const CHAT_DRAFT_PREFIX = "rag_draft_chat_";
const NOTE_DRAFT_PREFIX = "rag_draft_note_";

export interface NoteEditorDraft {
  mode: "create" | "edit";
  noteId: string | null;
  title: string;
  content: string;
  isDirty: boolean;
}

function isBrowser(): boolean {
  return typeof window !== "undefined" && typeof window.sessionStorage !== "undefined";
}

export function getChatDraft(notebookId: string): string {
  if (!isBrowser()) return "";
  try {
    return window.sessionStorage.getItem(`${CHAT_DRAFT_PREFIX}${notebookId}`) ?? "";
  } catch {
    return "";
  }
}

export function setChatDraft(notebookId: string, draft: string): void {
  if (!isBrowser()) return;
  try {
    if (!draft) {
      window.sessionStorage.removeItem(`${CHAT_DRAFT_PREFIX}${notebookId}`);
    } else {
      window.sessionStorage.setItem(`${CHAT_DRAFT_PREFIX}${notebookId}`, draft);
    }
  } catch {
    // Ignore storage quota / privacy mode errors.
  }
}

export function getNoteDraft(notebookId: string): NoteEditorDraft | null {
  if (!isBrowser()) return null;
  try {
    const raw = window.sessionStorage.getItem(`${NOTE_DRAFT_PREFIX}${notebookId}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as NoteEditorDraft;
    if (typeof parsed?.title !== "string" || typeof parsed?.content !== "string") {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function setNoteDraft(notebookId: string, draft: NoteEditorDraft | null): void {
  if (!isBrowser()) return;
  try {
    if (!draft || !draft.isDirty) {
      window.sessionStorage.removeItem(`${NOTE_DRAFT_PREFIX}${notebookId}`);
    } else {
      window.sessionStorage.setItem(`${NOTE_DRAFT_PREFIX}${notebookId}`, JSON.stringify(draft));
    }
  } catch {
    // Ignore storage quota / privacy mode errors.
  }
}

/** Clear all saved workspace drafts (used on explicit user logout). */
export function clearAllDrafts(): void {
  if (!isBrowser()) return;
  try {
    const keysToRemove: string[] = [];
    for (let i = 0; i < window.sessionStorage.length; i += 1) {
      const key = window.sessionStorage.key(i);
      if (key && (key.startsWith(CHAT_DRAFT_PREFIX) || key.startsWith(NOTE_DRAFT_PREFIX))) {
        keysToRemove.push(key);
      }
    }
    for (const key of keysToRemove) {
      window.sessionStorage.removeItem(key);
    }
  } catch {
    // Ignore storage access errors.
  }
}
