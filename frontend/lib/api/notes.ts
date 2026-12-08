import { apiRequest } from "@/lib/api/client";
import type { NoteCreate, NoteResponse, NoteUpdate } from "@/types/api";

export function listNotes(
  notebookId: string,
  skip = 0,
  limit = 100,
  signal?: AbortSignal,
): Promise<NoteResponse[]> {
  return apiRequest<NoteResponse[]>(
    `/notebooks/${encodeURIComponent(notebookId)}/notes?skip=${skip}&limit=${limit}`,
    {
      method: "GET",
      signal,
    },
  );
}

export function createNote(notebookId: string, payload: NoteCreate): Promise<NoteResponse> {
  return apiRequest<NoteResponse>(`/notebooks/${encodeURIComponent(notebookId)}/notes`, {
    method: "POST",
    body: payload,
  });
}

export function updateNote(
  notebookId: string,
  noteId: string,
  payload: NoteUpdate,
): Promise<NoteResponse> {
  return apiRequest<NoteResponse>(
    `/notebooks/${encodeURIComponent(notebookId)}/notes/${encodeURIComponent(noteId)}`,
    {
      method: "PATCH",
      body: payload,
    },
  );
}

export function deleteNote(notebookId: string, noteId: string): Promise<void> {
  return apiRequest<void>(
    `/notebooks/${encodeURIComponent(notebookId)}/notes/${encodeURIComponent(noteId)}`,
    {
      method: "DELETE",
    },
  );
}
