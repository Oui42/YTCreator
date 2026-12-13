import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Bookmark, BookmarkCheck, ChevronDown, FileText, Lightbulb, RotateCcw, Sparkles, ThumbsDown } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";
import ScriptOptionsDialog from "../components/ScriptOptionsDialog";
import { Badge, ErrorNote, ExternalLink, Modal, Segmented, Spinner } from "../components/ui";
import { t } from "../i18n";
import { content, type IdeaWithSources, type ScriptOptions } from "../lib/api";
import { contentKeys } from "../lib/events";
import { formatViews } from "../lib/format";

type Tab = "new" | "saved" | "scripted" | "rejected";

export default function IdeasPage() {
  const [tab, setTab] = useState<Tab>("new");
  const { data, isLoading, error } = useQuery({
    queryKey: [...contentKeys.ideas, tab],
    queryFn: () => content.ideas(tab),
  });

  return (
    <>
      <PageHeader title={t("pages.ideas.title")} subtitle={t("pages.ideas.subtitle")} />
      <div className="mb-5">
        <Segmented
          label={t("pages.ideas.title")}
          value={tab}
          onChange={setTab}
          options={[
            { value: "new", label: t("pages.ideas.tabNew") },
            { value: "saved", label: t("pages.ideas.tabSaved") },
            { value: "scripted", label: t("pages.ideas.tabScripted") },
            { value: "rejected", label: t("pages.ideas.tabRejected") },
          ]}
        />
      </div>
      {isLoading && <Spinner />}
      <ErrorNote error={error} />
      {data && !data.length && (
        <EmptyState icon={Lightbulb} text={tab === "new" ? t("pages.ideas.empty") : t("pages.ideas.emptyOther")}>
          {tab === "new" && (
            <Link to="/" className="btn-primary">
              {t("nav.dashboard")}
            </Link>
          )}
        </EmptyState>
      )}
      <div className="space-y-4">
        {data?.map((item) => <IdeaCard key={item.idea.id} item={item} />)}
      </div>
    </>
  );
}

const REASONS = ["done", "off", "boring", "hard", "other"] as const;

function ScoreBar({ label, value }: { label: string; value?: number }) {
  const v = Math.round((value ?? 0) * 100);
  return (
    <div className="flex items-center gap-2 text-xs" title={`${label}: ${v}%`}>
      <span className="w-44 muted">{label}</span>
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
        <div className="h-full rounded-full bg-accent-500" style={{ width: `${v}%` }} />
      </div>
    </div>
  );
}

/** Rejection reasons are stored as codes; older rows hold the label itself. */
function reasonLabel(reason: string): string {
  const key = `pages.ideas.reasons.${reason}`;
  const label = t(key);
  return label === key ? reason : label;
}

export function IdeaCard({ item, compact = false }: { item: IdeaWithSources; compact?: boolean }) {
  const { idea, sources, script_id } = item;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [expanded, setExpanded] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [generating, setGenerating] = useState(false);

  const status = useMutation({
    mutationFn: ({ s, reason }: { s: "new" | "saved" | "rejected"; reason?: string }) =>
      content.setIdeaStatus(idea.id, s, reason),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: contentKeys.ideas });
      void qc.invalidateQueries({ queryKey: contentKeys.profile });
    },
  });
  const create = useMutation({
    mutationFn: (options: ScriptOptions) => content.createScript({ idea_id: idea.id, options }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: contentKeys.scripts });
      void navigate(`/scenariusze/${res.script.id}`);
    },
  });

  return (
    <article className="card">
      <div className="flex items-start gap-4">
        <div className="min-w-0 flex-1">
          <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
            <Badge tone="accent">{idea.format}</Badge>
            {idea.novelty && (
              <Badge tone="blue">
                <Sparkles className="h-3 w-3" aria-hidden />
                {t("pages.ideas.novelty")}
              </Badge>
            )}
            <Badge>{t(`pages.ideas.effort${idea.effort}`)}</Badge>
            {idea.audience && <Badge>{idea.audience}</Badge>}
          </div>
          <h3 className="text-lg font-semibold leading-snug">{idea.title}</h3>
          <p className="mt-1.5 text-[15px] text-zinc-700 dark:text-zinc-300">{idea.angle}</p>
          {!compact && (
            <p className="mt-2 text-sm">
              <span className="font-medium">{t("pages.ideas.why")}: </span>
              <span className="muted">{idea.rationale}</span>
            </p>
          )}
          {idea.similar_own.length > 0 && (
            <p className="mt-2 text-sm text-amber-700 dark:text-amber-300">
              {t("pages.ideas.similarOwn")}{" "}
              <ExternalLink href={`https://www.youtube.com/watch?v=${idea.similar_own[0].youtube_id}`}>
                {idea.similar_own[0].title}
              </ExternalLink>
            </p>
          )}
          {idea.status === "rejected" && idea.reject_reason && (
            <p className="mt-2 text-sm muted">{t("pages.ideas.rejected", { reason: reasonLabel(idea.reject_reason) })}</p>
          )}
        </div>
        {idea.scores.total !== undefined && (
          <div
            className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full border-2 border-accent-500 text-sm font-semibold"
            title={t("pages.ideas.scoreFit")}
          >
            {Math.round(idea.scores.total * 100)}
          </div>
        )}
      </div>

      {!compact && (
        <button
          type="button"
          className="mt-3 inline-flex items-center gap-1 text-sm font-medium text-accent-700 hover:underline dark:text-accent-100"
          onClick={() => setExpanded((x) => !x)}
          aria-expanded={expanded}
        >
          <ChevronDown className={clsx("h-4 w-4 transition-transform", expanded && "rotate-180")} aria-hidden />
          {t("pages.ideas.sources", { count: sources.length })}
        </button>
      )}
      {expanded && (
        <div className="mt-3 grid gap-4 md:grid-cols-[1fr_16rem]">
          <ul className="space-y-2">
            {sources.map((s) => (
              <li key={s.id} className="flex items-start gap-3 rounded-lg bg-zinc-50 p-2.5 dark:bg-zinc-800/50">
                {s.video?.thumbnail_url && (
                  <img src={s.video.thumbnail_url} alt="" className="h-12 w-20 shrink-0 rounded object-cover" referrerPolicy="no-referrer" />
                )}
                <div className="min-w-0 text-sm">
                  <ExternalLink href={s.url} icon className="font-medium">
                    {s.title_pl || s.title}
                  </ExternalLink>
                  <div className="text-xs muted">
                    {s.video
                      ? `${s.video.channel_title ?? ""} · ${formatViews(s.video.views)} ${t("common.views")}${
                          s.video.outlier_score && s.video.outlier_score >= 1.5
                            ? " · " + t("materials.outlier", { x: s.video.outlier_score.toFixed(1).replace(".", ",") })
                            : ""
                        }`
                      : s.source_name}
                  </div>
                </div>
              </li>
            ))}
          </ul>
          <div className="space-y-2">
            <ScoreBar label={t("pages.ideas.scoreFit")} value={idea.scores.fit} />
            <ScoreBar label={t("pages.ideas.scoreTrend")} value={idea.scores.trend} />
            <ScoreBar label={t("pages.ideas.scoreNovelty")} value={idea.scores.novelty} />
            <ScoreBar label={t("pages.ideas.scoreFormat")} value={idea.scores.format} />
            {idea.scores.learned !== undefined && Math.abs(idea.scores.learned - 1) >= 0.05 && (
              <p className="pt-1 text-xs muted">
                {t(idea.scores.learned > 1 ? "pages.ideas.learnedUp" : "pages.ideas.learnedDown")}
              </p>
            )}
          </div>
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-zinc-200 pt-3 dark:border-zinc-800">
        {script_id ? (
          <Link to={`/scenariusze/${script_id}`} className="btn-primary">
            <FileText className="h-4 w-4" aria-hidden />
            {t("pages.ideas.openScript")}
          </Link>
        ) : (
          <button type="button" className="btn-primary" onClick={() => setGenerating(true)}>
            <Sparkles className="h-4 w-4" aria-hidden />
            {t("pages.ideas.generate")}
          </button>
        )}
        {idea.status === "new" && (
          <button type="button" className="btn-secondary" onClick={() => status.mutate({ s: "saved" })}>
            <Bookmark className="h-4 w-4" aria-hidden />
            {t("pages.ideas.save")}
          </button>
        )}
        {idea.status === "saved" && (
          <button type="button" className="btn-secondary" onClick={() => status.mutate({ s: "new" })}>
            <BookmarkCheck className="h-4 w-4" aria-hidden />
            {t("pages.ideas.unsave")}
          </button>
        )}
        {idea.status === "rejected" ? (
          <button type="button" className="btn-ghost" onClick={() => status.mutate({ s: "new" })}>
            <RotateCcw className="h-4 w-4" aria-hidden />
            {t("pages.ideas.restore")}
          </button>
        ) : (
          idea.status !== "scripted" && (
            <button type="button" className="btn-ghost ml-auto" onClick={() => setRejecting(true)}>
              <ThumbsDown className="h-4 w-4" aria-hidden />
              {t("pages.ideas.reject")}
            </button>
          )
        )}
      </div>

      <Modal open={rejecting} onClose={() => setRejecting(false)} title={t("pages.ideas.rejectTitle")}>
        <p className="mb-4 text-sm muted">{t("pages.ideas.rejectHelp")}</p>
        <div className="flex flex-col gap-2">
          {REASONS.map((r) => (
            <button
              key={r}
              type="button"
              className="btn-secondary justify-start"
              onClick={() => {
                status.mutate({ s: "rejected", reason: r });
                setRejecting(false);
              }}
            >
              {t(`pages.ideas.reasons.${r}`)}
            </button>
          ))}
        </div>
      </Modal>
      <ScriptOptionsDialog
        open={generating}
        onClose={() => setGenerating(false)}
        title={idea.title}
        onSubmit={(o) => create.mutate(o)}
        pending={create.isPending}
        error={create.error}
      />
    </article>
  );
}
