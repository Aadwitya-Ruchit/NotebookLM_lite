"use client";

import { useState } from "react";
import { FileText, Trash2 } from "lucide-react";

import { ConfirmDeleteDialog } from "@/components/shared/confirm-delete-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Counter } from "@/components/ui/counter";
import { LatticeLoader, type LatticeStatus } from "@/components/ui/lattice-loader";
import { SpotlightCard } from "@/components/ui/spotlight-card";
import { PdfUploadZone } from "@/components/workspace/pdf-upload-zone";
import { ApiError } from "@/lib/api/client";
import { formatFileSize } from "@/lib/validators";
import type { SourceResponse } from "@/types/api";

interface SourcesPanelProps {
  sources: SourceResponse[];
  loading: boolean;
  loadError: string | null;
  isPollingPaused: boolean;
  pollingError: string | null;
  isUploading: boolean;
  highlightedSource?: { sourceId: string; page?: number | string | null } | null;
  onRetryLoad: () => void;
  onRetryPolling: () => void;
  onUpload: (file: File) => Promise<void>;
  onDelete: (sourceId: string) => Promise<void>;
}

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function getStatusVisual(status: string): {
  latticeStatus: LatticeStatus;
  label: string;
  color: string;
  showTimer: boolean;
} {
  switch (status) {
    case "COMPLETED":
      return {
        latticeStatus: "done",
        label: "COMPLETED",
        color: "var(--status-done)",
        showTimer: false,
      };
    case "FAILED":
      return {
        latticeStatus: "error",
        label: "FAILED",
        color: "var(--ink)",
        showTimer: false,
      };
    case "PROCESSING":
      return {
        latticeStatus: "working",
        label: "PROCESSING",
        color: "var(--hairline)",
        showTimer: true,
      };
    case "PENDING":
    default:
      return {
        latticeStatus: "working",
        label: status || "PENDING",
        color: "var(--faint)",
        showTimer: false,
      };
  }
}

export function SourcesPanel({
  sources,
  loading,
  loadError,
  isPollingPaused,
  pollingError,
  isUploading,
  highlightedSource = null,
  onRetryLoad,
  onRetryPolling,
  onUpload,
  onDelete,
}: SourcesPanelProps) {
  const [deletingSource, setDeletingSource] = useState<SourceResponse | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  async function handleConfirmDelete() {
    if (!deletingSource) return;
    setIsDeleting(true);
    setDeleteError(null);

    try {
      await onDelete(deletingSource.id);
      setDeletingSource(null);
    } catch (err) {
      if (err instanceof ApiError) {
        setDeleteError(err.detail);
      } else {
        setDeleteError("Unable to delete source. Please try again.");
      }
    } finally {
      setIsDeleting(false);
    }
  }

  return (
    <section aria-labelledby="sources-heading" className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="space-y-1">
          <h2 id="sources-heading" className="font-heading text-[24px] leading-[1.3] font-normal text-ink">
            Sources
          </h2>
          <p className="text-[15px] leading-[1.47] text-muted-foreground">
            PDF documents uploaded to this notebook are indexed for retrieval.
          </p>
        </div>
        {!loading && !loadError && (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1 text-[13px] font-medium text-muted-foreground">
            <Counter value={sources.length} fontSize={13} textColor="var(--ink)" />
            <span>{sources.length === 1 ? "source" : "sources"}</span>
          </span>
        )}
      </div>

      <PdfUploadZone
        disabled={Boolean(loadError)}
        isUploading={isUploading}
        onUpload={onUpload}
      />

      {isPollingPaused && pollingError && (
        <div
          role="alert"
          className="flex flex-col gap-4 rounded-[24px] border border-[var(--border-strong)] bg-surface p-6 sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="text-[15px] font-medium text-ink">{pollingError}</p>
          <Button type="button" variant="outline" onClick={onRetryPolling}>
            Retry status updates
          </Button>
        </div>
      )}

      {loadError && (
        <div
          role="alert"
          className="flex flex-col gap-4 rounded-[24px] border border-[var(--border-strong)] bg-surface p-6 sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="text-[15px] font-medium text-ink">{loadError}</p>
          <Button type="button" variant="outline" onClick={onRetryLoad}>
            Retry
          </Button>
        </div>
      )}

      {loading ? (
        <div
          aria-busy="true"
          aria-label="Loading sources"
          className="space-y-4"
        >
          <div className="inline-flex items-center rounded-full border border-border bg-surface px-4 py-2">
            <LatticeLoader
              status="working"
              label="Loading sources..."
              color="var(--hairline)"
              cellSize={4}
              gap={2}
              fontSize={13}
              showTimer={false}
            />
          </div>
          {[0, 1].map((item) => (
            <div
              key={item}
              className="h-[104px] animate-pulse rounded-[24px] border border-border bg-surface"
            />
          ))}
        </div>
      ) : !loadError && sources.length === 0 ? (
        <div className="rounded-[24px] border border-border bg-surface p-8 sm:p-10">
          <h3 className="font-heading text-[20px] font-medium text-ink">
            No sources uploaded yet
          </h3>
          <p className="mt-2 max-w-xl text-[15px] leading-[1.47] text-muted-foreground">
            Upload a PDF above to start ingestion. Status will update automatically from PENDING to COMPLETED.
          </p>
        </div>
      ) : (
        <ul className="space-y-4">
          {sources.map((source) => {
            const statusVisual = getStatusVisual(source.status);
            const dateLabel = formatTimestamp(source.created_at);
            const isHighlighted = highlightedSource?.sourceId === source.id;
            const citedPageLabel =
              isHighlighted &&
              highlightedSource?.page !== null &&
              highlightedSource?.page !== undefined &&
              String(highlightedSource.page).trim() !== ""
                ? `Cited page ${highlightedSource.page}`
                : null;

            return (
              <li key={source.id} id={`source-${source.id}`}>
                <SpotlightCard
                  className={`nb-enter transition-shadow ${
                    isHighlighted ? "ring-2 ring-[var(--ring)]" : ""
                  }`}
                >
                  <Card size="sm" className="gap-3 border-0 bg-transparent shadow-none">
                    <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                    <div className="flex min-w-0 items-start gap-3">
                      <span
                        aria-hidden="true"
                        className="mt-0.5 flex size-10 shrink-0 items-center justify-center rounded-full bg-surface text-ink"
                      >
                        <FileText className="size-5" />
                      </span>
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="font-heading text-[18px] leading-[1.4] font-medium break-words text-ink">
                            {source.filename}
                          </p>
                          {citedPageLabel && (
                            <span className="rounded-full border border-hairline bg-surface px-2.5 py-0.5 text-[12px] font-medium text-ink">
                              {citedPageLabel}
                            </span>
                          )}
                        </div>
                        <p className="text-[12px] leading-[1.33] tracking-[0.1px] text-faint">
                          {source.file_type.toUpperCase()} · {formatFileSize(source.file_size)}
                          {dateLabel ? ` · Uploaded ${dateLabel}` : ""}
                        </p>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center justify-between gap-3 sm:justify-end">
                      <span className="inline-flex h-9 items-center rounded-full border border-border bg-surface px-3.5 text-[14px] text-ink">
                        <LatticeLoader
                          status={statusVisual.latticeStatus}
                          label={source.status === "PROCESSING" ? "PROCESSING" : "PENDING"}
                          doneLabel="COMPLETED"
                          errorLabel="FAILED"
                          color={statusVisual.color}
                          doneColor="var(--status-done)"
                          errorColor="var(--ink)"
                          cellSize={4}
                          gap={2}
                          fontSize={13}
                          showTimer={statusVisual.showTimer}
                        />
                      </span>

                      <Button
                        type="button"
                        variant="ghost"
                        size="icon-sm"
                        aria-label={`Delete ${source.filename}`}
                        onClick={() => {
                          setDeleteError(null);
                          setDeletingSource(source);
                        }}
                      >
                        <Trash2 />
                      </Button>
                    </div>
                  </CardContent>

                  {source.status === "FAILED" && (
                    <div
                      role="alert"
                      className="rounded-[16px] border border-[var(--border-strong)] bg-surface px-4 py-3 text-[14px] text-ink"
                    >
                      {source.error_message?.trim()
                        ? source.error_message
                        : "PDF processing failed. Remove this source and upload a valid PDF."}
                    </div>
                  )}
                  </Card>
                </SpotlightCard>
              </li>
            );
          })}
        </ul>
      )}

      <ConfirmDeleteDialog
        open={deletingSource !== null}
        onOpenChange={(open) => {
          if (!open) {
            setDeleteError(null);
            setDeletingSource(null);
          }
        }}
        title={`Delete "${deletingSource?.filename ?? "source"}"?`}
        description="This permanently removes the PDF file and its indexed chunks from this notebook."
        confirmLabel="Delete source"
        isDeleting={isDeleting}
        error={deleteError}
        onConfirm={() => void handleConfirmDelete()}
      />
    </section>
  );
}
