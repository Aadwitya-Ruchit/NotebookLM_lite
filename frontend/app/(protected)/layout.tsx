"use client";

import { useEffect, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";

import { AuthErrorFallback } from "@/components/auth/auth-error-fallback";
import { AppHeader } from "@/components/layout/app-header";
import { LatticeLoader } from "@/components/ui/lattice-loader";
import { useAuth } from "@/lib/auth/auth-context";

export default function ProtectedLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { status, sessionExpired, isExplicitLogout, authCheckError, retryAuthCheck, logout } =
    useAuth();

  useEffect(() => {
    if (status === "unauthenticated" && !isExplicitLogout()) {
      const params = new URLSearchParams();
      if (pathname) {
        params.set("redirect", pathname);
      }
      if (sessionExpired) {
        params.set("expired", "1");
      }
      const query = params.toString();
      router.replace(query ? `/login?${query}` : "/login");
    }
  }, [status, sessionExpired, isExplicitLogout, pathname, router]);

  if (status === "error") {
    return (
      <AuthErrorFallback
        message={authCheckError}
        onRetry={retryAuthCheck}
        onLogout={logout}
      />
    );
  }

  if (status !== "authenticated") {
    return (
      <main className="flex min-h-screen items-center justify-center bg-background p-6">
        <div className="rounded-[24px] border border-border bg-surface px-6 py-4 shadow-[var(--card-shadow)]">
          <LatticeLoader
            status="working"
            label="Checking session..."
            color="var(--hairline)"
            showTimer={false}
          />
        </div>
      </main>
    );
  }

  return (
    <div className="flex min-h-screen flex-col bg-background transition-colors duration-200">
      <AppHeader />
      <main className="mx-auto w-full max-w-[1408px] flex-1 px-4 py-8 sm:px-6 lg:px-8">
        {children}
      </main>
    </div>
  );
}
