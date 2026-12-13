import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Wrench } from "lucide-react";
import { useEffect, useRef } from "react";
import { ErrorNote, Spinner } from "../../components/ui";
import { t } from "../../i18n";
import { api } from "../../lib/api";
import { useActiveJob, useLastJob } from "../../lib/events";
import { timeAgo } from "../../lib/format";

const KEY = ["ytdlp"];

/** Settings → Aplikacja: the YouTube download tool (yt-dlp) keeps itself up to date. */
export default function YtdlpSection() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: KEY, queryFn: api.ytdlp });
  const job = useActiveJob("ytdlp");
  const last = useLastJob("ytdlp");
  const save = useMutation({ mutationFn: api.saveYtdlp, onSuccess: (d) => qc.setQueryData(KEY, d) });
  const update = useMutation({ mutationFn: api.updateYtdlp });
  const wasRunning = useRef(false);

  useEffect(() => {
    if (job) wasRunning.current = true;
    else if (wasRunning.current) {
      wasRunning.current = false;
      void qc.invalidateQueries({ queryKey: KEY });
    }
  }, [job, qc]);

  if (!data) return null;
  const upToDate = !data.pending && data.latest && data.latest === data.version;

  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Wrench className="h-5 w-5" aria-hidden />
        {t("settings.ytdlp.title")}
      </h2>
      <p className="mt-1 text-sm muted">{t("settings.ytdlp.help")}</p>
      <p className="mt-3 text-[15px]">
        {t("settings.ytdlp.version", { version: data.version })}
        {upToDate && <span className="ml-2 text-emerald-600">{t("settings.ytdlp.upToDate")}</span>}
      </p>
      {data.last_check && <p className="text-xs muted">{t("settings.ytdlp.lastCheck", { when: timeAgo(data.last_check) })}</p>}
      {data.restart_needed && (
        <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
          {t("settings.ytdlp.restart", { version: data.pending ?? "" })}
        </p>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button type="button" className="btn-secondary" disabled={!!job || update.isPending} onClick={() => update.mutate()}>
          {job || update.isPending ? <Spinner /> : <RefreshCw className="h-4 w-4" aria-hidden />}
          {t("settings.ytdlp.check")}
        </button>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="accent-accent-600"
            checked={save.variables ?? data.auto}
            onChange={(e) => save.mutate(e.target.checked)}
          />
          {t("settings.ytdlp.auto")}
        </label>
      </div>
      <div className="mt-2">
        <ErrorNote error={update.error ?? save.error} />
        {!job && last?.status === "failed" && <ErrorNote error={last.error} />}
      </div>
    </section>
  );
}
