import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { ErrorNote, ExternalLink, ProgressBar, Spinner } from "../../components/ui";
import { t } from "../../i18n";
import { api } from "../../lib/api";

const KEY = ["youtube-api"];

export default function YouTubeApiTab() {
  const qc = useQueryClient();
  const { data, isLoading, error } = useQuery({ queryKey: KEY, queryFn: api.youtubeApi, refetchInterval: 60_000 });
  const [key, setKey] = useState("");
  const [limit, setLimit] = useState<number | null>(null);
  const save = useMutation({
    mutationFn: api.saveYoutubeApi,
    onSuccess: (saved) => {
      qc.setQueryData(KEY, saved);
      setKey("");
      setLimit(null);
    },
  });

  if (isLoading || !data) return <Spinner className="h-5 w-5 text-zinc-400" />;
  const dailyLimit = limit ?? data.daily_limit;
  const used = Math.min(1, data.used_today / Math.max(1, data.daily_limit));

  return (
    <div className="space-y-6">
      <ErrorNote error={error} />
      <section className="card">
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <KeyRound className="h-5 w-5" aria-hidden />
          {t("settings.youtube.title")}
        </h2>
        <p className="mt-1 text-sm muted">{t("settings.youtube.help")}</p>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm">
          <li>{t("settings.youtube.benefitSearch")}</li>
          <li>{t("settings.youtube.benefitDetails")}</li>
        </ul>

        <div className="mt-5">
          {data.has_key ? (
            <p className="flex items-center gap-2 text-[15px]">
              <ShieldCheck className="h-5 w-5 text-emerald-500" aria-hidden />
              {t(data.from_env ? "settings.youtube.fromEnv" : "settings.youtube.saved", { hint: data.key_hint ?? "" })}
            </p>
          ) : (
            <p className="text-[15px] muted">{t("settings.youtube.noKey")}</p>
          )}
          <form
            className="mt-3 flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (key.trim()) save.mutate({ key: key.trim(), daily_limit: dailyLimit });
            }}
          >
            <input
              type="password"
              autoComplete="off"
              className="input max-w-md flex-1"
              placeholder={t(data.has_key ? "settings.youtube.replacePlaceholder" : "settings.youtube.placeholder")}
              value={key}
              onChange={(e) => setKey(e.target.value)}
              aria-label={t("settings.youtube.title")}
            />
            <button type="submit" className="btn-primary" disabled={!key.trim() || save.isPending}>
              {save.isPending && <Spinner />}
              {t("settings.youtube.check")}
            </button>
            {data.has_key && !data.from_env && (
              <button
                type="button"
                className="btn-secondary"
                disabled={save.isPending}
                onClick={() => save.mutate({ key: "", daily_limit: data.daily_limit })}
              >
                {t("settings.youtube.remove")}
              </button>
            )}
          </form>
          <div className="mt-2">
            <ErrorNote error={save.error} />
          </div>
          <p className="mt-3 text-sm muted">
            {t("settings.youtube.howTo")}{" "}
            <ExternalLink href="https://console.cloud.google.com/apis/library/youtube.googleapis.com" icon>
              console.cloud.google.com
            </ExternalLink>
          </p>
          <p className="mt-1 text-sm muted">{t("settings.youtube.privacy")}</p>
        </div>
      </section>

      <section className="card">
        <h2 className="text-lg font-semibold">{t("settings.youtube.quotaTitle")}</h2>
        <p className="mt-1 text-sm muted">{t("settings.youtube.quotaHelp")}</p>
        <div className="mt-4 max-w-md">
          <ProgressBar value={used} />
          <p className="mt-1 text-sm tabular-nums">
            {t("settings.youtube.usedToday", { used: data.used_today, limit: data.daily_limit })}
          </p>
        </div>
        <label className="mt-4 flex flex-wrap items-center gap-2 text-sm">
          {t("settings.youtube.limitLabel")}
          <input
            type="number"
            min={100}
            max={1000000}
            step={100}
            className="input w-32"
            value={dailyLimit}
            onChange={(e) => setLimit(Number(e.target.value))}
          />
          <button
            type="button"
            className="btn-secondary py-1"
            disabled={limit === null || limit === data.daily_limit || limit < 100 || save.isPending}
            onClick={() => save.mutate({ daily_limit: dailyLimit })}
          >
            {t("common.save")}
          </button>
        </label>
      </section>
    </div>
  );
}
