import { useMutation, useQuery } from "@tanstack/react-query";
import { Clapperboard, Mic, Play } from "lucide-react";
import { useState } from "react";
import PageHeader from "../components/PageHeader";
import { ErrorNote, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import { voiceApi, voiceUrls, type VoiceStatus } from "../lib/api";
import { contentKeys, useActiveJob, useLastJob } from "../lib/events";
import { AvatarInstall, clock, FacePicker, useFace } from "./AvatarSection";
import { AddonCard, VoiceCard } from "./VoicePage";

const MAX_CHARS = 1500;

/** "Voice and avatar": consent, sample and a playground — any typed text in the creator's voice and face. */
export default function VoiceStudioPage() {
  const { data: status } = useQuery({ queryKey: contentKeys.voice, queryFn: voiceApi.status });
  return (
    <div className="space-y-6">
      <PageHeader title={t("studio.title")} subtitle={t("studio.description")} />
      {!status ? (
        <Spinner />
      ) : !status.addon.installed ? (
        <AddonCard status={status} />
      ) : (
        <>
          <VoiceCard status={status} />
          {status.voice.ready ? <TryCard status={status} /> : <p className="text-sm muted">{t("studio.needVoice")}</p>}
        </>
      )}
    </div>
  );
}

function TryCard({ status }: { status: VoiceStatus }) {
  const last = status.voice.try;
  const job = useActiveJob("voice", 0);
  const lastJob = useLastJob("voice");
  const [text, setText] = useState(last?.text ?? t("studio.sample"));
  const [withFace, setWithFace] = useState(!!last?.video);
  const installed = status.avatar.installed;
  const face = useFace(last ?? {}, withFace && installed);
  const run = useMutation({
    mutationFn: () => voiceApi.tryText({ text, avatar: withFace, ...(withFace ? face.body : {}) }),
  });
  const busy = !!job || run.isPending || status.busy;
  const failed = !job && lastJob?.ref_id === 0 && lastJob.status === "failed" ? lastJob.error : null;
  const version = lastJob?.ref_id === 0 ? lastJob.id : 0;
  const tooLong = text.length > MAX_CHARS;

  return (
    <section className="card space-y-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Play className="h-5 w-5" aria-hidden />
        {t("studio.tryTitle")}
      </h2>
      <p className="text-sm muted">{t("studio.tryHelp")}</p>
      <label className="block">
        <span className="sr-only">{t("studio.text")}</span>
        <textarea
          className="input min-h-32 text-base leading-relaxed"
          value={text}
          disabled={busy}
          onChange={(e) => setText(e.target.value)}
        />
        <span className={`mt-1 block text-xs ${tooLong ? "text-red-600" : "muted"}`}>
          {t("studio.chars", { n: text.length, max: MAX_CHARS })}
        </span>
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={withFace} disabled={busy} onChange={(e) => setWithFace(e.target.checked)} />
        <Clapperboard className="h-4 w-4" aria-hidden />
        {t("studio.withAvatar")}
        <span className="rounded bg-amber-100 px-1.5 text-xs text-amber-800 dark:bg-amber-900 dark:text-amber-200">
          {t("voice.avatar.beta")}
        </span>
      </label>
      {withFace && (
        <div className="space-y-3 rounded-lg border border-zinc-200 p-3 text-sm dark:border-zinc-800">
          {installed ? <FacePicker face={face} busy={busy} name="footage-try" /> : <AvatarInstall />}
        </div>
      )}
      <button
        type="button"
        className="btn-primary"
        disabled={busy || !text.trim() || tooLong || (withFace && (!installed || !face.ready))}
        onClick={() => run.mutate()}
      >
        {busy ? <Spinner /> : withFace ? <Clapperboard className="h-4 w-4" aria-hidden /> : <Mic className="h-4 w-4" aria-hidden />}
        {withFace ? t("studio.makeVideo") : t("studio.read")}
      </button>
      {withFace && <p className="text-xs muted">{t("studio.time")}</p>}
      {job && (
        <div className="max-w-md">
          <ProgressBar value={job.progress} />
          <p className="mt-1 text-sm muted">{job.message}</p>
        </div>
      )}
      <ErrorNote error={run.error} />
      {failed && <ErrorNote error={failed} />}
      {last && !job && (
        <div className="space-y-2 border-t border-zinc-200 pt-4 dark:border-zinc-800">
          <h3 className="font-medium">{t("studio.result", { s: last.duration.toFixed(1) })}</h3>
          {last.video ? (
            <video controls preload="metadata" className="max-h-96 rounded-lg" src={voiceUrls.tryVideo(version)} />
          ) : (
            <audio controls preload="metadata" className="w-full max-w-xl" src={voiceUrls.tryAudio(version)} />
          )}
          {last.video && last.youtube_id && last.end_s ? (
            <p className="text-xs muted">{t("voice.avatar.used", { from: clock(last.start_s ?? 0), to: clock(last.end_s) })}</p>
          ) : null}
          <p className="text-xs muted">{t("voice.avatar.label")}</p>
        </div>
      )}
    </section>
  );
}
