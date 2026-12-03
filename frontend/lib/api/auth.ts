import { apiRequest } from "@/lib/api/client";
import type { LoginRequest, TokenResponse, UserCreate, UserResponse } from "@/types/api";

export function registerUser(payload: UserCreate): Promise<UserResponse> {
  return apiRequest<UserResponse>("/auth/register", {
    method: "POST",
    body: payload,
    auth: false,
  });
}

export function loginUser(payload: LoginRequest): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/auth/login", {
    method: "POST",
    body: payload,
    auth: false,
  });
}

export function fetchCurrentUser(): Promise<UserResponse> {
  return apiRequest<UserResponse>("/auth/me", {
    method: "GET",
    auth: true,
  });
}
