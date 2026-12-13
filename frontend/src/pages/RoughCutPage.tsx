import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  ChevronDown,
  Copy,
  Download,
  ExternalLink,
  FileVideo,
  FolderOpen,
  Images,
  ListChecks,
  RefreshCw,
  Scissors,
  Trash2,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import PageHeader from "../components/PageHeader";
import { ErrorNote, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import {
  brollImageUrl,
  content,
  roughCutFile,
  type BrollItem,
  type BrollKind,
  type RoughCut,
} from "../lib/api";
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

/** "1:23", "1:02:03" or "83" → seconds; null when it is not a time. */
function parseClock(text: string): number | null {
  const parts = text.trim().split(":");
  if (!parts.length || parts.some((p) => !/^\d+$/.test(p)) || parts.length > 3)
    return null;
  return parts.reduce((acc, p) => acc * 60 + Number(p), 0);
}

/** Rough cut: a raw recording → a Premiere timeline without silences and retakes, with markers from the script. */
export default function RoughCutPage() {
  const { data: cuts } = useQuery({
    queryKey: contentKeys.roughCuts,
    queryFn: content.roughCuts,
  });
  const hash = typeof window !== "undefined" ? window.location.hash : "";
  useEffect(() => {
    // "/montaz#ciecie-12" (from the voice-over page): show that timeline
    if (cuts && hash.startsWith("#ciecie-")) document.getElementById(hash.slice(1))?.scrollIntoView();
  }, [cuts, hash]);
  return (
    <div>
      <PageHeader title={t("cut.title")} subtitle={t("cut.description")} />
      <NewCutCard />
      <section className="mt-6 space-y-4">
        {cuts?.map((c) => (
          <CutCard key={c.id} cut={c} />
        ))}
      </section>
      <PremiereHelp />
    </div>
  );
}

function NewCutCard() {
  const [params] = useSearchParams();
  const { data: defaults } = useQuery({
    queryKey: [...contentKeys.roughCuts, "defaults"],
    queryFn: content.roughCutDefaults,
  });
  const { data: scripts } = useQuery({
    queryKey: contentKeys.scripts,
    queryFn: content.scripts,
  });
  const [path, setPath] = useState("");
  const [scriptId, setScriptId] = useState<string>(
    params.get("scenariusz") ?? "",
  );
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
          <select
            className="input mt-1"
            value={scriptId}
            onChange={(e) => setScriptId(e.target.value)}
          >
            <option value="">{t("cut.noScript")}</option>
            {scripts?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.title}
              </option>
            ))}
          </select>
          <span className="mt-1 block text-xs muted">
            {t("cut.scriptHelp")}
          </span>
        </label>
        <label className="block text-sm">
          <span className="font-medium">
            {t("cut.maxPause", { s: maxPause.toFixed(2).replace(".", ",") })}
          </span>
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
            {defaults?.from_style
              ? t("cut.pauseFromStyle")
              : t("cut.pauseDefault")}
          </span>
        </label>
      </div>
      <div className="space-y-2 text-sm">
        <label
          className={clsx("flex items-center gap-2", !asr && "opacity-60")}
        >
          <input
            type="checkbox"
            checked={asr && useAsr}
            disabled={!asr}
            onChange={(e) => setUseAsr(e.target.checked)}
          />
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
        <label
          className={clsx(
            "flex items-center gap-2",
            !(asr && useAsr) && "opacity-60",
          )}
        >
          <input
            type="checkbox"
            checked={asr && useAsr && retakes}
            disabled={!(asr && useAsr)}
            onChange={(e) => setRetakes(e.target.checked)}
          />
          {t("cut.retakes")}
        </label>
      </div>
      <button
        type="button"
        className="btn-primary"
        disabled={!path.trim() || create.isPending}
        onClick={() => create.mutate()}
      >
        {create.isPending ? (
          <Spinner />
        ) : (
          <Scissors className="h-4 w-4" aria-hidden />
        )}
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
  const lastJob = jobs?.find(
    (j) => j.type === "roughcut" && j.ref_id === cut.id,
  );
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const remove = useMutation({
    mutationFn: () => content.deleteRoughCut(cut.id),
    onSuccess: () =>
      void qc.invalidateQueries({ queryKey: contentKeys.roughCuts }),
  });
  const stats = cut.result.stats;
  const shots = cut.result.shots ?? [];
  const base =
    slugify(cut.script_title ?? cut.source_name.replace(/\.[^.]+$/, "")) ||
    "montaz";

  const download = async (kind: "xml" | "shotlist") => {
    setError(null);
    try {
      await saveBlob(
        await roughCutFile(cut.id, kind),
        `${base}-montaz.${kind === "xml" ? "xml" : "md"}`,
      );
    } catch (e) {
      setError(e);
    }
  };

  return (
    <article className="card scroll-mt-4" id={`ciecie-${cut.id}`}>
      <div className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="truncate font-semibold">
            {cut.script_title ?? cut.source_name}
          </h3>
          <p className="truncate text-xs muted" title={cut.source_path}>
            {cut.source_path}
          </p>
        </div>
        {cut.status === "done" && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="btn-primary"
              onClick={() => void download("xml")}
            >
              <Download className="h-4 w-4" aria-hidden />
              {t("cut.downloadXml")}
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void download("shotlist")}
            >
              <ListChecks className="h-4 w-4" aria-hidden />
              {t("cut.downloadShots")}
            </button>
          </div>
        )}
        {!job && (
          <button
            type="button"
            className="btn-ghost px-2"
            title={t("cut.delete")}
            onClick={() => remove.mutate()}
          >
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
      {cut.status === "failed" && !job && (
        <ErrorNote
          error={cut.result.error ?? lastJob?.error ?? t("cut.failed")}
        />
      )}
      {cut.status === "processing" &&
        !job &&
        lastJob?.status === "cancelled" && (
          <p className="mt-2 text-sm muted">{t("cut.cancelled")}</p>
        )}
      <ErrorNote error={error ?? remove.error} />
      {stats && (
        <>
          <dl className="mt-4 grid grid-cols-2 gap-3 text-sm md:grid-cols-4">
            <Stat label={t("cut.statSource")} value={clock(stats.source_s)} />
            <Stat
              label={t("cut.statTimeline")}
              value={clock(stats.timeline_s)}
            />
            <Stat label={t("cut.statRemoved")} value={clock(stats.removed_s)} />
            <Stat
              label={t("cut.statRetakes")}
              value={stats.asr ? String(stats.retakes) : "—"}
            />
          </dl>
          {!stats.asr && (
            <p className="mt-2 text-xs muted">{t("cut.noAsrNote")}</p>
          )}
          <BrollSection cut={cut} />
          {shots.length > 0 && (
            <div className="mt-4">
              <button
                type="button"
                className="flex items-center gap-2 text-sm font-medium"
                aria-expanded={open}
                onClick={() => setOpen((o) => !o)}
              >
                <ChevronDown
                  className={clsx(
                    "h-4 w-4 transition-transform",
                    open && "rotate-180",
                  )}
                  aria-hidden
                />
                {t("cut.shots", { n: shots.length })}
              </button>
              {open && (
                <table className="mt-2 w-full text-sm">
                  <tbody>
                    {shots.map((s, i) => (
                      <tr
                        key={i}
                        className="border-t border-zinc-200 dark:border-zinc-800"
                      >
                        <td className="w-20 py-1.5 pr-3 tabular-nums muted">
                          {s.approx ? "≈" : ""}
                          {clock(s.t)}
                        </td>
                        <td className="w-24 py-1.5 pr-3">
                          {t(`cut.kind.${s.kind}`)}
                        </td>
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

const BROLL_KINDS: BrollKind[] = [
  "web_page",
  "graphic",
  "screen_program",
  "photo",
  "video",
];

/** Stage 6: b-roll over the talking head, placed in the channel's rhythm; files + V2 track in the XML. */
function BrollSection({ cut }: { cut: RoughCut }) {
  const qc = useQueryClient();
  const job = useActiveJob("broll", cut.id);
  const { data: jobs } = useJobs();
  const lastJob = jobs?.find((j) => j.type === "broll" && j.ref_id === cut.id);
  const [error, setError] = useState<unknown>(null);
  const [folder, setFolder] = useState(cut.broll.folder ?? "");
  const [copied, setCopied] = useState(false);
  const refresh = () =>
    void qc.invalidateQueries({ queryKey: contentKeys.roughCuts });
  const plan = useMutation({
    mutationFn: () => content.planBroll(cut.id),
    onSuccess: refresh,
  });
  const attach = useMutation({
    mutationFn: (path: string) => content.attachBrollFiles(cut.id, path),
    onSuccess: refresh,
  });
  const items = cut.broll.items ?? [];
  const stats = cut.broll.stats;
  const base =
    slugify(cut.script_title ?? cut.source_name.replace(/\.[^.]+$/, "")) ||
    "montaz";

  if (!cut.script_id)
    return <p className="mt-4 text-sm muted">{t("broll.needsScript")}</p>;

  const chooseFolder = async () => {
    const path = await pickPath("folder");
    if (path) {
      setFolder(path);
      attach.mutate(path);
    }
  };
  const downloadTodo = async () => {
    setError(null);
    try {
      await saveBlob(
        await roughCutFile(cut.id, "broll/todo"),
        `${base}-przebitki.md`,
      );
    } catch (e) {
      setError(e);
    }
  };

  return (
    <section className="mt-5 border-t border-zinc-200 pt-4 dark:border-zinc-800">
      <div className="flex flex-wrap items-center gap-3">
        <h4 className="flex items-center gap-2 font-semibold">
          <Images className="h-4 w-4" aria-hidden /> {t("broll.title")}
        </h4>
        {stats && (
          <span className="text-sm muted">
            {t("broll.stats", { ready: stats.ready, todo: stats.todo })}
          </span>
        )}
        <div className="ml-auto flex flex-wrap gap-2">
          {!job && (
            <button
              type="button"
              className={items.length ? "btn-secondary" : "btn-primary"}
              disabled={plan.isPending}
              onClick={() => plan.mutate()}
            >
              <RefreshCw className="h-4 w-4" aria-hidden />
              {items.length ? t("broll.replan") : t("broll.plan")}
            </button>
          )}
          {stats && stats.todo > 0 && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void downloadTodo()}
            >
              <ListChecks className="h-4 w-4" aria-hidden />
              {t("broll.todoList")}
            </button>
          )}
        </div>
      </div>
      <p className="mt-1 text-sm muted">{t("broll.intro")}</p>
      {job && (
        <div className="mt-3 max-w-lg">
          <ProgressBar value={job.progress} />
          <p className="mt-1 text-sm muted">{job.message}</p>
        </div>
      )}
      {cut.broll.status === "failed" && !job && (
        <ErrorNote
          error={cut.broll.error ?? lastJob?.error ?? t("broll.failed")}
        />
      )}
      <ErrorNote error={error ?? plan.error ?? attach.error} />
      {cut.broll.rhythm && (
        <p className="mt-2 text-xs muted">
          {cut.broll.rhythm.from_style
            ? t("broll.rhythmStyle", {
                head: fmt1(cut.broll.rhythm.head_s),
                broll: fmt1(cut.broll.rhythm.broll_s),
              })
            : t("broll.rhythmDefault")}
          {stats?.approx ? " " + t("broll.approx") : ""}
        </p>
      )}
      {stats && stats.todo > 0 && (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <label className="min-w-64 flex-1 text-sm">
            <span className="mb-1 block font-medium">{t("broll.folder")}</span>
            <input
              className="input w-full"
              value={folder}
              placeholder={t("broll.folderPlaceholder")}
              onChange={(e) => setFolder(e.target.value)}
            />
          </label>
          {canPickPaths() && (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => void chooseFolder()}
            >
              <FolderOpen className="h-4 w-4" aria-hidden />{" "}
              {t("broll.chooseFolder")}
            </button>
          )}
          <button
            type="button"
            className="btn-secondary"
            disabled={!folder.trim() || attach.isPending}
            onClick={() => attach.mutate(folder.trim())}
          >
            {t("broll.attach")}
          </button>
          {attach.data && (
            <p className="w-full text-sm muted">
              {t("broll.attached", { n: attach.data.matched.length })}
            </p>
          )}
        </div>
      )}
      {cut.broll.description && (
        <div className="mt-3 rounded-lg bg-zinc-100 p-3 text-sm dark:bg-zinc-800/60">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{t("broll.description")}</span>
            <button
              type="button"
              className="btn-ghost ml-auto h-7 px-2 text-xs"
              onClick={() =>
                void navigator.clipboard
                  .writeText(cut.broll.description ?? "")
                  .then(() => setCopied(true))
              }
            >
              <Copy className="h-3.5 w-3.5" aria-hidden />{" "}
              {copied ? t("common.copied") : t("broll.copy")}
            </button>
          </div>
          <p className="mt-0.5 text-xs muted">{t("broll.descriptionHint")}</p>
          <pre className="mt-2 whitespace-pre-wrap break-all font-sans text-xs">
            {cut.broll.description}
          </pre>
        </div>
      )}
      {items.length > 0 && (
        <ul className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {items.map((it) => (
            <BrollCard
              key={it.n}
              cutId={cut.id}
              item={it}
              busy={!!job}
              onChanged={refresh}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

function fmt1(n: number): string {
  return n.toFixed(1).replace(".", ",");
}

function BrollCard({
  cutId,
  item,
  busy,
  onChanged,
}: {
  cutId: number;
  item: BrollItem;
  busy: boolean;
  onChanged: () => void;
}) {
  const [kind, setKind] = useState<BrollKind | "">("");
  const [moment, setMoment] = useState(
    item.at != null ? clock(item.at) : "",
  );
  const [mode, setMode] = useState<"clip" | "frame">(item.mode ?? "clip");
  const redo = useMutation({
    mutationFn: () => content.redoBroll(cutId, item.n, kind || undefined),
    onSuccess: onChanged,
  });
  const at = parseClock(moment);
  const retime = useMutation({
    mutationFn: () =>
      content.redoBroll(cutId, item.n, "video", {
        at: at ?? undefined,
        mode,
      }),
    onSuccess: onChanged,
  });
  const isVideo = item.kind === "video" && !!item.video;
  const remove = useMutation({
    mutationFn: () => content.deleteBroll(cutId, item.n),
    onSuccess: onChanged,
  });
  const hasImage =
    item.status === "ready" &&
    /\.(png|jpe?g|webp)$/i.test(item.preview || item.file);
  return (
    <li className="overflow-hidden rounded-lg border border-zinc-200 dark:border-zinc-800">
      <div className="relative aspect-video bg-zinc-100 dark:bg-zinc-900">
        {hasImage ? (
          <a
            href={brollImageUrl(cutId, item, "full")}
            target="_blank"
            rel="noreferrer"
          >
            <img
              src={brollImageUrl(cutId, item)}
              alt={item.caption || t(`broll.kind.${item.kind}`)}
              className="h-full w-full object-cover"
              loading="lazy"
            />
          </a>
        ) : (
          <div className="flex h-full items-center justify-center p-4 text-center text-sm muted">
            {item.status === "ready"
              ? item.file.split(/[\\/]/).pop()
              : item.note || t("broll.todo")}
          </div>
        )}
        <span className="absolute left-2 top-2 rounded bg-black/70 px-1.5 py-0.5 text-xs text-white tabular-nums">
          {item.approx ? "≈" : ""}
          {clock(item.t0)} · {fmt1(item.t1 - item.t0)} s
        </span>
        <span
          className={clsx(
            "absolute right-2 top-2 rounded px-1.5 py-0.5 text-xs",
            item.status === "ready"
              ? "bg-emerald-600 text-white"
              : "bg-amber-400 text-black",
          )}
        >
          {item.status === "ready" ? t("broll.ready") : t("broll.todo")}
        </span>
      </div>
      <div className="space-y-1.5 p-3 text-sm">
        <div className="font-medium">
          {item.n}. {t(`broll.kind.${item.kind}`)}
          {item.caption && (
            <span className="font-normal muted"> — {item.caption}</span>
          )}
        </div>
        <p className="line-clamp-2 text-xs muted" title={item.text}>
          „{item.text}”
        </p>
        {item.kind === "screen_program" && item.recording && (
          <p className="text-xs">
            {t("broll.record")}: {item.recording}{" "}
            <code className="text-[11px]">{item.file_name}</code>
          </p>
        )}
        {isVideo && (
          <p className="text-xs">
            {t(item.mode === "frame" ? "broll.videoFrame" : "broll.videoClip", {
              at: item.at != null ? clock(item.at) : "—",
            })}
            {item.video?.channel ? ` · ${item.video.channel}` : ""}
          </p>
        )}
        {item.source && (
          <a
            className="link flex items-center gap-1 truncate text-xs"
            href={item.link || item.source.url}
            target="_blank"
            rel="noreferrer"
            title={item.source.url}
          >
            <ExternalLink className="h-3 w-3 shrink-0" aria-hidden /> [
            {item.source.n}] {item.source.title}
          </a>
        )}
        {item.verify && (
          <p className="text-xs text-amber-700 dark:text-amber-400">
            {t("broll.verify")}
          </p>
        )}
        {item.status === "ready" && item.note && (
          <p className="text-xs muted">{item.note}</p>
        )}
        {isVideo && (
          <div className="flex flex-wrap items-center gap-1.5 pt-1">
            <input
              className="input h-8 w-20 py-0 text-xs tabular-nums"
              value={moment}
              placeholder="m:ss"
              aria-label={t("broll.moment")}
              title={t("broll.moment")}
              onChange={(e) => setMoment(e.target.value)}
            />
            <select
              className="input h-8 py-0 text-xs"
              value={mode}
              aria-label={t("broll.modeLabel")}
              onChange={(e) => setMode(e.target.value as "clip" | "frame")}
            >
              <option value="clip">{t("broll.mode.clip")}</option>
              <option value="frame">{t("broll.mode.frame")}</option>
            </select>
            <button
              type="button"
              className="btn-ghost h-8 px-2 text-xs"
              disabled={
                busy || retime.isPending || (moment.trim() !== "" && at == null)
              }
              onClick={() => retime.mutate()}
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden />{" "}
              {t("broll.applyMoment")}
            </button>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <select
            className="input h-8 py-0 text-xs"
            value={kind}
            aria-label={t("broll.kindLabel")}
            onChange={(e) => setKind(e.target.value as BrollKind | "")}
          >
            <option value="">{t("broll.anyKind")}</option>
            {BROLL_KINDS.map((k) => (
              <option key={k} value={k}>
                {t(`broll.kind.${k}`)}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn-ghost h-8 px-2 text-xs"
            disabled={busy || redo.isPending}
            onClick={() => redo.mutate()}
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden /> {t("broll.redo")}
          </button>
          <button
            type="button"
            className="btn-ghost h-8 px-2 text-xs"
            disabled={busy || remove.isPending}
            title={t("broll.remove")}
            onClick={() => remove.mutate()}
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden />
          </button>
        </div>
        <ErrorNote error={redo.error ?? retime.error ?? remove.error} />
      </div>
    </li>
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
      <button
        type="button"
        className="btn-secondary mt-3"
        onClick={() => void downloadPanel()}
      >
        <Download className="h-4 w-4" aria-hidden />
        {t("cut.panelDownload")}
      </button>
    </section>
  );
}
