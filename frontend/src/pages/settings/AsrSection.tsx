import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AudioLines, CheckCircle2, Download } from "lucide-react";
import { useEffect, useRef } from "react";
import { ErrorNote, ProgressBar, Spinner } from "../../components/ui";
import { t } from "../../i18n";
import { api, type AsrModel } from "../../lib/api";
import { useActiveJob, useLastJob } from "../../lib/events";

const KEY = ["asr"];
const MODELS: AsrModel[] = ["tiny", "base", "small", "medium"];

/** Settings → AI: optional speech recognition for foreign videos that have no subtitles. */
export default function AsrSection() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: KEY, queryFn: api.asr });
  const job = useActiveJob("asr_model");
  const last = useLastJob("asr_model");
  const save = useMutation({ mutationFn: api.saveAsr, onSuccess: (d) => qc.setQueryData(KEY, d) });
  const download = useMutation({ mutationFn: api.downloadAsr });
  const wasRunning = useRef(false);

  useEffect(() => {
    if (job) wasRunning.current = true;
    else if (wasRunning.current) {
      wasRunning.current = false;
      void qc.invalidateQueries({ queryKey: KEY });
    }
  }, [job, qc]);

  if (!data) return null;
  const model = save.variables?.model ?? data.model;
  const enabled = save.variables?.enabled ?? data.enabled;
  const isDownloaded = data.downloaded.includes(model);

  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <AudioLines className="h-5 w-5" aria-hidden />
        {t("settings.asr.title")}
      </h2>
      <p className="mt-1 text-sm muted">{t("settings.asr.help", { n: data.per_run })}</p>
      {!data.available ? (
        <p className="mt-3 text-sm text-amber-700 dark:text-amber-300">{t("settings.asr.unavailable")}</p>
      ) : (
        <>
          <label className="mt-4 flex items-center gap-3">
            <input
              type="checkbox"
              className="h-4 w-4 accent-accent-600"
              checked={enabled}
              onChange={(e) => save.mutate({ enabled: e.target.checked, model })}
            />
            <span className="font-medium">{t("settings.asr.enabled")}</span>
          </label>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <select
              className="input w-auto"
              value={model}
              aria-label={t("settings.asr.model")}
              onChange={(e) => save.mutate({ enabled, model: e.target.value as AsrModel })}
            >
              {MODELS.map((m) => (
                <option key={m} value={m}>
                  {t(`settings.asr.models.${m}`)} — {data.sizes_mb[m]} MB
                  {data.downloaded.includes(m) ? " ✓" : ""}
                </option>
              ))}
            </select>
            {isDownloaded ? (
              <span className="flex items-center gap-1 text-sm text-emerald-600">
                <CheckCircle2 className="h-4 w-4" aria-hidden />
                {t("settings.asr.downloaded")}
              </span>
            ) : (
              <button
                type="button"
                className="btn-primary"
                disabled={!!job || download.isPending}
                onClick={() => download.mutate(model)}
              >
                {job || download.isPending ? <Spinner /> : <Download className="h-4 w-4" aria-hidden />}
                {t("settings.asr.download", { size: data.sizes_mb[model] })}
              </button>
            )}
          </div>
          {job && (
            <div className="mt-3 max-w-md">
              <ProgressBar value={job.progress} />
              <p className="mt-1 text-sm muted">{job.message}</p>
            </div>
          )}
          {enabled && !isDownloaded && !job && <p className="mt-2 text-sm muted">{t("settings.asr.needModel")}</p>}
          <div className="mt-2">
            <ErrorNote error={download.error ?? save.error} />
            {!job && last?.status === "failed" && <ErrorNote error={last.error} />}
          </div>
          <p className="mt-3 text-xs muted">{t("settings.asr.privacy")}</p>
        </>
      )}
    </section>
  );
}
