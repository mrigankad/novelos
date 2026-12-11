"use client";

import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export type ConfirmOptions = {
  title: string;
  body?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  /** Destructive action: the confirm button uses the fail colour. Cancel stays the default focus. */
  danger?: boolean;
};

/**
 * Modal confirmation. Escape and the scrim cancel; Tab stays inside the dialog;
 * focus returns to whatever had it before the dialog opened. Prefer `useConfirm`
 * in screens; this component is the presentational half.
 */
export function ConfirmDialog({
  open, title, body, confirmLabel = "Confirm", cancelLabel = "Cancel", danger = false, onConfirm, onCancel,
}: ConfirmOptions & { open: boolean; onConfirm: () => void; onCancel: () => void }) {
  const titleId = useId();
  const panel = useRef<HTMLDivElement>(null);
  const cancelRef = useRef(onCancel);
  useEffect(() => { cancelRef.current = onCancel; });

  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement as HTMLElement | null;
    const el = panel.current;
    // Land on Cancel so a stray Enter cannot confirm a destructive action.
    (el?.querySelector<HTMLElement>("[data-cancel]") ?? el)?.focus();
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancelRef.current(); return; }
      if (e.key !== "Tab" || !el) return;
      const items = Array.from(el.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (!items.length) { e.preventDefault(); return; }
      const first = items[0], last = items[items.length - 1];
      const active = document.activeElement;
      if (e.shiftKey && (active === first || !el.contains(active))) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (active === last || !el.contains(active))) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
      opener?.focus?.();
    };
  }, [open]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div aria-hidden="true" className="absolute inset-0 bg-scrim" onClick={onCancel} />
      <div
        ref={panel}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="relative w-full max-w-[420px] rounded-[16px] bg-paper p-6 shadow-[0_4px_12px_rgba(20,19,26,0.12)] outline-none"
      >
        <h2 id={titleId} className="font-display text-[20px] font-bold tracking-[-0.02em] text-ink">{title}</h2>
        {body && <div className="mt-2 text-[14px] text-body">{body}</div>}
        <div className="mt-6 flex justify-end gap-2">
          <Button variant="secondary" data-cancel onClick={onCancel}>{cancelLabel}</Button>
          {danger ? (
            <button type="button" onClick={onConfirm}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-[10px] bg-fail px-4 text-[14px] font-semibold text-on-accent transition-opacity hover:opacity-90">
              {confirmLabel}
            </button>
          ) : (
            <Button variant="primary" onClick={onConfirm}>{confirmLabel}</Button>
          )}
        </div>
      </div>
    </div>
  );
}

/**
 * Promise-based confirm. Render `dialog` once in the component:
 *
 *   const { confirm, dialog } = useConfirm();
 *   if (await confirm({ title: "Delete?", danger: true })) ...
 *
 * A pending confirm is resolved false when another one starts or the host unmounts.
 */
export function useConfirm() {
  const [opts, setOpts] = useState<ConfirmOptions | null>(null);
  const pending = useRef<((ok: boolean) => void) | null>(null);

  const settle = useCallback((ok: boolean) => {
    const resolve = pending.current;
    pending.current = null;
    setOpts(null);
    resolve?.(ok);
  }, []);

  const confirm = useCallback((o: ConfirmOptions) => new Promise<boolean>((resolve) => {
    pending.current?.(false);
    pending.current = resolve;
    setOpts(o);
  }), []);

  useEffect(() => () => { pending.current?.(false); pending.current = null; }, []);

  const dialog = (
    <ConfirmDialog
      open={opts !== null}
      title={opts?.title ?? ""}
      body={opts?.body}
      confirmLabel={opts?.confirmLabel}
      cancelLabel={opts?.cancelLabel}
      danger={opts?.danger}
      onConfirm={() => settle(true)}
      onCancel={() => settle(false)}
    />
  );
  return { confirm, dialog };
}
