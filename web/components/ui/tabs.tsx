"use client";

import { clsx } from "clsx";
import { useRef, type KeyboardEvent, type ReactNode } from "react";

export type TabItem<T extends string> = { id: T; label: ReactNode };

/**
 * Horizontal tab list with the WAI-ARIA keyboard model: Left/Right (wrapping), Home and End
 * move and select; only the selected tab sits in the Tab order (roving tabindex).
 *
 * `base` must be unique on the page. Every tab points at one panel, `tabPanelProps(base, value)`,
 * so wrap the content that the tabs switch between in that panel.
 */
export function Tabs<T extends string>({
  base, items, value, onChange, label, className, tabClassName,
}: {
  base: string;
  items: readonly TabItem<T>[];
  value: T;
  onChange: (id: T) => void;
  /** Accessible name for the tab list. */
  label: string;
  className?: string;
  /** Classes for each tab button, given whether it is selected. */
  tabClassName?: (selected: boolean) => string;
}) {
  const list = useRef<HTMLDivElement>(null);

  function move(next: number) {
    const i = (next + items.length) % items.length;
    onChange(items[i].id);
    list.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[i]?.focus();
  }

  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    const i = items.findIndex((t) => t.id === value);
    if (e.key === "ArrowRight") { e.preventDefault(); move(i + 1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); move(i - 1); }
    else if (e.key === "Home") { e.preventDefault(); move(0); }
    else if (e.key === "End") { e.preventDefault(); move(items.length - 1); }
  }

  return (
    <div ref={list} role="tablist" aria-label={label} onKeyDown={onKey} className={className}>
      {items.map((t) => {
        const selected = t.id === value;
        return (
          <button
            key={t.id}
            id={tabId(base, t.id)}
            type="button"
            role="tab"
            aria-selected={selected}
            aria-controls={panelId(base)}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(t.id)}
            className={clsx(tabClassName?.(selected))}
          >
            {t.label}
          </button>
        );
      })}
    </div>
  );
}

function tabId(base: string, id: string) { return `${base}-tab-${id}`; }
function panelId(base: string) { return `${base}-panel`; }

/** Props for the element that holds the content the tabs switch between. Spread onto a div. */
export function tabPanelProps<T extends string>(base: string, value: T) {
  return { id: panelId(base), role: "tabpanel", tabIndex: 0, "aria-labelledby": tabId(base, value) } as const;
}
