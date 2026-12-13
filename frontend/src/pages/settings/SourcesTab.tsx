import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Globe, MessagesSquare, PlaySquare, Plus, Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { Badge, ErrorNote, ExternalLink, ProgressBar, Segmented, Spinner } from "../../components/ui";
import { t } from "../../i18n";
import { content, type Source } from "../../lib/api";
import { contentKeys, useActiveJob, useProfile } from "../../lib/events";
import { timeAgo } from "../../lib/format";

type Tab = "active" | "proposed" | "blocked";

export default function SourcesTab() {
  const qc = useQueryClient();
  const profile = useProfile();
  const hasProfile = !!profile.data?.profile;
  const [tab, setTab] = useState<Tab>("active");
  const [url, setUrl] = useState("");
  const { data, isLoading, error } = useQuery({ queryKey: contentKeys.sources, queryFn: content.sources, enabled: hasProfile });
  const job = useActiveJob("discovery");
  const names = profile.data?.language_names ?? {};

  const discover = useMutation({ mutationFn: content.discover });
  const add = useMutation({
    mutationFn: () => content.addSource(url),
    onSuccess: () => {
      setUrl("");
      setTab("active");
      void qc.invalidateQueries({ queryKey: contentKeys.sources });
    },
  });
  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: number; status: Source["status"] }) => content.setSourceStatus(id, status),
    onSuccess: () => void qc.invalidateQueries({ queryKey: contentKeys.sources }),
  });

  if (!profile.isLoading && !hasProfile)
    return (
      <p className="card">
        {t("settings.sources.needProfile")}{" "}
        <Link to="/kanal" className="font-medium text-accent-700 hover:underline dark:text-accent-100">
          {t("nav.channel")}
        </Link>
      </p>
    );

  const list = (data ?? []).filter((s) => (tab === "blocked" ? s.status === "blocked" || s.status === "stale" : s.status === tab));
  const count = (st: Tab) =>
    (data ?? []).filter((s) => s.status === st || (st === "blocked" && s.status === "stale")).length;

  return (
    <div className="space-y-5">
      <section className="card">
        <div className="flex items-start gap-4">
          <p className="flex-1 text-[15px] muted">{t("settings.sources.help")}</p>
          <button type="button" className="btn-primary shrink-0" disabled={!!job || discover.isPending} onClick={() => discover.mutate()}>
            {job ? <Spinner /> : <Search className="h-4 w-4" aria-hidden />}
            {job ? t("settings.sources.discovering") : t("settings.sources.discover")}
          </button>
        </div>
        {job && (
          <div className="mt-4">
            <ProgressBar value={job.progress} />
            <p className="mt-1.5 text-sm muted">{job.message}</p>
          </div>
        )}
        <ErrorNote error={discover.error} />
        <form
          className="mt-4 flex gap-2 border-t border-zinc-200 pt-4 dark:border-zinc-800"
          onSubmit={(e) => {
            e.preventDefault();
            if (url.trim()) add.mutate();
          }}
        >
          <input
            className="input"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder={t("settings.sources.addPlaceholder")}
            aria-label={t("settings.sources.add")}
          />
          <button type="submit" className="btn-secondary shrink-0" disabled={!url.trim() || add.isPending}>
            {add.isPending ? <Spinner /> : <Plus className="h-4 w-4" aria-hidden />}
            {t("settings.sources.addButton")}
          </button>
        </form>
        <div className="mt-2">
          <ErrorNote error={add.error} />
        </div>
      </section>

      <Segmented
        label={t("settings.sources.title")}
        value={tab}
        onChange={setTab}
        options={[
          { value: "active", label: t("settings.sources.active"), count: count("active") },
          { value: "proposed", label: t("settings.sources.proposed"), count: count("proposed") },
          { value: "blocked", label: t("settings.sources.blocked"), count: count("blocked") },
        ]}
      />
      {isLoading && <Spinner />}
      <ErrorNote error={error} />
      {data && !list.length && (
        <p className="card muted">{tab === "active" ? t("settings.sources.emptyActive") : t("settings.sources.emptyOther")}</p>
      )}
      <ul className="card divide-y divide-zinc-200 p-0 dark:divide-zinc-800">
        {list.map((s) => (
          <li key={s.id} className="flex items-center gap-3 px-5 py-3">
            {s.type === "yt_channel" ? (
              <PlaySquare className="h-5 w-5 shrink-0 text-red-500" aria-label={t("settings.sources.yt")} />
            ) : s.type === "hn" ? (
              <MessagesSquare className="h-5 w-5 shrink-0 text-orange-500" aria-label={t("settings.sources.hn")} />
            ) : (
              <Globe className="h-5 w-5 shrink-0 text-sky-500" aria-label={t("settings.sources.rss")} />
            )}
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <ExternalLink href={s.url} className="truncate font-medium">
                  {s.name}
                </ExternalLink>
                {s.language && <Badge>{names[s.language] ?? s.language}</Badge>}
                {s.origin === "user" && <Badge tone="accent">{t("settings.sources.user")}</Badge>}
              </div>
              <div className="truncate text-xs muted">
                {s.score_reason}
                {s.last_fetched_at && ` · ${timeAgo(s.last_fetched_at)}`}
              </div>
              {s.last_error && (
                <div className="truncate text-xs text-red-600 dark:text-red-400">
                  {t("settings.sources.error", { error: s.last_error })}
                </div>
              )}
            </div>
            {s.status === "active" && (
              <button type="button" className="btn-ghost" onClick={() => setStatus.mutate({ id: s.id, status: "blocked" })}>
                {t("settings.sources.disable")}
              </button>
            )}
            {s.status === "proposed" && (
              <>
                <button type="button" className="btn-ghost" onClick={() => setStatus.mutate({ id: s.id, status: "blocked" })}>
                  {t("settings.sources.disable")}
                </button>
                <button type="button" className="btn-secondary" onClick={() => setStatus.mutate({ id: s.id, status: "active" })}>
                  {t("settings.sources.accept")}
                </button>
              </>
            )}
            {(s.status === "blocked" || s.status === "stale") && (
              <button type="button" className="btn-secondary" onClick={() => setStatus.mutate({ id: s.id, status: "active" })}>
                {t("settings.sources.enable")}
              </button>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
