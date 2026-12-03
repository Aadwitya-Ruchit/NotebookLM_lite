/*
 * Adapted from React Bits — SpotlightCard (TS-TW, zero dependencies)
 * Original work: Copyright (c) 2026 David Haz (MIT + Commons Clause)
 * Adapted for NotebookLM Lite DESIGN.MD tokens & keyboard focus accessibility.
 */
"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

export interface SpotlightCardProps extends React.HTMLAttributes<HTMLDivElement> {
  children: React.ReactNode;
  spotlightColor?: string;
  spotlightSize?: number;
  disabled?: boolean;
}

export function SpotlightCard({
  children,
  className,
  spotlightColor = "var(--spotlight-color)",
  spotlightSize = 320,
  disabled = false,
  onMouseMove,
  onMouseEnter,
  onMouseLeave,
  onFocus,
  onBlur,
  ...props
}: SpotlightCardProps) {
  const cardRef = useRef<HTMLDivElement | null>(null);
  const [position, setPosition] = useState({ x: 0, y: 0 });
  const [opacity, setOpacity] = useState(0);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReducedMotion(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  const handleMouseMove = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      onMouseMove?.(event);
      if (disabled || reducedMotion || !cardRef.current) return;
      const rect = cardRef.current.getBoundingClientRect();
      setPosition({
        x: event.clientX - rect.left,
        y: event.clientY - rect.top,
      });
    },
    [disabled, reducedMotion, onMouseMove],
  );

  const handleMouseEnter = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      onMouseEnter?.(event);
      if (disabled || reducedMotion) return;
      setOpacity(1);
    },
    [disabled, reducedMotion, onMouseEnter],
  );

  const handleMouseLeave = useCallback(
    (event: React.MouseEvent<HTMLDivElement>) => {
      onMouseLeave?.(event);
      setOpacity(0);
    },
    [onMouseLeave],
  );

  const handleFocus = useCallback(
    (event: React.FocusEvent<HTMLDivElement>) => {
      onFocus?.(event);
      if (disabled || reducedMotion || !cardRef.current) return;
      const rect = cardRef.current.getBoundingClientRect();
      setPosition({ x: rect.width / 2, y: rect.height / 2 });
      setOpacity(0.8);
    },
    [disabled, reducedMotion, onFocus],
  );

  const handleBlur = useCallback(
    (event: React.FocusEvent<HTMLDivElement>) => {
      onBlur?.(event);
      if (!cardRef.current?.contains(event.relatedTarget as Node | null)) {
        setOpacity(0);
      }
    },
    [onBlur],
  );

  return (
    <div
      ref={cardRef}
      onMouseMove={handleMouseMove}
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
      onFocus={handleFocus}
      onBlur={handleBlur}
      className={cn(
        "relative overflow-hidden rounded-[24px] border border-border bg-card shadow-[var(--card-shadow)] transition-[box-shadow,border-color,transform] duration-200 ease-out hover:border-hairline/40 hover:shadow-[var(--card-shadow-hover)] focus-within:border-hairline/65",
        className,
      )}
      {...props}
    >
      {!disabled && !reducedMotion && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -inset-px rounded-[inherit] transition-opacity duration-300"
          style={{
            opacity,
            background: `radial-gradient(${spotlightSize}px circle at ${position.x}px ${position.y}px, ${spotlightColor}, transparent 68%)`,
          }}
        />
      )}
      <div className="relative z-[1] flex h-full flex-col">{children}</div>
    </div>
  );
}
