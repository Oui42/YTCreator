import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, ImagePlus, Trash2 } from "lucide-react";
import { useState } from "react";
import { ErrorNote, ProgressBar, Spinner } from "../../components/ui";
import { t } from "../../i18n";
import { content } from "../../lib/api";
import { contentKeys, useActiveJob, useLastJob } from "../../lib/events";

/** Settings → AI: the optional image generator for thumbnail backgrounds (a large add-on, downloaded on request). */
export default function ImagegenSection() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: contentKeys.imagegen, queryFn: content.imagegen });
  const job = useActiveJob("imagegen");
  const last = useLastJob("imagegen");
  const [model, setModel] = useState<string | null>(null);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: contentKeys.imagegen });
    void qc.invalidateQueries({ queryKey: contentKeys.thumbnailOptions });
  };
  const install = useMutation({ mutationFn: (m: string) => content.installImagegen(m) });
  const remove = useMutation({ mutationFn: content.removeImagegen, onSuccess: refresh });

  if (!data) return null;
  const chosen = model ?? data.model;
  const info = data.models[chosen];
  const size = (data.installed ? 0 : data.runtime_gb) + (info.downloaded ? 0 : info.download_gb);

  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <ImagePlus className="h-5 w-5" aria-hidden />
        {t("settings.imagegen.title")}
      </h2>
      <p className="mt-1 text-sm muted">{t("settings.imagegen.help")}</p>
      {!data.supported ? (
        <p className="mt-3 text-sm text-amber-700 dark:text-amber-300">{t("settings.imagegen.unsupported")}</p>
      ) : (
        <>
          {data.cuda === false && <p className="mt-2 text-sm text-amber-700 dark:text-amber-300">{t("settings.imagegen.cpu")}</p>}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <select
              className="input w-auto"
              value={chosen}
              aria-label={t("settings.imagegen.model")}
              onChange={(e) => setModel(e.target.value)}
              disabled={!!job}
            >
              {Object.entries(data.models).map(([k, m]) => (
                <option key={k} value={k}>
                  {m.label}
                  {m.downloaded ? " ✓" : ""}
                </option>
              ))}
            </select>
            {data.ready && chosen === data.model ? (
              <span className="flex items-center gap-1 text-sm text-emerald-600">
                <CheckCircle2 className="h-4 w-4" aria-hidden />
                {t("settings.imagegen.ready")}
              </span>
            ) : (
              <button
                type="button"
                className="btn-primary"
                disabled={!!job || install.isPending}
                onClick={() => install.mutate(chosen)}
              >
                {job || install.isPending ? <Spinner /> : <Download className="h-4 w-4" aria-hidden />}
                {info.downloaded ? t("settings.imagegen.use") : t("settings.imagegen.install", { gb: size.toFixed(1) })}
              </button>
            )}
          </div>
          <p className="mt-2 text-xs muted">{t("settings.imagegen.license", { license: info.license })}</p>
          {job && (
            <div className="mt-3 max-w-md">
              <ProgressBar value={job.progress} />
              <p className="mt-1 text-sm muted">{job.message}</p>
            </div>
          )}
          <ErrorNote error={install.error ?? remove.error} />
          {!job && last?.status === "failed" && <ErrorNote error={last.error} />}
          {data.installed && !job && (
            <div className="mt-4 border-t border-zinc-200 pt-3 dark:border-zinc-800">
              {confirmRemove ? (
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span>{t("settings.imagegen.removeConfirm")}</span>
                  <button type="button" className="btn-secondary" onClick={() => remove.mutate()} disabled={remove.isPending}>
                    {t("settings.imagegen.removeYes")}
                  </button>
                  <button type="button" className="btn-ghost" onClick={() => setConfirmRemove(false)}>
                    {t("common.cancel")}
                  </button>
                </div>
              ) : (
                <button type="button" className="btn-ghost text-sm" onClick={() => setConfirmRemove(true)}>
                  <Trash2 className="h-4 w-4" aria-hidden />
                  {t("settings.imagegen.remove")}
                </button>
              )}
            </div>
          )}
          <p className="mt-3 text-xs muted">{t("settings.imagegen.privacy")}</p>
        </>
      )}
    </section>
  );
}
