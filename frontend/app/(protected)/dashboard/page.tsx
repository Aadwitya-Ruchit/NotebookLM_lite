"use client";

import { useCallback, useEffect, useState } from "react";
import { Plus } from "lucide-react";

import { NotebookCard } from "@/components/dashboard/notebook-card";
import { NotebookFormDialog } from "@/components/dashboard/notebook-form-dialog";
import { ConfirmDeleteDialog } from "@/components/shared/confirm-delete-dialog";
import { Button } from "@/components/ui/button";
import { Counter } from "@/components/ui/counter";
import { LatticeLoader } from "@/components/ui/lattice-loader";
import { Magnet } from "@/components/ui/magnet";
import { ApiError } from "@/lib/api/client";
import {
  createNotebook,
  deleteNotebook,
  listNotebooks,
  updateNotebook,
} from "@/lib/api/notebooks";
import type { NotebookResponse } from "@/types/api";

export default function DashboardPage() {
  const [notebooks, setNotebooks] = useState<NotebookResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [editingNotebook, setEditingNotebook] = useState<NotebookResponse | null>(null);
  const [deletingNotebook, setDeletingNotebook] = useState<NotebookResponse | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function load() {
      try {
        const data = await listNotebooks();
        if (active) {
          setNotebooks(data);
          setLoadError(null);
        }
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiError) {
          setLoadError(err.detail);
        } else {
          setLoadError("Unable to load notebooks. Please check your connection.");
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    void load();
    return () => {
      active = false;
    };
  }, [reloadTick]);

  const handleRetry = useCallback(() => {
    setLoading(true);
    setLoadError(null);
    setReloadTick((t) => t + 1);
  }, []);

  async function handleCreate(values: { title: string; description: string | null }) {
    const created = await createNotebook(values);
    setNotebooks((prev) => [created, ...prev]);
    setStatusMessage(`Created "${created.title}".`);
  }

  async function handleUpdate(values: { title: string; description: string | null }) {
    if (!editingNotebook) return;
    const updated = await updateNotebook(editingNotebook.id, values);
    setNotebooks((prev) => prev.map((nb) => (nb.id === updated.id ? updated : nb)));
    setStatusMessage(`Updated "${updated.title}".`);
  }

  async function handleConfirmDelete() {
    if (!deletingNotebook) return;
    setIsDeleting(true);
    setDeleteError(null);
    try {
      await deleteNotebook(deletingNotebook.id);
      const deletedTitle = deletingNotebook.title;
      setNotebooks((prev) => prev.filter((nb) => nb.id !== deletingNotebook.id));
      setDeletingNotebook(null);
      setStatusMessage(`Deleted "${deletedTitle}".`);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 404) {
          setNotebooks((prev) => prev.filter((nb) => nb.id !== deletingNotebook.id));
          setDeletingNotebook(null);
          setStatusMessage("Notebook was already removed.");
        } else {
          setDeleteError(err.detail);
        }
      } else {
        setDeleteError("Unable to delete notebook. Please try again.");
      }
    } finally {
      setIsDeleting(false);
    }
  }

  return (
    <section className="nb-enter space-y-8">
      <div className="flex flex-col gap-4 rounded-[24px] border border-border bg-surface/80 p-6 sm:flex-row sm:items-center sm:justify-between sm:p-8">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-heading text-[32px] leading-[1.2] font-normal text-ink sm:text-[36px]">
              Your Notebooks
            </h1>
            {!loading && !loadError && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1 text-[13px] font-medium text-muted-foreground shadow-[var(--card-shadow)]">
                <Counter value={notebooks.length} fontSize={13} textColor="var(--ink)" />
                <span>{notebooks.length === 1 ? "notebook" : "notebooks"}</span>
              </span>
            )}
          </div>
          <p className="text-[15px] leading-[1.47] text-muted-foreground">
            Create isolated knowledge workspaces for your PDFs, notes, and AI chat.
          </p>
        </div>

        <Magnet magnetStrength={5} padding={36}>
          <Button type="button" size="lg" onClick={() => setCreateOpen(true)}>
            <Plus />
            New Notebook
          </Button>
        </Magnet>
      </div>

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

      {loadError && (
        <div
          role="alert"
          className="flex flex-col gap-4 rounded-[24px] border border-[var(--border-strong)] bg-surface p-6 sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="text-[15px] font-medium text-ink">{loadError}</p>
          <Button type="button" variant="outline" onClick={handleRetry}>
            Retry
          </Button>
        </div>
      )}

      {loading ? (
        <div aria-busy="true" aria-label="Loading notebooks" className="space-y-6">
          <div className="inline-flex items-center rounded-full border border-border bg-surface px-4 py-2">
            <LatticeLoader
              status="working"
              label="Loading notebooks..."
              color="var(--hairline)"
              cellSize={4}
              gap={2}
              fontSize={13}
              showTimer={false}
            />
          </div>
          <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-4">
            {[0, 1, 2, 3].map((item) => (
              <div
                key={item}
                className="h-[220px] animate-pulse rounded-[24px] border border-border bg-surface"
              />
            ))}
          </div>
        </div>
      ) : !loadError && notebooks.length === 0 ? (
        <div className="flex flex-col items-start gap-5 rounded-[24px] border border-border bg-surface p-8 sm:p-12">
          <div className="space-y-2">
            <h2 className="font-heading text-[24px] font-normal text-ink">
              No notebooks yet
            </h2>
            <p className="max-w-lg text-[16px] leading-[1.5] text-muted-foreground">
              Start by creating your first notebook. Once created, you can upload PDFs,
              write notes, and ask grounded questions.
            </p>
          </div>
          <Button type="button" size="lg" onClick={() => setCreateOpen(true)}>
            <Plus />
            Create your first notebook
          </Button>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2 lg:grid-cols-4">
          {notebooks.map((notebook) => (
            <NotebookCard
              key={notebook.id}
              notebook={notebook}
              onEdit={(nb) => setEditingNotebook(nb)}
              onDelete={(nb) => {
                setDeleteError(null);
                setDeletingNotebook(nb);
              }}
            />
          ))}
        </div>
      )}

      <NotebookFormDialog
        key={`create-${createOpen}`}
        open={createOpen}
        onOpenChange={setCreateOpen}
        mode="create"
        onSubmit={handleCreate}
      />

      <NotebookFormDialog
        key={`edit-${editingNotebook?.id ?? "none"}`}
        open={editingNotebook !== null}
        onOpenChange={(open) => {
          if (!open) setEditingNotebook(null);
        }}
        mode="edit"
        initialNotebook={editingNotebook}
        onSubmit={handleUpdate}
      />

      <ConfirmDeleteDialog
        open={deletingNotebook !== null}
        onOpenChange={(open) => {
          if (!open) {
            setDeleteError(null);
            setDeletingNotebook(null);
          }
        }}
        title={`Delete "${deletingNotebook?.title ?? "notebook"}"?`}
        description="This permanently deletes the notebook along with all uploaded PDFs, notes, and conversation history. This action cannot be undone."
        confirmLabel="Delete notebook"
        isDeleting={isDeleting}
        error={deleteError}
        onConfirm={() => void handleConfirmDelete()}
      />
    </section>
  );
}
