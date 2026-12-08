"use client";

import { useState } from "react";
import { Pencil, Plus, StickyNote, Trash2 } from "lucide-react";

import { ConfirmDeleteDialog } from "@/components/shared/confirm-delete-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Counter } from "@/components/ui/counter";
import { LatticeLoader } from "@/components/ui/lattice-loader";
import { Magnet } from "@/components/ui/magnet";
import { SpotlightCard } from "@/components/ui/spotlight-card";
import { NoteFormDialog } from "@/components/workspace/note-form-dialog";
import { ApiError } from "@/lib/api/client";
import type { NoteResponse } from "@/types/api";

interface NotesPanelProps {
  notes: NoteResponse[];
  loading: boolean;
  loadError: string | null;
  highlightedNoteId?: string | null;
  onRetryLoad: () => void;
  onCreate: (values: { title: string; content: string }) => Promise<void>;
  onUpdate: (noteId: string, values: { title: string; content: string }) => Promise<void>;
  onDelete: (noteId: string) => Promise<void>;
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

export function NotesPanel({
  notes,
  loading,
  loadError,
  highlightedNoteId = null,
  onRetryLoad,
  onCreate,
  onUpdate,
  onDelete,
}: NotesPanelProps) {
  const [createOpen, setCreateOpen] = useState(false);
  const [editingNote, setEditingNote] = useState<NoteResponse | null>(null);
  const [deletingNote, setDeletingNote] = useState<NoteResponse | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  async function handleConfirmDelete() {
    if (!deletingNote) return;
    setIsDeleting(true);
    setDeleteError(null);

    try {
      await onDelete(deletingNote.id);
      setDeletingNote(null);
    } catch (err) {
      if (err instanceof ApiError) {
        setDeleteError(err.detail);
      } else {
        setDeleteError("Unable to delete note. Please try again.");
      }
    } finally {
      setIsDeleting(false);
    }
  }

  return (
    <section aria-labelledby="notes-heading" className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-3">
            <h2 id="notes-heading" className="font-heading text-[24px] leading-[1.3] font-normal text-ink">
              Notes
            </h2>
            {!loading && !loadError && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1 text-[13px] font-medium text-muted-foreground">
                <Counter value={notes.length} fontSize={13} textColor="var(--ink)" />
                <span>{notes.length === 1 ? "note" : "notes"}</span>
              </span>
            )}
          </div>
          <p className="text-[15px] leading-[1.47] text-muted-foreground">
            Personal notes are indexed alongside your PDFs for retrieval and citations.
          </p>
        </div>

        <Magnet magnetStrength={5} padding={32} disabled={Boolean(loadError)}>
          <Button
            type="button"
            disabled={Boolean(loadError)}
            onClick={() => setCreateOpen(true)}
          >
            <Plus />
            New Note
          </Button>
        </Magnet>
      </div>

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
        <div aria-busy="true" aria-label="Loading notes" className="space-y-4">
          <div className="inline-flex items-center rounded-full border border-border bg-surface px-4 py-2">
            <LatticeLoader
              status="working"
              label="Loading notes..."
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
              className="h-[112px] animate-pulse rounded-[24px] border border-border bg-surface"
            />
          ))}
        </div>
      ) : !loadError && notes.length === 0 ? (
        <div className="flex flex-col items-start gap-4 rounded-[24px] border border-border bg-surface p-8 sm:p-10">
          <div className="space-y-1.5">
            <h3 className="font-heading text-[20px] font-medium text-ink">
              No notes yet
            </h3>
            <p className="max-w-xl text-[15px] leading-[1.47] text-muted-foreground">
              Write your first note to add custom summaries, takeaways, or annotations into this notebook.
            </p>
          </div>
          <Button type="button" onClick={() => setCreateOpen(true)}>
            <Plus />
            Create your first note
          </Button>
        </div>
      ) : (
        <ul className="space-y-4">
          {notes.map((note) => {
            const wasUpdated = note.updated_at && note.updated_at !== note.created_at;
            const dateLabel = formatTimestamp(note.updated_at || note.created_at);
            const isHighlighted = highlightedNoteId === note.id;

            return (
              <li key={note.id} id={`note-${note.id}`}>
                <SpotlightCard
                  className={`nb-enter transition-shadow ${
                    isHighlighted ? "ring-2 ring-[var(--ring)]" : ""
                  }`}
                >
                  <Card size="sm" className="gap-3 border-0 bg-transparent shadow-none">
                    <CardContent className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                      <div className="flex min-w-0 items-start gap-3">
                        <span
                          aria-hidden="true"
                          className="mt-0.5 flex size-10 shrink-0 items-center justify-center rounded-full bg-surface text-ink"
                        >
                          <StickyNote className="size-5" />
                        </span>
                        <div className="min-w-0 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <h3 className="font-heading text-[18px] leading-[1.4] font-medium break-words text-ink">
                              {note.title}
                            </h3>
                            {isHighlighted && (
                              <span className="rounded-full border border-hairline bg-surface px-2.5 py-0.5 text-[12px] font-medium text-ink">
                                Cited note
                              </span>
                            )}
                          </div>
                          <p className="line-clamp-3 whitespace-pre-wrap break-words text-[14px] leading-[1.5] text-muted-foreground">
                            {note.content}
                          </p>
                          {dateLabel && (
                            <p className="text-[12px] leading-[1.33] tracking-[0.1px] text-faint">
                              {wasUpdated ? `Updated ${dateLabel}` : `Created ${dateLabel}`}
                            </p>
                          )}
                        </div>
                      </div>

                      <div className="flex shrink-0 items-center gap-1 self-end sm:self-start">
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          aria-label={`Edit ${note.title}`}
                          onClick={() => setEditingNote(note)}
                        >
                          <Pencil />
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-sm"
                          aria-label={`Delete ${note.title}`}
                          onClick={() => {
                            setDeleteError(null);
                            setDeletingNote(note);
                          }}
                        >
                          <Trash2 />
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                </SpotlightCard>
              </li>
            );
          })}
        </ul>
      )}

      <NoteFormDialog
        key={`create-${createOpen}`}
        open={createOpen}
        onOpenChange={setCreateOpen}
        mode="create"
        onSubmit={onCreate}
      />

      <NoteFormDialog
        key={`edit-${editingNote?.id ?? "none"}`}
        open={editingNote !== null}
        onOpenChange={(open) => {
          if (!open) setEditingNote(null);
        }}
        mode="edit"
        initialNote={editingNote}
        onSubmit={async (values) => {
          if (!editingNote) return;
          await onUpdate(editingNote.id, values);
        }}
      />

      <ConfirmDeleteDialog
        open={deletingNote !== null}
        onOpenChange={(open) => {
          if (!open) {
            setDeleteError(null);
            setDeletingNote(null);
          }
        }}
        title={`Delete "${deletingNote?.title ?? "note"}"?`}
        description="This permanently deletes the note and removes its indexed chunks from this notebook."
        confirmLabel="Delete note"
        isDeleting={isDeleting}
        error={deleteError}
        onConfirm={() => void handleConfirmDelete()}
      />
    </section>
  );
}
