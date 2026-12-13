import { useQuery } from "@tanstack/react-query";
import { Newspaper, PlaySquare, Search, TrendingUp } from "lucide-react";
import { useState } from "react";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";
import { Badge, ErrorNote, ExternalLink, Spinner } from "../components/ui";
import { t } from "../i18n";
import { content, type Material, type MaterialFilters } from "../lib/api";
import { contentKeys, useProfile } from "../lib/events";
import { formatDuration, formatViews, timeAgo } from "../lib/format";

export default function MaterialsPage({ kind }: { kind: "article" | "video" }) {
  const isVideo = kind === "video";
  const profile = useProfile();
  const [filters, setFilters] = useState<MaterialFilters>({
    kind,
    days: 14,
    min_relevance: 0,
    sort: isVideo ? "outlier" : "relevance",
  });
  const [q, setQ] = useState("");
  const f = { ...filters, kind, q: q.trim() || undefined };
  const { data, isLoading, error } = useQuery({
    queryKey: [...contentKeys.materials, f],
    queryFn: () => content.materials(f),
    enabled: !!profile.data?.profile,
  });
  const set = <K extends keyof MaterialFilters>(k: K, v: MaterialFilters[K]) => setFilters((x) => ({ ...x, [k]: v }));
  const langs = profile.data?.profile?.search_languages ?? [];
  const names = profile.data?.language_names ?? {};
  const page = isVideo ? "videos" : "news";

  return (
    <>
      <PageHeader title={t(`pages.${page}.title`)} subtitle={t(`pages.${page}.subtitle`)} />
      <div className="mb-5 flex flex-wrap items-center gap-2">
        <div className="relative min-w-56 flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 muted" aria-hidden />
          <input
            className="input pl-9"
            placeholder={t("common.search")}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label={t("common.search")}
          />
        </div>
        <select
          className="input w-auto"
          value={filters.days}
          onChange={(e) => set("days", Number(e.target.value))}
          aria-label={t("materials.days")}
        >
          {[3, 7, 14, 30].map((n) => (
            <option key={n} value={n}>
              {t("materials.days")} {t("materials.daysN", { n })}
            </option>
          ))}
        </select>
        <select
          className="input w-auto"
          value={filters.sort}
          onChange={(e) => set("sort", e.target.value as MaterialFilters["sort"])}
          aria-label={t("materials.sort")}
        >
          {isVideo && <option value="outlier">{t("materials.sortOutlier")}</option>}
          <option value="relevance">{t("materials.sortRelevance")}</option>
          <option value="date">{t("materials.sortDate")}</option>
        </select>
        {isVideo && langs.length > 1 && (
          <select
            className="input w-auto"
            value={filters.language ?? ""}
            onChange={(e) => set("language", e.target.value || undefined)}
            aria-label={t("materials.language")}
          >
            <option value="">{t("common.all")}</option>
            {langs.map((l) => (
              <option key={l} value={l}>
                {names[l] ?? l}
              </option>
            ))}
          </select>
        )}
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="accent-accent-600"
            checked={filters.min_relevance > 0}
            onChange={(e) => set("min_relevance", e.target.checked ? 60 : 0)}
          />
          {t("materials.minRelevance")}
        </label>
      </div>
      {isLoading && <Spinner />}
      <ErrorNote error={error} />
      {data && !data.length && (
        <EmptyState
          icon={isVideo ? PlaySquare : Newspaper}
          text={q || filters.min_relevance ? t("common.noResults") : t(isVideo ? "materials.videosEmpty" : "materials.newsEmpty")}
        />
      )}
      <div className={isVideo ? "grid gap-4 md:grid-cols-2" : "space-y-3"}>
        {data?.map((m) => (isVideo ? <VideoCard key={m.id} m={m} names={names} /> : <ArticleCard key={m.id} m={m} />))}
      </div>
    </>
  );
}

function Relevance({ value }: { value: number | null }) {
  if (value == null) return null;
  const tone = value >= 70 ? "green" : value >= 40 ? "amber" : "zinc";
  return <Badge tone={tone}>{t("materials.relevance", { n: value })}</Badge>;
}

export function ArticleCard({ m }: { m: Material }) {
  return (
    <article className="card">
      <div className="mb-1 flex flex-wrap items-center gap-2 text-xs muted">
        <span className="font-medium text-zinc-700 dark:text-zinc-300">{m.source_name}</span>
        {m.published_at && <span>· {timeAgo(m.published_at)}</span>}
        <span className="ml-auto">
          <Relevance value={m.relevance} />
        </span>
      </div>
      <h3 className="font-semibold leading-snug">
        <ExternalLink href={m.url} icon>
          {m.title_pl || m.title}
        </ExternalLink>
      </h3>
      {m.title_pl && m.title_pl !== m.title && <p className="text-xs muted">{m.title}</p>}
      <p className="mt-2 text-[15px] text-zinc-700 dark:text-zinc-300">{m.summary_pl}</p>
      {m.key_points.length > 0 && (
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-sm muted">
          {m.key_points.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
      {m.tags.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {m.tags.map((tag) => (
            <Badge key={tag}>{tag}</Badge>
          ))}
        </div>
      )}
    </article>
  );
}

export function VideoCard({ m, names }: { m: Material; names: Record<string, string> }) {
  const v = m.video;
  const outlier = v?.outlier_score ?? null;
  return (
    <article className="card flex flex-col p-0">
      <ExternalLink href={m.url} className="relative block">
        {v?.thumbnail_url && (
          <img src={v.thumbnail_url} alt="" className="aspect-video w-full rounded-t-xl object-cover" loading="lazy" referrerPolicy="no-referrer" />
        )}
        {v?.duration_s ? (
          <span className="absolute bottom-2 right-2 rounded bg-black/75 px-1.5 py-0.5 text-xs text-white">
            {formatDuration(v.duration_s)}
          </span>
        ) : null}
        {outlier !== null && outlier >= 1.5 && (
          <span
            className="absolute left-2 top-2 inline-flex items-center gap-1 rounded-full bg-accent-600 px-2 py-0.5 text-xs font-semibold text-white"
            title={t("materials.outlierHelp")}
          >
            <TrendingUp className="h-3 w-3" aria-hidden />
            {t("materials.outlier", { x: outlier.toFixed(1).replace(".", ",") })}
          </span>
        )}
      </ExternalLink>
      <div className="flex flex-1 flex-col p-4">
        <h3 className="font-semibold leading-snug">
          <ExternalLink href={m.url}>{m.title_pl || m.title}</ExternalLink>
        </h3>
        <p className="mt-0.5 text-xs muted" title={t("materials.original")}>
          {m.title}
        </p>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 text-xs muted">
          <span className="font-medium text-zinc-700 dark:text-zinc-300">{v?.channel_title}</span>
          <span>· {formatViews(v?.views)} {t("common.views")}</span>
          {m.published_at && <span>· {timeAgo(m.published_at)}</span>}
          {m.language && <span>· {names[m.language] ?? m.language}</span>}
        </div>
        <p className="mt-2 text-sm text-zinc-700 dark:text-zinc-300">{m.summary_pl}</p>
        {m.extra.hook && m.extra.hook !== "brak danych" && (
          <p className="mt-2 text-sm">
            <span className="font-medium">{t("materials.hook")}: </span>
            <span className="muted">{m.extra.hook}</span>
          </p>
        )}
        {m.extra.why_it_works && (
          <p className="mt-1 text-sm">
            <span className="font-medium">{t("materials.whyWorks")}: </span>
            <span className="muted">{m.extra.why_it_works}</span>
          </p>
        )}
        <div className="mt-auto flex flex-wrap items-center gap-1.5 pt-3">
          {m.extra.format && <Badge tone="accent">{m.extra.format}</Badge>}
          <Relevance value={m.relevance} />
          {v && !v.has_transcript && <span className="text-xs muted">{t("materials.noTranscript")}</span>}
          {v?.transcript_asr && <span className="text-xs muted" title={t("materials.asrHelp")}>{t("materials.asr")}</span>}
        </div>
      </div>
    </article>
  );
}
