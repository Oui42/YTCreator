import { CheckCircle2, X, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { t } from "../i18n";
import { content, type Job } from "../lib/api";
import { useJobs } from "../lib/events";
import { ProgressBar, Spinner } from "./ui";

const RECENT_MS = 8000;

/** Global strip showing background work (analysis, source search, script writing) with cancel. */
export default function JobBar() {
  const { data } = useJobs();
  const [dismissed, setDismissed] = useState<Set<number>>(new Set());
  const [, tick] = useState(0);

  useEffect(() => {
    const id = setInterval(() => tick((x) => x + 1), 2000);
    return () => clearInterval(id);
  }, []);

  const visible = (data ?? []).filter((j) => {
    if (dismissed.has(j.id)) return false;
    if (j.status === "queued" || j.status === "running") return true;
    if (j.status === "failed") return Date.now() - new Date(j.finished_at ?? j.created_at).getTime() < 60_000;
    return Date.now() - new Date(j.finished_at ?? j.created_at).getTime() < RECENT_MS;
  });
  if (!visible.length) return null;

  return (
    <div className="sticky top-0 z-30 space-y-px border-b border-zinc-200 bg-white/95 backdrop-blur dark:border-zinc-800 dark:bg-zinc-900/95">
      {visible.slice(0, 3).map((job) => (
        <JobRow key={job.id} job={job} onDismiss={() => setDismissed((s) => new Set(s).add(job.id))} />
      ))}
    </div>
  );
}

function JobRow({ job, onDismiss }: { job: Job; onDismiss: () => void }) {
  const [cancelling, setCancelling] = useState(false);
  const active = job.status === "queued" || job.status === "running";
  return (
    <div className="mx-auto flex max-w-5xl items-center gap-3 px-8 py-2.5 text-sm" role="status" aria-live="polite">
      {active ? (
        <Spinner className="text-accent-600" />
      ) : job.status === "done" ? (
        <CheckCircle2 className="h-4 w-4 text-emerald-500" aria-hidden />
      ) : (
        <XCircle className="h-4 w-4 text-red-500" aria-hidden />
      )}
      <span className="font-medium">{job.title}</span>
      <span className="min-w-0 flex-1 truncate muted">
        {job.status === "queued" && t("jobs.queued")}
        {job.status === "running" && job.message}
        {job.status === "done" && (job.message || t("jobs.done"))}
        {job.status === "cancelled" && t("jobs.cancelled")}
        {job.status === "failed" && t("jobs.failed", { error: job.error ?? "" })}
      </span>
      {active && <ProgressBar value={job.progress} className="w-40" />}
      {active && <span className="w-10 text-right tabular-nums muted">{Math.round(job.progress * 100)}%</span>}
      {active ? (
        <button
          type="button"
          className="btn-ghost px-2 py-1"
          disabled={cancelling}
          onClick={() => {
            setCancelling(true);
            void content.cancelJob(job.id).catch(() => setCancelling(false));
          }}
        >
          {t("jobs.cancel")}
        </button>
      ) : (
        <button type="button" className="btn-ghost px-1.5 py-1" onClick={onDismiss} aria-label={t("jobs.dismiss")}>
          <X className="h-4 w-4" aria-hidden />
        </button>
      )}
    </div>
  );
}
