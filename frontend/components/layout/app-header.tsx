"use client";

import Link from "next/link";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth/auth-context";

export function AppHeader() {
  const { user, logout } = useAuth();

  return (
    <header className="sticky top-0 z-[100] border-b border-[#3186FF]/30 bg-white px-4 py-4 sm:px-6 lg:px-8">
      <div className="mx-auto flex max-w-[1408px] items-center justify-between gap-4">
        <Link
          href="/dashboard"
          className="font-heading text-[20px] font-medium tracking-tight text-black no-underline hover:text-[rgb(23,78,166)]"
        >
          RAG Notebook Lite
        </Link>
        <div className="flex items-center gap-4">
          {user && (
            <span className="hidden text-[15px] font-medium text-[#3C4043] sm:inline">
              {user.email}
            </span>
          )}
          <Button type="button" variant="outline" size="sm" onClick={logout}>
            Log out
          </Button>
        </div>
      </div>
    </header>
  );
}
