const nf = new Intl.NumberFormat("pl-PL");

export function formatViews(n: number | null | undefined): string {
  if (n == null) return "—";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(".", ",")} mln`;
  if (n >= 10_000) return `${Math.round(n / 1000)} tys.`;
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

/** "dziś", "wczoraj", "3 dni temu", "2 tyg. temu", or a date. */
export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(iso);
  const days = Math.floor((Date.now() - date.getTime()) / 86_400_000);
  if (days <= 0) {
    const minutes = Math.floor((Date.now() - date.getTime()) / 60_000);
    if (minutes < 2) return "przed chwilą";
    if (minutes < 60) return `${minutes} min temu`;
    return `${Math.floor(minutes / 60)} godz. temu`;
  }
  if (days === 1) return "wczoraj";
  if (days < 14) return `${days} dni temu`;
  if (days < 60) return `${Math.floor(days / 7)} tyg. temu`;
  return date.toLocaleDateString("pl-PL");
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso).toLocaleString("pl-PL", { dateStyle: "medium", timeStyle: "short" });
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
