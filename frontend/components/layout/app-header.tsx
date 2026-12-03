"use client";

import Link from "next/link";
import { Sparkles } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ShinyText } from "@/components/ui/shiny-text";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { useAuth } from "@/lib/auth/auth-context";

export function AppHeader() {
  const { user, logout } = useAuth();

  return (
    <header className="sticky top-0 z-[100] border-b border-border bg-background/90 px-4 py-3.5 backdrop-blur-sm transition-colors duration-200 sm:px-6 lg:px-8">
      <div className="mx-auto flex max-w-[1408px] items-center justify-between gap-4">
        <Link
          href="/dashboard"
          className="group inline-flex items-center gap-2.5 font-heading text-[20px] font-medium tracking-tight text-ink no-underline transition-opacity hover:opacity-90"
        >
          <span
            aria-hidden="true"
            className="flex size-8 items-center justify-center rounded-full border border-border bg-surface text-hairline transition-colors duration-200 group-hover:border-hairline/40"
          >
            <Sparkles className="size-4" />
          </span>
          <ShinyText
            text="NotebookLM Lite"
            color="var(--ink)"
            shineColor="var(--hairline)"
            speed={5.5}
          />
        </Link>
        <div className="flex items-center gap-2.5 sm:gap-3">
          {user && (
            <span className="hidden rounded-full border border-border bg-surface px-3.5 py-1.5 text-[13px] font-medium text-muted-foreground sm:inline-flex">
              {user.email}
            </span>
          )}
          <Button type="button" variant="outline" size="sm" onClick={logout}>
            Log out
          </Button>
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
