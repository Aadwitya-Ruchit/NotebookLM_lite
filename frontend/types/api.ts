export interface UserCreate {
  email: string;
  password: string;
}

export interface UserResponse {
  id: string;
  email: string;
  is_active: boolean;
  created_at: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface NotebookCreate {
  title: string;
  description?: string | null;
}

export interface NotebookUpdate {
  title?: string | null;
  description?: string | null;
}

export interface NotebookResponse {
  id: string;
  user_id: string;
  title: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export type SourceStatus = "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED";

export interface SourceResponse {
  id: string;
  notebook_id: string;
  filename: string;
  file_size: number;
  file_type: string;
  status: SourceStatus | string;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface NoteCreate {
  title: string;
  content: string;
}

export interface NoteUpdate {
  title?: string | null;
  content?: string | null;
}

export interface NoteResponse {
  id: string;
  notebook_id: string;
  user_id: string;
  title: string;
  content: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationCreate {
  title?: string | null;
}

export interface ConversationResponse {
  id: string;
  notebook_id: string;
  user_id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface SourceReference {
  type: "source" | "note" | string;
  source_id?: string | null;
  filename?: string | null;
  page?: number | string | null;
  note_id?: string | null;
  title?: string | null;
  score?: number | null;
}

export interface MessageResponse {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | string;
  content: string;
  citations: Record<string, unknown>[];
  created_at: string;
}

export interface ChatRequest {
  message: string;
  conversation_id?: string | null;
}

export interface ChatResponse {
  answer: string;
  sources: SourceReference[];
  conversation_id: string | null;
}
