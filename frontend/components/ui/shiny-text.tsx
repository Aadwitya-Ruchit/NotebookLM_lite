/*
 * Adapted from React Bits — ShinyText (TS-TW, zero dependencies)
 * Original work: Copyright (c) 2026 David Haz (MIT + Commons Clause)
 * Adapted for NotebookLM Lite DESIGN.MD subtle brand glint (#1F1F1F -> #3186FF).
 */
"use client";

import React, { useEffect, useRef } from "react";

import { cn } from "@/lib/utils";

export interface ShinyTextProps extends React.HTMLAttributes<HTMLSpanElement> {
  text: string;
  disabled?: boolean;
  speed?: number;
  color?: string;
  shineColor?: string;
  spread?: number;
  pauseOnHover?: boolean;
}

export function ShinyText({
  text,
  disabled = false,
  speed = 4.5,
  color = "var(--shine-base)",
  shineColor = "var(--shine-accent)",
  spread = 110,
  pauseOnHover = true,
  className,
  onMouseEnter,
  onMouseLeave,
  ...props
}: ShinyTextProps) {
  const spanRef = useRef<HTMLSpanElement | null>(null);
  const pausedRef = useRef(false);
  const settingsRef = useRef({ disabled, speed, pauseOnHover });

  useEffect(() => {
    settingsRef.current = { disabled, speed, pauseOnHover };
  });

  useEffect(() => {
    const el = spanRef.current;
    if (!el) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    let rafId = 0;
    let progress = 0;
    let lastTime = performance.now();

    const tick = (now: number) => {
      const dt = Math.min(0.05, Math.max(0, (now - lastTime) / 1000));
      lastTime = now;

      const s = settingsRef.current;
      if (s.disabled || mq.matches) {
        el.style.backgroundPosition = "150% center";
        return;
      }

      if (!(s.pauseOnHover && pausedRef.current)) {
        const duration = Math.max(0.8, s.speed);
        progress = (progress + (dt / duration) * 200) % 200;
        const pos = 150 - progress;
        el.style.backgroundPosition = `${pos}% center`;
      }
      rafId = requestAnimationFrame(tick);
    };

    const onChange = () => {
      if (rafId) cancelAnimationFrame(rafId);
      lastTime = performance.now();
      rafId = requestAnimationFrame(tick);
    };

    rafId = requestAnimationFrame(tick);
    mq.addEventListener("change", onChange);

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      mq.removeEventListener("change", onChange);
    };
  }, [disabled, speed]);

  return (
    <span
      ref={spanRef}
      className={cn("inline-block bg-clip-text text-transparent", className)}
      style={{
        backgroundImage: `linear-gradient(${spread}deg, ${color} 0%, ${color} 40%, ${shineColor} 50%, ${color} 60%, ${color} 100%)`,
        backgroundSize: "200% auto",
        WebkitBackgroundClip: "text",
      }}
      onMouseEnter={(event) => {
        pausedRef.current = true;
        onMouseEnter?.(event);
      }}
      onMouseLeave={(event) => {
        pausedRef.current = false;
        onMouseLeave?.(event);
      }}
      {...props}
    >
      {text}
    </span>
  );
}
