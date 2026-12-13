import { useMutation, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { CheckCircle2, Circle, Loader2, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";
import { Link, Navigate } from "react-router";
import PageHeader from "../components/PageHeader";
import { ErrorNote, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import { content } from "../lib/api";
import { contentKeys, useActiveJob, useLastJob, useProfile } from "../lib/events";
import { timeAgo } from "../lib/format";
import { useAiStatus } from "../lib/queries";
import { IdeaCard } from "./IdeasPage";
import { DirectionBadge, Sparkline } from "./TrendsPage";
import { WIZARD_DISMISSED } from "./WizardPage";

type StepState = "done" | "todo" | "loading";

function Step({ state, label, action }: { state: StepState; label: string; action?: ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-2">
      {state === "loading" ? (
        <Loader2 className="h-5 w-5 animate-spin text-zinc-400" aria-hidden />
      ) : state === "done" ? (
        <CheckCircle2 className="h-5 w-5 text-emerald-500" aria-hidden />
      ) : (
        <Circle className="h-5 w-5 text-amber-500" aria-hidden />
      )}
      <span className={clsx(state === "done" && "muted")}>{label}</span>
      {state === "todo" && action && <span className="ml-auto">{action}</span>}
    </li>
  );
}

function Stat({ label, value, to }: { label: string; value: number | undefined; to: string }) {
  return (
    <Link to={to} className="card block p-4 transition-colors hover:border-accent-500">
      <div className="text-2xl font-semibold tabular-nums">{value ?? "—"}</div>
      <div className="text-sm muted">{label}</div>
    </Link>
  );
}

export default function DashboardPage() {
  const ai = useAiStatus();
  const profileQ = useProfile();
  const runJob = useActiveJob("run");
  const lastRun = useLastJob("run");
  const start = useMutation({ mutationFn: content.startRun });
  const profile = profileQ.data?.profile;
  const stats = profileQ.data?.stats ?? {};
  const ideas = useQuery({
    queryKey: [...contentKeys.ideas, "new"],
    queryFn: () => content.ideas("new"),
    enabled: !!profile,
  });

  const trends = useQuery({ queryKey: contentKeys.trends, queryFn: content.trends, enabled: !!profile });
  const rising = (trends.data ?? []).filter((x) => x.trend.direction !== "down").slice(0, 3);

  const loading = ai.isLoading || profileQ.isLoading;
  const st = (ok: boolean | undefined): StepState => (loading ? "loading" : ok ? "done" : "todo");
  const steps = {
    ollama: st(ai.data?.ollama.running),
    models: st(ai.data?.roles.every((r) => r.installed || r.optional)),
    channel: st(!!profile),
    profile: st(profile?.status === "active"),
    run: st(!!profile?.last_run_at),
  };
  const setupDone = Object.values(steps).every((s) => s === "done");
  const aiReady = steps.ollama === "done" && steps.models === "done";
  const topIdeas = [...(ideas.data ?? [])]
    .sort((a, b) => (b.idea.scores.total ?? 0) - (a.idea.scores.total ?? 0))
    .slice(0, 3);

  // the very first start goes through the wizard once; later the checklist below links to it
  if (!loading && !profile && !localStorage.getItem(WIZARD_DISMISSED)) return <Navigate to="/start" replace />;

  return (
    <>
      <PageHeader title={t("pages.dashboard.title")} subtitle={t("pages.dashboard.subtitle")} />
      <div className="grid gap-6 md:grid-cols-2">
        <section className="card">
          <h2 className="text-lg font-semibold">{t("pages.dashboard.runTitle")}</h2>
          <p className="mt-1 text-sm muted">
            {profile?.last_run_at
              ? t("pages.dashboard.lastRun", { when: timeAgo(profile.last_run_at) })
              : t("pages.dashboard.neverRun")}
          </p>
          <p className="mt-3 text-[15px]">{t("pages.dashboard.runHelp")}</p>
          {runJob ? (
            <div className="mt-4">
              <ProgressBar value={runJob.progress} />
              <p className="mt-2 text-sm muted">{runJob.message || t("pages.dashboard.running")}</p>
            </div>
          ) : (
            <button
              type="button"
              className="btn-primary mt-4"
              disabled={!profile || !aiReady || start.isPending}
              onClick={() => start.mutate()}
            >
              {start.isPending ? <Spinner /> : <RefreshCw className="h-4 w-4" aria-hidden />}
              {t("pages.dashboard.runNow")}
            </button>
          )}
          <div className="mt-3">
            <ErrorNote error={start.error} />
            {!runJob && lastRun?.status === "failed" && <ErrorNote error={lastRun.error} />}
          </div>
        </section>

        {!setupDone ? (
          <section className="card">
            <div className="flex items-start justify-between gap-3">
              <h2 className="text-lg font-semibold">{t("pages.dashboard.checklistTitle")}</h2>
              <Link to="/start" className="btn-primary py-1">
                {t("wizard.open")}
              </Link>
            </div>
            <ul className="mt-2">
              <Step
                state={steps.ollama}
                label={t("pages.dashboard.stepOllama")}
                action={<Link to="/ustawienia/ai" className="btn-secondary py-1">{t("common.open")}</Link>}
              />
              <Step
                state={steps.models}
                label={t("pages.dashboard.stepModels")}
                action={<Link to="/ustawienia/ai" className="btn-secondary py-1">{t("common.open")}</Link>}
              />
              <Step
                state={steps.channel}
                label={t("pages.dashboard.stepChannel")}
                action={<Link to="/kanal" className="btn-primary py-1">{t("pages.dashboard.addChannel")}</Link>}
              />
              <Step
                state={steps.profile}
                label={t("pages.dashboard.stepProfile")}
                action={
                  profile && <Link to="/kanal" className="btn-secondary py-1">{t("pages.dashboard.confirmProfile")}</Link>
                }
              />
              <Step state={steps.run} label={t("pages.dashboard.stepRun")} />
            </ul>
          </section>
        ) : (
          <div className="grid grid-cols-2 gap-4">
            <Stat label={t("pages.dashboard.newIdeas")} value={stats.ideas_new} to="/pomysly" />
            <Stat label={t("pages.dashboard.analyzed")} value={stats.items_analyzed} to="/nowosci" />
            <Stat label={t("pages.dashboard.sources")} value={stats.sources_active} to="/ustawienia/zrodla" />
            <Stat label={t("pages.dashboard.scripts")} value={stats.scripts} to="/scenariusze" />
          </div>
        )}
      </div>

      {profile && (
        <section className="mt-8">
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-lg font-semibold">{t("pages.dashboard.topIdeas")}</h2>
            {topIdeas.length > 0 && (
              <Link to="/pomysly" className="text-sm font-medium text-accent-700 hover:underline dark:text-accent-100">
                {t("pages.dashboard.seeAll")}
              </Link>
            )}
          </div>
          {topIdeas.length ? (
            <div className="space-y-4">
              {topIdeas.map((item) => (
                <IdeaCard key={item.idea.id} item={item} compact />
              ))}
            </div>
          ) : (
            <p className="card muted">{t("pages.dashboard.noIdeas")}</p>
          )}
        </section>
      )}

      {rising.length > 0 && (
        <section className="mt-8">
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-lg font-semibold">{t("trends.dashboardTitle")}</h2>
            <Link to="/trendy" className="text-sm font-medium text-accent-700 hover:underline dark:text-accent-100">
              {t("trends.seeAll")}
            </Link>
          </div>
          <div className="grid gap-4 md:grid-cols-3">
            {rising.map(({ trend }) => (
              <Link key={trend.id} to={`/trendy/${trend.id}`} className="card block transition-colors hover:border-accent-500">
                <div className="mb-2 flex items-start gap-2">
                  <h3 className="flex-1 font-semibold leading-snug">{trend.label}</h3>
                  <DirectionBadge direction={trend.direction} />
                </div>
                <Sparkline series={trend.series} />
                <p className="mt-2 text-xs muted">
                  {t("trends.numbers", { items: trend.item_count, sources: trend.sources_count, recent: trend.recent_count })}
                </p>
              </Link>
            ))}
          </div>
        </section>
      )}
    </>
  );
}
