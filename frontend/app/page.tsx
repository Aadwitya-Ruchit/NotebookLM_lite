"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { AuthErrorFallback } from "@/components/auth/auth-error-fallback";
import { useAuth } from "@/lib/auth/auth-context";

export default function HomePage() {
  const router = useRouter();
  const { status, authCheckError, retryAuthCheck, logout } = useAuth();

  useEffect(() => {
    if (status === "authenticated") {
      router.replace("/dashboard");
    } else if (status === "unauthenticated") {
      router.replace("/login");
    }
  }, [status, router]);

  if (status === "error") {
    return (
      <AuthErrorFallback
        message={authCheckError}
        onRetry={retryAuthCheck}
        onLogout={logout}
      />
    );
  }

  return (
    <main className="flex min-h-screen items-center justify-center p-6 text-sm text-muted-foreground">
      Loading session...
    </main>
  );
}
