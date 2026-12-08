"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";

import { Button } from "@/components/ui/button";
import { LatticeLoader } from "@/components/ui/lattice-loader";
import { ChatPanel } from "@/components/workspace/chat-panel";
import { NotesPanel } from "@/components/workspace/notes-panel";
import { SourcesPanel } from "@/components/workspace/sources-panel";
import { useSourcePolling } from "@/hooks/use-source-polling";
import {
  deleteConversation,
  listConversations,
  listMessages,
  sendChatMessage,
} from "@/lib/api/chat";
import { ApiError } from "@/lib/api/client";
import { getNotebook } from "@/lib/api/notebooks";
import { createNote, deleteNote, listNotes, updateNote } from "@/lib/api/notes";
import { deleteSource, listSources, uploadSource } from "@/lib/api/sources";
import type {
  ConversationResponse,
  MessageResponse,
  NoteResponse,
  NotebookResponse,
  SourceReference,
  SourceResponse,
} from "@/types/api";

type WorkspaceTab = "chat" | "sources" | "notes";

export default function NotebookWorkspacePage() {
  const params = useParams<{ notebookId: string }>();
  const notebookId = typeof params.notebookId === "string" ? params.notebookId : "";
  return <NotebookWorkspaceContent key={notebookId} notebookId={notebookId} />;
}

function NotebookWorkspaceContent({ notebookId }: { notebookId: string }) {

  const [notebook, setNotebook] = useState<NotebookResponse | null>(null);
  const [notebookLoading, setNotebookLoading] = useState(Boolean(notebookId));
  const [notebookNotFound, setNotebookNotFound] = useState(!notebookId);
  const [notebookError, setNotebookError] = useState<string | null>(null);

  const [sources, setSources] = useState<SourceResponse[]>([]);
  const [sourcesLoading, setSourcesLoading] = useState(Boolean(notebookId));
  const [sourcesError, setSourcesError] = useState<string | null>(null);

  const [notes, setNotes] = useState<NoteResponse[]>([]);
  const [notesLoading, setNotesLoading] = useState(Boolean(notebookId));
  const [notesError, setNotesError] = useState<string | null>(null);

  const [conversations, setConversations] = useState<ConversationResponse[]>([]);
  const [conversationsLoading, setConversationsLoading] = useState(Boolean(notebookId));
  const [conversationsError, setConversationsError] = useState<string | null>(null);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageResponse[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [messagesError, setMessagesError] = useState<string | null>(null);

  const [chatDraft, setChatDraft] = useState("");
  const [isSendingChat, setIsSendingChat] = useState(false);
  const [chatSendError, setChatSendError] = useState<string | null>(null);
  const [pendingUserMessage, setPendingUserMessage] = useState<string | null>(null);

  const [mobileTab, setMobileTab] = useState<WorkspaceTab>("chat");
  const [highlightedSource, setHighlightedSource] = useState<{
    sourceId: string;
    page?: number | string | null;
  } | null>(null);
  const [highlightedNoteId, setHighlightedNoteId] = useState<string | null>(null);

  const [isUploading, setIsUploading] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [sourcesReloadTick, setSourcesReloadTick] = useState(0);
  const [notesReloadTick, setNotesReloadTick] = useState(0);
  const [conversationsReloadTick, setConversationsReloadTick] = useState(0);
  const [messagesReloadTick, setMessagesReloadTick] = useState(0);

  const sendAbortRef = useRef<AbortController | null>(null);
  const skipNextMessagesFetchRef = useRef<string | null>(null);
  const highlightTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      sendAbortRef.current?.abort();
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (!notebookId) return undefined;

    const controller = new AbortController();
    let active = true;

    async function loadWorkspace() {
      try {
        const nb = await getNotebook(notebookId, controller.signal);
        if (!active) return;
        setNotebook(nb);
        setNotebookNotFound(false);
        setNotebookError(null);
        setNotebookLoading(false);

        const [sourcesResult, notesResult, conversationsResult] = await Promise.allSettled([
          listSources(notebookId, 0, 100, controller.signal),
          listNotes(notebookId, 0, 100, controller.signal),
          listConversations(notebookId, controller.signal),
        ]);
        if (!active) return;

        if (sourcesResult.status === "fulfilled") {
          setSources(sourcesResult.value);
          setSourcesError(null);
        } else {
          const err = sourcesResult.reason;
          if (!(err instanceof DOMException && err.name === "AbortError")) {
            setSourcesError(
              err instanceof ApiError
                ? err.detail
                : "Unable to load sources. Please check your connection.",
            );
          }
        }
        setSourcesLoading(false);

        if (notesResult.status === "fulfilled") {
          setNotes(notesResult.value);
          setNotesError(null);
        } else {
          const err = notesResult.reason;
          if (!(err instanceof DOMException && err.name === "AbortError")) {
            setNotesError(
              err instanceof ApiError
                ? err.detail
                : "Unable to load notes. Please check your connection.",
            );
          }
        }
        setNotesLoading(false);

        if (conversationsResult.status === "fulfilled") {
          setConversations(conversationsResult.value);
          setConversationsError(null);
          if (conversationsResult.value.length > 0) {
            setMessagesLoading(true);
            setActiveConversationId((prev) => prev ?? conversationsResult.value[0].id);
          }
        } else {
          const err = conversationsResult.reason;
          if (!(err instanceof DOMException && err.name === "AbortError")) {
            setConversationsError(
              err instanceof ApiError
                ? err.detail
                : "Unable to load conversation history. Please check your connection.",
            );
          }
        }
        setConversationsLoading(false);
      } catch (err) {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        if (err instanceof ApiError && (err.status === 404 || err.status === 422)) {
          setNotebookNotFound(true);
          setNotebookError(null);
        } else if (err instanceof ApiError) {
          setNotebookError(err.detail);
        } else {
          setNotebookError("Unable to load notebook. Please check your connection.");
        }
        setNotebookLoading(false);
        setSourcesLoading(false);
        setNotesLoading(false);
        setConversationsLoading(false);
      }
    }

    void loadWorkspace();
    return () => {
      active = false;
      controller.abort();
    };
  }, [notebookId, reloadTick]);

  useEffect(() => {
    if (sourcesReloadTick === 0 || !notebookId || !notebook) return undefined;

    const controller = new AbortController();
    let active = true;

    async function reloadSourcesOnly() {
      try {
        const data = await listSources(notebookId, 0, 100, controller.signal);
        if (!active) return;
        setSources(data);
        setSourcesError(null);
      } catch (err) {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        if (err instanceof ApiError) {
          setSourcesError(err.detail);
        } else {
          setSourcesError("Unable to load sources. Please check your connection.");
        }
      } finally {
        if (active) setSourcesLoading(false);
      }
    }

    void reloadSourcesOnly();
    return () => {
      active = false;
      controller.abort();
    };
  }, [notebookId, notebook, sourcesReloadTick]);

  useEffect(() => {
    if (notesReloadTick === 0 || !notebookId || !notebook) return undefined;

    const controller = new AbortController();
    let active = true;

    async function reloadNotesOnly() {
      try {
        const data = await listNotes(notebookId, 0, 100, controller.signal);
        if (!active) return;
        setNotes(data);
        setNotesError(null);
      } catch (err) {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        if (err instanceof ApiError) {
          setNotesError(err.detail);
        } else {
          setNotesError("Unable to load notes. Please check your connection.");
        }
      } finally {
        if (active) setNotesLoading(false);
      }
    }

    void reloadNotesOnly();
    return () => {
      active = false;
      controller.abort();
    };
  }, [notebookId, notebook, notesReloadTick]);

  useEffect(() => {
    if (conversationsReloadTick === 0 || !notebookId || !notebook) return undefined;

    const controller = new AbortController();
    let active = true;

    async function reloadConversationsOnly() {
      try {
        const data = await listConversations(notebookId, controller.signal);
        if (!active) return;
        setConversations(data);
        setConversationsError(null);
      } catch (err) {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        setConversationsError(
          err instanceof ApiError
            ? err.detail
            : "Unable to load conversation history. Please check your connection.",
        );
      } finally {
        if (active) setConversationsLoading(false);
      }
    }

    void reloadConversationsOnly();
    return () => {
      active = false;
      controller.abort();
    };
  }, [notebookId, notebook, conversationsReloadTick]);

  useEffect(() => {
    if (!notebookId || !activeConversationId) {
      return undefined;
    }

    if (skipNextMessagesFetchRef.current === activeConversationId) {
      skipNextMessagesFetchRef.current = null;
      return undefined;
    }

    const controller = new AbortController();
    let active = true;
    const requestedConversationId = activeConversationId;

    async function loadMessagesForConversation() {
      try {
        const data = await listMessages(notebookId, requestedConversationId, controller.signal);
        if (!active) return;
        setMessages(data);
        setMessagesError(null);
      } catch (err) {
        if (!active || (err instanceof DOMException && err.name === "AbortError")) return;
        if (err instanceof ApiError && err.status === 404) {
          setConversations((prev) => prev.filter((c) => c.id !== requestedConversationId));
          setActiveConversationId(null);
          setMessages([]);
          setStatusMessage("That conversation was no longer available.");
          return;
        }
        setMessagesError(
          err instanceof ApiError
            ? err.detail
            : "Unable to load conversation messages. Please check your connection.",
        );
      } finally {
        if (active) setMessagesLoading(false);
      }
    }

    void loadMessagesForConversation();
    return () => {
      active = false;
      controller.abort();
    };
  }, [notebookId, activeConversationId, messagesReloadTick]);

  const handleRetryNotebook = useCallback(() => {
    setNotebookLoading(true);
    setNotebookNotFound(false);
    setNotebookError(null);
    setSourcesLoading(true);
    setSourcesError(null);
    setNotesLoading(true);
    setNotesError(null);
    setConversationsLoading(true);
    setConversationsError(null);
    setReloadTick((t) => t + 1);
  }, []);

  const handleRetrySources = useCallback(() => {
    setSourcesLoading(true);
    setSourcesError(null);
    setSourcesReloadTick((t) => t + 1);
  }, []);

  const handleRetryNotes = useCallback(() => {
    setNotesLoading(true);
    setNotesError(null);
    setNotesReloadTick((t) => t + 1);
  }, []);

  const handleRetryConversations = useCallback(() => {
    setConversationsLoading(true);
    setConversationsError(null);
    setConversationsReloadTick((t) => t + 1);
  }, []);

  const handleRetryMessages = useCallback(() => {
    setMessagesLoading(true);
    setMessagesError(null);
    setMessagesReloadTick((t) => t + 1);
  }, []);

  const handleSelectConversation = useCallback(
    (conversationId: string) => {
      if (isSendingChat || conversationId === activeConversationId) return;
      setChatSendError(null);
      setMessages([]);
      setMessagesError(null);
      setMessagesLoading(true);
      setActiveConversationId(conversationId);
    },
    [isSendingChat, activeConversationId],
  );

  const handleNewChat = useCallback(() => {
    if (isSendingChat) return;
    setChatSendError(null);
    setMessagesError(null);
    setMessagesLoading(false);
    setMessages([]);
    setActiveConversationId(null);
  }, [isSendingChat]);

  const handleDeleteConversation = useCallback(
    async (conversationId: string) => {
      try {
        await deleteConversation(notebookId, conversationId);
      } catch (err) {
        if (!(err instanceof ApiError && err.status === 404)) {
          throw err;
        }
      }

      setConversations((prev) => prev.filter((c) => c.id !== conversationId));
      if (activeConversationId === conversationId) {
        setActiveConversationId(null);
        setMessages([]);
        setMessagesError(null);
        setMessagesLoading(false);
      }
      setStatusMessage("Conversation deleted.");
    },
    [notebookId, activeConversationId],
  );

  const handleSendMessage = useCallback(
    async (cleanMessage: string) => {
      if (sendAbortRef.current || isSendingChat || !notebookId) return;

      const controller = new AbortController();
      sendAbortRef.current = controller;

      const targetConversationId = activeConversationId;
      setIsSendingChat(true);
      setChatSendError(null);
      setPendingUserMessage(cleanMessage);

      try {
        const response = await sendChatMessage(
          notebookId,
          {
            message: cleanMessage,
            conversation_id: targetConversationId,
          },
          controller.signal,
        );

        const resolvedConvId = response.conversation_id ?? targetConversationId ?? "";
        const nowIso = new Date().toISOString();

        const userTurn: MessageResponse = {
          id: `local-user-${Date.now()}`,
          conversation_id: resolvedConvId,
          role: "user",
          content: cleanMessage,
          citations: [],
          created_at: nowIso,
        };
        const assistantTurn: MessageResponse = {
          id: `local-assistant-${Date.now()}`,
          conversation_id: resolvedConvId,
          role: "assistant",
          content: response.answer,
          citations: response.sources as unknown as Record<string, unknown>[],
          created_at: nowIso,
        };

        setChatDraft("");
        setPendingUserMessage(null);
        setMessages((prev) => [...prev, userTurn, assistantTurn]);

        if (!targetConversationId && response.conversation_id) {
          skipNextMessagesFetchRef.current = response.conversation_id;
          setActiveConversationId(response.conversation_id);
          try {
            const refreshed = await listConversations(notebookId, controller.signal);
            setConversations(refreshed);
            setConversationsError(null);
          } catch (refreshErr) {
            if (refreshErr instanceof DOMException && refreshErr.name === "AbortError") return;
            setConversations((prev) => [
              {
                id: response.conversation_id!,
                notebook_id: notebookId,
                user_id: notebook?.user_id ?? "",
                title: null,
                created_at: nowIso,
                updated_at: nowIso,
              },
              ...prev.filter((c) => c.id !== response.conversation_id),
            ]);
          }
        } else if (targetConversationId) {
          setConversations((prev) => {
            const existing = prev.find((c) => c.id === targetConversationId);
            if (!existing) return prev;
            const updated = { ...existing, updated_at: nowIso };
            return [updated, ...prev.filter((c) => c.id !== targetConversationId)];
          });
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setPendingUserMessage(null);

        if (err instanceof ApiError) {
          if (err.status === 429) {
            setChatSendError(
              err.retryAfterSeconds
                ? `Chat rate limit reached. Wait ${err.retryAfterSeconds}s and retry. Your question has been preserved.`
                : `${err.detail} Your question has been preserved.`,
            );
            return;
          }
          if (err.status === 404 && targetConversationId) {
            setConversations((prev) => prev.filter((c) => c.id !== targetConversationId));
            setActiveConversationId(null);
            setMessages([]);
            setChatSendError(
              "That conversation is no longer available. Your question has been preserved—send again to start a new chat.",
            );
            return;
          }
          if (err.status === 503 || err.status === 504) {
            setChatSendError(`${err.detail} Your question has been preserved.`);
            return;
          }
          setChatSendError(err.detail);
          return;
        }

        setChatSendError(
          "Unable to send message. Please check your connection and retry. Your question has been preserved.",
        );
      } finally {
        if (sendAbortRef.current === controller) {
          sendAbortRef.current = null;
        }
        setIsSendingChat(false);
      }
    },
    [isSendingChat, notebookId, activeConversationId, notebook?.user_id],
  );

  const handleSelectCitation = useCallback(
    (citation: SourceReference) => {
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current);
      }

      if (citation.type === "note" && citation.note_id) {
        const exists = notes.some((n) => n.id === citation.note_id);
        if (!exists) {
          setStatusMessage(
            `Referenced note "${citation.title ?? "Untitled note"}" is no longer in this notebook.`,
          );
          return;
        }

        setHighlightedSource(null);
        setHighlightedNoteId(citation.note_id);
        setMobileTab("notes");
        window.requestAnimationFrame(() => {
          document.getElementById(`note-${citation.note_id}`)?.scrollIntoView({
            behavior: "smooth",
            block: "center",
          });
        });
      } else if (citation.source_id) {
        const exists = sources.some((s) => s.id === citation.source_id);
        if (!exists) {
          const pageInfo =
            citation.page !== null && citation.page !== undefined ? ` (page ${citation.page})` : "";
          setStatusMessage(
            `Referenced source "${citation.filename ?? "PDF Source"}"${pageInfo} is no longer in this notebook.`,
          );
          return;
        }

        setHighlightedNoteId(null);
        setHighlightedSource({ sourceId: citation.source_id, page: citation.page ?? null });
        setMobileTab("sources");
        window.requestAnimationFrame(() => {
          document.getElementById(`source-${citation.source_id}`)?.scrollIntoView({
            behavior: "smooth",
            block: "center",
          });
        });
      }

      highlightTimerRef.current = window.setTimeout(() => {
        setHighlightedSource(null);
        setHighlightedNoteId(null);
      }, 4000);
    },
    [notes, sources],
  );

  const hasActiveSources = useMemo(
    () => sources.some((src) => src.status === "PENDING" || src.status === "PROCESSING"),
    [sources],
  );

  const handleSourcesUpdate = useCallback((updated: SourceResponse[]) => {
    setSources(updated);
  }, []);

  const { isPollingPaused, pollingError, retryPolling, resetPollingErrors } = useSourcePolling({
    notebookId,
    enabled: Boolean(notebook) && !sourcesLoading && !sourcesError,
    hasActiveSources,
    onSourcesUpdate: handleSourcesUpdate,
  });

  const handleUpload = useCallback(
    async (file: File) => {
      setIsUploading(true);
      try {
        const created = await uploadSource(notebookId, file);
        resetPollingErrors();
        setStatusMessage(`Uploaded "${created.filename}". Ingestion queued.`);
        try {
          const refreshed = await listSources(notebookId);
          setSources(refreshed);
        } catch {
          setSources((prev) => [created, ...prev.filter((item) => item.id !== created.id)]);
        }
      } finally {
        setIsUploading(false);
      }
    },
    [notebookId, resetPollingErrors],
  );

  const handleDelete = useCallback(
    async (sourceId: string) => {
      const target = sources.find((s) => s.id === sourceId);
      try {
        await deleteSource(notebookId, sourceId);
        const refreshed = await listSources(notebookId);
        setSources(refreshed);
        setStatusMessage(target ? `Deleted "${target.filename}".` : "Source deleted.");
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          setSources((prev) => prev.filter((s) => s.id !== sourceId));
          setStatusMessage("Source was already removed.");
          return;
        }
        throw err;
      }
    },
    [notebookId, sources],
  );

  const handleCreateNote = useCallback(
    async (values: { title: string; content: string }) => {
      const created = await createNote(notebookId, values);
      setStatusMessage(`Created note "${created.title}" and indexed it for retrieval.`);
      try {
        const refreshed = await listNotes(notebookId);
        setNotes(refreshed);
      } catch {
        setNotes((prev) => [created, ...prev.filter((item) => item.id !== created.id)]);
      }
    },
    [notebookId],
  );

  const handleUpdateNote = useCallback(
    async (noteId: string, values: { title: string; content: string }) => {
      const updated = await updateNote(notebookId, noteId, values);
      setStatusMessage(`Updated note "${updated.title}" and refreshed its index.`);
      try {
        const refreshed = await listNotes(notebookId);
        setNotes(refreshed);
      } catch {
        setNotes((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      }
    },
    [notebookId],
  );

  const handleDeleteNote = useCallback(
    async (noteId: string) => {
      const target = notes.find((n) => n.id === noteId);
      try {
        await deleteNote(notebookId, noteId);
        const refreshed = await listNotes(notebookId);
        setNotes(refreshed);
        setStatusMessage(target ? `Deleted note "${target.title}".` : "Note deleted.");
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          setNotes((prev) => prev.filter((n) => n.id !== noteId));
          setStatusMessage("Note was already removed.");
          return;
        }
        throw err;
      }
    },
    [notebookId, notes],
  );

  if (notebookLoading) {
    return (
      <section aria-busy="true" aria-label="Loading notebook workspace" className="space-y-8">
        <div className="space-y-4">
          <div className="inline-flex items-center rounded-full border border-border bg-surface px-4 py-2">
            <LatticeLoader
              status="working"
              label="Loading workspace..."
              color="var(--hairline)"
              cellSize={4}
              gap={2}
              fontSize={13}
              showTimer={false}
            />
          </div>
          <div className="h-9 w-72 animate-pulse rounded-[16px] bg-surface" />
          <div className="h-5 w-96 max-w-full animate-pulse rounded-[12px] bg-surface" />
        </div>
        <div className="h-44 animate-pulse rounded-[24px] border border-border bg-surface" />
      </section>
    );
  }

  if (notebookNotFound) {
    return (
      <section className="space-y-6 rounded-[24px] border border-border bg-surface p-8 sm:p-12">
        <div className="space-y-2">
          <h1 className="font-heading text-[30px] leading-[1.3] font-normal text-ink">
            Notebook not found
          </h1>
          <p className="max-w-lg text-[16px] leading-[1.5] text-muted-foreground">
            This notebook does not exist or you do not have permission to access it.
          </p>
        </div>

        <Link
          href="/dashboard"
          className="inline-flex h-[46px] items-center gap-2 rounded-[24px] border border-[var(--border-strong)] bg-card px-5 text-[15px] font-medium text-ink no-underline hover:bg-surface-raised"
        >
          <ArrowLeft className="size-4" />
          Back to Dashboard
        </Link>
      </section>
    );
  }

  if (notebookError || !notebook) {
    return (
      <section className="space-y-6 rounded-[24px] border border-[var(--border-strong)] bg-surface p-8 sm:p-10">
        <div className="space-y-2">
          <h1 className="font-heading text-[28px] leading-[1.3] font-normal text-ink">
            Unable to open notebook
          </h1>
          <p role="alert" className="text-[15px] font-medium text-ink">
            {notebookError ?? "Unable to load notebook. Please try again."}
          </p>
        </div>

        <div className="flex flex-wrap gap-3">
          <Button type="button" onClick={handleRetryNotebook}>
            Retry
          </Button>
          <Link
            href="/dashboard"
            className="inline-flex h-[46px] items-center gap-2 rounded-[24px] border border-[var(--border-strong)] bg-card px-5 text-[15px] font-medium text-ink no-underline hover:bg-surface-raised"
          >
            <ArrowLeft className="size-4" />
            Back to Dashboard
          </Link>
        </div>
      </section>
    );
  }

  return (
    <div className="nb-enter space-y-8">
      <header className="space-y-4 rounded-[24px] border border-border bg-surface/80 p-6 sm:p-8">
        <Link
          href="/dashboard"
          className="inline-flex h-11 items-center gap-2 rounded-full border border-border bg-card px-4 text-[14px] font-medium text-ink no-underline shadow-[var(--card-shadow)] transition-colors hover:border-hairline/40 hover:bg-surface-raised"
        >
          <ArrowLeft className="size-4" />
          Back to Dashboard
        </Link>

        <div className="space-y-2">
          <h1 className="font-heading text-[32px] leading-[1.2] font-normal break-words text-ink sm:text-[36px]">
            {notebook.title}
          </h1>
          {notebook.description?.trim() && (
            <p className="max-w-3xl text-[16px] leading-[1.56] break-words text-muted-foreground">
              {notebook.description}
            </p>
          )}
        </div>
      </header>

      {statusMessage && (
        <div
          role="status"
          className="flex items-center justify-between gap-4 rounded-[24px] border border-hairline bg-surface px-6 py-4 text-[15px] text-ink"
        >
          <span>{statusMessage}</span>
          <Button
            type="button"
            variant="ghost"
            size="xs"
            onClick={() => setStatusMessage(null)}
          >
            Dismiss
          </Button>
        </div>
      )}

      <div
        role="tablist"
        aria-label="Workspace sections"
        className="grid grid-cols-3 gap-1.5 rounded-[24px] border border-border bg-surface p-1.5 lg:hidden"
      >
        {(
          [
            { id: "chat", label: "Chat" },
            { id: "sources", label: `Sources (${sources.length})` },
            { id: "notes", label: `Notes (${notes.length})` },
          ] as const
        ).map((tab) => {
          const selected = mobileTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setMobileTab(tab.id)}
              className={`min-h-11 rounded-full px-3 text-[13px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-transparent focus-visible:shadow-[0_0_0_2px_var(--ring)] ${
                selected
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-surface-raised hover:text-ink"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,440px)_minmax(0,1fr)]">
        <div
          className={
            mobileTab === "chat" ? "hidden lg:block lg:space-y-10" : "space-y-10"
          }
        >
          <div className={mobileTab === "sources" ? "block" : "hidden lg:block"}>
            <SourcesPanel
              sources={sources}
              loading={sourcesLoading}
              loadError={sourcesError}
              isPollingPaused={isPollingPaused}
              pollingError={pollingError}
              isUploading={isUploading}
              highlightedSource={highlightedSource}
              onRetryLoad={handleRetrySources}
              onRetryPolling={retryPolling}
              onUpload={handleUpload}
              onDelete={handleDelete}
            />
          </div>

          <div className={mobileTab === "notes" ? "block" : "hidden lg:block"}>
            <NotesPanel
              notes={notes}
              loading={notesLoading}
              loadError={notesError}
              highlightedNoteId={highlightedNoteId}
              onRetryLoad={handleRetryNotes}
              onCreate={handleCreateNote}
              onUpdate={handleUpdateNote}
              onDelete={handleDeleteNote}
            />
          </div>
        </div>

        <div className={mobileTab === "chat" ? "block" : "hidden lg:block"}>
          <ChatPanel
            notebookTitle={notebook.title}
            hasKnowledge={
              sources.some((s) => s.status === "COMPLETED") || notes.length > 0
            }
            conversations={conversations}
            conversationsLoading={conversationsLoading}
            conversationsError={conversationsError}
            activeConversationId={activeConversationId}
            messages={messages}
            messagesLoading={messagesLoading}
            messagesError={messagesError}
            draft={chatDraft}
            isSending={isSendingChat}
            sendError={chatSendError}
            pendingUserMessage={pendingUserMessage}
            onDraftChange={setChatDraft}
            onSelectConversation={handleSelectConversation}
            onNewChat={handleNewChat}
            onDeleteConversation={handleDeleteConversation}
            onRetryConversations={handleRetryConversations}
            onRetryMessages={handleRetryMessages}
            onSendMessage={handleSendMessage}
            onSelectCitation={handleSelectCitation}
          />
        </div>
      </div>
    </div>
  );
}

