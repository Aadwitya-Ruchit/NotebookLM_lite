const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export const MAX_PDF_FILE_SIZE = 10 * 1024 * 1024;

export function isValidEmail(email: string): boolean {
  return EMAIL_REGEX.test(email.trim());
}

/** Validate relative redirect target to prevent open-redirect attacks. */
export function getSafeRedirectPath(rawPath: string | null | undefined, fallback = "/dashboard"): string {
  if (!rawPath) return fallback;
  const trimmed = rawPath.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.startsWith("/\\")) {
    return fallback;
  }
  return trimmed;
}

/** Validate a PDF File before uploading, matching backend limits (10 MB, .pdf, non-empty). */
export function validatePdfFile(file: File): string | null {
  const name = file.name.trim();
  if (!name || !name.toLowerCase().endsWith(".pdf")) {
    return "Only PDF files (.pdf) are allowed.";
  }

  if (file.type && file.type !== "application/pdf") {
    return "File must have application/pdf content type.";
  }

  if (file.size <= 0) {
    return "Uploaded file is empty.";
  }

  if (file.size > MAX_PDF_FILE_SIZE) {
    return "PDF must be 10 MB or smaller.";
  }

  return null;
}

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
