"use client";

import { Button } from "@/components/ui/button";

interface AuthErrorFallbackProps {
  message: string | null;
  onRetry: () => void;
  onLogout: () => void;
}

export function AuthErrorFallback({
  message,
  onRetry,
  onLogout,
}: AuthErrorFallbackProps) {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center gap-4 p-6 text-center">
      <p role="alert" className="max-w-md text-sm text-destructive">
        {message ?? "Unable to verify your session."}
      </p>
      <div className="flex gap-2">
        <Button type="button" onClick={onRetry}>
          Retry
        </Button>
        <Button type="button" variant="outline" onClick={onLogout}>
          Log out
        </Button>
      </div>
    </main>
  );
}
