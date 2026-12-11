"use client";

import { clsx } from "clsx";
import { useRef, type KeyboardEvent, type PointerEvent } from "react";

/**
 * Custom single-value slider. The thumb is a focusable role="slider": arrows step by `step`,
 * PageUp/PageDown by ten steps, Home/End jump to the ends. Pointer drags call `onChange` as
 * the value moves and `onCommit` on release, so callers can save once per gesture.
 */
export function Slider({
  value, min, max, step = 1, onChange, onCommit, label, valueText, disabled, className,
}: {
  value: number;
  min: number;
  max: number;
  step?: number;
  onChange: (v: number) => void;
  /** Fired when a drag ends or a key is pressed (the new value). */
  onCommit?: (v: number) => void;
  label: string;
  /** Text announced for the value. Defaults to the number. */
  valueText?: string;
  disabled?: boolean;
  className?: string;
}) {
  const track = useRef<HTMLDivElement>(null);
  const thumb = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);
  const decimals = (String(step).split(".")[1] ?? "").length;
  const clamp = (v: number) => {
    const snapped = Math.round((v - min) / step) * step + min;
    return Number(Math.min(max, Math.max(min, snapped)).toFixed(decimals));
  };
  const pct = max === min ? 0 : ((value - min) / (max - min)) * 100;

  const fromPointer = (clientX: number) => {
    const rect = track.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return value;
    return clamp(min + ((clientX - rect.left) / rect.width) * (max - min));
  };

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (disabled) return;
    dragging.current = true;
    e.currentTarget.setPointerCapture(e.pointerId);
    const v = fromPointer(e.clientX);
    onChange(v);
    thumb.current?.focus();
  };
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (dragging.current) onChange(fromPointer(e.clientX));
  };
  const endDrag = (e: PointerEvent<HTMLDivElement>) => {
    if (!dragging.current) return;
    dragging.current = false;
    onCommit?.(fromPointer(e.clientX));
  };

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return;
    let next: number | null = null;
    switch (e.key) {
      case "ArrowRight": case "ArrowUp": next = clamp(value + step); break;
      case "ArrowLeft": case "ArrowDown": next = clamp(value - step); break;
      case "PageUp": next = clamp(value + step * 10); break;
      case "PageDown": next = clamp(value - step * 10); break;
      case "Home": next = min; break;
      case "End": next = max; break;
    }
    if (next === null) return;
    e.preventDefault();
    if (next !== value) onChange(next);
    onCommit?.(next);
  };

  return (
    <div ref={track} onPointerDown={onPointerDown} onPointerMove={onPointerMove}
      onPointerUp={endDrag} onPointerCancel={() => { dragging.current = false; }}
      className={clsx("relative flex h-6 w-full touch-none select-none items-center", disabled ? "cursor-not-allowed opacity-40" : "cursor-pointer", className)}>
      <div className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-rule-strong" aria-hidden="true" />
      <div className="absolute left-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-ink" style={{ width: `${pct}%` }} aria-hidden="true" />
      <div ref={thumb} role="slider" tabIndex={disabled ? -1 : 0} aria-label={label} aria-valuemin={min} aria-valuemax={max}
        aria-valuenow={value} aria-valuetext={valueText ?? String(value)} aria-disabled={disabled || undefined}
        onKeyDown={onKeyDown}
        className="absolute top-1/2 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-ink bg-paper outline-none focus-visible:ring-2 focus-visible:ring-gall focus-visible:ring-offset-2"
        style={{ left: `${pct}%` }} />
    </div>
  );
}
