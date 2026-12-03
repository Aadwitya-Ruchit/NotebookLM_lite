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
import type { NotebookResponse } from "@/types/api";

interface NotebookFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: "create" | "edit";
  initialNotebook?: NotebookResponse | null;
  onSubmit: (values: { title: string; description: string | null }) => Promise<void>;
}

const MAX_TITLE_LENGTH = 255;
const MAX_DESCRIPTION_LENGTH = 5000;

export function NotebookFormDialog({
  open,
  onOpenChange,
  mode,
  initialNotebook,
  onSubmit,
}: NotebookFormDialogProps) {
  const isEdit = mode === "edit";
  const [title, setTitle] = useState(isEdit ? (initialNotebook?.title ?? "") : "");
  const [description, setDescription] = useState(
    isEdit ? (initialNotebook?.description ?? "") : "",
  );
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    const cleanTitle = title.trim();
    if (!cleanTitle || cleanTitle.length > MAX_TITLE_LENGTH) {
      setError(`Title must be between 1 and ${MAX_TITLE_LENGTH} characters.`);
      return;
    }

    const cleanDescription = description.trim();
    if (cleanDescription.length > MAX_DESCRIPTION_LENGTH) {
      setError(`Description must be ${MAX_DESCRIPTION_LENGTH} characters or fewer.`);
      return;
    }

    setSubmitting(true);
    try {
      await onSubmit({
        title: cleanTitle,
        description: cleanDescription ? cleanDescription : null,
      });
      onOpenChange(false);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
      } else {
        setError("Unable to reach the server. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !submitting && onOpenChange(next)}>
      <DialogContent showCloseButton={!submitting}>
        <DialogHeader>
          <DialogTitle className="font-heading text-[20px] font-medium text-ink">
            {isEdit ? "Rename notebook" : "Create notebook"}
          </DialogTitle>
          <DialogDescription className="text-[15px] leading-[1.47] text-muted-foreground">
            {isEdit
              ? "Update your notebook title or description."
              : "Create an isolated workspace for your PDFs, notes, and AI chat."}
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
            <Label htmlFor="notebook-title">Title</Label>
            <Input
              id="notebook-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={MAX_TITLE_LENGTH}
              required
              disabled={submitting}
              placeholder="e.g. Machine Learning Research"
            />
          </div>

          <div className="space-y-2">
            <Label htmlFor="notebook-description">Description (optional)</Label>
            <Textarea
              id="notebook-description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              maxLength={MAX_DESCRIPTION_LENGTH}
              disabled={submitting}
              placeholder="Brief summary of what this notebook covers"
              rows={3}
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
                  ? "Saving..."
                  : "Creating..."
                : isEdit
                  ? "Save changes"
                  : "Create notebook"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
