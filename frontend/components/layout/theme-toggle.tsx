"use client";

import { useSyncExternalStore } from "react";
import { Moon, Sun } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useTheme } from "@/lib/theme/theme-context";

const subscribeNoop = () => () => {};

interface ThemeToggleProps {
  className?: string;
}

export function ThemeToggle({ className }: ThemeToggleProps) {
  const { theme, toggleTheme } = useTheme();
  const mounted = useSyncExternalStore(
    subscribeNoop,
    () => true,
    () => false,
  );

  const isDark = mounted && theme === "dark";
  const label = isDark ? "Switch to light mode" : "Switch to dark mode";

  return (
    <Button
      type="button"
      variant="outline"
      size="icon"
      onClick={toggleTheme}
      aria-label={label}
      title={label}
      className={cn(
        "rounded-full border-border bg-surface text-foreground hover:border-hairline hover:bg-surface-raised",
        className,
      )}
    >
      {!mounted ? (
        <Moon aria-hidden="true" className="size-4 opacity-0" />
      ) : isDark ? (
        <Sun aria-hidden="true" className="size-4 text-hairline transition-transform duration-200" />
      ) : (
        <Moon aria-hidden="true" className="size-4 text-card-foreground transition-transform duration-200" />
      )}
    </Button>
  );
}
