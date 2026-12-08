"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/client";
import {
  MAX_NOTE_CONTENT_LENGTH,
  MAX_NOTE_TITLE_LENGTH,
  validateNoteInput,
} from "@/lib/validators";
import type { NoteResponse } from "@/types/api";

interface NoteFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: "create" | "edit";
  initialNote?: NoteResponse | null;
  onSubmit: (values: { title: string; content: string }) => Promise<void>;
}

function formatApiError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 429) {
      const wait = err.retryAfterSeconds ? ` Wait ${err.retryAfterSeconds}s and retry.` : "";
      return `Note save rate limit reached.${wait} Your text has been preserved.`;
    }
    if (err.status === 503) {
      return `${err.detail} Your text has been preserved.`;
    }
    return err.detail;
  }
  return "Unable to reach the server. Your text has been preserved—please try again.";
}

export function NoteFormDialog({
  open,
  onOpenChange,
  mode,
  initialNote,
  onSubmit,
}: NoteFormDialogProps) {
  const isEdit = mode === "edit";
  const [title, setTitle] = useState(isEdit ? (initialNote?.title ?? "") : "");
  const [content, setContent] = useState(isEdit ? (initialNote?.content ?? "") : "");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;

    setError(null);
    const validated = validateNoteInput(title, content);
    if (validated.error !== null) {
      setError(validated.error);
      return;
    }

    setSubmitting(true);
    try {
      await onSubmit({
        title: validated.title,
        content: validated.content,
      });
      onOpenChange(false);
    } catch (err) {
      setError(formatApiError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !submitting && onOpenChange(next)}>
      <DialogContent showCloseButton={!submitting} className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="font-heading text-[20px] font-medium text-ink">
            {isEdit ? "Edit note" : "Create note"}
          </DialogTitle>
          <DialogDescription className="text-[15px] leading-[1.47] text-muted-foreground">
            {isEdit
              ? "Update this note and re-index it into your notebook's search context."
              : "Add a personal note. It will be chunked and indexed alongside your PDFs."}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          {error && (
            <p
              role="alert"
              className="rounded-[16px] border border-[var(--border-strong)] bg-surface px-4 py-3 text-[14px] font-medium text-ink"
            >
              {error}
            </p>
          )}

          <div className="space-y-2">
            <Label htmlFor="note-title">Title</Label>
            <Input
              id="note-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={MAX_NOTE_TITLE_LENGTH}
              required
              disabled={submitting}
              placeholder="e.g. Key Formulas & Observations"
            />
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="note-content">Content</Label>
              <span className="text-[12px] text-faint tabular-nums">
                {content.length.toLocaleString()} / {MAX_NOTE_CONTENT_LENGTH.toLocaleString()}
              </span>
            </div>
            <Textarea
              id="note-content"
              value={content}
              onChange={(e) => setContent(e.target.value)}
              maxLength={MAX_NOTE_CONTENT_LENGTH}
              required
              disabled={submitting}
              placeholder="Write summaries, definitions, or ideas to include in notebook retrieval..."
              rows={7}
              className="max-h-80 resize-y"
            />
          </div>

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={submitting}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={submitting}>
              {submitting
                ? isEdit
                  ? "Saving & indexing..."
                  : "Creating & indexing..."
                : isEdit
                  ? "Save note"
                  : "Create note"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
