"use client";

import { useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";

import { getSafeRedirectPath } from "@/lib/validators";
import { useAuth } from "@/lib/auth/auth-context";

export default function AuthLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const { status } = useAuth();

  useEffect(() => {
    if (status === "authenticated") {
      const params = new URLSearchParams(window.location.search);
      router.replace(getSafeRedirectPath(params.get("redirect"), "/dashboard"));
    }
  }, [status, router]);

  if (status === "loading" || status === "authenticated") {
    return (
      <main className="flex min-h-screen items-center justify-center p-6 text-sm text-muted-foreground">
        Loading...
      </main>
    );
  }

  return (
    <main className="flex min-h-screen items-center justify-center p-6">
      {children}
    </main>
  );
}
