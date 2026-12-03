"use client";

import { Button } from "@/components/ui/button";
import { LatticeLoader } from "@/components/ui/lattice-loader";
import { SpotlightCard } from "@/components/ui/spotlight-card";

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
    <main className="flex min-h-screen items-center justify-center bg-background p-6">
      <SpotlightCard className="nb-enter w-full max-w-md bg-surface p-8 text-center">
        <div className="flex flex-col items-center gap-5">
          <LatticeLoader
            status="error"
            label="Session unavailable"
            color="var(--ink)"
            showTimer={false}
          />
          <p role="alert" className="text-[15px] leading-[1.47] text-muted-foreground">
            {message ?? "Unable to verify your session."}
          </p>
          <div className="flex flex-wrap justify-center gap-3">
            <Button type="button" onClick={onRetry}>
              Retry
            </Button>
            <Button type="button" variant="outline" onClick={onLogout}>
              Log out
            </Button>
          </div>
        </div>
      </SpotlightCard>
    </main>
  );
}
