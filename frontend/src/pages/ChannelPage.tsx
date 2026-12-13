import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { CheckCircle2, Film, RefreshCw, Sparkles, Tv, Wand2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";
import PageHeader from "../components/PageHeader";
import { Badge, ChipsInput, ErrorNote, ExternalLink, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import { content, type ChannelProfile, type ShotKind, type VisualStyle, type FormatWeight, type ProfileResponse, type ProfileUpdate, type StyleGuide } from "../lib/api";
import { contentKeys, useActiveJob, useLastJob, useProfile } from "../lib/events";
import { formatDuration, formatViews, timeAgo } from "../lib/format";

export default function ChannelPage() {
  const { data, isLoading, error } = useProfile();
  const job = useActiveJob("channel");

  if (isLoading) return <Spinner />;
  if (error) return <ErrorNote error={error} />;
  if (!data?.profile || (job && !data.profile.niche)) return <AddChannel running={!!job} />;
  return <ProfileView data={data} profile={data.profile} />;
}

function AddChannel({ running }: { running: boolean }) {
  const [url, setUrl] = useState("");
  const job = useActiveJob("channel");
  const last = useLastJob("channel");
  const start = useMutation({ mutationFn: () => content.analyzeChannel(url.trim()) });

  return (
    <>
      <PageHeader title={t("pages.channel.title")} subtitle={t("pages.channel.subtitle")} />
      <section className="card mx-auto max-w-2xl p-8">
        <div className="mb-4 inline-flex rounded-full bg-accent-50 p-3 text-accent-600 dark:bg-accent-600/15 dark:text-accent-100">
          <Tv className="h-6 w-6" aria-hidden />
        </div>
        <h2 className="text-xl font-semibold">{t("pages.channel.addTitle")}</h2>
        <p className="mt-2 muted">{t("pages.channel.addText")}</p>
        <form
          className="mt-6 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (url.trim()) start.mutate();
          }}
        >
          <label className="sr-only" htmlFor="channel-url">
            {t("pages.channel.urlLabel")}
          </label>
          <input
            id="channel-url"
            className="input text-[15px]"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder={t("pages.channel.urlPlaceholder")}
            disabled={running}
            autoFocus
          />
          <button type="submit" className="btn-primary shrink-0" disabled={running || !url.trim() || start.isPending}>
            {running ? <Spinner /> : <Sparkles className="h-4 w-4" aria-hidden />}
            {running ? t("pages.channel.analyzing") : t("pages.channel.analyze")}
          </button>
        </form>
        {job && (
          <div className="mt-5">
            <ProgressBar value={job.progress} />
            <p className="mt-2 text-sm muted">{job.message}</p>
          </div>
        )}
        <div className="mt-4">
          <ErrorNote error={start.error} />
          {!job && last?.status === "failed" && <ErrorNote error={last.error} />}
        </div>
      </section>
    </>
  );
}

function Field({ label, help, children }: { label: string; help?: string; children: ReactNode }) {
  return (
    <div>
      <div className="mb-1.5 text-sm font-medium">{label}</div>
      {children}
      {help && <p className="mt-1 text-xs muted">{help}</p>}
    </div>
  );
}

/** The editable profile card; used on "Mój kanał" and in the first-run wizard. */
export function ProfileEditor({
  data,
  profile,
  confirmLabel,
  onConfirmed,
}: {
  data: ProfileResponse;
  profile: ChannelProfile;
  confirmLabel?: string; // wizard: one button that saves and confirms the profile
  onConfirmed?: () => void;
}) {
  const qc = useQueryClient();
  const [form, setForm] = useState<ProfileUpdate>({});
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const merged = { ...profile, ...form } as ChannelProfile;
  const dirty = Object.keys(form).length > 0;

  useEffect(() => setForm({}), [profile.id, profile.niche]);

  const save = useMutation({
    mutationFn: (extra: ProfileUpdate) => content.updateProfile({ ...form, ...extra }),
    onSuccess: (p, extra) => {
      qc.setQueryData<ProfileResponse>(contentKeys.profile, (old) => (old ? { ...old, profile: p } : old));
      setForm({});
      setSavedAt(Date.now());
      if (extra.status === "active") onConfirmed?.();
    },
  });
  const set = <K extends keyof ProfileUpdate>(key: K, value: ProfileUpdate[K]) => setForm((f) => ({ ...f, [key]: value }));

  const weights = new Map(merged.formats.map((f) => [f.name, f.weight]));
  const setWeight = (name: string, weight: number) => {
    const next: FormatWeight[] = data.formats_catalog
      .map((n) => ({ name: n, weight: n === name ? weight : (weights.get(n) ?? 0) }))
      .filter((f) => f.weight > 0);
    set("formats", next);
  };
  const languageOptions = Object.entries(data.language_names).filter(([code]) => code !== profile.language);

  return (
      <section className="card space-y-5">
        <Field label={t("pages.channel.niche")}>
          <input className="input" value={merged.niche} onChange={(e) => set("niche", e.target.value)} />
        </Field>
        <Field label={t("pages.channel.subtopics")}>
          <ChipsInput label={t("pages.channel.subtopics")} value={merged.subtopics} onChange={(v) => set("subtopics", v)} />
        </Field>
        <div className="grid gap-5 md:grid-cols-2">
          <Field label={t("pages.channel.keywords")} help={t("pages.channel.keywordsHelp")}>
            <ChipsInput label={t("pages.channel.keywords")} value={merged.keywords} onChange={(v) => set("keywords", v)} />
          </Field>
          <Field label={t("pages.channel.keywordsEn")}>
            <ChipsInput label={t("pages.channel.keywordsEn")} value={merged.keywords_en} onChange={(v) => set("keywords_en", v)} />
          </Field>
        </div>
        <Field label={t("pages.channel.languages")} help={t("pages.channel.languagesHelp")}>
          <div className="flex flex-wrap gap-2">
            {languageOptions.map(([code, name]) => {
              const on = merged.search_languages.includes(code);
              return (
                <button
                  key={code}
                  type="button"
                  aria-pressed={on}
                  onClick={() =>
                    set(
                      "search_languages",
                      on ? merged.search_languages.filter((x) => x !== code) : [...merged.search_languages, code],
                    )
                  }
                  className={clsx(
                    "rounded-full border px-3 py-1 text-sm",
                    on
                      ? "border-accent-600 bg-accent-600 text-white"
                      : "border-zinc-300 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-800",
                  )}
                >
                  {name}
                </button>
              );
            })}
          </div>
        </Field>
        <Field label={t("pages.channel.formats")} help={t("pages.channel.formatsHelp")}>
          <div className="grid gap-2 sm:grid-cols-2">
            {data.formats_catalog.map((name) => {
              const w = weights.get(name) ?? 0;
              return (
                <div key={name} className="flex items-center justify-between gap-3 rounded-lg border border-zinc-200 px-3 py-2 dark:border-zinc-800">
                  <span className={clsx("text-sm", !w && "muted")}>{name}</span>
                  <div className="flex gap-0.5" role="group" aria-label={`${t("pages.channel.weight")}: ${name}`}>
                    {[0, 1, 2, 3].map((n) => (
                      <button
                        key={n}
                        type="button"
                        title={n === 0 ? t("pages.channel.weightOff") : `${t("pages.channel.weight")} ${n}`}
                        aria-pressed={w === n}
                        onClick={() => setWeight(name, n)}
                        className={clsx(
                          "h-7 w-7 rounded-md text-xs font-medium",
                          w === n ? "bg-accent-600 text-white" : "bg-zinc-100 hover:bg-zinc-200 dark:bg-zinc-800 dark:hover:bg-zinc-700",
                        )}
                      >
                        {n === 0 ? "–" : n}
                      </button>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </Field>
        <div className="grid gap-5 md:grid-cols-[12rem_1fr]">
          <Field label={t("pages.channel.length")}>
            <input
              type="number"
              min={1}
              max={120}
              className="input"
              value={merged.typical_length_min}
              onChange={(e) => set("typical_length_min", Number(e.target.value) || 1)}
            />
          </Field>
          <Field label={t("pages.channel.audience")}>
            <input className="input" value={merged.audience} onChange={(e) => set("audience", e.target.value)} />
          </Field>
        </div>
        <Field label={t("pages.channel.style")}>
          <textarea
            className="input min-h-24"
            value={merged.style_notes ?? ""}
            onChange={(e) => set("style_notes", e.target.value)}
          />
        </Field>
        <div className="flex items-center gap-3 border-t border-zinc-200 pt-4 dark:border-zinc-800">
          {confirmLabel ? (
            <button type="button" className="btn-primary" disabled={save.isPending} onClick={() => save.mutate({ status: "active" })}>
              {save.isPending && <Spinner />}
              {confirmLabel}
            </button>
          ) : (
            <button type="button" className="btn-primary" disabled={!dirty || save.isPending} onClick={() => save.mutate({})}>
              {t("common.save")}
            </button>
          )}
          {dirty && !confirmLabel && (
            <button type="button" className="btn-ghost" onClick={() => setForm({})}>
              {t("common.cancel")}
            </button>
          )}
          {!dirty && savedAt && <span className="text-sm text-emerald-600">{t("pages.channel.saved")}</span>}
          <ErrorNote error={save.error} />
        </div>
      </section>
  );
}

function ProfileView({ data, profile }: { data: ProfileResponse; profile: ChannelProfile }) {
  const qc = useQueryClient();
  const reanalyzing = useActiveJob("channel");
  const save = useMutation({
    mutationFn: (extra: ProfileUpdate) => content.updateProfile(extra),
    onSuccess: (p) =>
      qc.setQueryData<ProfileResponse>(contentKeys.profile, (old) => (old ? { ...old, profile: p } : old)),
  });
  const reanalyze = useMutation({ mutationFn: () => content.analyzeChannel(profile.channel_url ?? "") });

  return (
    <>
      <PageHeader
        title={t("pages.channel.title")}
        subtitle={t("pages.channel.subtitle")}
        action={
          <button type="button" className="btn-secondary" disabled={!!reanalyzing} onClick={() => reanalyze.mutate()}>
            {reanalyzing ? <Spinner /> : <RefreshCw className="h-4 w-4" aria-hidden />}
            {t("pages.channel.reanalyze")}
          </button>
        }
      />

      <section className="card mb-6 flex items-center gap-4">
        {profile.thumbnail_url ? (
          <img src={profile.thumbnail_url} alt="" className="h-16 w-16 rounded-full object-cover" referrerPolicy="no-referrer" />
        ) : (
          <div className="flex h-16 w-16 items-center justify-center rounded-full bg-accent-50 text-2xl font-semibold text-accent-700 dark:bg-accent-600/20 dark:text-accent-100">
            {profile.name.slice(0, 1)}
          </div>
        )}
        <div className="min-w-0 flex-1">
          <div className="text-lg font-semibold">
            {profile.channel_url ? (
              <ExternalLink href={profile.channel_url} icon>
                {profile.name}
              </ExternalLink>
            ) : (
              profile.name
            )}
          </div>
          <p className="muted">{profile.niche}</p>
        </div>
        {profile.status === "active" && (
          <Badge tone="green">
            <CheckCircle2 className="h-3.5 w-3.5" aria-hidden /> {t("pages.channel.confirmed")}
          </Badge>
        )}
      </section>

      {profile.status === "draft" && (
        <div className="mb-6 flex items-center gap-4 rounded-xl border border-accent-100 bg-accent-50 px-5 py-4 dark:border-accent-600/30 dark:bg-accent-600/10">
          <Sparkles className="h-5 w-5 shrink-0 text-accent-600" aria-hidden />
          <p className="flex-1 text-[15px]">{t("pages.channel.draftBanner")}</p>
          <button type="button" className="btn-primary" onClick={() => save.mutate({ status: "active" })} disabled={save.isPending}>
            {t("pages.channel.confirm")}
          </button>
        </div>
      )}
      {profile.status === "active" && !profile.last_run_at && (
        <div className="mb-6 flex items-center gap-4 rounded-xl border border-emerald-200 bg-emerald-50 px-5 py-4 dark:border-emerald-500/30 dark:bg-emerald-500/10">
          <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" aria-hidden />
          <p className="flex-1 text-[15px]">{t("pages.channel.confirmedThen")}</p>
          <Link to="/" className="btn-secondary">
            {t("nav.dashboard")}
          </Link>
        </div>
      )}

      <ProfileEditor data={data} profile={profile} />

      <StyleSection profile={profile} />
      <EditingSection profile={profile} />

      <section className="card mt-6">
        <h2 className="text-lg font-semibold">{t("pages.channel.videos", { count: data.videos.length })}</h2>
        <p className="mb-3 text-sm muted">{t("pages.channel.videosHelp")}</p>
        <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
          {data.videos.map((v) => (
            <li key={v.id} className="flex items-center gap-3 py-2.5">
              <img
                src={`https://i.ytimg.com/vi/${v.youtube_id}/mqdefault.jpg`}
                alt=""
                className="h-12 w-20 shrink-0 rounded object-cover"
                loading="lazy"
                referrerPolicy="no-referrer"
              />
              <div className="min-w-0 flex-1">
                <ExternalLink href={`https://www.youtube.com/watch?v=${v.youtube_id}`} className="block truncate font-medium">
                  {v.title}
                </ExternalLink>
                <div className="text-xs muted">
                  {formatViews(v.views)} {t("common.views")} · {formatDuration(v.duration_s)}
                  {v.published_at && ` · ${timeAgo(v.published_at)}`}
                  {v.transcript && ` · ${t("pages.channel.transcript")}`}
                </div>
                {v.summary && <div className="truncate text-sm muted">{v.summary}</div>}
              </div>
              {v.format && <Badge>{v.format}</Badge>}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}

const STYLE_TEXT_FIELDS = ["tone", "opening", "closing", "pacing", "explaining"] as const;

/** ChannelAnalyst result: how the creator talks. Scripts are written to match it; every field is editable. */
function StyleSection({ profile }: { profile: ChannelProfile }) {
  const qc = useQueryClient();
  const [guide, setGuide] = useState<StyleGuide | null>(null);
  const styleJob = useActiveJob("style");
  const channelJob = useActiveJob("channel");
  const running = styleJob ?? channelJob;
  const lastStyle = useLastJob("style");
  const current = guide ?? profile.style_guide ?? {};
  const empty = !Object.values(profile.style_guide ?? {}).some((v) => (Array.isArray(v) ? v.length : v));

  useEffect(() => setGuide(null), [profile.id, profile.style_analyzed_at]);

  const save = useMutation({
    mutationFn: () => content.updateProfile({ style_guide: current }),
    onSuccess: (p) => {
      qc.setQueryData<ProfileResponse>(contentKeys.profile, (old) => (old ? { ...old, profile: p } : old));
      setGuide(null);
    },
  });
  const analyze = useMutation({ mutationFn: content.analyzeStyle });
  const set = <K extends keyof StyleGuide>(key: K, value: StyleGuide[K]) => setGuide({ ...current, [key]: value });

  return (
    <section className="card mt-6 space-y-5">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">{t("pages.channel.styleTitle")}</h2>
          <p className="text-sm muted">
            {t("pages.channel.styleHelp")}
            {profile.style_analyzed_at && ` ${t("pages.channel.styleAnalyzed", { when: timeAgo(profile.style_analyzed_at) })}`}
          </p>
        </div>
        <button type="button" className="btn-secondary shrink-0" disabled={!!running} onClick={() => analyze.mutate()}>
          {running ? <Spinner /> : <Wand2 className="h-4 w-4" aria-hidden />}
          {t(empty ? "pages.channel.styleAnalyze" : "pages.channel.styleReanalyze")}
        </button>
      </div>
      {running && (
        <div className="max-w-lg">
          <ProgressBar value={running.progress} />
          <p className="mt-1 text-sm muted">{running.message}</p>
        </div>
      )}
      <ErrorNote error={analyze.error} />
      {!running && lastStyle?.status === "failed" && <ErrorNote error={lastStyle.error} />}
      {empty && !running ? (
        <p className="muted">{t("pages.channel.styleEmpty")}</p>
      ) : (
        <>
          <div className="grid gap-5 md:grid-cols-2">
            {STYLE_TEXT_FIELDS.map((key) => (
              <Field key={key} label={t(`pages.channel.styleFields.${key}`)}>
                <textarea className="input min-h-16" value={current[key] ?? ""} onChange={(e) => set(key, e.target.value)} />
              </Field>
            ))}
            <Field label={t("pages.channel.styleFields.address")}>
              <select
                className="input"
                value={current.address ?? "ty"}
                onChange={(e) => set("address", e.target.value as StyleGuide["address"])}
              >
                <option value="ty">{t("pages.channel.address.ty")}</option>
                <option value="wy">{t("pages.channel.address.wy")}</option>
                <option value="bezosobowo">{t("pages.channel.address.bezosobowo")}</option>
              </select>
            </Field>
          </div>
          <Field label={t("pages.channel.styleFields.phrases")} help={t("pages.channel.phrasesHelp")}>
            <ChipsInput label={t("pages.channel.styleFields.phrases")} value={current.phrases ?? []} onChange={(v) => set("phrases", v)} />
          </Field>
          <Field label={t("pages.channel.styleFields.avoid")}>
            <ChipsInput label={t("pages.channel.styleFields.avoid")} value={current.avoid ?? []} onChange={(v) => set("avoid", v)} />
          </Field>
          <div className="flex items-center gap-3 border-t border-zinc-200 pt-4 dark:border-zinc-800">
            <button type="button" className="btn-primary" disabled={!guide || save.isPending} onClick={() => save.mutate()}>
              {t("common.save")}
            </button>
            {guide && (
              <button type="button" className="btn-ghost" onClick={() => setGuide(null)}>
                {t("common.cancel")}
              </button>
            )}
            <ErrorNote error={save.error} />
          </div>
        </>
      )}
    </section>
  );
}

function EditingSection({ profile }: { profile: ChannelProfile }) {
  const job = useActiveJob("editing");
  const last = useLastJob("editing");
  const analyze = useMutation({ mutationFn: content.analyzeEditing });
  const style = profile.editing_style;
  const has = !!style?.avg_shot_s;
  return (
    <section className="card mt-6 space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">{t("pages.channel.editingTitle")}</h2>
          <p className="text-sm muted">
            {t("pages.channel.editingHelp")}
            {style?.analyzed_at && ` ${t("pages.channel.styleAnalyzed", { when: timeAgo(style.analyzed_at) })}`}
          </p>
        </div>
        <button type="button" className="btn-secondary shrink-0" disabled={!!job || analyze.isPending} onClick={() => analyze.mutate()}>
          {job ? <Spinner /> : <Film className="h-4 w-4" aria-hidden />}
          {t(has ? "pages.channel.styleReanalyze" : "pages.channel.editingAnalyze")}
        </button>
      </div>
      {job && (
        <div className="max-w-lg">
          <ProgressBar value={job.progress} />
          <p className="mt-1 text-sm muted">{job.message}</p>
        </div>
      )}
      <ErrorNote error={analyze.error} />
      {!job && last?.status === "failed" && <ErrorNote error={last.error} />}
      {has && style ? (
        <>
          <p>{style.description}</p>
          <dl className="grid grid-cols-2 gap-3 text-sm md:grid-cols-4">
            <Stat label={t("pages.channel.editingShot")} value={`${fmt(style.avg_shot_s)} s`} />
            <Stat label={t("pages.channel.editingCuts")} value={fmt(style.cuts_per_min)} />
            <Stat label={t("pages.channel.editingPause")} value={style.pause_median_s == null ? "—" : `${fmt(style.pause_median_s, 2)} s`} />
            <Stat label={t("pages.channel.editingSpeech")} value={style.speech_share == null ? "—" : `${Math.round(style.speech_share * 100)}%`} />
          </dl>
          {style.visual && <VisualStyleView visual={style.visual} />}
          {style.videos && style.videos.length > 0 && (
            <p className="text-xs muted">
              {t("pages.channel.editingFrom")} {style.videos.map((v) => v.title).join(" · ")}
            </p>
          )}
        </>
      ) : (
        !job && <p className="muted">{t("pages.channel.editingEmpty")}</p>
      )}
    </section>
  );
}

const SHOT_COLOURS: Record<ShotKind, string> = {
  talking_head: "#8b7cf6",
  screen_program: "#38bdf8",
  web_page: "#f59e0b",
  graphic: "#34d399",
  photo: "#f472b6",
  other: "#a1a1aa",
};

function VisualStyleView({ visual }: { visual: VisualStyle }) {
  const kinds = (Object.keys(visual.shares) as ShotKind[]).filter((k) => visual.shares[k] > 0);
  return (
    <div className="space-y-2">
      <h3 className="font-medium">{t("pages.channel.visualTitle")}</h3>
      <p className="text-sm">{visual.description}</p>
      <div className="flex h-4 overflow-hidden rounded" role="img" aria-label={t("pages.channel.visualTitle")}>
        {kinds.map((k) => (
          <div key={k} style={{ width: `${visual.shares[k] * 100}%`, background: SHOT_COLOURS[k] }} title={t(`shots.${k}`)} />
        ))}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
        {kinds.map((k) => (
          <li key={k} className="flex items-center gap-1.5">
            <span className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: SHOT_COLOURS[k] }} aria-hidden />
            {t(`shots.${k}`)} {Math.round(visual.shares[k] * 100)}%
            {visual.median_len_s[k] != null && <span className="muted">· {t("pages.channel.visualLen", { s: fmt(visual.median_len_s[k]) })}</span>}
          </li>
        ))}
      </ul>
      <p className="text-xs muted">
        {visual.method === "vision" ? t("pages.channel.visualByModel", { model: visual.model ?? "", n: visual.shots }) : t("pages.channel.visualByRules", { n: visual.shots })}
      </p>
    </div>
  );
}

function fmt(n: number | null | undefined, digits = 1): string {
  return n == null ? "—" : n.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-zinc-100 px-3 py-2 dark:bg-zinc-800/60">
      <dt className="text-xs muted">{label}</dt>
      <dd className="text-lg font-semibold tabular-nums">{value}</dd>
    </div>
  );
}
