import { apiRequest } from "@/lib/api/client";
import type { SourceResponse } from "@/types/api";

export function listSources(
  notebookId: string,
  skip = 0,
  limit = 100,
  signal?: AbortSignal,
): Promise<SourceResponse[]> {
  return apiRequest<SourceResponse[]>(
    `/notebooks/${encodeURIComponent(notebookId)}/sources?skip=${skip}&limit=${limit}`,
    {
      method: "GET",
      signal,
    },
  );
}

export function uploadSource(notebookId: string, file: File): Promise<SourceResponse> {
  const formData = new FormData();
  formData.append("file", file);

  return apiRequest<SourceResponse>(`/notebooks/${encodeURIComponent(notebookId)}/sources`, {
    method: "POST",
    body: formData,
  });
}

export function deleteSource(notebookId: string, sourceId: string): Promise<void> {
  return apiRequest<void>(
    `/notebooks/${encodeURIComponent(notebookId)}/sources/${encodeURIComponent(sourceId)}`,
    {
      method: "DELETE",
    },
  );
}
