import { useMutation, useQuery } from "@tanstack/react-query";
import { Clapperboard, Download, FileVideo, MonitorPlay, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { ErrorNote, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import { voiceApi, voiceUrls, type AvatarFootage, type Voiceover } from "../lib/api";
import { contentKeys, useActiveJob, useLastJob } from "../lib/events";
import { canPickPaths, pickPath } from "../lib/files";

/** "1:23" or "83" → seconds (0 when empty or not a time). */
export function seconds(text: string): number {
  const parts = text.trim().split(":");
  if (!text.trim() || parts.some((p) => !/^\d+(\.\d+)?$/.test(p))) return 0;
  return parts.reduce((acc, p) => acc * 60 + Number(p), 0);
}

/** 83.4 → "1:23". */
export function clock(s: number): string {
  const whole = Math.round(s);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

export type FaceInit = { youtube_id?: string | null; source_name?: string; start_s?: number; end_s?: number };

/** Where the avatar's face comes from: a talking-head shot of the creator's channel video, or a local file. */
export function useFace(init: FaceInit, enabled: boolean) {
  const [mode, setMode] = useState<"channel" | "file">(init.source_name && !init.youtube_id ? "file" : "channel");
  const [path, setPath] = useState("");
  const [videoId, setVideoId] = useState(init.youtube_id ?? "");
  const [from, setFrom] = useState(init.start_s ? clock(init.start_s) : "");
  const [to, setTo] = useState(init.end_s ? clock(init.end_s) : "");
  const { data: footage } = useQuery({ queryKey: ["avatar-footage"], queryFn: voiceApi.avatarFootage, enabled });
  const choose = (f: AvatarFootage | undefined) => {
    if (!f) return;
    setVideoId(f.youtube_id);
    setFrom(clock(f.start_s));
    setTo(clock(f.end_s));
  };
  // The best fragment is picked for the creator; they may change it or the range.
  useEffect(() => {
    if (!videoId && footage?.items.length) choose(footage.items[0]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [footage]);
  return {
    mode,
    setMode,
    path,
    setPath,
    videoId,
    from,
    setFrom,
    to,
    setTo,
    footage,
    choose,
    placeholder: (!init.youtube_id && init.source_name) || "",
    ready: mode === "channel" ? !!videoId : !!path.trim(),
    body: {
      ...(mode === "channel" ? { youtube_id: videoId } : { source_path: path }),
      start_s: seconds(from),
      end_s: seconds(to),
    },
  };
}

export type Face = ReturnType<typeof useFace>;

export function FacePicker({ face, busy, name }: { face: Face; busy: boolean; name: string }) {
  const { footage } = face;
  const selected = footage?.items.findIndex((f) => f.youtube_id === face.videoId && clock(f.start_s) === face.from) ?? -1;
  return (
    <>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={t("voice.avatar.source")}>
        <button
          type="button"
          role="radio"
          aria-checked={face.mode === "channel"}
          className={face.mode === "channel" ? "btn-primary" : "btn-secondary"}
          onClick={() => face.setMode("channel")}
        >
          <MonitorPlay className="h-4 w-4" aria-hidden />
          {t("voice.avatar.fromChannel")}
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={face.mode === "file"}
          className={face.mode === "file" ? "btn-primary" : "btn-secondary"}
          onClick={() => face.setMode("file")}
        >
          <FileVideo className="h-4 w-4" aria-hidden />
          {t("voice.avatar.fromFile")}
        </button>
      </div>
      {face.mode === "channel" ? (
        footage && !footage.items.length ? (
          <p className="muted">{footage.analyzed ? t("voice.avatar.noFootage") : t("voice.avatar.needStyle")}</p>
        ) : (
          <div className="space-y-1">
            <p className="muted">{t("voice.avatar.footageHelp")}</p>
            <ul className="space-y-1">
              {(footage?.items ?? []).map((f, i) => (
                <li key={`${f.youtube_id}-${f.start_s}`}>
                  <label className="flex cursor-pointer items-center gap-3 rounded-lg border border-zinc-200 p-2 hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-900">
                    <input type="radio" name={name} checked={selected === i} disabled={busy} onChange={() => face.choose(f)} />
                    <img
                      src={`https://i.ytimg.com/vi/${f.youtube_id}/mqdefault.jpg`}
                      alt=""
                      className="h-12 w-20 rounded object-cover"
                      referrerPolicy="no-referrer"
                    />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{f.title}</span>
                      <span className="text-xs muted">
                        {t("voice.avatar.fragment", { from: clock(f.start_s), to: clock(f.end_s), s: Math.round(f.seconds) })}
                        {i === 0 && ` · ${t("voice.avatar.best")}`}
                      </span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </div>
        )
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          {canPickPaths() && (
            <button
              type="button"
              className="btn-secondary"
              disabled={busy}
              onClick={async () => {
                const p = await pickPath("video");
                if (p) face.setPath(p);
              }}
            >
              <FileVideo className="h-4 w-4" aria-hidden />
              {t("voice.avatar.choose")}
            </button>
          )}
          <input
            className="input min-w-0 flex-1"
            value={face.path}
            placeholder={face.placeholder || t("voice.avatar.pathPlaceholder")}
            aria-label={t("voice.avatar.path")}
            onChange={(e) => face.setPath(e.target.value)}
          />
        </div>
      )}
      <div className="flex flex-wrap items-end gap-2">
        <label className="block">
          <span className="font-medium">{t("voice.avatar.from")}</span>
          <input className="input mt-1 w-24" value={face.from} placeholder="0:00" onChange={(e) => face.setFrom(e.target.value)} />
        </label>
        <label className="block">
          <span className="font-medium">{t("voice.avatar.to")}</span>
          <input className="input mt-1 w-24" value={face.to} placeholder="0:20" onChange={(e) => face.setTo(e.target.value)} />
        </label>
        <span className="pb-2 text-xs muted">{t("voice.avatar.rangeHelp")}</span>
      </div>
    </>
  );
}

/** Downloads the avatar model (MuseTalk etc.) — shared by the voice-over card and the "Voice" tab. */
export function AvatarInstall() {
  const { data: status } = useQuery({ queryKey: contentKeys.voice, queryFn: voiceApi.status });
  const installJob = useActiveJob("avatar-install");
  const lastInstall = useLastJob("avatar-install");
  const install = useMutation({ mutationFn: voiceApi.installAvatar });
  return (
    <div className="space-y-2">
      <button type="button" className="btn-primary" disabled={!!installJob || install.isPending} onClick={() => install.mutate()}>
        {installJob || install.isPending ? <Spinner /> : <Download className="h-4 w-4" aria-hidden />}
        {t("voice.avatar.install", { gb: (status?.avatar.download_gb ?? 4).toFixed(0) })}
      </button>
      <p className="text-xs muted">{t("voice.avatar.license")}</p>
      {installJob && (
        <div className="max-w-md">
          <ProgressBar value={installJob.progress} />
          <p className="mt-1 muted">{installJob.message}</p>
        </div>
      )}
      <ErrorNote error={install.error} />
      {!installJob && lastInstall?.status === "failed" && <ErrorNote error={lastInstall.error} />}
    </div>
  );
}

/** Stage 7c (experiment): the creator's face from their own footage, lips moved to the voice-over. */
export default function AvatarSection({ vo }: { vo: Voiceover }) {
  const { data: status } = useQuery({ queryKey: contentKeys.voice, queryFn: voiceApi.status });
  const job = useActiveJob("avatar", vo.id);
  const last = useLastJob("avatar");
  const [open, setOpen] = useState(false);
  const installed = !!status?.avatar.installed;
  const face = useFace(vo.avatar, open && installed);
  const run = useMutation({ mutationFn: (preview: boolean) => voiceApi.avatar(vo.id, { ...face.body, preview }) });
  const a = vo.avatar;
  const busy = !!job || run.isPending;
  return (
    <div className="mt-3 border-t border-zinc-200 pt-3 dark:border-zinc-800">
      <button type="button" className="btn-ghost text-sm" onClick={() => setOpen(!open)}>
        <Clapperboard className="h-4 w-4" aria-hidden />
        {a.status === "done" ? t("voice.avatar.ready") : t("voice.avatar.title")}
        <span className="rounded bg-amber-100 px-1.5 text-xs text-amber-800 dark:bg-amber-900 dark:text-amber-200">
          {t("voice.avatar.beta")}
        </span>
      </button>
      {open && (
        <div className="mt-2 space-y-3 text-sm">
          <p className="muted">{t("voice.avatar.help")}</p>
          {!installed ? (
            <AvatarInstall />
          ) : (
            <>
              <FacePicker face={face} busy={busy} name={`footage-${vo.id}`} />
              <div className="flex flex-wrap gap-2">
                <button type="button" className="btn-secondary" disabled={busy || !face.ready} onClick={() => run.mutate(true)}>
                  {busy ? <Spinner /> : <Play className="h-4 w-4" aria-hidden />}
                  {t("voice.avatar.preview")}
                </button>
                <button type="button" className="btn-primary" disabled={busy || !face.ready} onClick={() => run.mutate(false)}>
                  <Clapperboard className="h-4 w-4" aria-hidden />
                  {t("voice.avatar.all")}
                </button>
              </div>
            </>
          )}
          {job && (
            <div className="max-w-md">
              <ProgressBar value={job.progress} />
              <p className="mt-1 muted">{job.message}</p>
            </div>
          )}
          {(a.status === "preview" || a.status === "done") && !job && (
            <video
              controls
              preload="metadata"
              className="max-h-72 rounded-lg"
              src={voiceUrls.avatarPreview(vo.id, `${a.status}-${last?.id ?? 0}`)}
            />
          )}
          {(a.status === "preview" || a.status === "done") && !job && a.youtube_id && a.end_s ? (
            <p className="text-xs muted">{t("voice.avatar.used", { from: clock(a.start_s ?? 0), to: clock(a.end_s) })}</p>
          ) : null}
          {a.status === "done" && <p className="text-emerald-600">{t("voice.avatar.onTimeline")}</p>}
          {a.status === "failed" && a.error && !job && <ErrorNote error={a.error} />}
          <ErrorNote error={run.error} />
          <p className="text-xs muted">{t("voice.avatar.label")}</p>
        </div>
      )}
    </div>
  );
}
