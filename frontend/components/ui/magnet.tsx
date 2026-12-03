/*
 * Adapted from React Bits — Magnet (TS-TW, zero dependencies)
 * Original work: Copyright (c) 2026 David Haz (MIT + Commons Clause)
 * Adapted for NotebookLM Lite DESIGN.MD subtle CTA micro-interaction.
 */
"use client";

import React, { useEffect, useRef, useState } from "react";

import { cn } from "@/lib/utils";

export interface MagnetProps extends React.HTMLAttributes<HTMLDivElement> {
  children: React.ReactNode;
  padding?: number;
  disabled?: boolean;
  magnetStrength?: number;
  activeTransition?: string;
  inactiveTransition?: string;
  wrapperClassName?: string;
  innerClassName?: string;
}

export function Magnet({
  children,
  padding = 48,
  disabled = false,
  magnetStrength = 4,
  activeTransition = "transform 0.25s cubic-bezier(0.22, 1, 0.36, 1)",
  inactiveTransition = "transform 0.45s cubic-bezier(0.22, 1, 0.36, 1)",
  wrapperClassName,
  innerClassName,
  className,
  ...props
}: MagnetProps) {
  const magnetRef = useRef<HTMLDivElement | null>(null);
  const [isActive, setIsActive] = useState(false);
  const [position, setPosition] = useState({ x: 0, y: 0 });
  const [reducedMotion, setReducedMotion] = useState(false);

  const settingsRef = useRef({ padding, disabled, magnetStrength, reducedMotion });
  useEffect(() => {
    settingsRef.current = { padding, disabled, magnetStrength, reducedMotion };
  });

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReducedMotion(mq.matches);
    update();
    mq.addEventListener("change", update);
    return () => mq.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    if (disabled || reducedMotion) {
      return;
    }

    const handleMouseMove = (event: MouseEvent) => {
      const el = magnetRef.current;
      const { padding: p, disabled: isDisabled, magnetStrength: strength } = settingsRef.current;
      if (!el || isDisabled) return;

      const { left, top, width, height } = el.getBoundingClientRect();
      const centerX = left + width / 2;
      const centerY = top + height / 2;
      const distX = Math.abs(centerX - event.clientX);
      const distY = Math.abs(centerY - event.clientY);

      if (distX < width / 2 + p && distY < height / 2 + p) {
        setIsActive(true);
        const safeStrength = Math.max(1, strength);
        setPosition({
          x: (event.clientX - centerX) / safeStrength,
          y: (event.clientY - centerY) / safeStrength,
        });
      } else {
        setIsActive(false);
        setPosition({ x: 0, y: 0 });
      }
    };

    window.addEventListener("mousemove", handleMouseMove, { passive: true });
    return () => {
      window.removeEventListener("mousemove", handleMouseMove);
    };
  }, [disabled, reducedMotion]);

  const effectivePosition = disabled || reducedMotion ? { x: 0, y: 0 } : position;
  const effectiveActive = !disabled && !reducedMotion && isActive;

  return (
    <div
      ref={magnetRef}
      className={cn("relative inline-block", wrapperClassName, className)}
      {...props}
    >
      <div
        className={cn("inline-flex", innerClassName)}
        style={{
          transform: `translate3d(${effectivePosition.x}px, ${effectivePosition.y}px, 0)`,
          transition: effectiveActive ? activeTransition : inactiveTransition,
          willChange: effectiveActive ? "transform" : undefined,
        }}
      >
        {children}
      </div>
    </div>
  );
}
