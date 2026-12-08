import { apiRequest } from "@/lib/api/client";
import type {
  ChatRequest,
  ChatResponse,
  ConversationCreate,
  ConversationResponse,
  MessageResponse,
} from "@/types/api";

export function listConversations(
  notebookId: string,
  signal?: AbortSignal,
): Promise<ConversationResponse[]> {
  return apiRequest<ConversationResponse[]>(
    `/notebooks/${encodeURIComponent(notebookId)}/conversations`,
    {
      method: "GET",
      signal,
    },
  );
}

export function createConversation(
  notebookId: string,
  payload?: ConversationCreate,
  signal?: AbortSignal,
): Promise<ConversationResponse> {
  return apiRequest<ConversationResponse>(
    `/notebooks/${encodeURIComponent(notebookId)}/conversations`,
    {
      method: "POST",
      body: payload ?? {},
      signal,
    },
  );
}

export function listMessages(
  notebookId: string,
  conversationId: string,
  signal?: AbortSignal,
): Promise<MessageResponse[]> {
  return apiRequest<MessageResponse[]>(
    `/notebooks/${encodeURIComponent(notebookId)}/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      method: "GET",
      signal,
    },
  );
}

export function deleteConversation(notebookId: string, conversationId: string): Promise<void> {
  return apiRequest<void>(
    `/notebooks/${encodeURIComponent(notebookId)}/conversations/${encodeURIComponent(conversationId)}`,
    {
      method: "DELETE",
    },
  );
}

export function sendChatMessage(
  notebookId: string,
  payload: ChatRequest,
  signal?: AbortSignal,
): Promise<ChatResponse> {
  return apiRequest<ChatResponse>(`/notebooks/${encodeURIComponent(notebookId)}/chat`, {
    method: "POST",
    body: payload,
    signal,
  });
}
