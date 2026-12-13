import { locale, t } from "../i18n";

export function formatViews(n: number | null | undefined): string {
  if (n == null) return "—";
  const nf = new Intl.NumberFormat(locale(), { maximumFractionDigits: 1 });
  if (n >= 1_000_000) return t("format.millions", { n: nf.format(n / 1_000_000) });
  if (n >= 10_000) return t("format.thousands", { n: Math.round(n / 1000) });
  return nf.format(n);
}

export function formatDuration(seconds: number | null | undefined): string {
  if (!seconds) return "";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  const pad = (x: number) => String(x).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

/** "just now", "yesterday", "3 days ago", "2 weeks ago" (in the UI language), or a date. */
export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  const days = Math.floor((Date.now() - date.getTime()) / 86_400_000);
  if (days <= 0) {
    const minutes = Math.floor((Date.now() - date.getTime()) / 60_000);
    if (minutes < 2) return t("format.justNow");
    if (minutes < 60) return t("format.minutesAgo", { n: minutes });
    return t("format.hoursAgo", { n: Math.floor(minutes / 60) });
  }
  if (days === 1) return t("format.yesterday");
  if (days < 14) return t("format.daysAgo", { n: days });
  if (days < 60) return t("format.weeksAgo", { n: Math.floor(days / 7) });
  return date.toLocaleDateString(locale());
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleString(locale(), { dateStyle: "medium", timeStyle: "short" });
}

export function slugify(text: string): string {
  return (
    text
      .toLowerCase()
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .replace(/ł/g, "l")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 60) || "scenariusz"
  );
}
