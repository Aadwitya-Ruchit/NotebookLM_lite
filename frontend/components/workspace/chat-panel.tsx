"use client";

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { History, MessageSquare, Plus, Send, Sparkles, Trash2, X } from "lucide-react";

import { ConfirmDeleteDialog } from "@/components/shared/confirm-delete-dialog";
import { Button } from "@/components/ui/button";
import { LatticeLoader } from "@/components/ui/lattice-loader";
import { Magnet } from "@/components/ui/magnet";
import { Textarea } from "@/components/ui/textarea";
import { CitationList } from "@/components/workspace/citation-list";
import { ApiError } from "@/lib/api/client";
import { MAX_CHAT_MESSAGE_LENGTH, validateChatMessage } from "@/lib/validators";
import type { ConversationResponse, MessageResponse, SourceReference } from "@/types/api";

interface ChatPanelProps {
  notebookTitle: string;
  hasKnowledge: boolean;
  conversations: ConversationResponse[];
  conversationsLoading: boolean;
  conversationsError: string | null;
  activeConversationId: string | null;
  messages: MessageResponse[];
  messagesLoading: boolean;
  messagesError: string | null;
  draft: string;
  isSending: boolean;
  sendError: string | null;
  pendingUserMessage: string | null;
  onDraftChange: (value: string) => void;
  onSelectConversation: (conversationId: string) => void;
  onNewChat: () => void;
  onDeleteConversation: (conversationId: string) => Promise<void>;
  onRetryConversations: () => void;
  onRetryMessages: () => void;
  onSendMessage: (message: string) => Promise<void>;
  onSelectCitation: (citation: SourceReference) => void;
}

function formatConversationLabel(conv: ConversationResponse): string {
  if (conv.title?.trim()) return conv.title.trim();
  const date = new Date(conv.updated_at || conv.created_at);
  if (Number.isNaN(date.getTime())) return "Conversation";
  return `Chat · ${date.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  })} ${date.toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  })}`;
}

function formatMessageTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });
}

export function ChatPanel({
  notebookTitle,
  hasKnowledge,
  conversations,
  conversationsLoading,
  conversationsError,
  activeConversationId,
  messages,
  messagesLoading,
  messagesError,
  draft,
  isSending,
  sendError,
  pendingUserMessage,
  onDraftChange,
  onSelectConversation,
  onNewChat,
  onDeleteConversation,
  onRetryConversations,
  onRetryMessages,
  onSendMessage,
  onSelectCitation,
}: ChatPanelProps) {
  const [historyOpen, setHistoryOpen] = useState(false);
  const [localValidationError, setLocalValidationError] = useState<string | null>(null);
  const [deletingConversation, setDeletingConversation] =
    useState<ConversationResponse | null>(null);
  const [isDeletingConversation, setIsDeletingConversation] = useState(false);
  const [deleteConversationError, setDeleteConversationError] = useState<string | null>(null);

  const threadEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    threadEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, pendingUserMessage, activeConversationId]);

  const activeConversation = conversations.find((c) => c.id === activeConversationId) ?? null;
  const displayError = localValidationError ?? sendError;

  async function submitDraft() {
    if (isSending) return;
    setLocalValidationError(null);

    const validated = validateChatMessage(draft);
    if (validated.error !== null) {
      setLocalValidationError(validated.error);
      return;
    }

    await onSendMessage(validated.message);
  }

  function handleFormSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submitDraft();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitDraft();
    }
  }

  async function handleConfirmDeleteConversation() {
    if (!deletingConversation) return;
    setIsDeletingConversation(true);
    setDeleteConversationError(null);

    try {
      await onDeleteConversation(deletingConversation.id);
      setDeletingConversation(null);
    } catch (err) {
      setDeleteConversationError(
        err instanceof ApiError ? err.detail : "Unable to delete conversation. Please try again.",
      );
    } finally {
      setIsDeletingConversation(false);
    }
  }

  return (
    <section
      aria-labelledby="chat-heading"
      className="flex min-h-[540px] flex-col rounded-[24px] border border-border bg-surface/60 lg:h-[calc(100dvh-220px)] lg:min-h-[600px]"
    >
      {/* Header & Conversation Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-4 sm:px-6">
        <div className="min-w-0 space-y-0.5">
          <div className="flex items-center gap-2">
            <Sparkles aria-hidden="true" className="size-4 shrink-0 text-hairline" />
            <h2
              id="chat-heading"
              className="font-heading text-[22px] leading-[1.3] font-normal text-ink"
            >
              Grounded AI Chat
            </h2>
          </div>
          <p className="truncate text-[13px] text-muted-foreground">
            {activeConversation
              ? formatConversationLabel(activeConversation)
              : `New conversation · ${notebookTitle}`}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-expanded={historyOpen}
            aria-controls="conversation-history-drawer"
            onClick={() => setHistoryOpen((prev) => !prev)}
          >
            <History />
            <span>History</span>
            {!conversationsLoading && !conversationsError && (
              <span className="rounded-full bg-surface-raised px-2 py-0.5 text-[12px] text-ink">
                {conversations.length}
              </span>
            )}
          </Button>

          <Magnet magnetStrength={4} padding={24} disabled={isSending}>
            <Button type="button" size="sm" disabled={isSending} onClick={onNewChat}>
              <Plus />
              <span>New Chat</span>
            </Button>
          </Magnet>
        </div>
      </div>

      {/* Collapsible Conversation History Drawer */}
      {historyOpen && (
        <div
          id="conversation-history-drawer"
          className="border-b border-border bg-card/90 px-5 py-4 sm:px-6"
        >
          <div className="mb-3 flex items-center justify-between gap-2">
            <h3 className="font-heading text-[15px] font-medium text-ink">
              Conversation History
            </h3>
            <Button
              type="button"
              variant="ghost"
              size="icon-xs"
              aria-label="Close conversation history"
              onClick={() => setHistoryOpen(false)}
            >
              <X />
            </Button>
          </div>

          {conversationsError ? (
            <div
              role="alert"
              className="flex flex-col gap-3 rounded-[16px] border border-[var(--border-strong)] bg-surface p-4 sm:flex-row sm:items-center sm:justify-between"
            >
              <p className="text-[14px] text-ink">{conversationsError}</p>
              <Button type="button" variant="outline" size="xs" onClick={onRetryConversations}>
                Retry
              </Button>
            </div>
          ) : conversationsLoading ? (
            <div aria-busy="true" className="space-y-2">
              <div className="h-11 animate-pulse rounded-[16px] bg-surface" />
              <div className="h-11 animate-pulse rounded-[16px] bg-surface" />
            </div>
          ) : conversations.length === 0 ? (
            <p className="text-[14px] text-muted-foreground">
              No saved conversations yet. Send a message below to start one.
            </p>
          ) : (
            <ul className="max-h-56 space-y-2 overflow-y-auto pr-1">
              {conversations.map((conv) => {
                const isActive = conv.id === activeConversationId;
                const label = formatConversationLabel(conv);

                return (
                  <li
                    key={conv.id}
                    className={`flex items-center justify-between gap-2 rounded-[16px] border px-3 py-1.5 transition-colors ${
                      isActive
                        ? "border-hairline bg-surface"
                        : "border-border bg-card hover:bg-surface/70"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onSelectConversation(conv.id);
                        setHistoryOpen(false);
                      }}
                      className="flex min-h-11 min-w-0 flex-1 items-center gap-2.5 text-left focus-visible:outline-2 focus-visible:outline-transparent focus-visible:shadow-[0_0_0_2px_var(--ring)]"
                    >
                      <MessageSquare
                        aria-hidden="true"
                        className={`size-4 shrink-0 ${isActive ? "text-hairline" : "text-faint"}`}
                      />
                      <span className="truncate text-[14px] font-medium text-ink">{label}</span>
                    </button>

                    <Button
                      type="button"
                      variant="ghost"
                      size="icon-sm"
                      aria-label={`Delete ${label}`}
                      onClick={() => {
                        setDeleteConversationError(null);
                        setDeletingConversation(conv);
                      }}
                    >
                      <Trash2 />
                    </Button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}

      {/* Independent conversation list error notice when drawer is closed */}
      {!historyOpen && conversationsError && (
        <div
          role="alert"
          className="mx-5 mt-4 flex flex-col gap-3 rounded-[16px] border border-[var(--border-strong)] bg-card px-4 py-3 sm:mx-6 sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="text-[14px] text-ink">{conversationsError}</p>
          <Button type="button" variant="outline" size="xs" onClick={onRetryConversations}>
            Retry history
          </Button>
        </div>
      )}

      {/* Message Thread */}
      <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5 sm:px-6">
        {messagesError ? (
          <div
            role="alert"
            className="flex flex-col gap-4 rounded-[20px] border border-[var(--border-strong)] bg-card p-5 sm:flex-row sm:items-center sm:justify-between"
          >
            <p className="text-[15px] font-medium text-ink">{messagesError}</p>
            <Button type="button" variant="outline" size="sm" onClick={onRetryMessages}>
              Retry
            </Button>
          </div>
        ) : messagesLoading ? (
          <div aria-busy="true" aria-label="Loading conversation messages" className="space-y-4">
            <div className="inline-flex items-center rounded-full border border-border bg-card px-4 py-2">
              <LatticeLoader
                status="working"
                label="Loading messages..."
                color="var(--hairline)"
                cellSize={4}
                gap={2}
                fontSize={13}
                showTimer={false}
              />
            </div>
            <div className="ml-auto h-16 w-2/3 animate-pulse rounded-[20px] bg-card" />
            <div className="h-28 w-5/6 animate-pulse rounded-[20px] border border-border bg-card" />
          </div>
        ) : messages.length === 0 && !pendingUserMessage ? (
          <div className="flex h-full min-h-[240px] flex-col items-start justify-center rounded-[20px] border border-border bg-card p-6 sm:p-8">
            <h3 className="font-heading text-[20px] font-medium text-ink">
              {hasKnowledge ? "Ask anything about your notebook" : "Ready when your knowledge is"}
            </h3>
            <p className="mt-2 max-w-lg text-[15px] leading-[1.5] text-muted-foreground">
              {hasKnowledge
                ? "Answers are grounded strictly in your uploaded PDFs and personal notes, with clickable citations back to each source."
                : "Upload a PDF source or write a note first for grounded citations. If you ask now, the assistant will let you know when no context matches."}
            </p>
          </div>
        ) : (
          <div className="space-y-4">
            {messages.map((msg) => {
              const isUser = msg.role === "user";
              const timeLabel = formatMessageTime(msg.created_at);

              return (
                <article
                  key={msg.id}
                  aria-label={isUser ? "Your message" : "Assistant response"}
                  className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}
                >
                  <div
                    className={`max-w-[92%] rounded-[20px] px-4 py-3.5 sm:max-w-[85%] sm:px-5 ${
                      isUser
                        ? "bg-primary text-primary-foreground"
                        : "border border-border bg-card text-ink shadow-[var(--card-shadow)]"
                    }`}
                  >
                    <div className="mb-1 flex items-center justify-between gap-3 text-[11px] font-medium opacity-75">
                      <span>{isUser ? "You" : "Assistant"}</span>
                      {timeLabel && <span>{timeLabel}</span>}
                    </div>
                    <p className="whitespace-pre-wrap break-words text-[15px] leading-[1.55]">
                      {msg.content}
                    </p>
                    {!isUser && (
                      <CitationList
                        citations={msg.citations}
                        onSelectCitation={onSelectCitation}
                      />
                    )}
                  </div>
                </article>
              );
            })}

            {pendingUserMessage && (
              <>
                <article aria-label="Sending message" className="flex flex-col items-end">
                  <div className="max-w-[92%] rounded-[20px] bg-primary px-4 py-3.5 text-primary-foreground sm:max-w-[85%] sm:px-5">
                    <div className="mb-1 text-[11px] font-medium opacity-75">You</div>
                    <p className="whitespace-pre-wrap break-words text-[15px] leading-[1.55]">
                      {pendingUserMessage}
                    </p>
                  </div>
                </article>
                <div
                  aria-live="polite"
                  className="inline-flex items-center rounded-[20px] border border-border bg-card px-4 py-3 shadow-[var(--card-shadow)]"
                >
                  <LatticeLoader
                    status="working"
                    label="Thinking..."
                    color="var(--hairline)"
                    cellSize={4}
                    gap={2}
                    fontSize={14}
                    showTimer={true}
                  />
                </div>
              </>
            )}
          </div>
        )}
        <div ref={threadEndRef} />
      </div>

      {/* Message Composer */}
      <form
        onSubmit={handleFormSubmit}
        noValidate
        className="space-y-3 border-t border-border bg-card/70 px-5 py-4 rounded-b-[24px] sm:px-6"
      >
        {displayError && (
          <div
            role="alert"
            className="rounded-[16px] border border-[var(--border-strong)] bg-surface px-4 py-2.5 text-[14px] text-ink"
          >
            {displayError}
          </div>
        )}

        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="chat-composer-input" className="text-[13px] font-medium text-ink">
              Ask a question
            </label>
            <span className="text-[12px] text-faint">
              {draft.length.toLocaleString()} / {MAX_CHAT_MESSAGE_LENGTH.toLocaleString()}
            </span>
          </div>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <Textarea
              id="chat-composer-input"
              value={draft}
              onChange={(event) => {
                onDraftChange(event.target.value);
                if (localValidationError) setLocalValidationError(null);
              }}
              onKeyDown={handleKeyDown}
              placeholder="Ask about your PDFs or notes... (Enter to send, Shift+Enter for new line)"
              maxLength={MAX_CHAT_MESSAGE_LENGTH}
              disabled={isSending}
              rows={2}
              className="min-h-[60px] flex-1 resize-y rounded-[20px]"
            />

            <Button
              type="submit"
              disabled={isSending}
              className="w-full shrink-0 sm:w-auto"
            >
              <Send />
              <span>{isSending ? "Sending..." : "Send"}</span>
            </Button>
          </div>
        </div>
      </form>

      <ConfirmDeleteDialog
        open={deletingConversation !== null}
        onOpenChange={(open) => {
          if (!open) {
            setDeleteConversationError(null);
            setDeletingConversation(null);
          }
        }}
        title="Delete conversation?"
        description="This permanently deletes this conversation and all of its messages."
        confirmLabel="Delete conversation"
        isDeleting={isDeletingConversation}
        error={deleteConversationError}
        onConfirm={() => void handleConfirmDeleteConversation()}
      />
    </section>
  );
}
