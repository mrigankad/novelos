import { clsx } from "clsx";

export function Switch({ checked, onChange, label, disabled }: {
  checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean;
}) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled}
      onClick={() => onChange(!checked)}
      className={clsx("relative h-5 w-9 shrink-0 rounded-full transition-colors disabled:opacity-40",
        checked ? "bg-ink" : "bg-rule-strong")}>
      <span className={clsx("absolute top-0.5 h-4 w-4 rounded-full bg-paper shadow transition-[left]",
        checked ? "left-[18px]" : "left-0.5")} />
    </button>
  );
}
