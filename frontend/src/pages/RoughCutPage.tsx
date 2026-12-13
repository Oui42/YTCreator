import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ChevronDown, Download, FileVideo, ListChecks, Scissors, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import PageHeader from "../components/PageHeader";
import { ErrorNote, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import { content, roughCutFile, type RoughCut } from "../lib/api";
import { contentKeys, useActiveJob, useJobs } from "../lib/events";
import { canPickPaths, pickPath, saveBlob } from "../lib/files";
import { slugify } from "../lib/format";

function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rest = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${rest}` : `${m}:${rest}`;
}

/** Rough cut: a raw recording → a Premiere timeline without silences and retakes, with markers from the script. */
export default function RoughCutPage() {
  const { data: cuts } = useQuery({ queryKey: contentKeys.roughCuts, queryFn: content.roughCuts });
  return (
    <div>
      <PageHeader title={t("cut.title")} subtitle={t("cut.description")} />
      <NewCutCard />
      <section className="mt-6 space-y-4">
        {cuts?.map((c) => <CutCard key={c.id} cut={c} />)}
      </section>
      <PremiereHelp />
    </div>
  );
}

function NewCutCard() {
  const [params] = useSearchParams();
  const { data: defaults } = useQuery({ queryKey: [...contentKeys.roughCuts, "defaults"], queryFn: content.roughCutDefaults });
  const { data: scripts } = useQuery({ queryKey: contentKeys.scripts, queryFn: content.scripts });
  const [path, setPath] = useState("");
  const [scriptId, setScriptId] = useState<string>(params.get("scenariusz") ?? "");
  const [pause, setPause] = useState<number | null>(null);
  const [retakes, setRetakes] = useState(true);
  const [useAsr, setUseAsr] = useState(true);
  const create = useMutation({
    mutationFn: () =>
      content.createRoughCut({
        source_path: path,
        script_id: scriptId ? Number(scriptId) : null,
        max_pause_s: pause ?? undefined,
        remove_retakes: retakes,
        use_asr: useAsr,
      }),
  });
  useEffect(() => {
    if (create.isSuccess) setPath("");
  }, [create.isSuccess]);
  const maxPause = pause ?? defaults?.max_pause_s ?? 0.5;
  const asr = !!defaults?.asr;

  return (
    <section className="card space-y-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Scissors className="h-5 w-5" aria-hidden />
        {t("cut.new")}
      </h2>
      <div className="flex flex-wrap items-center gap-2">
        {canPickPaths() && (
          <button
            type="button"
            className="btn-secondary"
            onClick={async () => {
              const p = await pickPath("video");
              if (p) setPath(p);
            }}
          >
            <FileVideo className="h-4 w-4" aria-hidden />
            {t("cut.choose")}
          </button>
        )}
        <input
          className="input min-w-0 flex-1"
          value={path}
          placeholder={t("cut.pathPlaceholder")}
          aria-label={t("cut.path")}
          onChange={(e) => setPath(e.target.value)}
        />
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <label className="block text-sm">
          <span className="font-medium">{t("cut.script")}</span>
          <select className="input mt-1" value={scriptId} onChange={(e) => setScriptId(e.target.value)}>
            <option value="">{t("cut.noScript")}</option>
            {scripts?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
          <span className="mt-1 block text-xs muted">{t("cut.scriptHelp")}</span>
        </label>
        <label className="block text-sm">
          <span className="font-medium">{t("cut.maxPause", { s: maxPause.toFixed(2).replace(".", ",") })}</span>
          <input
            type="range"
            className="mt-3 w-full accent-accent-500"
            min={0.2}
            max={1.5}
            step={0.05}
            value={maxPause}
            onChange={(e) => setPause(Number(e.target.value))}
          />
          <span className="mt-1 block text-xs muted">
            {defaults?.from_style ? t("cut.pauseFromStyle") : t("cut.pauseDefault")}
          </span>
        </label>
      </div>
      <div className="space-y-2 text-sm">
        <label className={clsx("flex items-center gap-2", !asr && "opacity-60")}>
          <input type="checkbox" checked={asr && useAsr} disabled={!asr} onChange={(e) => setUseAsr(e.target.checked)} />
          {t("cut.useAsr")}
        </label>
        {!asr && (
          <p className="text-xs muted">
            {t("cut.asrMissing")}{" "}
            <Link className="underline" to="/ustawienia/ai">
              {t("cut.asrLink")}
            </Link>
          </p>
        )}
        <label className={clsx("flex items-center gap-2", !(asr && useAsr) && "opacity-60")}>
          <input
            type="checkbox"
            checked={asr && useAsr && retakes}
            disabled={!(asr && useAsr)}
            onChange={(e) => setRetakes(e.target.checked)}
          />
          {t("cut.retakes")}
        </label>
      </div>
      <button type="button" className="btn-primary" disabled={!path.trim() || create.isPending} onClick={() => create.mutate()}>
        {create.isPending ? <Spinner /> : <Scissors className="h-4 w-4" aria-hidden />}
        {t("cut.start")}
      </button>
      <ErrorNote error={create.error} />
    </section>
  );
}

function CutCard({ cut }: { cut: RoughCut }) {
  const qc = useQueryClient();
  const job = useActiveJob("roughcut", cut.id);
  const { data: jobs } = useJobs();
  const lastJob = jobs?.find((j) => j.type === "roughcut" && j.ref_id === cut.id);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const remove = useMutation({
    mutationFn: () => content.deleteRoughCut(cut.id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: contentKeys.roughCuts }),
  });
  const stats = cut.result.stats;
  const shots = cut.result.shots ?? [];
  const base = slugify(cut.script_title ?? cut.source_name.replace(/\.[^.]+$/, "")) || "montaz";

  const download = async (kind: "xml" | "shotlist") => {
    setError(null);
    try {
      await saveBlob(await roughCutFile(cut.id, kind), `${base}-montaz.${kind === "xml" ? "xml" : "md"}`);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <article className="card">
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="truncate font-semibold">{cut.script_title ?? cut.source_name}</h3>
          <p className="truncate text-xs muted" title={cut.source_path}>
            {cut.source_path}
          </p>
        </div>
        {cut.status === "done" && (
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary" onClick={() => void download("xml")}>
              <Download className="h-4 w-4" aria-hidden />
              {t("cut.downloadXml")}
            </button>
            <button type="button" className="btn-secondary" onClick={() => void download("shotlist")}>
              <ListChecks className="h-4 w-4" aria-hidden />
              {t("cut.downloadShots")}
            </button>
          </div>
        )}
        {!job && (
          <button type="button" className="btn-ghost px-2" title={t("cut.delete")} onClick={() => remove.mutate()}>
            <Trash2 className="h-4 w-4" aria-hidden />
          </button>
        )}
      </div>
      {job && (
        <div className="mt-3 max-w-lg">
          <ProgressBar value={job.progress} />
          <p className="mt-1 text-sm muted">{job.message}</p>
        </div>
      )}
      {cut.status === "failed" && !job && <ErrorNote error={cut.result.error ?? lastJob?.error ?? t("cut.failed")} />}
      {cut.status === "processing" && !job && lastJob?.status === "cancelled" && <p className="mt-2 text-sm muted">{t("cut.cancelled")}</p>}
      <ErrorNote error={error ?? remove.error} />
      {stats && (
        <>
          <dl className="mt-4 grid grid-cols-2 gap-3 text-sm md:grid-cols-4">
            <Stat label={t("cut.statSource")} value={clock(stats.source_s)} />
            <Stat label={t("cut.statTimeline")} value={clock(stats.timeline_s)} />
            <Stat label={t("cut.statRemoved")} value={clock(stats.removed_s)} />
            <Stat label={t("cut.statRetakes")} value={stats.asr ? String(stats.retakes) : "—"} />
          </dl>
          {!stats.asr && <p className="mt-2 text-xs muted">{t("cut.noAsrNote")}</p>}
          {shots.length > 0 && (
            <div className="mt-4">
              <button type="button" className="flex items-center gap-2 text-sm font-medium" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
                <ChevronDown className={clsx("h-4 w-4 transition-transform", open && "rotate-180")} aria-hidden />
                {t("cut.shots", { n: shots.length })}
              </button>
              {open && (
                <table className="mt-2 w-full text-sm">
                  <tbody>
                    {shots.map((s, i) => (
                      <tr key={i} className="border-t border-zinc-200 dark:border-zinc-800">
                        <td className="w-20 py-1.5 pr-3 tabular-nums muted">
                          {s.approx ? "≈" : ""}
                          {clock(s.t)}
                        </td>
                        <td className="w-24 py-1.5 pr-3">{t(`cut.kind.${s.kind}`)}</td>
                        <td className="py-1.5">{s.text}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}
        </>
      )}
    </article>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-zinc-100 px-3 py-2 dark:bg-zinc-800/60">
      <dt className="text-xs muted">{label}</dt>
      <dd className="text-lg font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

async function downloadPanel(): Promise<void> {
  const res = await fetch("/api/premiere/panel");
  if (res.ok) await saveBlob(await res.blob(), "YTCreator-Premiere.ccx");
}

function PremiereHelp() {
  return (
    <section className="card mt-6 text-sm">
      <h2 className="mb-2 text-lg font-semibold">{t("cut.helpTitle")}</h2>
      <ol className="list-decimal space-y-1 pl-5">
        <li>{t("cut.help1")}</li>
        <li>{t("cut.help2")}</li>
        <li>{t("cut.help3")}</li>
      </ol>
      <h3 className="mt-4 font-semibold">{t("cut.panelTitle")}</h3>
      <p className="mt-1 muted">{t("cut.panelNote")}</p>
      <ol className="mt-2 list-decimal space-y-1 pl-5">
        <li>{t("cut.panel1")}</li>
        <li>{t("cut.panel2")}</li>
        <li>{t("cut.panel3")}</li>
      </ol>
      <button type="button" className="btn-secondary mt-3" onClick={() => void downloadPanel()}>
        <Download className="h-4 w-4" aria-hidden />
        {t("cut.panelDownload")}
      </button>
    </section>
  );
}
