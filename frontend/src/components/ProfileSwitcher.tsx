import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, ChevronsUpDown, Plus, Settings2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { t } from "../i18n";
import { content, type ProfileSummary } from "../lib/api";
import { useProfiles } from "../lib/events";

function Avatar({ p, size = 8 }: { p: Pick<ProfileSummary, "name" | "thumbnail_url">; size?: 6 | 8 }) {
  const cls = size === 8 ? "h-8 w-8" : "h-6 w-6";
  return p.thumbnail_url ? (
    <img src={p.thumbnail_url} alt="" className={clsx(cls, "shrink-0 rounded-full object-cover")} referrerPolicy="no-referrer" />
  ) : (
    <span
      className={clsx(
        cls,
        "flex shrink-0 items-center justify-center rounded-full bg-accent-50 text-sm font-semibold text-accent-700 dark:bg-accent-600/20 dark:text-accent-100",
      )}
    >
      {p.name.slice(0, 1) || "?"}
    </span>
  );
}

/** Which creator channel the app is working for; switching reloads all data. */
export default function ProfileSwitcher() {
  const { data } = useProfiles();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!data?.length) return null;
  const current = data.find((p) => p.active) ?? data[0];

  const activate = async (id: number) => {
    setOpen(false);
    if (id === current.id) return;
    await content.activateProfile(id);
    await qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "jobs" && q.queryKey[0] !== "system" });
    void navigate("/");
  };

  return (
    <div ref={ref} className="relative px-3 pb-3">
      <button
        type="button"
        className="flex w-full items-center gap-2.5 rounded-lg border border-zinc-200 px-2.5 py-2 text-left hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-800"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={t("profiles.switch")}
        onClick={() => setOpen((x) => !x)}
      >
        <Avatar p={current} />
        <span className="min-w-0 flex-1">
          <span className="block text-xs muted">{t("profiles.label")}</span>
          <span className="block truncate text-sm font-medium">{current.name}</span>
        </span>
        <ChevronsUpDown className="h-4 w-4 shrink-0 muted" aria-hidden />
      </button>
      {open && (
        <div className="absolute inset-x-3 top-full z-40 mt-1 rounded-lg border border-zinc-200 bg-white p-1 shadow-lg dark:border-zinc-700 dark:bg-zinc-900">
          <ul role="listbox" aria-label={t("profiles.switch")}>
            {data.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  role="option"
                  aria-selected={p.id === current.id}
                  className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-zinc-100 dark:hover:bg-zinc-800"
                  onClick={() => void activate(p.id)}
                >
                  <Avatar p={p} size={6} />
                  <span className="min-w-0 flex-1 truncate">{p.name}</span>
                  {p.status === "draft" && <span className="text-xs muted">{t("profiles.draft")}</span>}
                  {p.id === current.id && <Check className="h-4 w-4 text-accent-600" aria-hidden />}
                </button>
              </li>
            ))}
          </ul>
          <div className="mt-1 border-t border-zinc-200 pt-1 dark:border-zinc-800">
            <Link
              to="/start?nowy=1"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-zinc-100 dark:hover:bg-zinc-800"
            >
              <Plus className="h-4 w-4" aria-hidden />
              {t("profiles.add")}
            </Link>
            <Link
              to="/ustawienia/kanal"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-zinc-100 dark:hover:bg-zinc-800"
            >
              <Settings2 className="h-4 w-4" aria-hidden />
              {t("profiles.manage")}
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
