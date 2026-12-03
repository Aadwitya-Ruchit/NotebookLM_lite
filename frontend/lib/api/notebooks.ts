import { apiRequest } from "@/lib/api/client";
import type { NotebookCreate, NotebookResponse, NotebookUpdate } from "@/types/api";

export function listNotebooks(skip = 0, limit = 100): Promise<NotebookResponse[]> {
  return apiRequest<NotebookResponse[]>(`/notebooks?skip=${skip}&limit=${limit}`, {
    method: "GET",
  });
}

export function getNotebook(notebookId: string, signal?: AbortSignal): Promise<NotebookResponse> {
  return apiRequest<NotebookResponse>(`/notebooks/${encodeURIComponent(notebookId)}`, {
    method: "GET",
    signal,
  });
}

export function createNotebook(payload: NotebookCreate): Promise<NotebookResponse> {
  return apiRequest<NotebookResponse>("/notebooks", {
    method: "POST",
    body: payload,
  });
}

export function updateNotebook(
  notebookId: string,
  payload: NotebookUpdate,
): Promise<NotebookResponse> {
  return apiRequest<NotebookResponse>(`/notebooks/${notebookId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function deleteNotebook(notebookId: string): Promise<void> {
  return apiRequest<void>(`/notebooks/${notebookId}`, {
    method: "DELETE",
  });
}
