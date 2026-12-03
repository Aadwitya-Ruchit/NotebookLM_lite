"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { AuthErrorFallback } from "@/components/auth/auth-error-fallback";
import { LatticeLoader } from "@/components/ui/lattice-loader";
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
    <main className="flex min-h-screen items-center justify-center bg-background p-6">
      <div className="rounded-[24px] border border-border bg-surface px-6 py-4 shadow-[var(--card-shadow)]">
        <LatticeLoader
          status="working"
          label="Loading session..."
          color="var(--hairline)"
          showTimer={false}
        />
      </div>
    </main>
  );
}
