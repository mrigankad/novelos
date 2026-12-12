import { clsx } from "clsx";

/** "mixed" is for a parent whose children are only partly ticked. */
export function Checkbox({ checked, onChange, label, disabled }: {
  checked: boolean | "mixed"; onChange: (v: boolean) => void; label: string; disabled?: boolean;
}) {
  return (
    <button type="button" role="checkbox" aria-checked={checked} aria-label={label} disabled={disabled}
      onClick={() => onChange(checked !== true)}
      className={clsx("grid h-4 w-4 shrink-0 place-items-center rounded-[4px] transition-colors disabled:opacity-40",
        checked ? "bg-inverse text-on-inverse" : "border-[1.5px] border-muted hover:border-ink")}>
      {checked === true && (
        <svg width="10" height="8" viewBox="0 0 10 8" aria-hidden>
          <path d="M1 4l3 3 5-6" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )}
      {checked === "mixed" && (
        <svg width="10" height="2" viewBox="0 0 10 2" aria-hidden><path d="M1 1h8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
      )}
    </button>
  );
}
