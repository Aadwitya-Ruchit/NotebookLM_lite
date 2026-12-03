"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { usePathname, useRouter } from "next/navigation";

import { fetchCurrentUser, loginUser, registerUser } from "@/lib/api/auth";
import {
  ApiError,
  clearStoredToken,
  getStoredToken,
  setAuthExpiredHandler,
  setStoredToken,
} from "@/lib/api/client";
import { clearAllDrafts } from "@/lib/auth/draft-storage";
import type { UserResponse } from "@/types/api";

export type AuthStatus = "loading" | "authenticated" | "unauthenticated" | "error";

interface AuthContextValue {
  user: UserResponse | null;
  status: AuthStatus;
  sessionExpired: boolean;
  isExplicitLogout: () => boolean;
  authCheckError: string | null;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<UserResponse>;
  logout: () => void;
  retryAuthCheck: () => void;
  clearSessionExpiredFlag: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<UserResponse | null>(null);
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [sessionExpired, setSessionExpired] = useState(false);
  const explicitLogoutRef = useRef(false);
  const [authCheckError, setAuthCheckError] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState(0);

  const handleAuthExpired = useCallback(() => {
    // Preserve sessionStorage drafts so unsaved work survives re-login.
    clearStoredToken();
    setUser(null);
    setStatus("unauthenticated");
    setSessionExpired(true);
    setAuthCheckError(null);
  }, []);

  useEffect(() => {
    setAuthExpiredHandler(handleAuthExpired);
    return () => setAuthExpiredHandler(null);
  }, [handleAuthExpired]);

  useEffect(() => {
    if (pathname === "/login") {
      explicitLogoutRef.current = false;
    }
  }, [pathname]);

  useEffect(() => {
    let active = true;

    async function hydrateSession() {
      const token = getStoredToken();
      if (!token) {
        if (active) {
          setUser(null);
          setStatus("unauthenticated");
          setAuthCheckError(null);
        }
        return;
      }

      if (active) {
        setStatus("loading");
        setAuthCheckError(null);
      }

      try {
        const currentUser = await fetchCurrentUser();
        if (active) {
          setUser(currentUser);
          setStatus("authenticated");
          setSessionExpired(false);
          setAuthCheckError(null);
        }
      } catch (err) {
        if (!active) return;

        // 401 and 403 ("Inactive user") are already cleared by apiRequest -> handleAuthExpired.
        if (
          err instanceof ApiError &&
          (err.status === 401 || (err.status === 403 && err.detail === "Inactive user"))
        ) {
          clearStoredToken();
          setUser(null);
          setStatus("unauthenticated");
          setAuthCheckError(null);
          return;
        }

        // Preserve token on other 403s, 5xx, and network errors so temporary outages do not log users out.
        const message =
          err instanceof ApiError
            ? err.status === 403
              ? `Permission denied: ${err.detail}`
              : `Unable to verify session (${err.status}). Please retry.`
            : "Unable to reach the server to verify your session. Please retry.";

        setUser(null);
        setStatus("error");
        setAuthCheckError(message);
      }
    }

    void hydrateSession();
    return () => {
      active = false;
    };
  }, [retryTick]);

  const retryAuthCheck = useCallback(() => {
    setRetryTick((t) => t + 1);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    explicitLogoutRef.current = false;
    const tokenRes = await loginUser({ email: email.trim(), password });
    setStoredToken(tokenRes.access_token);
    try {
      const currentUser = await fetchCurrentUser();
      setUser(currentUser);
      setStatus("authenticated");
      setSessionExpired(false);
      setAuthCheckError(null);
    } catch (error) {
      clearStoredToken();
      setUser(null);
      setStatus("unauthenticated");
      throw error;
    }
  }, []);

  const register = useCallback(async (email: string, password: string) => {
    return registerUser({ email: email.trim(), password });
  }, []);

  const logout = useCallback(() => {
    explicitLogoutRef.current = true;
    clearStoredToken();
    clearAllDrafts();
    setUser(null);
    setStatus("unauthenticated");
    setSessionExpired(false);
    setAuthCheckError(null);
    router.replace("/login");
  }, [router]);

  const isExplicitLogout = useCallback(() => explicitLogoutRef.current, []);

  const clearSessionExpiredFlag = useCallback(() => {
    setSessionExpired(false);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      status,
      sessionExpired,
      isExplicitLogout,
      authCheckError,
      login,
      register,
      logout,
      retryAuthCheck,
      clearSessionExpiredFlag,
    }),
    [
      user,
      status,
      sessionExpired,
      isExplicitLogout,
      authCheckError,
      login,
      register,
      logout,
      retryAuthCheck,
      clearSessionExpiredFlag,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
