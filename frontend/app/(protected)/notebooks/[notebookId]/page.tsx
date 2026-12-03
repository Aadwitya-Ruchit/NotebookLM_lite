"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";

import { Button } from "@/components/ui/button";
import { LatticeLoader } from "@/components/ui/lattice-loader";
import { SpotlightCard } from "@/components/ui/spotlight-card";
import { SourcesPanel } from "@/components/workspace/sources-panel";
import { useSourcePolling } from "@/hooks/use-source-polling";
import { ApiError } from "@/lib/api/client";
import { getNotebook } from "@/lib/api/notebooks";
import { deleteSource, listSources, uploadSource } from "@/lib/api/sources";
import type { NotebookResponse, SourceResponse } from "@/types/api";

export default function NotebookWorkspacePage() {
  const params = useParams<{ notebookId: string }>();
  const notebookId = typeof params.notebookId === "string" ? params.notebookId : "";

  const [notebook, setNotebook] = useState<NotebookResponse | null>(null);
  const [notebookLoading, setNotebookLoading] = useState(Boolean(notebookId));
  const [notebookNotFound, setNotebookNotFound] = useState(!notebookId);
  const [notebookError, setNotebookError] = useState<string | null>(null);

  const [sources, setSources] = useState<SourceResponse[]>([]);
  const [sourcesLoading, setSourcesLoading] = useState(Boolean(notebookId));
  const [sourcesError, setSourcesError] = useState<string | null>(null);

  const [isUploading, setIsUploading] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [sourcesReloadTick, setSourcesReloadTick] = useState(0);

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

        try {
          const initialSources = await listSources(notebookId, 0, 100, controller.signal);
          if (!active) return;
          setSources(initialSources);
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

  const handleRetryNotebook = useCallback(() => {
    setNotebookLoading(true);
    setNotebookNotFound(false);
    setNotebookError(null);
    setSourcesLoading(true);
    setSourcesError(null);
    setReloadTick((t) => t + 1);
  }, []);

  const handleRetrySources = useCallback(() => {
    setSourcesLoading(true);
    setSourcesError(null);
    setSourcesReloadTick((t) => t + 1);
  }, []);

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

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
        <SourcesPanel
          sources={sources}
          loading={sourcesLoading}
          loadError={sourcesError}
          isPollingPaused={isPollingPaused}
          pollingError={pollingError}
          isUploading={isUploading}
          onRetryLoad={handleRetrySources}
          onRetryPolling={retryPolling}
          onUpload={handleUpload}
          onDelete={handleDelete}
        />

        <aside className="h-fit">
          <SpotlightCard className="bg-surface p-6">
            <div className="space-y-4">
              <h2 className="font-heading text-[20px] font-medium text-ink">
                Workspace Modules
              </h2>
              <p className="text-[14px] leading-[1.5] text-muted-foreground">
                PDF Sources and ingestion status are active in Phase 3. Notes and grounded AI Chat panels will be added in Phases 4 and 5.
              </p>
              <ul className="space-y-2 border-t border-border pt-4 text-[13px] font-medium text-muted-foreground">
                <li className="flex items-center justify-between">
                  <span className="text-ink">PDF Sources</span>
                  <span className="rounded-full border border-hairline/40 bg-card px-2.5 py-0.5 text-[12px] text-[var(--link-hover)]">
                    Active
                  </span>
                </li>
                <li className="flex items-center justify-between">
                  <span>Notes</span>
                  <span className="rounded-full border border-border bg-card px-2.5 py-0.5 text-[12px] text-faint">
                    Phase 4
                  </span>
                </li>
                <li className="flex items-center justify-between">
                  <span>Grounded AI Chat</span>
                  <span className="rounded-full border border-border bg-card px-2.5 py-0.5 text-[12px] text-faint">
                    Phase 5
                  </span>
                </li>
              </ul>
            </div>
          </SpotlightCard>
        </aside>
      </div>
    </div>
  );
}

