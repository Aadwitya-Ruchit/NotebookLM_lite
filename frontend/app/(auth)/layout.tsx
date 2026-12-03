"use client";

import { useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Sparkles } from "lucide-react";

import { DotGrid } from "@/components/ui/dot-grid";
import { LatticeLoader } from "@/components/ui/lattice-loader";
import { ShinyText } from "@/components/ui/shiny-text";
import { ThemeToggle } from "@/components/layout/theme-toggle";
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
      <main className="flex min-h-screen items-center justify-center bg-background p-6">
        <div className="rounded-[24px] border border-border bg-surface px-6 py-4 shadow-[var(--card-shadow)]">
          <LatticeLoader
            status="working"
            label="Loading..."
            color="var(--hairline)"
            showTimer={false}
          />
        </div>
      </main>
    );
  }

  return (
    <div className="relative flex min-h-screen flex-col items-center justify-center overflow-hidden bg-background p-6 transition-colors duration-200">
      <div className="pointer-events-none fixed inset-0">
        <DotGrid
          dotSize={3}
          gap={26}
          baseColor="var(--dot-base)"
          activeColor="var(--dot-active)"
          proximity={110}
          opacity={0.85}
        />
      </div>

      <div className="fixed top-4 right-4 z-[100]">
        <ThemeToggle />
      </div>

      <main className="nb-enter relative z-[1] flex w-full max-w-[420px] flex-col items-center gap-6">
        <div className="inline-flex items-center gap-2.5 rounded-full border border-border bg-surface/90 px-4 py-2 shadow-[var(--card-shadow)] backdrop-blur-sm">
          <Sparkles aria-hidden="true" className="size-4 text-hairline" />
          <ShinyText
            text="NotebookLM Lite"
            color="var(--shine-base)"
            shineColor="var(--shine-accent)"
            speed={5}
            className="font-heading text-[15px] font-medium tracking-tight"
          />
        </div>

        {children}
      </main>
    </div>
  );
}
