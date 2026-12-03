/*
 * Adapted from React Bits — Counter (TS-TW, zero dependencies)
 * Original work: Copyright (c) 2026 David Haz (MIT + Commons Clause)
 * Adapted for NotebookLM Lite DESIGN.MD tabular-nums workspace & dashboard counts.
 */
"use client";

import React, { useEffect, useState } from "react";

import { cn } from "@/lib/utils";

export interface CounterProps extends React.HTMLAttributes<HTMLSpanElement> {
  value: number;
  fontSize?: number;
  padding?: number;
  gap?: number;
  textColor?: string;
  fontWeight?: React.CSSProperties["fontWeight"];
}

function DigitColumn({
  digit,
  height,
  reducedMotion,
}: {
  digit: number;
  height: number;
  reducedMotion: boolean;
}) {
  return (
    <span
      aria-hidden="true"
      className="relative inline-block w-[0.65em] overflow-hidden align-top tabular-nums"
      style={{ height: `${height}px`, lineHeight: `${height}px` }}
    >
      <span
        className="flex flex-col"
        style={{
          transform: `translate3d(0, -${digit * height}px, 0)`,
          transition: reducedMotion
            ? "none"
            : "transform 420ms cubic-bezier(0.22, 1, 0.36, 1)",
        }}
      >
        {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => (
          <span
            key={n}
            className="flex items-center justify-center"
            style={{ height: `${height}px`, lineHeight: `${height}px` }}
          >
            {n}
          </span>
        ))}
      </span>
    </span>
  );
}

export function Counter({
  value,
  fontSize = 15,
  padding = 4,
  gap = 1,
  textColor = "currentColor",
  fontWeight = 500,
  className,
  ...props
}: CounterProps) {
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReducedMotion(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  const safeValue = Math.max(0, Math.floor(Number.isFinite(value) ? value : 0));
  const height = fontSize + padding;
  const digits = String(safeValue).split("").map((ch) => Number.parseInt(ch, 10));

  return (
    <span
      className={cn("inline-flex items-center select-none tabular-nums", className)}
      style={{ fontSize: `${fontSize}px`, color: textColor, fontWeight, gap: `${gap}px` }}
      {...props}
    >
      <span className="sr-only">{safeValue}</span>
      {digits.map((digit, index) => (
        <DigitColumn
          key={`place-${digits.length - index}`}
          digit={digit}
          height={height}
          reducedMotion={reducedMotion}
        />
      ))}
    </span>
  );
}
