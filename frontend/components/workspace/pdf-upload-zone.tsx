"use client";

import { useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { Upload } from "lucide-react";

import { Button } from "@/components/ui/button";
import { LatticeLoader } from "@/components/ui/lattice-loader";
import { Magnet } from "@/components/ui/magnet";
import { ApiError } from "@/lib/api/client";
import { validatePdfFile } from "@/lib/validators";

interface PdfUploadZoneProps {
  disabled?: boolean;
  isUploading: boolean;
  onUpload: (file: File) => Promise<void>;
}

export function PdfUploadZone({
  disabled = false,
  isUploading,
  onUpload,
}: PdfUploadZoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isLocked = disabled || isUploading;

  async function processFile(file: File | undefined) {
    if (!file || isLocked) return;
    setError(null);

    const validationError = validatePdfFile(file);
    if (validationError) {
      setError(validationError);
      return;
    }

    try {
      await onUpload(file);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          const wait = err.retryAfterSeconds ? ` Wait ${err.retryAfterSeconds}s and try again.` : "";
          setError(`Upload rate limit reached.${wait}`);
        } else {
          setError(err.detail);
        }
      } else {
        setError("Unable to upload PDF. Please check your connection and try again.");
      }
    }
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    void processFile(file);
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (!isLocked && !isDragging) {
      setIsDragging(true);
    }
  }

  function handleDragLeave(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setIsDragging(false);
    }
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsDragging(false);
    if (isLocked) return;
    const file = event.dataTransfer.files?.[0];
    void processFile(file);
  }

  return (
    <div className="space-y-3">
      <div
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        data-dragging={isDragging ? "" : undefined}
        className="flex flex-col items-start justify-between gap-4 rounded-[24px] border border-dashed border-hairline bg-surface p-6 transition-colors data-[dragging]:border-solid data-[dragging]:bg-surface-raised sm:flex-row sm:items-center"
      >
        <div className="space-y-1">
          <p className="font-heading text-[18px] leading-[1.4] font-medium text-ink">
            Upload PDF source
          </p>
          <p className="text-[14px] leading-[1.5] text-muted-foreground">
            Drag and drop a .pdf file here, or choose a file from your computer (max 10 MB).
          </p>
        </div>

        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          className="sr-only"
          aria-label="Choose PDF file"
          disabled={isLocked}
          onChange={handleFileChange}
        />

        {isUploading ? (
          <div className="flex h-[46px] shrink-0 items-center rounded-full border border-hairline bg-card px-5">
            <LatticeLoader
              status="working"
              label="Uploading PDF..."
              color="var(--hairline)"
              cellSize={5}
              gap={2}
              fontSize={14}
              showTimer={false}
            />
          </div>
        ) : (
          <Magnet magnetStrength={5} padding={32} disabled={isLocked}>
            <Button
              type="button"
              disabled={isLocked}
              onClick={() => inputRef.current?.click()}
            >
              <Upload />
              Upload PDF
            </Button>
          </Magnet>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-[24px] border border-[var(--border-strong)] bg-surface px-5 py-3 text-[14px] font-medium text-ink"
        >
          {error}
        </div>
      )}
    </div>
  );
}
