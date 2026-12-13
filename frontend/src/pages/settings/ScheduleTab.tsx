import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Info } from "lucide-react";
import { useEffect, useState } from "react";
import { ErrorNote, Spinner } from "../../components/ui";
import { t } from "../../i18n";
import { api, type ScheduleSettings } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import { useIsDesktop } from "../../lib/queries";

const LIMITS = [0, 15, 30, 60, 120];

export default function ScheduleTab() {
  const qc = useQueryClient();
  const isDesktop = useIsDesktop();
  const { data, isLoading, error } = useQuery({ queryKey: ["schedule"], queryFn: api.schedule });
  const [form, setForm] = useState<ScheduleSettings | null>(null);
  useEffect(() => {
    if (data && !form) setForm({ enabled: data.enabled, time: data.time, max_minutes: data.max_minutes });
  }, [data, form]);
  const save = useMutation({
    mutationFn: api.saveSchedule,
    onSuccess: (saved) => {
      qc.setQueryData(["schedule"], saved);
      setForm({ enabled: saved.enabled, time: saved.time, max_minutes: saved.max_minutes });
    },
  });

  if (isLoading || !form) return <Spinner className="h-5 w-5 text-zinc-400" />;
  const dirty =
    !!data && (form.enabled !== data.enabled || form.time !== data.time || form.max_minutes !== data.max_minutes);

  return (
    <div className="space-y-6">
      <ErrorNote error={error} />
      <section className="card">
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <CalendarClock className="h-5 w-5" aria-hidden />
          {t("settings.schedule.title")}
        </h2>
        <p className="mt-1 text-sm muted">{t("settings.schedule.help")}</p>
        <label className="mt-4 flex items-center gap-3">
          <input
            type="checkbox"
            className="h-4 w-4 accent-accent-600"
            checked={form.enabled}
            onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
          />
          <span className="font-medium">{t("settings.schedule.enabled")}</span>
          <input
            type="time"
            className="input w-auto"
            value={form.time}
            disabled={!form.enabled}
            onChange={(e) => setForm({ ...form, time: e.target.value })}
            aria-label={t("settings.schedule.time")}
          />
        </label>
        {data?.enabled && data.next_run && (
          <p className="mt-2 text-sm muted">{t("settings.schedule.next", { when: formatDateTime(data.next_run) })}</p>
        )}
        <ul className="mt-3 space-y-1 text-sm muted">
          <li className="flex gap-2">
            <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
            {t(isDesktop ? "settings.schedule.noteDesktop" : "settings.schedule.noteBrowser")}
          </li>
          <li className="flex gap-2">
            <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
            {t("settings.schedule.noteCatchUp")}
          </li>
        </ul>
      </section>

      <section className="card">
        <h2 className="text-lg font-semibold">{t("settings.schedule.limitTitle")}</h2>
        <p className="mt-1 text-sm muted">{t("settings.schedule.limitHelp")}</p>
        <select
          className="input mt-3 w-auto"
          value={form.max_minutes}
          onChange={(e) => setForm({ ...form, max_minutes: Number(e.target.value) })}
          aria-label={t("settings.schedule.limitTitle")}
        >
          {LIMITS.map((m) => (
            <option key={m} value={m}>
              {m ? t("settings.schedule.minutes", { n: m }) : t("settings.schedule.noLimit")}
            </option>
          ))}
        </select>
      </section>

      <div className="flex items-center gap-3">
        <button type="button" className="btn-primary" disabled={!dirty || save.isPending} onClick={() => save.mutate(form)}>
          {save.isPending && <Spinner />}
          {t("common.save")}
        </button>
        {save.isSuccess && !dirty && <span className="text-sm muted">{t("settings.schedule.saved")}</span>}
        <ErrorNote error={save.error} />
      </div>
    </div>
  );
}
