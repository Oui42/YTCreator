import { useMutation, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowDownRight, ArrowLeft, ArrowRight, ArrowUpRight, RefreshCw, Sparkles, TrendingUp } from "lucide-react";
import { Link, useParams } from "react-router";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";
import { Badge, ErrorNote, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import { content, type Trend, type TrendDirection } from "../lib/api";
import { contentKeys, useActiveJob, useProfile } from "../lib/events";
import { timeAgo } from "../lib/format";
import { IdeaCard } from "./IdeasPage";
import { ArticleCard, VideoCard } from "./MaterialsPage";

const RECENT_DAYS = 7;

const DIRECTION: Record<TrendDirection, { icon: typeof ArrowUpRight; tone: "green" | "accent" | "zinc" | "amber" }> = {
  new: { icon: Sparkles, tone: "accent" },
  up: { icon: ArrowUpRight, tone: "green" },
  flat: { icon: ArrowRight, tone: "zinc" },
  down: { icon: ArrowDownRight, tone: "amber" },
};

export function DirectionBadge({ direction }: { direction: TrendDirection }) {
  const { icon: Icon, tone } = DIRECTION[direction];
  return (
    <Badge tone={tone} title={t(`trends.directionHelp.${direction}`)}>
      <Icon className="h-3.5 w-3.5" aria-hidden />
      {t(`trends.direction.${direction}`)}
    </Badge>
  );
}

/** Materials per day; the last week is highlighted. */
export function Sparkline({ series, large = false }: { series: number[]; large?: boolean }) {
  const max = Math.max(1, ...series);
  const total = series.reduce((a, b) => a + b, 0);
  return (
    <div>
      <div
        className={clsx("flex items-end gap-px", large ? "h-28" : "h-8")}
        role="img"
        aria-label={t("trends.chartLabel", { n: total, days: series.length })}
      >
        {series.map((n, i) => (
          <div
            key={i}
            title={t("trends.dayTip", { n, ago: series.length - 1 - i })}
            className={clsx(
              "flex-1 rounded-sm",
              i >= series.length - RECENT_DAYS ? "bg-accent-500" : "bg-zinc-300 dark:bg-zinc-700",
            )}
            style={{ height: n ? `${Math.max(8, (n / max) * 100)}%` : "2px" }}
          />
        ))}
      </div>
      {large && (
        <div className="mt-1 flex justify-between text-xs muted">
          <span>{t("trends.weeksAgo", { n: Math.round(series.length / 7) })}</span>
          <span>{t("trends.thisWeek")}</span>
        </div>
      )}
    </div>
  );
}

function Numbers({ trend }: { trend: Trend }) {
  return (
    <p className="text-xs muted">
      {t("trends.numbers", {
        items: trend.item_count,
        sources: trend.sources_count,
        recent: trend.recent_count,
      })}
      {trend.previous_avg > 0 &&
        " " + t("trends.before", { avg: trend.previous_avg.toFixed(1).replace(".", ",") })}
    </p>
  );
}

function RefreshButton() {
  const job = useActiveJob("trends");
  const runJob = useActiveJob("run");
  const refresh = useMutation({ mutationFn: content.refreshTrends });
  return (
    <div className="flex flex-col items-end gap-1">
      <button
        type="button"
        className="btn-secondary"
        disabled={!!job || !!runJob || refresh.isPending}
        onClick={() => refresh.mutate()}
        title={t("trends.refreshHelp")}
      >
        {job || refresh.isPending ? <Spinner /> : <RefreshCw className="h-4 w-4" aria-hidden />}
        {t("trends.refresh")}
      </button>
      {job && <ProgressBar value={job.progress} className="w-40" />}
      <ErrorNote error={refresh.error} />
    </div>
  );
}

export default function TrendsPage() {
  const { id } = useParams();
  return id ? <TrendDetailView id={Number(id)} /> : <TrendList />;
}

function TrendList() {
  const profile = useProfile().data?.profile;
  const { data, isLoading, error } = useQuery({
    queryKey: contentKeys.trends,
    queryFn: content.trends,
    enabled: !!profile,
  });
  return (
    <>
      <PageHeader
        title={t("pages.trends.title")}
        subtitle={t("pages.trends.subtitle")}
        action={profile?.last_run_at ? <RefreshButton /> : undefined}
      />
      {isLoading && <Spinner />}
      <ErrorNote error={error} />
      {(!profile || (data && !data.length)) && (
        <EmptyState
          icon={TrendingUp}
          text={profile?.last_run_at ? t("trends.none") : t("pages.trends.empty")}
          hint={profile?.last_run_at ? t("trends.noneHint") : t("trends.runFirst")}
        />
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        {data?.map(({ trend, examples }) => (
          <Link
            key={trend.id}
            to={`/trendy/${trend.id}`}
            className="card block transition-colors hover:border-accent-500"
          >
            <div className="flex items-start gap-3">
              <h2 className="flex-1 text-lg font-semibold leading-snug">{trend.label}</h2>
              <DirectionBadge direction={trend.direction} />
            </div>
            <p className="mt-1 text-[15px] text-zinc-700 dark:text-zinc-300">{trend.description}</p>
            <div className="mt-3">
              <Sparkline series={trend.series} />
            </div>
            <div className="mt-2">
              <Numbers trend={trend} />
            </div>
            {examples.length > 0 && (
              <ul className="mt-3 space-y-1 border-t border-zinc-200 pt-3 text-sm dark:border-zinc-800">
                {examples.map((m) => (
                  <li key={m.id} className="truncate">
                    <span className="muted">{m.kind === "video" ? "▶ " : "• "}</span>
                    {m.title_pl || m.title}
                  </li>
                ))}
              </ul>
            )}
          </Link>
        ))}
      </div>
    </>
  );
}

function TrendDetailView({ id }: { id: number }) {
  const names = useProfile().data?.language_names ?? {};
  const { data, isLoading, error } = useQuery({
    queryKey: [...contentKeys.trends, id],
    queryFn: () => content.trend(id),
  });
  const trend = data?.trend;
  const videos = data?.materials.filter((m) => m.kind === "video") ?? [];
  const articles = data?.materials.filter((m) => m.kind !== "video") ?? [];
  return (
    <>
      <Link to="/trendy" className="mb-4 inline-flex items-center gap-1 text-sm muted hover:underline">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {t("trends.back")}
      </Link>
      {isLoading && <Spinner />}
      <ErrorNote error={error} />
      {trend && (
        <>
          <PageHeader title={trend.label} subtitle={trend.description} action={<DirectionBadge direction={trend.direction} />} />
          <section className="card">
            <Sparkline series={trend.series} large />
            <div className="mt-3 flex flex-wrap items-baseline justify-between gap-2">
              <Numbers trend={trend} />
              <span className="text-xs muted">{t("trends.firstSeen", { when: timeAgo(trend.first_seen) })}</span>
            </div>
            {trend.why_now && (
              <p className="mt-3 text-[15px]">
                <span className="font-medium">{t("trends.whyNow")}: </span>
                {trend.why_now}
              </p>
            )}
          </section>

          <section className="mt-8">
            <h2 className="mb-3 text-lg font-semibold">{t("trends.ideas")}</h2>
            {data.ideas.length ? (
              <div className="space-y-4">
                {data.ideas.map((item) => (
                  <IdeaCard key={item.idea.id} item={item} compact />
                ))}
              </div>
            ) : (
              <p className="card muted">{t("trends.noIdeas")}</p>
            )}
          </section>

          {videos.length > 0 && (
            <section className="mt-8">
              <h2 className="mb-3 text-lg font-semibold">{t("trends.videos", { n: videos.length })}</h2>
              <div className="grid gap-4 md:grid-cols-2">
                {videos.map((m) => (
                  <VideoCard key={m.id} m={m} names={names} />
                ))}
              </div>
            </section>
          )}
          {articles.length > 0 && (
            <section className="mt-8">
              <h2 className="mb-3 text-lg font-semibold">{t("trends.articles", { n: articles.length })}</h2>
              <div className="space-y-3">
                {articles.map((m) => (
                  <ArticleCard key={m.id} m={m} />
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </>
  );
}
