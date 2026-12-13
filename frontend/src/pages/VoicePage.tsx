import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  Download,
  FileAudio,
  Mic,
  Play,
  RefreshCw,
  Scissors,
  ShieldCheck,
  Square,
  Trash2,
  UserRound,
  MonitorPlay,
  Volume2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { ErrorNote, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import {
  content,
  voiceApi,
  voiceUrls,
  type RecordingBody,
  type VoiceStatus,
  type Voiceover,
} from "../lib/api";
import { contentKeys, useActiveJob, useLastJob, useProfile } from "../lib/events";
import { blobToBase64, canPickPaths, pickPath, saveBlob } from "../lib/files";
import { slugify } from "../lib/format";
import { openMicrophone, useLevel, useMicrophones, type Microphone } from "../lib/microphones";
import AvatarSection from "./AvatarSection";

function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Stage 7: the script read in the creator's own (cloned) voice — consent first, then voice-over and timeline. */
export default function VoicePage() {
  const id = Number(useParams().id);
  const { data } = useQuery({ queryKey: contentKeys.script(id), queryFn: () => content.script(id) });
  const { data: status } = useQuery({ queryKey: contentKeys.voice, queryFn: voiceApi.status });
  if (!data || !status) return <Spinner />;
  const script = data.script;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <Link to={`/scenariusze/${id}`} className="btn-ghost px-2">
          <ArrowLeft className="h-4 w-4" aria-hidden />
          {t("voice.backToScript")}
        </Link>
        <h1 className="min-w-0 flex-1 truncate text-xl font-semibold">{script.title}</h1>
      </div>
      <p className="text-sm muted">{t("voice.intro")}</p>
      {!status.addon.installed ? (
        <AddonCard status={status} />
      ) : (
        <>
          <VoiceCard status={status} />
          {status.voice.ready && <ReadCard scriptId={id} title={script.title} status={status} />}
        </>
      )}
    </div>
  );
}

// ---------------- add-on ----------------

export function AddonCard({ status, compact }: { status: VoiceStatus; compact?: boolean }) {
  const qc = useQueryClient();
  const job = useActiveJob("voice-install");
  const last = useLastJob("voice-install");
  const install = useMutation({ mutationFn: voiceApi.install });
  const [confirmRemove, setConfirmRemove] = useState(false);
  const remove = useMutation({
    mutationFn: voiceApi.removeAddon,
    onSuccess: () => void qc.invalidateQueries({ queryKey: contentKeys.voice }),
  });
  const a = status.addon;
  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Mic className="h-5 w-5" aria-hidden />
        {t("voice.addon.title")}
      </h2>
      <p className="mt-1 text-sm muted">{t("voice.addon.help")}</p>
      {!a.supported ? (
        <p className="mt-3 text-sm text-amber-700 dark:text-amber-300">{t("voice.addon.unsupported")}</p>
      ) : a.installed ? (
        <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
          <span className="flex items-center gap-1 text-emerald-600">
            <CheckCircle2 className="h-4 w-4" aria-hidden />
            {t("voice.addon.ready", { gb: a.size_gb.toFixed(1) })}
          </span>
          {a.cuda === false && <span className="text-amber-700 dark:text-amber-300">{t("voice.addon.cpu")}</span>}
          {compact &&
            (confirmRemove ? (
              <span className="flex flex-wrap items-center gap-2">
                {t("voice.addon.removeConfirm")}
                <button type="button" className="btn-secondary" onClick={() => remove.mutate()}>
                  {t("voice.addon.removeYes")}
                </button>
                <button type="button" className="btn-ghost" onClick={() => setConfirmRemove(false)}>
                  {t("common.cancel")}
                </button>
              </span>
            ) : (
              <button type="button" className="btn-ghost" onClick={() => setConfirmRemove(true)}>
                <Trash2 className="h-4 w-4" aria-hidden />
                {t("voice.addon.remove")}
              </button>
            ))}
        </div>
      ) : (
        <div className="mt-4 space-y-2">
          <button
            type="button"
            className="btn-primary"
            disabled={!!job || install.isPending}
            onClick={() => install.mutate()}
          >
            {job || install.isPending ? <Spinner /> : <Download className="h-4 w-4" aria-hidden />}
            {t("voice.addon.install", { gb: a.download_gb.toFixed(1) })}
          </button>
          <p className="text-xs muted">{t("voice.addon.license")}</p>
        </div>
      )}
      {job && (
        <div className="mt-3 max-w-md">
          <ProgressBar value={job.progress} />
          <p className="mt-1 text-sm muted">{job.message}</p>
        </div>
      )}
      <ErrorNote error={install.error ?? remove.error} />
      {!job && last?.status === "failed" && <ErrorNote error={last.error} />}
      <p className="mt-3 text-xs muted">{t("voice.addon.privacy")}</p>
    </section>
  );
}

// ---------------- microphone ----------------

function useRecorder(deviceId: string) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const rec = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | undefined>(undefined);

  useEffect(() => () => clearInterval(timer.current), []);

  const start = async () => {
    setError(null);
    setNote(null);
    setBlob(null);
    try {
      const { stream: s, fallback } = await openMicrophone(deviceId);
      if (fallback) setNote(t("voice.mic.fallback"));
      const r = new MediaRecorder(s);
      const parts: Blob[] = [];
      r.ondataavailable = (e) => e.data.size && parts.push(e.data);
      r.onstop = () => {
        s.getTracks().forEach((tr) => tr.stop());
        setStream(null);
        setBlob(new Blob(parts, { type: r.mimeType || "audio/webm" }));
      };
      r.start();
      rec.current = r;
      setStream(s);
      setSeconds(0);
      setRecording(true);
      const t0 = Date.now();
      timer.current = setInterval(() => setSeconds((Date.now() - t0) / 1000), 250);
    } catch {
      setError(t("voice.mic.denied"));
    }
  };
  const stop = () => {
    clearInterval(timer.current);
    rec.current?.stop();
    setRecording(false);
  };
  return { recording, seconds, blob, error, note, stream, start, stop, clear: () => setBlob(null) };
}

/** A bar showing how loud the microphone hears the creator (too quiet / good / too loud). */
function LevelMeter({ stream }: { stream: MediaStream | null }) {
  const level = useLevel(stream);
  const pct = Math.min(100, Math.round(Math.sqrt(level) * 100));
  const colour = level > 0.95 ? "bg-red-500" : level > 0.08 ? "bg-emerald-500" : "bg-zinc-400";
  return (
    <div className="flex items-center gap-2 text-xs muted" aria-label={t("voice.mic.level")}>
      <div className="h-2 w-48 overflow-hidden rounded bg-zinc-200 dark:bg-zinc-800">
        <div className={`h-full ${colour} transition-[width] duration-75`} style={{ width: `${pct}%` }} />
      </div>
      {level > 0.95 ? t("voice.mic.tooLoud") : level > 0.08 ? t("voice.mic.good") : t("voice.mic.quiet")}
    </div>
  );
}

/** Which microphone records (webcam, headset, studio mic…), with a level test before recording. */
function MicPicker({
  mics,
  selected,
  onChoose,
  onOpen,
  disabled,
}: {
  mics: Microphone[];
  selected: string;
  onChoose: (id: string) => void;
  onOpen: () => void;
  disabled: boolean;
}) {
  const [test, setTest] = useState<MediaStream | null>(null);
  const [error, setError] = useState<string | null>(null);
  const stopTest = () => {
    test?.getTracks().forEach((tr) => tr.stop());
    setTest(null);
  };
  useEffect(() => () => test?.getTracks().forEach((tr) => tr.stop()), [test]);
  useEffect(() => {
    if (disabled) stopTest();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [disabled]);
  const startTest = async (id: string) => {
    setError(null);
    try {
      setTest((await openMicrophone(id)).stream);
      onOpen();
    } catch {
      setError(t("voice.mic.denied"));
    }
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm">
          <span className="font-medium">{t("voice.mic.device")}</span>
          <select
            className="input w-auto max-w-sm py-1"
            value={selected}
            disabled={disabled}
            onFocus={onOpen}
            onChange={(e) => {
              onChoose(e.target.value);
              if (test) {
                stopTest();
                void startTest(e.target.value);
              }
            }}
          >
            <option value="">{t("voice.mic.default")}</option>
            {selected && !mics.some((m) => m.id === selected) && <option value={selected}>{t("voice.mic.remembered")}</option>}
            {mics.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="btn-ghost text-sm"
          disabled={disabled}
          onClick={() => (test ? stopTest() : void startTest(selected))}
        >
          <Volume2 className="h-4 w-4" aria-hidden />
          {test ? t("voice.mic.testStop") : t("voice.mic.test")}
        </button>
      </div>
      {test && <LevelMeter stream={test} />}
      {error && <p className="text-sm text-red-600">{error}</p>}
    </div>
  );
}

async function blobBody(blob: Blob): Promise<RecordingBody> {
  const ext = blob.type.includes("ogg") ? ".ogg" : blob.type.includes("mp4") ? ".m4a" : ".webm";
  return { filename: `nagranie${ext}`, content_b64: await blobToBase64(blob) };
}

/** A recording from the microphone or a file (desktop: a native dialog; browser: a file input). */
function RecordingInput({
  busy,
  onSubmit,
  submitLabel,
  minSeconds,
}: {
  busy: boolean;
  onSubmit: (body: RecordingBody) => void;
  submitLabel: string;
  minSeconds: number;
}) {
  const { mics, selected, choose, refresh } = useMicrophones();
  const mic = useRecorder(selected);
  const fileInput = useRef<HTMLInputElement>(null);
  const url = mic.blob ? URL.createObjectURL(mic.blob) : null;
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url]);
  return (
    <div className="space-y-3">
      <MicPicker
        mics={mics}
        selected={selected}
        onChoose={choose}
        onOpen={() => void refresh(mics.some((m) => m.label.startsWith("Mikrofon ")) || !mics.length)}
        disabled={busy || mic.recording}
      />
      <div className="flex flex-wrap items-center gap-2">
        {mic.recording ? (
          <button type="button" className="btn-primary bg-red-600 hover:bg-red-700" onClick={mic.stop}>
            <Square className="h-4 w-4" aria-hidden />
            {t("voice.mic.stop", { s: clock(mic.seconds) })}
          </button>
        ) : (
          <button type="button" className="btn-primary" disabled={busy} onClick={() => void mic.start()}>
            <Mic className="h-4 w-4" aria-hidden />
            {mic.blob ? t("voice.mic.again") : t("voice.mic.start")}
          </button>
        )}
        <button
          type="button"
          className="btn-secondary"
          disabled={busy || mic.recording}
          onClick={async () => {
            if (canPickPaths()) {
              const p = await pickPath("audio");
              if (p) onSubmit({ path: p });
            } else fileInput.current?.click();
          }}
        >
          <FileAudio className="h-4 w-4" aria-hidden />
          {t("voice.mic.file")}
        </button>
        <input
          ref={fileInput}
          type="file"
          accept="audio/*,video/*"
          className="hidden"
          onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) onSubmit({ filename: f.name, content_b64: await blobToBase64(f) });
          }}
        />
      </div>
      {mic.recording && <LevelMeter stream={mic.stream} />}
      {mic.note && <p className="text-sm text-amber-700 dark:text-amber-300">{mic.note}</p>}
      {mic.error && <p className="text-sm text-red-600">{mic.error}</p>}
      {mic.blob && url && !mic.recording && (
        <div className="flex flex-wrap items-center gap-3">
          <audio controls src={url} className="h-9" />
          <button
            type="button"
            className="btn-primary"
            disabled={busy || mic.seconds < minSeconds}
            onClick={async () => onSubmit(await blobBody(mic.blob as Blob))}
          >
            <CheckCircle2 className="h-4 w-4" aria-hidden />
            {submitLabel}
          </button>
          {mic.seconds < minSeconds && <span className="text-sm muted">{t("voice.mic.tooShort", { s: minSeconds })}</span>}
        </div>
      )}
    </div>
  );
}

// ---------------- the creator's voice ----------------

export function VoiceCard({ status }: { status: VoiceStatus }) {
  const qc = useQueryClient();
  const job = useActiveJob("voice");
  const last = useLastJob("voice");
  const refresh = () => void qc.invalidateQueries({ queryKey: contentKeys.voice });
  const phrase = useMutation({ mutationFn: voiceApi.phrase, onSuccess: refresh });
  const consent = useMutation({ mutationFn: voiceApi.consent });
  const forget = useMutation({ mutationFn: voiceApi.forget, onSuccess: refresh });
  const [confirmForget, setConfirmForget] = useState(false);
  const v = status.voice;
  const busy = !!job || status.busy;
  const failed = !job && last?.status === "failed" ? last.error : null;

  return (
    <section className="card space-y-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <ShieldCheck className="h-5 w-5" aria-hidden />
        {t("voice.consent.title")}
      </h2>
      {!v.consent ? (
        <>
          <p className="text-sm muted">{t("voice.consent.help")}</p>
          {v.pending ? (
            <>
              <blockquote className="rounded-lg border border-zinc-200 bg-zinc-50 p-4 text-lg leading-relaxed dark:border-zinc-800 dark:bg-zinc-900">
                {v.pending.text}
              </blockquote>
              <RecordingInput
                busy={busy}
                minSeconds={8}
                submitLabel={t("voice.consent.check")}
                onSubmit={(body) => consent.mutate(body)}
              />
              <button type="button" className="btn-ghost text-sm" disabled={busy} onClick={() => phrase.mutate()}>
                <RefreshCw className="h-4 w-4" aria-hidden />
                {t("voice.consent.newPhrase")}
              </button>
            </>
          ) : (
            <button type="button" className="btn-primary" disabled={busy || phrase.isPending} onClick={() => phrase.mutate()}>
              <ShieldCheck className="h-4 w-4" aria-hidden />
              {t("voice.consent.start")}
            </button>
          )}
        </>
      ) : (
        <>
          <p className="flex items-center gap-2 text-sm text-emerald-600">
            <CheckCircle2 className="h-4 w-4" aria-hidden />
            {t("voice.consent.done", { date: new Date(v.consent.verified_at * 1000).toLocaleDateString() })}
          </p>
          <ReferenceSection status={status} busy={busy} />
          <SettingsSection status={status} />
          <div className="border-t border-zinc-200 pt-3 dark:border-zinc-800">
            {confirmForget ? (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span>{t("voice.forget.confirm")}</span>
                <button type="button" className="btn-secondary" disabled={busy} onClick={() => forget.mutate()}>
                  {t("voice.forget.yes")}
                </button>
                <button type="button" className="btn-ghost" onClick={() => setConfirmForget(false)}>
                  {t("common.cancel")}
                </button>
              </div>
            ) : (
              <button type="button" className="btn-ghost text-sm" onClick={() => setConfirmForget(true)}>
                <Trash2 className="h-4 w-4" aria-hidden />
                {t("voice.forget.button")}
              </button>
            )}
          </div>
        </>
      )}
      {job && job.type === "voice" && job.ref_id !== 0 && (
        <div className="max-w-md">
          <ProgressBar value={job.progress} />
          <p className="mt-1 text-sm muted">{job.message}</p>
        </div>
      )}
      <ErrorNote error={phrase.error ?? consent.error ?? forget.error} />
      {failed && <ErrorNote error={failed} />}
    </section>
  );
}

function ReferenceSection({ status, busy }: { status: VoiceStatus; busy: boolean }) {
  const { data: profile } = useProfile();
  const ref = status.voice.reference;
  const [open, setOpen] = useState(false);
  const [videoId, setVideoId] = useState("");
  const [start, setStart] = useState(60);
  const fromFile = useMutation({ mutationFn: voiceApi.reference });
  const fromVideo = useMutation({ mutationFn: () => voiceApi.referenceFromVideo(Number(videoId), start) });
  const source = ref?.source?.startsWith("youtube:")
    ? t("voice.reference.fromVideo")
    : ref?.source === "consent"
      ? t("voice.reference.fromConsent")
      : t("voice.reference.fromFile");
  return (
    <div className="space-y-3">
      <h3 className="font-medium">{t("voice.reference.title")}</h3>
      {ref && (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <audio controls src={voiceUrls.reference(`${ref.source}-${ref.similarity}-${ref.seconds}`)} className="h-9" />
          <span className="muted">
            {source} · {t("voice.reference.length", { s: Math.round(ref.seconds) })}
            {ref.source !== "consent" && ` · ${t("voice.reference.match", { p: Math.round(ref.similarity * 100) })}`}
          </span>
        </div>
      )}
      <button type="button" className="btn-ghost text-sm" onClick={() => setOpen(!open)}>
        <ChevronDown className={clsx("h-4 w-4 transition", open && "rotate-180")} aria-hidden />
        {t("voice.reference.change")}
      </button>
      {open && (
        <div className="space-y-4 rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
          <p className="text-sm muted">{t("voice.reference.help")}</p>
          <RecordingInput
            busy={busy}
            minSeconds={10}
            submitLabel={t("voice.reference.use")}
            onSubmit={(body) => fromFile.mutate(body)}
          />
          {!!profile?.videos.length && (
            <div className="flex flex-wrap items-end gap-2">
              <label className="block text-sm">
                <span className="font-medium">{t("voice.reference.video")}</span>
                <select className="input mt-1 max-w-sm" value={videoId} onChange={(e) => setVideoId(e.target.value)}>
                  <option value="">{t("voice.reference.pickVideo")}</option>
                  {profile.videos.map((vid) => (
                    <option key={vid.id} value={vid.id}>
                      {vid.title}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block text-sm">
                <span className="font-medium">{t("voice.reference.from")}</span>
                <input
                  type="number"
                  min={0}
                  className="input mt-1 w-24"
                  value={start}
                  onChange={(e) => setStart(Math.max(0, Number(e.target.value) || 0))}
                />
              </label>
              <button
                type="button"
                className="btn-secondary"
                disabled={busy || !videoId}
                onClick={() => fromVideo.mutate()}
              >
                <MonitorPlay className="h-4 w-4" aria-hidden />
                {t("voice.reference.useVideo")}
              </button>
            </div>
          )}
          <ErrorNote error={fromFile.error ?? fromVideo.error} />
        </div>
      )}
    </div>
  );
}

function lexiconText(lex: Record<string, string>): string {
  return Object.entries(lex)
    .map(([k, v]) => `${k} = ${v}`)
    .join("\n");
}

function parseLexicon(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const line of text.split("\n")) {
    const i = line.indexOf("=");
    if (i > 0 && line.slice(i + 1).trim()) out[line.slice(0, i).trim()] = line.slice(i + 1).trim();
  }
  return out;
}

function SettingsSection({ status }: { status: VoiceStatus }) {
  const qc = useQueryClient();
  const { data: defaults } = useQuery({ queryKey: [...contentKeys.voice, "lexicon"], queryFn: voiceApi.defaultLexicon });
  const s = status.voice.settings;
  const [open, setOpen] = useState(false);
  const [exaggeration, setExaggeration] = useState(s.exaggeration ?? 0.5);
  const [cfg, setCfg] = useState(s.cfg_weight ?? 0.5);
  const [lexicon, setLexicon] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () =>
      voiceApi.saveSettings({
        exaggeration,
        cfg_weight: cfg,
        temperature: s.temperature ?? 0.8,
        lexicon: lexicon === null ? undefined : parseLexicon(lexicon),
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: contentKeys.voice }),
  });
  const lexValue = lexicon ?? lexiconText(status.voice.lexicon ?? defaults ?? {});
  return (
    <div>
      <button type="button" className="btn-ghost text-sm" onClick={() => setOpen(!open)}>
        <ChevronDown className={clsx("h-4 w-4 transition", open && "rotate-180")} aria-hidden />
        {t("voice.settings.title")}
      </button>
      {open && (
        <div className="mt-2 grid gap-4 rounded-lg border border-zinc-200 p-3 md:grid-cols-2 dark:border-zinc-800">
          <label className="block text-sm">
            <span className="font-medium">{t("voice.settings.expression", { v: exaggeration.toFixed(2) })}</span>
            <input
              type="range"
              min={0.25}
              max={1.2}
              step={0.05}
              value={exaggeration}
              onChange={(e) => setExaggeration(Number(e.target.value))}
              className="mt-2 w-full"
            />
            <span className="text-xs muted">{t("voice.settings.expressionHelp")}</span>
          </label>
          <label className="block text-sm">
            <span className="font-medium">{t("voice.settings.pace", { v: cfg.toFixed(2) })}</span>
            <input
              type="range"
              min={0.1}
              max={0.9}
              step={0.05}
              value={cfg}
              onChange={(e) => setCfg(Number(e.target.value))}
              className="mt-2 w-full"
            />
            <span className="text-xs muted">{t("voice.settings.paceHelp")}</span>
          </label>
          <label className="block text-sm md:col-span-2">
            <span className="font-medium">{t("voice.settings.lexicon")}</span>
            <textarea
              className="input mt-1 h-32 font-mono text-xs"
              value={lexValue}
              onChange={(e) => setLexicon(e.target.value)}
            />
            <span className="text-xs muted">{t("voice.settings.lexiconHelp")}</span>
          </label>
          <div className="md:col-span-2">
            <button type="button" className="btn-secondary" disabled={save.isPending} onClick={() => save.mutate()}>
              {t("voice.settings.save")}
            </button>
            {save.isSuccess && <span className="ml-2 text-sm text-emerald-600">{t("voice.settings.saved")}</span>}
            <ErrorNote error={save.error} />
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------- reading the script ----------------

function ReadCard({ scriptId, title, status }: { scriptId: number; title: string; status: VoiceStatus }) {
  const qc = useQueryClient();
  const { data: plan } = useQuery({
    queryKey: [...contentKeys.voice, "speech", scriptId],
    queryFn: () => voiceApi.speech(scriptId),
  });
  const { data: list } = useQuery({
    queryKey: contentKeys.voiceovers(scriptId),
    queryFn: () => voiceApi.voiceovers(scriptId),
  });
  const job = useActiveJob("voice");
  const last = useLastJob("voice");
  const preview = useMutation({ mutationFn: () => voiceApi.preview(scriptId) });
  const create = useMutation({
    mutationFn: () => voiceApi.create(scriptId),
    onSuccess: () => void qc.invalidateQueries({ queryKey: contentKeys.voiceovers(scriptId) }),
  });
  const [showText, setShowText] = useState(false);
  const busy = !!job;
  const previewVersion = last?.status === "done" ? last.id : "x"; // a new preview → reload the player

  return (
    <section className="card space-y-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Play className="h-5 w-5" aria-hidden />
        {t("voice.read.title")}
      </h2>
      {plan && (
        <>
          {plan.outline && (
            <p className="flex items-start gap-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-950 dark:text-amber-200">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              {t("voice.read.outline")}
            </p>
          )}
          <p className="text-sm muted">
            {t("voice.read.estimate", { min: clock(plan.estimated_s), n: plan.chunks.length, pause: plan.pause_s.toFixed(2) })}
          </p>
          <button type="button" className="btn-ghost text-sm" onClick={() => setShowText(!showText)}>
            <ChevronDown className={clsx("h-4 w-4 transition", showText && "rotate-180")} aria-hidden />
            {t("voice.read.showText")}
          </button>
          {showText && (
            <ol className="max-h-80 space-y-2 overflow-auto rounded-lg border border-zinc-200 p-3 text-sm dark:border-zinc-800">
              {plan.chunks.map((c) => (
                <li key={c.n}>
                  <span className="mr-2 text-xs muted">{c.n}.</span>
                  {c.spoken}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn-secondary" disabled={busy || preview.isPending} onClick={() => preview.mutate()}>
          <Play className="h-4 w-4" aria-hidden />
          {t("voice.read.preview")}
        </button>
        <button type="button" className="btn-primary" disabled={busy || create.isPending || !plan?.chunks.length} onClick={() => create.mutate()}>
          <Mic className="h-4 w-4" aria-hidden />
          {t("voice.read.all")}
        </button>
      </div>
      {status.preview && <audio controls src={voiceUrls.preview(previewVersion)} className="h-9" />}
      {job && (
        <div className="max-w-md">
          <ProgressBar value={job.progress} />
          <p className="mt-1 text-sm muted">{job.message}</p>
        </div>
      )}
      <ErrorNote error={preview.error ?? create.error} />
      <div className="space-y-3">
        {list?.map((vo) => (
          <VoiceoverRow key={vo.id} vo={vo} title={title} />
        ))}
      </div>
      <p className="flex items-start gap-2 text-xs muted">
        <UserRound className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
        {t("voice.read.disclosure")}
      </p>
    </section>
  );
}

function VoiceoverRow({ vo, title }: { vo: Voiceover; title: string }) {
  const qc = useQueryClient();
  const remove = useMutation({
    mutationFn: () => voiceApi.remove(vo.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: contentKeys.voiceovers(vo.script_id) });
      void qc.invalidateQueries({ queryKey: contentKeys.roughCuts });
    },
  });
  const [confirm, setConfirm] = useState(false);
  const download = async (kind: "audio" | "srt") => {
    const res = await fetch(kind === "audio" ? voiceUrls.audio(vo.id) : voiceUrls.srt(vo.id));
    if (res.ok) await saveBlob(await res.blob(), `${slugify(title)}-lektor.${kind === "audio" ? "wav" : "srt"}`);
  };
  return (
    <div className="rounded-lg border border-zinc-200 p-3 dark:border-zinc-800">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span className="font-medium">
          {t("voice.row.title", { date: new Date(vo.created_at).toLocaleString() })}
        </span>
        {vo.status === "processing" && <Spinner />}
        {vo.status === "failed" && <span className="text-red-600">{vo.error || t("voice.row.failed")}</span>}
        {vo.status === "done" && vo.result.duration !== undefined && <span className="muted">{clock(vo.result.duration)}</span>}
        <span className="flex-1" />
        {confirm ? (
          <span className="flex items-center gap-2">
            {vo.rough_cut_id ? t("voice.row.removeWithCut") : t("voice.row.remove")}
            <button type="button" className="btn-secondary" onClick={() => remove.mutate()}>
              {t("common.delete")}
            </button>
            <button type="button" className="btn-ghost" onClick={() => setConfirm(false)}>
              {t("common.cancel")}
            </button>
          </span>
        ) : (
          <button type="button" className="btn-ghost px-2" aria-label={t("common.delete")} onClick={() => setConfirm(true)}>
            <Trash2 className="h-4 w-4" aria-hidden />
          </button>
        )}
      </div>
      {vo.status === "done" && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <audio controls preload="none" src={voiceUrls.audio(vo.id)} className="h-9" />
          <button type="button" className="btn-secondary" onClick={() => void download("audio")}>
            <Download className="h-4 w-4" aria-hidden />
            WAV
          </button>
          <button type="button" className="btn-secondary" onClick={() => void download("srt")}>
            <Download className="h-4 w-4" aria-hidden />
            {t("voice.row.srt")}
          </button>
          {vo.rough_cut_id && (
            <Link to={`/montaz#ciecie-${vo.rough_cut_id}`} className="btn-primary">
              <Scissors className="h-4 w-4" aria-hidden />
              {t("voice.row.timeline")}
            </Link>
          )}
        </div>
      )}
      {vo.status === "done" && <AvatarSection vo={vo} />}
      <ErrorNote error={remove.error} />
    </div>
  );
}
