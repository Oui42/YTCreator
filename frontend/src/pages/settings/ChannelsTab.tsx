import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { Link } from "react-router";
import { Badge, ErrorNote, Spinner } from "../../components/ui";
import { t } from "../../i18n";
import { content } from "../../lib/api";
import { useProfiles } from "../../lib/events";

export default function ChannelsTab() {
  const qc = useQueryClient();
  const { data, isLoading } = useProfiles();
  const refreshAll = () => qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "system" });
  const activate = useMutation({ mutationFn: content.activateProfile, onSuccess: refreshAll });
  const remove = useMutation({ mutationFn: content.deleteProfile, onSuccess: refreshAll });

  return (
    <section className="card">
      <div className="mb-4 flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">{t("settings.channels.title")}</h2>
          <p className="text-sm muted">{t("settings.channels.help")}</p>
        </div>
        <Link to="/start?nowy=1" className="btn-primary shrink-0">
          <Plus className="h-4 w-4" aria-hidden />
          {t("settings.channels.add")}
        </Link>
      </div>
      {isLoading && <Spinner />}
      <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
        {data?.map((p) => (
          <li key={p.id} className="flex items-center gap-3 py-3">
            {p.thumbnail_url ? (
              <img src={p.thumbnail_url} alt="" className="h-10 w-10 rounded-full object-cover" referrerPolicy="no-referrer" />
            ) : (
              <span className="flex h-10 w-10 items-center justify-center rounded-full bg-accent-50 font-semibold text-accent-700 dark:bg-accent-600/20 dark:text-accent-100">
                {p.name.slice(0, 1)}
              </span>
            )}
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 font-medium">
                {p.name}
                {p.active && <Badge tone="green">{t("settings.channels.active")}</Badge>}
                {p.status === "draft" && <Badge>{t("profiles.draft")}</Badge>}
              </div>
              <div className="truncate text-sm muted">{p.niche}</div>
            </div>
            {!p.active && (
              <button type="button" className="btn-secondary" onClick={() => activate.mutate(p.id)}>
                {t("settings.channels.activate")}
              </button>
            )}
            <button
              type="button"
              className="btn-ghost px-2 text-red-600 dark:text-red-400"
              aria-label={`${t("settings.channels.delete")}: ${p.name}`}
              onClick={() => {
                if (window.confirm(t("settings.channels.deleteConfirm", { name: p.name }))) remove.mutate(p.id);
              }}
            >
              <Trash2 className="h-4 w-4" aria-hidden />
            </button>
          </li>
        ))}
      </ul>
      <ErrorNote error={remove.error ?? activate.error} />
    </section>
  );
}
