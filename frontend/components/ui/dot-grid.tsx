/*
 * Adapted from React Bits — DotGrid (TS-TW, zero dependencies)
 * Original work: Copyright (c) 2026 David Haz (MIT + Commons Clause)
 * Adapted for NotebookLM Lite DESIGN.MD ambient auth canvas with Canvas 2D spring physics & reduced-motion guard.
 */
"use client";

import React, { useEffect, useRef } from "react";

import { cn } from "@/lib/utils";

export interface DotGridProps extends React.HTMLAttributes<HTMLDivElement> {
  dotSize?: number;
  gap?: number;
  baseColor?: string;
  activeColor?: string;
  proximity?: number;
  shockRadius?: number;
  shockStrength?: number;
  returnDuration?: number;
  opacity?: number;
}

interface DotPoint {
  cx: number;
  cy: number;
  xOffset: number;
  yOffset: number;
  vx: number;
  vy: number;
}

interface ShockWave {
  x: number;
  y: number;
  start: number;
}

function parseColorToRgb(input: string, element: HTMLElement | null, fallback: [number, number, number]): [number, number, number] {
  let value = input.trim();
  if (value.startsWith("var(") && value.endsWith(")") && element) {
    const inner = value.slice(4, -1).split(",")[0]?.trim() ?? "";
    const resolved = getComputedStyle(element).getPropertyValue(inner).trim();
    if (resolved) value = resolved;
  }
  const rgbMatch = value.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
  if (rgbMatch) {
    return [Number(rgbMatch[1]), Number(rgbMatch[2]), Number(rgbMatch[3])];
  }
  const clean = value.replace("#", "").trim();
  const full =
    clean.length === 3
      ? clean
          .split("")
          .map((ch) => ch + ch)
          .join("")
      : clean;
  const num = Number.parseInt(full, 16);
  if (Number.isNaN(num)) return fallback;
  return [(num >> 16) & 255, (num >> 8) & 255, num & 255];
}

export function DotGrid({
  dotSize = 4,
  gap = 24,
  baseColor = "var(--dot-base)",
  activeColor = "var(--dot-active)",
  proximity = 120,
  shockRadius = 220,
  shockStrength = 4,
  returnDuration = 1.2,
  opacity = 0.85,
  className,
  ...props
}: DotGridProps) {
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const settingsRef = useRef({
    dotSize,
    gap,
    baseColor,
    activeColor,
    proximity,
    shockRadius,
    shockStrength,
    returnDuration,
    opacity,
  });

  useEffect(() => {
    settingsRef.current = {
      dotSize,
      gap,
      baseColor,
      activeColor,
      proximity,
      shockRadius,
      shockStrength,
      returnDuration,
      opacity,
    };
  });

  useEffect(() => {
    const wrapper = wrapperRef.current;
    const canvas = canvasRef.current;
    if (!wrapper || !canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    let reducedMotion = mq.matches;

    let dots: DotPoint[] = [];
    const pointer = { x: -9999, y: -9999, inside: false };
    const shocks: ShockWave[] = [];
    let rafId = 0;
    let width = 0;
    let height = 0;
    let lastTime = performance.now();

    const buildGrid = () => {
      const rect = wrapper.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(1, Math.round(rect.width));
      height = Math.max(1, Math.round(rect.height));
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const { dotSize: size, gap: spacing } = settingsRef.current;
      const cell = Math.max(4, size + spacing);
      const cols = Math.max(1, Math.floor((width + spacing) / cell));
      const rows = Math.max(1, Math.floor((height + spacing) / cell));
      const startX = (width - (cols * cell - spacing)) / 2 + size / 2;
      const startY = (height - (rows * cell - spacing)) / 2 + size / 2;

      const nextDots: DotPoint[] = [];
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          nextDots.push({
            cx: startX + c * cell,
            cy: startY + r * cell,
            xOffset: 0,
            yOffset: 0,
            vx: 0,
            vy: 0,
          });
        }
      }
      dots = nextDots;
    };

    const drawFrame = (now: number) => {
      rafId = 0;
      const dt = Math.min(0.05, Math.max(0.001, (now - lastTime) / 1000));
      lastTime = now;

      const s = settingsRef.current;
      const baseRgb = parseColorToRgb(s.baseColor, wrapper, [233, 237, 241]);
      const activeRgb = parseColorToRgb(s.activeColor, wrapper, [49, 134, 255]);
      const radius = Math.max(1, s.dotSize / 2);
      const prox = Math.max(1, s.proximity);
      const stiffness = 14 / Math.max(0.2, s.returnDuration);
      const damping = 0.84;

      ctx.clearRect(0, 0, width, height);
      ctx.globalAlpha = s.opacity;

      let keepAnimating = pointer.inside || shocks.length > 0;

      for (let i = shocks.length - 1; i >= 0; i--) {
        if ((now - shocks[i].start) / 1000 > 0.7) {
          shocks.splice(i, 1);
        }
      }

      for (let i = 0; i < dots.length; i++) {
        const dot = dots[i];
        let ax = -dot.xOffset * stiffness;
        let ay = -dot.yOffset * stiffness;
        let glow = 0;

        if (!reducedMotion && pointer.inside) {
          const dx = dot.cx - pointer.x;
          const dy = dot.cy - pointer.y;
          const dist = Math.hypot(dx, dy);
          if (dist < prox && dist > 0.001) {
            const falloff = 1 - dist / prox;
            glow = falloff * falloff;
            const push = glow * 140;
            ax += (dx / dist) * push;
            ay += (dy / dist) * push;
          }
        }

        if (!reducedMotion && shocks.length > 0) {
          for (const shock of shocks) {
            const age = (now - shock.start) / 1000;
            const front = age * 460;
            const dx = dot.cx - shock.x;
            const dy = dot.cy - shock.y;
            const dist = Math.hypot(dx, dy);
            const band = Math.abs(dist - front);
            if (dist < s.shockRadius && band < 48 && dist > 0.001) {
              const wave = (1 - band / 48) * (1 - dist / s.shockRadius);
              ax += (dx / dist) * wave * s.shockStrength * 95;
              ay += (dy / dist) * wave * s.shockStrength * 95;
              glow = Math.max(glow, wave * 0.85);
            }
          }
        }

        if (!reducedMotion) {
          dot.vx = (dot.vx + ax * dt) * damping;
          dot.vy = (dot.vy + ay * dt) * damping;
          dot.xOffset += dot.vx * dt * 16;
          dot.yOffset += dot.vy * dt * 16;
          if (
            Math.abs(dot.xOffset) > 0.05 ||
            Math.abs(dot.yOffset) > 0.05 ||
            Math.abs(dot.vx) > 0.05 ||
            Math.abs(dot.vy) > 0.05
          ) {
            keepAnimating = true;
          } else {
            dot.xOffset = 0;
            dot.yOffset = 0;
            dot.vx = 0;
            dot.vy = 0;
          }
        }

        const r = Math.round(baseRgb[0] + (activeRgb[0] - baseRgb[0]) * glow);
        const g = Math.round(baseRgb[1] + (activeRgb[1] - baseRgb[1]) * glow);
        const b = Math.round(baseRgb[2] + (activeRgb[2] - baseRgb[2]) * glow);

        ctx.fillStyle = `rgb(${r}, ${g}, ${b})`;
        ctx.beginPath();
        ctx.arc(
          dot.cx + dot.xOffset,
          dot.cy + dot.yOffset,
          radius + glow * 1.1,
          0,
          Math.PI * 2,
        );
        ctx.fill();
      }

      if (keepAnimating && !reducedMotion) {
        rafId = requestAnimationFrame(drawFrame);
      }
    };

    const scheduleFrame = () => {
      if (!rafId) {
        lastTime = performance.now();
        rafId = requestAnimationFrame(drawFrame);
      }
    };

    const onPointerMove = (event: PointerEvent) => {
      const rect = canvas.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      const inside = x >= 0 && y >= 0 && x <= rect.width && y <= rect.height;
      pointer.x = x;
      pointer.y = y;
      pointer.inside = inside;
      if (inside) scheduleFrame();
    };

    const onPointerDown = (event: PointerEvent) => {
      if (reducedMotion) return;
      const rect = canvas.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      if (x >= 0 && y >= 0 && x <= rect.width && y <= rect.height) {
        shocks.push({ x, y, start: performance.now() });
        scheduleFrame();
      }
    };

    const onReducedMotionChange = () => {
      reducedMotion = mq.matches;
      scheduleFrame();
    };

    buildGrid();
    scheduleFrame();

    const resizeObserver = new ResizeObserver(() => {
      buildGrid();
      scheduleFrame();
    });
    resizeObserver.observe(wrapper);

    const themeObserver = new MutationObserver(() => {
      scheduleFrame();
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    });

    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("pointerdown", onPointerDown, { passive: true });
    mq.addEventListener("change", onReducedMotionChange);

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      themeObserver.disconnect();
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerdown", onPointerDown);
      mq.removeEventListener("change", onReducedMotionChange);
    };
  }, []);

  return (
    <div
      ref={wrapperRef}
      aria-hidden="true"
      className={cn("pointer-events-none relative h-full w-full overflow-hidden", className)}
      {...props}
    >
      <canvas ref={canvasRef} className="block h-full w-full" />
    </div>
  );
}
