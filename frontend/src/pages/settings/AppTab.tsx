import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Info, Languages, Loader2 } from "lucide-react";
import { changeLanguage, language, LANGUAGES, t, type Language } from "../../i18n";
import { api, type CloseAction } from "../../lib/api";
import { queryKeys, useAppSettings, useIsDesktop } from "../../lib/queries";
import AppUpdateSection from "./AppUpdateSection";
import YtdlpSection from "./YtdlpSection";

const options: { value: CloseAction; label: string; hint: string }[] = [
  { value: "ask", label: t("settings.app.ask"), hint: t("settings.app.askHint") },
  { value: "tray", label: t("settings.app.tray"), hint: t("settings.app.trayHint") },
  { value: "quit", label: t("settings.app.quit"), hint: t("settings.app.quitHint") },
];

export default function AppTab() {
  const qc = useQueryClient();
  const isDesktop = useIsDesktop();
  const { data, isLoading } = useAppSettings();
  const save = useMutation({
    mutationFn: (close_action: CloseAction) => api.saveAppSettings({ close_action }),
    onSuccess: (saved) => qc.setQueryData(queryKeys.appSettings, saved),
  });

  if (isLoading || !data) {
    return <Loader2 className="h-5 w-5 animate-spin text-zinc-400" />;
  }

  return (
    <div className="space-y-6">
      <section className="card">
        <h2 className="text-lg font-semibold">{t("settings.app.closeTitle")}</h2>
        <p className="mt-1 text-sm muted">{t("settings.app.closeHelp")}</p>
        {!isDesktop && (
          <p className="mt-3 flex items-center gap-2 text-sm muted">
            <Info className="h-4 w-4" aria-hidden /> {t("settings.app.browserOnly")}
          </p>
        )}
        <div className="mt-4 space-y-2" role="radiogroup" aria-label={t("settings.app.closeTitle")}>
          {options.map((o) => {
            const checked = (save.variables ?? data.close_action) === o.value;
            return (
              <label
                key={o.value}
                className={clsx(
                  "flex cursor-pointer items-start gap-3 rounded-lg border p-3.5 transition-colors",
                  checked
                    ? "border-accent-500 bg-accent-50/60 dark:bg-accent-600/10"
                    : "border-zinc-200 hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-800/50",
                )}
              >
                <input
                  type="radio"
                  name="close-action"
                  className="mt-1 accent-accent-600"
                  checked={checked}
                  onChange={() => save.mutate(o.value)}
                />
                <div>
                  <div className="font-medium">{o.label}</div>
                  <p className="text-sm muted">{o.hint}</p>
                </div>
              </label>
            );
          })}
        </div>
      </section>
      <LanguageSection />
      <AppUpdateSection />
      <YtdlpSection />
    </div>
  );
}

function LanguageSection() {
  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Languages className="h-5 w-5" aria-hidden />
        {t("settings.language.title")}
      </h2>
      <p className="mt-1 text-sm muted">{t("settings.language.help")}</p>
      <select
        className="input mt-3 w-auto"
        value={language()}
        aria-label={t("settings.language.title")}
        onChange={(e) => changeLanguage(e.target.value as Language)}
      >
        {LANGUAGES.map((l) => (
          <option key={l.code} value={l.code}>
            {l.label}
          </option>
        ))}
      </select>
    </section>
  );
}
