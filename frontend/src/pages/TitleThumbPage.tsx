import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  ArrowLeft,
  Check,
  ChevronDown,
  Copy,
  Download,
  Film,
  ImageIcon,
  Palette,
  Pencil,
  Sparkles,
  Trash2,
  Type,
  Wand2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { ErrorNote, ExternalLink, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import {
  content,
  thumbnailBlob,
  thumbnailUrl,
  type BackgroundKind,
  type Thumbnail,
  type ThumbnailConcept,
  type ThumbnailOptions,
} from "../lib/api";
import { contentKeys, useActiveJob, useLastJob } from "../lib/events";
import { blobToBase64, canPickPaths, pickPath, saveBlob } from "../lib/files";
import { slugify } from "../lib/format";

const TITLE_LIMIT = 70; // YouTube cuts longer titles in most views

/** Titles and thumbnails for one script: patterns from the niche, AI title ideas, 3 thumbnail designs. */
export default function TitleThumbPage() {
  const id = Number(useParams().id);
  const { data } = useQuery({ queryKey: contentKeys.script(id), queryFn: () => content.script(id) });
  if (!data) return <Spinner />;
  const script = data.script;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <Link to={`/scenariusze/${id}`} className="btn-ghost px-2">
          <ArrowLeft className="h-4 w-4" aria-hidden />
          {t("thumbs.backToScript")}
        </Link>
        <h1 className="min-w-0 flex-1 truncate text-xl font-semibold">{script.title}</h1>
      </div>
      <TitlesCard scriptId={id} titles={script.extras?.titles ?? []} empty={!script.draft_md.trim()} />
      <ThumbnailsCard scriptId={id} scriptTitle={script.title} suggestions={script.extras?.titles ?? []} />
    </div>
  );
}

// ---------------- titles ----------------

function TitlesCard({
  scriptId,
  titles,
  empty,
}: {
  scriptId: number;
  titles: { title: string; pattern: string; why: string; length: number }[];
  empty: boolean;
}) {
  const qc = useQueryClient();
  const job = useActiveJob("titles", scriptId);
  const last = useLastJob("titles");
  const suggest = useMutation({ mutationFn: () => content.suggestTitles(scriptId) });
  const useTitle = useMutation({
    mutationFn: (title: string) => content.saveDraft(scriptId, { title }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: contentKeys.script(scriptId) }),
  });
  const [copied, setCopied] = useState<string | null>(null);
  const busy = !!job || suggest.isPending;

  const copy = async (text: string) => {
    await navigator.clipboard.writeText(text);
    setCopied(text);
    setTimeout(() => setCopied(null), 1500);
  };

  return (
    <section className="card">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="flex flex-1 items-center gap-2 text-lg font-semibold">
          <Type className="h-5 w-5" aria-hidden />
          {t("titles.title")}
        </h2>
        <button type="button" className="btn-primary" disabled={busy || empty} onClick={() => suggest.mutate()}>
          {busy ? <Spinner /> : <Sparkles className="h-4 w-4" aria-hidden />}
          {titles.length ? t("titles.again") : t("titles.suggest")}
        </button>
      </div>
      <p className="mt-1 text-sm muted">{t("titles.help")}</p>
      {job && <JobLine progress={job.progress} message={job.message} />}
      <ErrorNote error={suggest.error ?? useTitle.error} />
      {!job && last?.status === "failed" && last.ref_id === scriptId && <ErrorNote error={last.error} />}
      {titles.length > 0 && (
        <ul className="mt-4 divide-y divide-zinc-200 dark:divide-zinc-800">
          {titles.map((s) => (
            <li key={s.title} className="flex flex-wrap items-start gap-3 py-3">
              <div className="min-w-0 flex-1">
                <p className="text-[15px] font-medium">{s.title}</p>
                <p className="mt-0.5 text-xs muted">
                  <span className={clsx("tabular-nums", s.length > TITLE_LIMIT && "text-amber-600")}>
                    {t("titles.chars", { n: s.length })}
                  </span>
                  {s.pattern && ` · ${s.pattern}`}
                  {s.why && ` · ${s.why}`}
                </p>
              </div>
              <button type="button" className="btn-ghost px-2" onClick={() => void copy(s.title)} title={t("titles.copy")}>
                {copied === s.title ? <Check className="h-4 w-4 text-emerald-600" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
              </button>
              <button type="button" className="btn-secondary" onClick={() => useTitle.mutate(s.title)} disabled={useTitle.isPending}>
                {t("titles.use")}
              </button>
            </li>
          ))}
        </ul>
      )}
      <PatternsPanel />
    </section>
  );
}

function PatternsPanel() {
  const [open, setOpen] = useState(false);
  const { data } = useQuery({ queryKey: contentKeys.titlePatterns, queryFn: content.titlePatterns, enabled: open });
  return (
    <div className="mt-4 rounded-lg border border-zinc-200 dark:border-zinc-800">
      <button
        type="button"
        className="flex w-full items-center gap-2 px-4 py-3 text-left text-sm font-medium"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <ChevronDown className={clsx("h-4 w-4 transition-transform", open && "rotate-180")} aria-hidden />
        {t("titles.patterns")}
      </button>
      {open && !data && (
        <div className="px-4 pb-4">
          <Spinner />
        </div>
      )}
      {open && data && (
        <div className="space-y-4 px-4 pb-4 text-sm">
          {data.videos < 8 ? (
            <p className="muted">{t("titles.fewVideos", { n: data.videos })}</p>
          ) : (
            <>
              <p className="muted">
                {t("titles.patternsHelp", { top: data.top_videos, all: data.videos, chars: data.median_length, words: data.median_words })}
              </p>
              <ul className="space-y-2">
                {data.patterns.map((p) => (
                  <li key={p.key}>
                    <div className="flex items-center justify-between gap-2">
                      <span>{p.label}</span>
                      <span className="tabular-nums muted">
                        {t("titles.share", { top: Math.round(p.share_top * 100), all: Math.round(p.share_all * 100) })}
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 rounded bg-zinc-200 dark:bg-zinc-800" aria-hidden>
                      <div className="h-1.5 rounded bg-accent-500" style={{ width: `${Math.round(p.share_top * 100)}%` }} />
                    </div>
                  </li>
                ))}
              </ul>
            </>
          )}
          {data.top_titles.length > 0 && (
            <div>
              <h3 className="mb-1 font-medium">{t("titles.topTitles")}</h3>
              <ul className="space-y-1">
                {data.top_titles.slice(0, 8).map((v) => (
                  <li key={v.url} className="truncate">
                    <ExternalLink href={v.url}>{v.title}</ExternalLink>
                    {v.channel && <span className="muted"> · {v.channel}</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function JobLine({ progress, message }: { progress: number; message: string }) {
  return (
    <div className="mt-3 max-w-lg">
      <ProgressBar value={progress} />
      <p className="mt-1 text-sm muted">{message}</p>
    </div>
  );
}

// ---------------- thumbnails ----------------

function ThumbnailsCard({
  scriptId,
  scriptTitle,
  suggestions,
}: {
  scriptId: number;
  scriptTitle: string;
  suggestions: { title: string }[];
}) {
  const { data: options } = useQuery({ queryKey: contentKeys.thumbnailOptions, queryFn: content.thumbnailOptions });
  const { data: items } = useQuery({ queryKey: contentKeys.thumbnails(scriptId), queryFn: () => content.thumbnails(scriptId) });
  const job = useActiveJob("thumbnails", scriptId);
  const last = useLastJob("thumbnails");
  const [kind, setKind] = useState<BackgroundKind>("gradient");
  const [photo, setPhoto] = useState<{ path: string; preview: string } | null>(null);
  const [video, setVideo] = useState<{ path: string; time: number | null; preview: string } | null>(null);
  const [title, setTitle] = useState<string>("");
  const design = useMutation({
    mutationFn: () =>
      content.designThumbnails(scriptId, {
        background:
          kind === "photo" && photo
            ? { kind, path: photo.path }
            : kind === "frame" && video
              ? { kind, path: video.path, time_s: video.time ?? undefined }
              : { kind },
        title: title || undefined,
      }),
  });
  const ready = kind === "gradient" || kind === "generated" || (kind === "photo" && !!photo) || (kind === "frame" && !!video);
  const busy = !!job || design.isPending;
  const batches = groupBatches(items ?? []);

  return (
    <section className="card">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <ImageIcon className="h-5 w-5" aria-hidden />
        {t("thumbs.title")}
      </h2>
      <p className="mt-1 text-sm muted">{t("thumbs.help")}</p>

      <fieldset className="mt-4">
        <legend className="mb-2 text-sm font-medium">{t("thumbs.background")}</legend>
        <div className="flex flex-wrap gap-2">
          {(["gradient", "photo", "frame", "generated"] as const).map((k) => (
            <button
              key={k}
              type="button"
              aria-pressed={kind === k}
              disabled={k === "generated" && !options?.generator}
              title={k === "generated" && !options?.generator ? t("thumbs.generatorMissing") : undefined}
              onClick={() => setKind(k)}
              className={clsx("btn-secondary", kind === k && "ring-2 ring-accent-500")}
            >
              {t(`thumbs.bg.${k}`)}
            </button>
          ))}
        </div>
        {kind === "generated" && !options?.generator && <p className="mt-2 text-sm muted">{t("thumbs.generatorMissing")}</p>}
        {!options?.generator && (
          <p className="mt-2 text-xs muted">
            <Link className="underline" to="/ustawienia/ai">
              {t("thumbs.generatorLink")}
            </Link>
          </p>
        )}
        {kind === "photo" && <PhotoPicker value={photo} onChange={setPhoto} />}
        {kind === "frame" && <FramePicker value={video} onChange={setVideo} />}
      </fieldset>

      {suggestions.length > 0 && (
        <label className="mt-4 block max-w-xl text-sm">
          <span className="font-medium">{t("thumbs.forTitle")}</span>
          <select className="input mt-1" value={title} onChange={(e) => setTitle(e.target.value)}>
            <option value="">{scriptTitle}</option>
            {suggestions.map((s) => (
              <option key={s.title} value={s.title}>
                {s.title}
              </option>
            ))}
          </select>
        </label>
      )}

      <div className="mt-4 flex items-center gap-3">
        <button type="button" className="btn-primary" disabled={busy || !ready} onClick={() => design.mutate()}>
          {busy ? <Spinner /> : <Wand2 className="h-4 w-4" aria-hidden />}
          {t("thumbs.design")}
        </button>
        {!ready && <span className="text-sm muted">{t(kind === "photo" ? "thumbs.needPhoto" : "thumbs.needVideo")}</span>}
      </div>
      {job && <JobLine progress={job.progress} message={job.message} />}
      <ErrorNote error={design.error} />
      {!job && last?.status === "failed" && last.ref_id === scriptId && <ErrorNote error={last.error} />}

      {options &&
        batches.map((batch) => (
          <div key={batch[0].batch} className="mt-6">
            <h3 className="mb-2 text-sm font-medium muted">{t("thumbs.batch", { n: batch[0].batch })}</h3>
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {batch.map((thumb) => (
                <ThumbCard key={thumb.id} thumb={thumb} scriptId={scriptId} scriptTitle={scriptTitle} options={options} />
              ))}
            </div>
          </div>
        ))}
    </section>
  );
}

function groupBatches(items: Thumbnail[]): Thumbnail[][] {
  const map = new Map<number, Thumbnail[]>();
  for (const it of items) map.set(it.batch, [...(map.get(it.batch) ?? []), it]);
  return [...map.values()];
}

function PhotoPicker({
  value,
  onChange,
}: {
  value: { path: string; preview: string } | null;
  onChange: (v: { path: string; preview: string } | null) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const fromFile = async (file: File) => {
    setBusy(true);
    setError(null);
    try {
      const { path } = await content.uploadPhoto(file.name, await blobToBase64(file));
      onChange({ path, preview: URL.createObjectURL(file) });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const choose = async () => {
    if (!canPickPaths()) return input.current?.click();
    const path = await pickPath("image");
    if (path) onChange({ path, preview: "" });
  };
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3">
      <button type="button" className="btn-secondary" onClick={() => void choose()} disabled={busy}>
        {busy ? <Spinner /> : <ImageIcon className="h-4 w-4" aria-hidden />}
        {value ? t("thumbs.changePhoto") : t("thumbs.choosePhoto")}
      </button>
      <input
        ref={input}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={(e) => e.target.files?.[0] && void fromFile(e.target.files[0])}
      />
      {value?.preview && <img src={value.preview} alt="" className="h-16 rounded border border-zinc-300 dark:border-zinc-700" />}
      {value && !value.preview && <span className="truncate text-sm muted">{value.path}</span>}
      <span className="w-full text-xs muted">{t("thumbs.photoHelp")}</span>
      <ErrorNote error={error} />
    </div>
  );
}

function FramePicker({
  value,
  onChange,
}: {
  value: { path: string; time: number | null; preview: string } | null;
  onChange: (v: { path: string; time: number | null; preview: string } | null) => void;
}) {
  const [path, setPath] = useState(value?.path ?? "");
  const [time, setTime] = useState("");
  const frame = useMutation({
    mutationFn: ({ p, s }: { p: string; s?: number }) => content.framePreview(p, s),
    onSuccess: (r, vars) => onChange({ path: vars.p, time: r.time_s, preview: r.image }),
  });
  const choose = async () => {
    const p = await pickPath("video");
    if (p) {
      setPath(p);
      frame.mutate({ p });
    }
  };
  return (
    <div className="mt-3 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        {canPickPaths() ? (
          <button type="button" className="btn-secondary" onClick={() => void choose()}>
            <Film className="h-4 w-4" aria-hidden />
            {t("thumbs.chooseVideo")}
          </button>
        ) : (
          <input
            className="input max-w-lg"
            placeholder={t("thumbs.videoPath")}
            value={path}
            onChange={(e) => setPath(e.target.value)}
            onBlur={() => path && frame.mutate({ p: path })}
          />
        )}
        {path && (
          <>
            <label className="flex items-center gap-2 text-sm">
              {t("thumbs.second")}
              <input
                className="input w-24"
                type="number"
                min={0}
                step={0.5}
                value={time}
                placeholder={t("thumbs.auto")}
                onChange={(e) => setTime(e.target.value)}
              />
            </label>
            <button
              type="button"
              className="btn-ghost"
              onClick={() => frame.mutate({ p: path, s: time === "" ? undefined : Number(time) })}
              disabled={frame.isPending}
            >
              {frame.isPending ? <Spinner /> : t("thumbs.showFrame")}
            </button>
          </>
        )}
      </div>
      {value?.preview && (
        <figure className="flex items-end gap-3">
          <img src={value.preview} alt="" className="h-28 rounded border border-zinc-300 dark:border-zinc-700" />
          <figcaption className="text-xs muted">{t("thumbs.frameAt", { s: value.time ?? 0 })}</figcaption>
        </figure>
      )}
      <p className="text-xs muted">{t("thumbs.frameHelp")}</p>
      <ErrorNote error={frame.error} />
    </div>
  );
}

function ThumbCard({
  thumb,
  scriptId,
  scriptTitle,
  options,
}: {
  thumb: Thumbnail;
  scriptId: number;
  scriptTitle: string;
  options: ThumbnailOptions;
}) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState<"png" | "jpg" | null>(null);
  const [error, setError] = useState<unknown>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: contentKeys.thumbnails(scriptId) });
  const remove = useMutation({ mutationFn: () => content.deleteThumbnail(thumb.id), onSuccess: refresh });
  const c = thumb.concept;

  const download = async (format: "png" | "jpg") => {
    setSaving(format);
    setError(null);
    try {
      await saveBlob(await thumbnailBlob(thumb, format), `${slugify(scriptTitle) || "miniatura"}-${thumb.batch}-${thumb.n}.${format}`);
    } catch (e) {
      setError(e);
    } finally {
      setSaving(null);
    }
  };

  return (
    <article className="overflow-hidden rounded-xl border border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      <img src={thumbnailUrl(thumb)} alt={c.headline} className="aspect-video w-full bg-zinc-100 object-cover dark:bg-zinc-800" />
      <div className="space-y-2 p-3">
        {c.why && <p className="text-xs muted">{c.why}</p>}
        {c.photo_hint && thumb.background.kind !== "frame" && (
          <p className="text-xs muted">
            {t("thumbs.photoHint")}: {c.photo_hint}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-secondary" onClick={() => void download("jpg")} disabled={!!saving}>
            {saving === "jpg" ? <Spinner /> : <Download className="h-4 w-4" aria-hidden />}
            JPG
          </button>
          <button type="button" className="btn-secondary" onClick={() => void download("png")} disabled={!!saving}>
            {saving === "png" ? <Spinner /> : <Download className="h-4 w-4" aria-hidden />}
            PNG
          </button>
          <button type="button" className="btn-ghost px-2" onClick={() => setEditing((e) => !e)} aria-expanded={editing} title={t("thumbs.edit")}>
            <Pencil className="h-4 w-4" aria-hidden />
          </button>
          <button type="button" className="btn-ghost px-2" onClick={() => remove.mutate()} title={t("thumbs.delete")}>
            <Trash2 className="h-4 w-4" aria-hidden />
          </button>
        </div>
        <p className="text-xs muted">{t("thumbs.sizeNote", { w: options.size[0], h: options.size[1] })}</p>
        <ErrorNote error={error ?? remove.error} />
        {editing && <ThumbEditor thumb={thumb} options={options} onSaved={refresh} />}
      </div>
    </article>
  );
}

function ThumbEditor({ thumb, options, onSaved }: { thumb: Thumbnail; options: ThumbnailOptions; onSaved: () => void }) {
  const [draft, setDraft] = useState<ThumbnailConcept>(thumb.concept);
  useEffect(() => setDraft(thumb.concept), [thumb.concept]);
  const save = useMutation({ mutationFn: () => content.editThumbnail(thumb.id, draft), onSuccess: onSaved });
  const set = (patch: Partial<ThumbnailConcept>) => setDraft((d) => ({ ...d, ...patch }));
  return (
    <form
      className="space-y-2 border-t border-zinc-200 pt-3 text-sm dark:border-zinc-800"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <label className="block">
        {t("thumbs.headline")}
        <input className="input mt-1" value={draft.headline} maxLength={80} onChange={(e) => set({ headline: e.target.value })} />
      </label>
      <div className="grid grid-cols-2 gap-2">
        <label className="block">
          {t("thumbs.accent")}
          <input className="input mt-1" value={draft.accent_word ?? ""} maxLength={40} onChange={(e) => set({ accent_word: e.target.value })} />
        </label>
        <label className="block">
          {t("thumbs.subline")}
          <input className="input mt-1" value={draft.subline ?? ""} maxLength={60} onChange={(e) => set({ subline: e.target.value })} />
        </label>
        <label className="block">
          {t("thumbs.layout")}
          <select className="input mt-1" value={draft.layout} onChange={(e) => set({ layout: e.target.value })}>
            {Object.entries(options.layouts).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          {t("thumbs.badge")}
          <input className="input mt-1" value={draft.badge ?? ""} maxLength={20} onChange={(e) => set({ badge: e.target.value })} />
        </label>
      </div>
      <fieldset>
        <legend className="flex items-center gap-1">
          <Palette className="h-4 w-4" aria-hidden />
          {t("thumbs.palette")}
        </legend>
        <div className="mt-1 flex flex-wrap gap-2">
          {Object.entries(options.palettes).map(([k, p]) => (
            <button
              key={k}
              type="button"
              title={p.label}
              aria-label={p.label}
              aria-pressed={draft.palette === k}
              onClick={() => set({ palette: k })}
              className={clsx("h-8 w-12 rounded border-2", draft.palette === k ? "border-accent-500" : "border-transparent")}
              style={{ background: `linear-gradient(135deg, ${p.bg[0]}, ${p.bg[1]})`, boxShadow: `inset -10px 0 0 ${p.accent}` }}
            />
          ))}
        </div>
      </fieldset>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={draft.uppercase ?? true} onChange={(e) => set({ uppercase: e.target.checked })} />
        {t("thumbs.uppercase")}
      </label>
      <button type="submit" className="btn-primary" disabled={save.isPending || !draft.headline.trim()}>
        {save.isPending ? <Spinner /> : <Check className="h-4 w-4" aria-hidden />}
        {t("thumbs.apply")}
      </button>
      <ErrorNote error={save.error} />
    </form>
  );
}
