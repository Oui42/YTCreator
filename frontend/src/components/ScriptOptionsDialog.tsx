import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { t } from "../i18n";
import { content, type ScriptOptions } from "../lib/api";
import { ErrorNote, Modal, Spinner } from "./ui";

export default function ScriptOptionsDialog({
  open,
  onClose,
  onSubmit,
  title,
  initial,
  pending,
  error,
  regenerate = false,
  askTopic = false,
}: {
  open: boolean;
  onClose: () => void;
  onSubmit: (options: ScriptOptions, topic?: string) => void;
  title?: string;
  initial?: Partial<ScriptOptions>;
  pending?: boolean;
  error?: unknown;
  regenerate?: boolean;
  askTopic?: boolean;
}) {
  const defaults = useQuery({ queryKey: ["scripts", "defaults"], queryFn: content.scriptDefaults, enabled: open });
  const [opts, setOpts] = useState<ScriptOptions | null>(null);
  const [topic, setTopic] = useState("");

  useEffect(() => {
    if (open && defaults.data) setOpts({ ...defaults.data, ...initial });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, defaults.data]);

  const set = <K extends keyof ScriptOptions>(k: K, v: ScriptOptions[K]) => setOpts((o) => (o ? { ...o, [k]: v } : o));

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={regenerate ? t("scriptOptions.titleRegenerate") : t("scriptOptions.title")}
      wide
    >
      {!opts ? (
        <Spinner />
      ) : (
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            onSubmit(opts, askTopic ? topic.trim() : undefined);
          }}
        >
          {title && <p className="font-medium">{title}</p>}
          {askTopic && (
            <label className="block">
              <span className="mb-1.5 block text-sm font-medium">{t("pages.scripts.ownTitle")}</span>
              <input
                className="input"
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder={t("pages.scripts.ownPlaceholder")}
                autoFocus
              />
            </label>
          )}
          <fieldset>
            <legend className="mb-1.5 text-sm font-medium">{t("scriptOptions.mode")}</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {(["full", "outline"] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  aria-pressed={opts.mode === mode}
                  onClick={() => set("mode", mode)}
                  className={clsx(
                    "rounded-lg border p-3 text-left",
                    opts.mode === mode
                      ? "border-accent-600 bg-accent-50 dark:bg-accent-600/10"
                      : "border-zinc-200 hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-800",
                  )}
                >
                  <div className="font-medium">{mode === "full" ? t("scriptOptions.modeFull") : t("scriptOptions.modeOutline")}</div>
                  <div className="text-xs muted">
                    {mode === "full" ? t("scriptOptions.modeFullHint") : t("scriptOptions.modeOutlineHint")}
                  </div>
                </button>
              ))}
            </div>
          </fieldset>
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium">{t("scriptOptions.minutes", { n: opts.minutes })}</span>
            <input
              type="range"
              min={2}
              max={30}
              value={opts.minutes}
              onChange={(e) => set("minutes", Number(e.target.value))}
              className="w-full accent-accent-600"
            />
          </label>
          <fieldset>
            <legend className="mb-1.5 text-sm font-medium">{t("scriptOptions.tone")}</legend>
            <div className="flex gap-2">
              {(["casual", "neutral", "energetic"] as const).map((tone) => (
                <button
                  key={tone}
                  type="button"
                  aria-pressed={opts.tone === tone}
                  onClick={() => set("tone", tone)}
                  className={clsx(
                    "rounded-full border px-3 py-1 text-sm",
                    opts.tone === tone ? "border-accent-600 bg-accent-600 text-white" : "border-zinc-300 dark:border-zinc-700",
                  )}
                >
                  {t(`scriptOptions.tone${tone[0].toUpperCase()}${tone.slice(1)}`)}
                </button>
              ))}
            </div>
          </fieldset>
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium">{t("scriptOptions.audience")}</span>
            <input className="input" value={opts.audience} onChange={(e) => set("audience", e.target.value)} />
          </label>
          <label className="block">
            <span className="mb-1.5 block text-sm font-medium">{t("scriptOptions.notes")}</span>
            <textarea
              className="input min-h-20"
              value={opts.notes}
              placeholder={t("scriptOptions.notesPlaceholder")}
              onChange={(e) => set("notes", e.target.value)}
            />
          </label>
          <p className="text-xs muted">{regenerate ? t("scriptOptions.regenerateNote") : t("scriptOptions.time")}</p>
          <ErrorNote error={error} />
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-ghost" onClick={onClose}>
              {t("common.cancel")}
            </button>
            <button type="submit" className="btn-primary" disabled={pending || (askTopic && !topic.trim())}>
              {pending ? <Spinner /> : <Sparkles className="h-4 w-4" aria-hidden />}
              {t("scriptOptions.start")}
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
}
