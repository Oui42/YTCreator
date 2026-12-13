import clsx from "clsx";
import { ExternalLink as ExternalIcon, Loader2, X } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { t } from "../i18n";

/** Links to the internet always open in the system browser (desktop) or a new tab. */
export function ExternalLink({
  href,
  children,
  className,
  icon = false,
}: {
  href: string;
  children: ReactNode;
  className?: string;
  icon?: boolean;
}) {
  return (
    <a href={href} target="_blank" rel="noreferrer noopener" className={clsx("hover:underline", className)}>
      {children}
      {icon && <ExternalIcon className="ml-1 inline h-3.5 w-3.5 align-[-2px] opacity-60" aria-hidden />}
    </a>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={clsx("h-4 w-4 animate-spin", className)} aria-hidden />;
}

export function Badge({
  children,
  tone = "zinc",
  title,
}: {
  children: ReactNode;
  tone?: "zinc" | "accent" | "green" | "amber" | "red" | "blue";
  title?: string;
}) {
  const tones = {
    zinc: "bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300",
    accent: "bg-accent-50 text-accent-700 dark:bg-accent-600/20 dark:text-accent-100",
    green: "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300",
    amber: "bg-amber-50 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300",
    red: "bg-red-50 text-red-700 dark:bg-red-500/15 dark:text-red-300",
    blue: "bg-sky-50 text-sky-700 dark:bg-sky-500/15 dark:text-sky-300",
  };
  return (
    <span title={title} className={clsx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium", tones[tone])}>
      {children}
    </span>
  );
}

export function ProgressBar({ value, className }: { value: number; className?: string }) {
  return (
    <div className={clsx("h-1.5 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800", className)}>
      <div
        className="h-full rounded-full bg-accent-600 transition-[width] duration-500"
        style={{ width: `${Math.max(2, Math.round(value * 100))}%` }}
      />
    </div>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  return (
    <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-500/10 dark:text-red-300" role="alert">
      {message || t("common.error")}
    </p>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={clsx("card max-h-[90vh] w-full overflow-y-auto", wide ? "max-w-2xl" : "max-w-lg")}
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-start justify-between gap-4">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button type="button" className="btn-ghost -mr-2 -mt-1 px-2" onClick={onClose} aria-label={t("common.close")}>
            <X className="h-5 w-5" aria-hidden />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Segmented<T extends string>({
  value,
  onChange,
  options,
  label,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; count?: number }[];
  label: string;
}) {
  return (
    <div className="inline-flex rounded-lg bg-zinc-100 p-0.5 dark:bg-zinc-800" role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={value === o.value}
          onClick={() => onChange(o.value)}
          className={clsx(
            "rounded-md px-3 py-1.5 text-sm",
            value === o.value ? "bg-white font-medium shadow-sm dark:bg-zinc-700" : "muted hover:text-zinc-800 dark:hover:text-zinc-200",
          )}
        >
          {o.label}
          {o.count !== undefined && <span className="ml-1.5 text-xs opacity-60">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

/** Editable list of short phrases (chips). */
export function ChipsInput({
  value,
  onChange,
  placeholder,
  label,
}: {
  value: string[];
  onChange: (v: string[]) => void;
  placeholder?: string;
  label: string;
}) {
  const add = (raw: string) => {
    const items = raw.split(",").map((x) => x.trim()).filter(Boolean);
    if (items.length) onChange([...value, ...items.filter((x) => !value.includes(x))]);
  };
  return (
    <div className="input flex flex-wrap gap-1.5 py-1.5" aria-label={label}>
      {value.map((chip) => (
        <span key={chip} className="inline-flex items-center gap-1 rounded-md bg-zinc-100 py-0.5 pl-2 pr-1 text-sm dark:bg-zinc-700">
          {chip}
          <button
            type="button"
            className="rounded p-0.5 hover:bg-zinc-200 dark:hover:bg-zinc-600"
            onClick={() => onChange(value.filter((x) => x !== chip))}
            aria-label={t("common.removeItem", { item: chip })}
          >
            <X className="h-3 w-3" aria-hidden />
          </button>
        </span>
      ))}
      <input
        className="min-w-[8rem] flex-1 bg-transparent py-0.5 outline-none"
        placeholder={placeholder}
        onKeyDown={(e) => {
          const el = e.currentTarget;
          if ((e.key === "Enter" || e.key === ",") && el.value.trim()) {
            e.preventDefault();
            add(el.value);
            el.value = "";
          } else if (e.key === "Backspace" && !el.value && value.length) {
            onChange(value.slice(0, -1));
          }
        }}
        onBlur={(e) => {
          if (e.currentTarget.value.trim()) {
            add(e.currentTarget.value);
            e.currentTarget.value = "";
          }
        }}
      />
    </div>
  );
}
