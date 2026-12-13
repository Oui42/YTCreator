import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpCircle, Download, RefreshCw, Rocket } from "lucide-react";
import { useEffect, useRef } from "react";
import { ErrorNote, ExternalLink, ProgressBar, Spinner } from "../../components/ui";
import { t } from "../../i18n";
import { api } from "../../lib/api";
import { useActiveJob, useLastJob } from "../../lib/events";
import { timeAgo } from "../../lib/format";

const KEY = ["app-update"];

/** Settings → Aplikacja: newer versions of the program from GitHub releases (checked only on click). */
export default function AppUpdateSection() {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: KEY, queryFn: api.appUpdate });
  const job = useActiveJob("appupdate");
  const last = useLastJob("appupdate");
  const check = useMutation({ mutationFn: api.checkAppUpdate, onSuccess: (d) => qc.setQueryData(KEY, d) });
  const download = useMutation({ mutationFn: api.downloadAppUpdate });
  const install = useMutation({ mutationFn: api.installAppUpdate });
  const wasRunning = useRef(false);

  useEffect(() => {
    if (job) wasRunning.current = true;
    else if (wasRunning.current) {
      wasRunning.current = false;
      void qc.invalidateQueries({ queryKey: KEY });
    }
  }, [job, qc]);

  if (!data) return null;
  const mb = data.asset_size ? Math.round(data.asset_size / 1024 / 1024) : 0;

  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <ArrowUpCircle className="h-5 w-5" aria-hidden />
        {t("settings.appUpdate.title")}
      </h2>
      <p className="mt-2 text-[15px]">
        {t("settings.appUpdate.current", { v: data.current })}{" "}
        {data.latest && (data.newer ? t("settings.appUpdate.newer", { v: data.latest }) : t("settings.appUpdate.upToDate"))}
      </p>
      {data.checked_at && <p className="text-xs muted">{t("settings.appUpdate.checked", { when: timeAgo(data.checked_at) })}</p>}
      {data.error && <p className="mt-2 text-sm text-amber-700 dark:text-amber-300">{data.error}</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button type="button" className="btn-secondary" onClick={() => check.mutate()} disabled={check.isPending || !!job}>
          {check.isPending ? <Spinner /> : <RefreshCw className="h-4 w-4" aria-hidden />}
          {t("settings.appUpdate.check")}
        </button>
        {data.newer && data.can_install && data.asset_name && !data.downloaded && (
          <button type="button" className="btn-primary" onClick={() => download.mutate()} disabled={!!job || download.isPending}>
            {job ? <Spinner /> : <Download className="h-4 w-4" aria-hidden />}
            {t("settings.appUpdate.download", { mb })}
          </button>
        )}
        {data.newer && data.can_install && data.downloaded && (
          <button type="button" className="btn-primary" onClick={() => install.mutate()} disabled={install.isPending || install.isSuccess}>
            {install.isPending ? <Spinner /> : <Rocket className="h-4 w-4" aria-hidden />}
            {t("settings.appUpdate.install")}
          </button>
        )}
        {data.page_url && data.newer && <ExternalLink href={data.page_url}>{t("settings.appUpdate.page")}</ExternalLink>}
      </div>
      {data.newer && data.can_install && data.downloaded && <p className="mt-2 text-sm muted">{t("settings.appUpdate.installNote")}</p>}
      {data.newer && !data.can_install && <p className="mt-2 text-sm muted">{t("settings.appUpdate.sourceNote")}</p>}
      {data.newer && data.can_install && !data.asset_name && <p className="mt-2 text-sm muted">{t("settings.appUpdate.noAsset")}</p>}
      {job && (
        <div className="mt-3 max-w-md">
          <ProgressBar value={job.progress} />
          <p className="mt-1 text-sm muted">{job.message}</p>
        </div>
      )}
      <ErrorNote error={check.error ?? download.error ?? install.error} />
      {!job && last?.status === "failed" && <ErrorNote error={last.error} />}
      {data.newer && data.notes && (
        <details className="mt-3 text-sm">
          <summary className="cursor-pointer font-medium">{t("settings.appUpdate.notes")}</summary>
          <pre className="mt-2 whitespace-pre-wrap font-sans muted">{data.notes}</pre>
        </details>
      )}
      <p className="mt-3 text-xs muted">{t("settings.appUpdate.privacy")}</p>
    </section>
  );
}
