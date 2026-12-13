import { t } from "../i18n";
export type Role = "fast" | "main" | "writer" | "embed" | "vision";

export interface GpuInfo {
  name: string;
  vendor: string;
  vram_mb: number | null;
  discrete: boolean;
}

export interface HardwareInfo {
  os: string;
  cpu_name: string;
  cpu_cores: number;
  cpu_threads: number;
  ram_gb: number;
  gpus: GpuInfo[];
  apple_silicon: boolean;
  best_gpu: GpuInfo | null;
}

export interface HardwareProfile {
  id: string;
  name_pl: string;
  description_pl: string;
  speed_pl: string;
  quality_pl: string;
  models: Record<Role, string>;
  num_ctx: number;
  llm_parallel: number;
  max_transcripts_per_run: number;
}

export interface BenchmarkResult {
  model: string;
  tokens_per_s: number | null;
  load_s: number;
  total_s: number;
  gpu_fraction: number | null;
  sample: string;
}

export interface RoleStatus {
  role: Role;
  label: string;
  optional?: boolean; // the program works without this model
  model: string;
  custom: boolean;
  installed: boolean;
  size_gb: number | null;
  note: string | null;
  benchmark: BenchmarkResult | null;
}

export interface AiStatus {
  ollama: { running: boolean; version: string | null };
  profile_id: string;
  profile_is_auto: boolean;
  recommended_id: string;
  recommended_reason: string;
  profiles: HardwareProfile[];
  roles: RoleStatus[];
  installed_models: string[];
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(t("errors.offline"), 0);
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

export type CloseAction = "ask" | "tray" | "quit";

export interface AppSettings {
  close_action: CloseAction;
}

export interface ScheduleSettings {
  enabled: boolean;
  time: string;
  max_minutes: number;
}

export interface ScheduleInfo extends ScheduleSettings {
  next_run: string | null;
  queued: number;
}

export interface YouTubeApiInfo {
  has_key: boolean;
  key_hint: string | null;
  from_env: boolean;
  daily_limit: number;
  used_today: number;
}

export type AsrModel = "tiny" | "base" | "small" | "medium";

export interface AsrInfo {
  enabled: boolean;
  model: AsrModel;
  available: boolean;
  downloaded: AsrModel[];
  sizes_mb: Record<AsrModel, number>;
  per_run: number;
}

export interface YtdlpStatus {
  version: string;
  latest: string | null;
  last_check: string | null;
  auto: boolean;
  restart_needed: boolean;
  pending: string | null;
}

export const api = {
  ytdlp: () => request<YtdlpStatus>("/api/ytdlp"),
  appUpdate: () => request<AppUpdateStatus>("/api/app-update"),
  checkAppUpdate: () =>
    request<AppUpdateStatus>("/api/app-update/check", { method: "POST" }),
  downloadAppUpdate: () =>
    request<Job>("/api/app-update/download", { method: "POST" }),
  installAppUpdate: () =>
    request<{ ok: boolean }>("/api/app-update/install", { method: "POST" }),
  saveYtdlp: (auto: boolean) =>
    request<YtdlpStatus>("/api/ytdlp", {
      method: "PUT",
      body: JSON.stringify({ auto }),
    }),
  updateYtdlp: () => request<Job>("/api/ytdlp/update", { method: "POST" }),
  asr: () => request<AsrInfo>("/api/asr"),
  saveAsr: (body: { enabled: boolean; model: AsrModel }) =>
    request<AsrInfo>("/api/asr", { method: "PUT", body: JSON.stringify(body) }),
  downloadAsr: (model: AsrModel) =>
    request<Job>("/api/asr/download", {
      method: "POST",
      body: JSON.stringify({ enabled: true, model }),
    }),
  schedule: () => request<ScheduleInfo>("/api/schedule"),
  saveSchedule: (body: ScheduleSettings) =>
    request<ScheduleInfo>("/api/schedule", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  youtubeApi: () => request<YouTubeApiInfo>("/api/youtube-api"),
  saveYoutubeApi: (body: { key?: string | null; daily_limit: number }) =>
    request<YouTubeApiInfo>("/api/youtube-api", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  health: () =>
    request<{ status: string; version: string; desktop: boolean }>(
      "/api/system/health",
    ),
  appSettings: () => request<AppSettings>("/api/app/settings"),
  saveAppSettings: (body: AppSettings) =>
    request<AppSettings>("/api/app/settings", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  hardware: () => request<HardwareInfo>("/api/system/hardware"),
  aiStatus: () => request<AiStatus>("/api/system/ai"),
  saveAi: (
    profile_id: string | null,
    role_models: Partial<Record<Role, string | null>>,
  ) =>
    request<{ status: string }>("/api/system/ai", {
      method: "PUT",
      body: JSON.stringify({ profile_id, role_models }),
    }),
  startOllama: () =>
    request<{ running: boolean }>("/api/system/ollama/start", {
      method: "POST",
    }),
  benchmark: (role: Role) =>
    request<BenchmarkResult>("/api/system/benchmark", {
      method: "POST",
      body: JSON.stringify({ role }),
    }),
};

export interface PullProgress {
  status?: string;
  completed?: number | null;
  total?: number | null;
  done?: boolean;
  error?: string;
}

/** POST + Server-Sent Events reader. Calls onEvent for each `data:` JSON payload. */
export async function pullModel(
  model: string,
  onEvent: (ev: PullProgress) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch("/api/system/models/pull", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model }),
    signal,
  });
  if (!res.ok || !res.body)
    throw new ApiError(`HTTP ${res.status}`, res.status);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      for (const line of chunk.split("\n")) {
        if (line.startsWith("data: "))
          onEvent(JSON.parse(line.slice(6)) as PullProgress);
      }
    }
  }
}

// ---------------- Stage 1: content ----------------

export interface AppUpdateStatus {
  current: string;
  latest: string | null;
  newer: boolean;
  notes: string;
  published_at: string | null;
  page_url: string | null;
  asset_name: string | null;
  asset_size: number | null;
  checked_at: string | null;
  error: string | null;
  downloaded: boolean;
  can_install: boolean;
}

export interface Job {
  id: number;
  profile_id: number | null;
  type: "channel" | "discovery" | "run" | "script" | string;
  ref_id: number | null;
  title: string;
  status: "queued" | "running" | "done" | "failed" | "cancelled";
  progress: number;
  message: string;
  error: string | null;
  result: Record<string, unknown>;
  created_at: string;
  finished_at: string | null;
}

export interface FormatWeight {
  name: string;
  weight: number;
}

export interface ChannelProfile {
  id: number;
  name: string;
  youtube_channel_id: string | null;
  channel_url: string | null;
  thumbnail_url: string | null;
  language: string;
  niche: string;
  subtopics: string[];
  keywords: string[];
  keywords_en: string[];
  search_languages: string[];
  formats: FormatWeight[];
  typical_length_min: number;
  audience: string;
  style_notes: string | null;
  style_guide: StyleGuide;
  style_analyzed_at: string | null;
  editing_style?: EditingStyle | null;
  status: "draft" | "active";
  last_discovery_at: string | null;
  last_run_at: string | null;
}

export interface StyleGuide {
  tone?: string;
  address?: "ty" | "wy" | "bezosobowo";
  opening?: string;
  closing?: string;
  phrases?: string[];
  pacing?: string;
  explaining?: string;
  avoid?: string[];
}

export interface OwnVideo {
  id: number;
  youtube_id: string;
  title: string;
  published_at: string | null;
  views: number | null;
  duration_s: number | null;
  format: string | null;
  transcript: string | null;
  summary: string | null;
  topics: string[] | null;
}

export interface ProfileResponse {
  profile: ChannelProfile | null;
  videos: OwnVideo[];
  formats_catalog: string[];
  language_names: Record<string, string>;
  stats: {
    sources_active?: number;
    sources_proposed?: number;
    ideas_new?: number;
    items_analyzed?: number;
    scripts?: number;
  };
}

export type ProfileUpdate = Partial<
  Pick<
    ChannelProfile,
    | "niche"
    | "subtopics"
    | "keywords"
    | "keywords_en"
    | "search_languages"
    | "formats"
    | "typical_length_min"
    | "audience"
    | "style_notes"
    | "style_guide"
    | "status"
  >
>;

export interface Source {
  id: number;
  type: "yt_channel" | "rss" | "hn";
  name: string;
  url: string;
  external_id: string;
  language: string | null;
  enabled: boolean;
  origin: "discovered" | "catalog" | "user";
  status: "active" | "proposed" | "blocked" | "stale";
  score: number;
  score_reason: string;
  last_fetched_at: string | null;
  last_error: string | null;
}

export interface Material {
  id: number;
  kind: "article" | "video";
  url: string;
  title: string;
  title_pl: string | null;
  summary_pl: string | null;
  tags: string[];
  key_points: string[];
  relevance: number | null;
  author: string | null;
  source_name: string | null;
  language: string | null;
  published_at: string | null;
  status: string;
  video: {
    channel_title: string | null;
    views: number | null;
    likes: number | null;
    comments: number | null;
    duration_s: number | null;
    thumbnail_url: string | null;
    outlier_score: number | null;
    has_transcript: boolean;
    transcript_asr?: boolean;
  } | null;
  extra: { format?: string; hook?: string; why_it_works?: string };
}

export interface Idea {
  id: number;
  title: string;
  angle: string;
  audience: string;
  format: string;
  effort: "S" | "M" | "L";
  rationale: string;
  scores: {
    fit?: number;
    trend?: number;
    novelty?: number;
    format?: number;
    learned?: number;
    total?: number;
  };
  novelty: boolean;
  similar_own: { youtube_id: string; title: string; similarity: number }[];
  status: "new" | "saved" | "rejected" | "scripted";
  reject_reason: string | null;
  created_at: string;
}

export interface IdeaWithSources {
  idea: Idea;
  sources: Material[];
  script_id: number | null;
}

export interface ScriptOptions {
  mode: "full" | "outline";
  minutes: number;
  tone: "casual" | "neutral" | "energetic";
  audience: string;
  notes: string;
}

export interface ScriptSummary {
  id: number;
  title: string;
  status: "generating" | "draft" | "ready" | "recorded";
  idea_id: number | null;
  current_version: number;
  options: Partial<ScriptOptions>;
  created_at: string;
  updated_at: string;
}

export type ShotKind =
  | "talking_head"
  | "screen_program"
  | "web_page"
  | "graphic"
  | "photo"
  | "other";

export interface VisualStyle {
  method: "vision" | "rules";
  model: string | null;
  shots: number;
  shares: Record<ShotKind, number>;
  median_len_s: Partial<Record<ShotKind, number>>;
  head_run_s: number | null;
  broll_len_s: number | null;
  pip_share: number;
  hook_head_share: number;
  description: string;
}

export interface EditingStyle {
  avg_shot_s?: number;
  cuts_per_min?: number | null;
  hook_cuts_per_min?: number | null;
  pause_median_s?: number | null;
  speech_share?: number | null;
  description?: string;
  analyzed_at?: string;
  rough_cut?: { max_pause_s: number; padding_s: number; broll_every_s: number };
  visual?: VisualStyle;
  videos?: {
    youtube_id: string;
    title: string;
    avg_shot_s: number;
    cuts_per_min: number;
  }[];
}

export interface RoughCutShot {
  t: number;
  kind: "section" | "screen" | "pace";
  text: string;
  approx: boolean;
}

export interface RoughCut {
  id: number;
  script_id: number | null;
  script_title: string | null;
  source_path: string;
  source_name: string;
  status: "processing" | "done" | "failed";
  settings: Record<string, unknown>;
  media: { duration?: number; width?: number; height?: number; fps?: number };
  result: {
    error?: string;
    shots?: RoughCutShot[];
    retakes?: { start: number; end: number; text: string }[];
    stats?: {
      source_s: number;
      timeline_s: number;
      removed_s: number;
      clips: number;
      retakes: number;
      words: number;
      asr: boolean;
    };
  };
  broll: BrollPlan;
  xml_path: string;
  created_at: string;
}

export type BrollKind =
  | "web_page"
  | "graphic"
  | "screen_program"
  | "photo"
  | "video";

export interface BrollItem {
  n: number;
  t0: number;
  t1: number;
  kind: BrollKind;
  text: string;
  section: string;
  cue: string;
  approx: boolean;
  caption: string;
  status: "ready" | "todo";
  note: string;
  file: string;
  source?: { n: number; title: string; url: string };
  highlight?: string;
  graphic?: Record<string, unknown> & { kind: string };
  verify?: boolean;
  recording?: string;
  file_name?: string;
  image_prompt?: string;
  /** someone else's video shown as a frame or a clip, always with its link */
  video?: { n: number; id: string; title: string; channel: string; duration: number };
  mode?: "clip" | "frame";
  at?: number | null;
  link?: string;
  preview?: string;
}

export interface BrollPlan {
  status?: "processing" | "done" | "failed";
  error?: string;
  created_at?: string;
  folder?: string;
  rhythm?: {
    head_s: number;
    broll_s: number;
    hook_head_s: number;
    shares: Record<BrollKind, number>;
    from_style: boolean;
  };
  items?: BrollItem[];
  stats?: { items: number; ready: number; todo: number; approx?: boolean };
  /** sources shown on screen, ready for the video's description */
  description?: string;
}

export interface RoughCutDefaults {
  max_pause_s: number;
  padding_s: number;
  broll_every_s: number;
  from_style: boolean;
  asr: boolean;
}

export interface TitleSuggestion {
  title: string;
  pattern: string;
  why: string;
  length: number;
}

export interface Script extends ScriptSummary {
  draft_md: string;
  extras?: { titles?: TitleSuggestion[]; titles_at?: string } | null;
}

export interface TitlePattern {
  key: string;
  label: string;
  share_top: number;
  share_all: number;
  lift: number;
  examples: string[];
}

export interface TitlePatterns {
  videos: number;
  top_videos: number;
  median_length: number;
  median_words: number;
  patterns: TitlePattern[];
  top_titles: {
    title: string;
    url: string;
    views: number;
    outlier: number | null;
    channel: string | null;
  }[];
  own_top: { title: string; views: number }[];
}

export interface ThumbnailConcept {
  headline: string;
  subline?: string;
  accent_word?: string;
  layout: string;
  palette: string;
  badge?: string;
  image_prompt?: string;
  photo_hint?: string;
  why?: string;
  uppercase?: boolean;
}

export interface Thumbnail {
  id: number;
  batch: number;
  n: number;
  concept: ThumbnailConcept;
  background: { kind: BackgroundKind; time_s?: number };
  created_at: string;
  version: string;
}

export type BackgroundKind = "gradient" | "photo" | "frame" | "generated";

export interface ThumbnailOptions {
  layouts: Record<string, string>;
  palettes: Record<
    string,
    { label: string; bg: [string, string]; text: string; accent: string }
  >;
  generator: boolean;
  size: [number, number];
}

export interface ImagegenStatus {
  supported: boolean;
  installed: boolean;
  cuda: boolean | null;
  model: string;
  model_downloaded: boolean;
  ready: boolean;
  installing: boolean;
  runtime_gb: number;
  models: Record<
    string,
    { label: string; download_gb: number; license: string; downloaded: boolean }
  >;
}

export interface ScriptVersionInfo {
  id: number;
  number: number;
  author: "ai" | "user";
  model: string | null;
  note: string | null;
  created_at: string;
}

export interface ScriptDetail {
  script: Script;
  versions: ScriptVersionInfo[];
  job: Job | null;
  idea: IdeaWithSources | null;
}

export interface MaterialFilters {
  kind: "article" | "video";
  days: number;
  min_relevance: number;
  sort: "relevance" | "date" | "outlier";
  language?: string;
  q?: string;
}

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

function qs(params: Record<string, string | number | undefined>): string {
  const entries = Object.entries(params).filter(
    ([, v]) => v !== undefined && v !== "",
  );
  return new URLSearchParams(
    entries.map(([k, v]) => [k, String(v)]),
  ).toString();
}

export interface ProfileSummary {
  id: number;
  name: string;
  thumbnail_url: string | null;
  niche: string;
  status: "draft" | "active";
  active: boolean;
}

export type AssistAction =
  | "improve"
  | "shorten"
  | "expand"
  | "simplify"
  | "style"
  | "section"
  | "custom";

export interface AssistRequest {
  action: AssistAction;
  selection: string;
  before: string;
  after: string;
  instruction?: string;
}

/** Streams an AI rewrite of a fragment; resolves with the final, cleaned text. Nothing is saved server-side. */
export async function assistStream(
  scriptId: number,
  body: AssistRequest,
  onChunk: (text: string) => void,
  signal: AbortSignal,
): Promise<string> {
  let res: Response;
  try {
    res = await fetch(`/api/scripts/${scriptId}/assist`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if (signal.aborted) throw e;
    throw new ApiError(t("errors.offline"), 0);
  }
  if (!res.ok || !res.body) {
    let detail = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") detail = data.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(detail, res.status);
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let nl: number;
    while ((nl = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, nl).trim();
      buffer = buffer.slice(nl + 1);
      if (!line) continue;
      const msg = JSON.parse(line) as {
        t?: string;
        done?: string;
        error?: string;
      };
      if (msg.t) onChunk(msg.t);
      if (msg.error) throw new ApiError(msg.error, 500);
      if (msg.done !== undefined) return msg.done;
    }
  }
  throw new ApiError(t("errors.streamCut"), 500);
}

export type TrendDirection = "new" | "up" | "flat" | "down";

export interface Trend {
  id: number;
  label: string;
  description: string;
  why_now: string;
  direction: TrendDirection;
  score: number;
  item_count: number;
  recent_count: number;
  previous_avg: number;
  sources_count: number;
  series: number[];
  first_seen: string;
  updated_at: string;
}

export interface TrendWithExamples {
  trend: Trend;
  examples: Material[];
}

export interface TrendDetail {
  trend: Trend;
  materials: Material[];
  ideas: IdeaWithSources[];
}

/** Word/PDF file built by the backend from the editor's current text. */
export async function exportScript(
  id: number,
  format: "docx" | "pdf",
  markdown: string,
): Promise<Blob> {
  const res = await fetch(`/api/scripts/${id}/export`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ format, markdown }),
  });
  if (!res.ok) {
    let detail = "";
    try {
      detail = ((await res.json()) as { detail?: string }).detail ?? "";
    } catch {
      /* not JSON */
    }
    throw new ApiError(detail || `Błąd ${res.status}`, res.status);
  }
  return res.blob();
}

export const content = {
  roughCuts: () => request<RoughCut[]>("/api/roughcuts"),
  roughCutDefaults: () => request<RoughCutDefaults>("/api/roughcuts/defaults"),
  createRoughCut: (body: {
    source_path: string;
    script_id?: number | null;
    max_pause_s?: number;
    padding_s?: number;
    remove_retakes: boolean;
    use_asr: boolean;
  }) => request<Job>("/api/roughcuts", { method: "POST", ...json(body) }),
  deleteRoughCut: (id: number) =>
    request<{ ok: boolean }>(`/api/roughcuts/${id}`, { method: "DELETE" }),
  planBroll: (id: number) =>
    request<Job>(`/api/roughcuts/${id}/broll`, { method: "POST" }),
  redoBroll: (
    id: number,
    n: number,
    kind?: BrollKind,
    video?: { at?: number; mode?: "clip" | "frame" },
  ) =>
    request<Job>(`/api/roughcuts/${id}/broll/${n}/redo`, {
      method: "POST",
      ...json({
        kind: kind ?? null,
        at: video?.at ?? null,
        mode: video?.mode ?? null,
      }),
    }),
  deleteBroll: (id: number, n: number) =>
    request<RoughCut>(`/api/roughcuts/${id}/broll/${n}`, { method: "DELETE" }),
  attachBrollFiles: (id: number, folder: string) =>
    request<{ matched: number[]; cut: RoughCut }>(
      `/api/roughcuts/${id}/broll/files`,
      { method: "POST", ...json({ folder }) },
    ),
  analyzeEditing: () =>
    request<Job>("/api/profile/editing", { method: "POST" }),
  titlePatterns: () => request<TitlePatterns>("/api/titles/patterns"),
  suggestTitles: (scriptId: number) =>
    request<Job>(`/api/scripts/${scriptId}/titles`, { method: "POST" }),
  thumbnailOptions: () => request<ThumbnailOptions>("/api/thumbnails/options"),
  thumbnails: (scriptId: number) =>
    request<Thumbnail[]>(`/api/scripts/${scriptId}/thumbnails`),
  designThumbnails: (
    scriptId: number,
    body: {
      background: { kind: BackgroundKind; path?: string; time_s?: number };
      title?: string;
    },
  ) =>
    request<Job>(`/api/scripts/${scriptId}/thumbnails`, {
      method: "POST",
      ...json(body),
    }),
  editThumbnail: (id: number, body: Partial<ThumbnailConcept>) =>
    request<Thumbnail>(`/api/thumbnails/${id}`, {
      method: "PUT",
      ...json(body),
    }),
  deleteThumbnail: (id: number) =>
    request<{ ok: boolean }>(`/api/thumbnails/${id}`, { method: "DELETE" }),
  uploadPhoto: (filename: string, contentBase64: string) =>
    request<{ path: string }>("/api/thumbnails/upload", {
      method: "POST",
      ...json({ filename, content_b64: contentBase64 }),
    }),
  framePreview: (path: string, timeS?: number) =>
    request<{ time_s: number; image: string }>("/api/thumbnails/frame", {
      method: "POST",
      ...json({ path, time_s: timeS }),
    }),
  imagegen: () => request<ImagegenStatus>("/api/imagegen"),
  installImagegen: (model: string) =>
    request<Job>("/api/imagegen/install", {
      method: "POST",
      ...json({ model }),
    }),
  removeImagegen: () =>
    request<{ ok: boolean }>("/api/imagegen", { method: "DELETE" }),
  trends: () => request<TrendWithExamples[]>("/api/trends"),
  trend: (id: number) => request<TrendDetail>(`/api/trends/${id}`),
  refreshTrends: () => request<Job>("/api/trends/refresh", { method: "POST" }),
  profiles: () => request<ProfileSummary[]>("/api/profiles"),
  analyzeStyle: () => request<Job>("/api/profile/style", { method: "POST" }),
  activateProfile: (id: number) =>
    request<{ ok: boolean }>(`/api/profiles/${id}/activate`, {
      method: "POST",
    }),
  deleteProfile: (id: number) =>
    request<{ ok: boolean }>(`/api/profiles/${id}`, { method: "DELETE" }),

  jobs: () => request<Job[]>("/api/jobs?limit=30"),
  cancelJob: (id: number) =>
    request<{ ok: boolean }>(`/api/jobs/${id}/cancel`, { method: "POST" }),

  profile: () => request<ProfileResponse>("/api/profile"),
  analyzeChannel: (url: string) =>
    request<Job>("/api/profile/analyze", { method: "POST", ...json({ url }) }),
  updateProfile: (body: ProfileUpdate) =>
    request<ChannelProfile>("/api/profile", { method: "PUT", ...json(body) }),

  sources: () => request<Source[]>("/api/sources"),
  discover: () => request<Job>("/api/sources/discover", { method: "POST" }),
  addSource: (url: string) =>
    request<Source>("/api/sources", { method: "POST", ...json({ url }) }),
  setSourceStatus: (id: number, status: Source["status"]) =>
    request<Source>(`/api/sources/${id}`, {
      method: "PATCH",
      ...json({ status }),
    }),

  startRun: () => request<Job>("/api/runs", { method: "POST" }),

  materials: (f: MaterialFilters) =>
    request<Material[]>(`/api/materials?${qs({ ...f })}`),

  ideas: (status: string) =>
    request<IdeaWithSources[]>(`/api/ideas?status=${status}`),
  setIdeaStatus: (
    id: number,
    status: "new" | "saved" | "rejected",
    reject_reason?: string,
  ) =>
    request<Idea>(`/api/ideas/${id}`, {
      method: "PATCH",
      ...json({ status, reject_reason }),
    }),

  scripts: () => request<ScriptSummary[]>("/api/scripts"),
  scriptDefaults: () => request<ScriptOptions>("/api/scripts/defaults"),
  createScript: (body: {
    idea_id?: number;
    title?: string;
    options: ScriptOptions;
  }) =>
    request<{ script: Script; job: Job }>("/api/scripts", {
      method: "POST",
      ...json(body),
    }),
  script: (id: number) => request<ScriptDetail>(`/api/scripts/${id}`),
  saveDraft: (
    id: number,
    body: { draft_md?: string; title?: string; status?: Script["status"] },
  ) => request<Script>(`/api/scripts/${id}`, { method: "PUT", ...json(body) }),
  saveVersion: (id: number, note?: string) =>
    request<ScriptVersionInfo>(`/api/scripts/${id}/versions`, {
      method: "POST",
      ...json({ note }),
    }),
  version: (id: number, number: number) =>
    request<ScriptVersionInfo & { content_md: string }>(
      `/api/scripts/${id}/versions/${number}`,
    ),
  regenerate: (id: number, options: ScriptOptions) =>
    request<Job>(`/api/scripts/${id}/regenerate`, {
      method: "POST",
      ...json(options),
    }),
  deleteScript: (id: number) =>
    request<{ ok: boolean }>(`/api/scripts/${id}`, { method: "DELETE" }),
};

export function thumbnailUrl(
  thumb: Thumbnail,
  size: "preview" | "full" = "preview",
  format: "png" | "jpg" = "png",
): string {
  return `/api/thumbnails/${thumb.id}/image?size=${size}&format=${format}&v=${thumb.version}`;
}

export async function thumbnailBlob(
  thumb: Thumbnail,
  format: "png" | "jpg",
): Promise<Blob> {
  const res = await fetch(thumbnailUrl(thumb, "full", format));
  if (!res.ok) throw new ApiError(t("thumbs.downloadError"), res.status);
  return res.blob();
}

export function brollImageUrl(
  cutId: number,
  item: BrollItem,
  size: "small" | "full" = "small",
): string {
  return `/api/roughcuts/${cutId}/broll/${item.n}/image?size=${size}&v=${encodeURIComponent(item.preview || item.file)}`;
}

export async function roughCutFile(
  id: number,
  kind: "xml" | "shotlist" | "broll/todo",
): Promise<Blob> {
  const res = await fetch(`/api/roughcuts/${id}/${kind}`);
  if (!res.ok) throw new ApiError(t("cut.downloadError"), res.status);
  return res.blob();
}

// ---------------- stage 7: voice and voice-over ----------------

export interface VoiceAddon {
  supported: boolean;
  base: boolean;
  installed: boolean;
  cuda: boolean | null;
  download_gb: number;
  size_gb: number;
  installing: boolean;
}

export interface VoiceSettings {
  exaggeration: number;
  cfg_weight: number;
  temperature: number;
}

export interface VoiceProfile {
  pending: { text: string } | null;
  consent: { verified_at: number; heard: string; text_score: number } | null;
  reference: { source: string; similarity: number; seconds: number } | null;
  lexicon: Record<string, string> | null;
  settings: Partial<VoiceSettings>;
  ready: boolean;
  /** The last typed-text try (the "Voice and avatar" tab). */
  try: {
    text: string;
    duration: number;
    video: boolean;
    youtube_id?: string | null;
    source_name?: string;
    start_s?: number;
    end_s?: number;
  } | null;
}

/** A talking-head fragment of the creator's own video (from the editing-style analysis). */
export interface AvatarFootage {
  youtube_id: string;
  title: string;
  start_s: number;
  end_s: number;
  seconds: number;
}

export interface VoiceStatus {
  addon: VoiceAddon;
  avatar: { installed: boolean; download_gb: number; installing: boolean };
  voice: VoiceProfile;
  busy: boolean;
  preview: boolean;
}

export interface SpeechChunk {
  n: number;
  text: string;
  spoken: string;
  section: string;
  pause_after: number;
}

export interface SpeechPlan {
  chunks: SpeechChunk[];
  chars: number;
  estimated_s: number;
  outline: boolean;
  pause_s: number;
}

export interface Voiceover {
  id: number;
  script_id: number;
  status: "processing" | "done" | "failed";
  settings: Record<string, number>;
  result: { duration?: number; chars?: number; timings?: { n: number; start: number; end: number }[] };
  avatar: {
    status?: "processing" | "preview" | "done" | "failed";
    error?: string;
    source_name?: string;
    duration?: number;
    start_s?: number;
    end_s?: number;
    youtube_id?: string | null;
  };
  rough_cut_id: number | null;
  error: string;
  created_at: string;
}

export interface RecordingBody {
  path?: string;
  filename?: string;
  content_b64?: string;
  start_s?: number;
}

export const voiceApi = {
  status: () => request<VoiceStatus>("/api/voice"),
  install: () => request<Job>("/api/voice/install", { method: "POST" }),
  removeAddon: () => request<{ ok: boolean }>("/api/voice/addon", { method: "DELETE" }),
  phrase: () => request<{ text: string }>("/api/voice/consent/phrase", { method: "POST" }),
  consent: (body: RecordingBody) => request<Job>("/api/voice/consent", { method: "POST", ...json(body) }),
  reference: (body: RecordingBody) => request<Job>("/api/voice/reference", { method: "POST", ...json(body) }),
  referenceFromVideo: (ownVideoId: number, startS: number) =>
    request<Job>("/api/voice/reference/own-video", {
      method: "POST",
      ...json({ own_video_id: ownVideoId, start_s: startS }),
    }),
  saveSettings: (body: VoiceSettings & { lexicon?: Record<string, string> }) =>
    request<VoiceProfile>("/api/voice/settings", { method: "PUT", ...json(body) }),
  defaultLexicon: () => request<Record<string, string>>("/api/voice/lexicon/default"),
  forget: () => request<{ ok: boolean }>("/api/voice", { method: "DELETE" }),
  speech: (scriptId: number) => request<SpeechPlan>(`/api/scripts/${scriptId}/speech`),
  preview: (scriptId: number) => request<Job>(`/api/scripts/${scriptId}/voice-preview`, { method: "POST" }),
  voiceovers: (scriptId: number) => request<Voiceover[]>(`/api/scripts/${scriptId}/voiceovers`),
  create: (scriptId: number) => request<Job>(`/api/scripts/${scriptId}/voiceovers`, { method: "POST" }),
  remove: (id: number) => request<{ ok: boolean }>(`/api/voiceovers/${id}`, { method: "DELETE" }),
  installAvatar: () => request<Job>("/api/voice/avatar/install", { method: "POST" }),
  tryText: (body: {
    text: string;
    avatar: boolean;
    youtube_id?: string;
    source_path?: string;
    start_s?: number;
    end_s?: number;
  }) => request<Job>("/api/voice/try", { method: "POST", ...json(body) }),
  avatarFootage: () => request<{ analyzed: boolean; items: AvatarFootage[] }>("/api/voice/avatar/footage"),
  avatar: (
    id: number,
    body: { source_path?: string; youtube_id?: string; preview: boolean; start_s: number; end_s: number },
  ) =>
    request<Job>(`/api/voiceovers/${id}/avatar`, { method: "POST", ...json(body) }),
};

export const voiceUrls = {
  reference: (v: string | number) => `/api/voice/reference/audio?v=${v}`,
  preview: (v: string | number) => `/api/voice/preview/audio?v=${v}`,
  audio: (id: number) => `/api/voiceovers/${id}/audio`,
  srt: (id: number) => `/api/voiceovers/${id}/srt`,
  tryAudio: (v: string | number) => `/api/voice/try/audio?v=${v}`,
  tryVideo: (v: string | number) => `/api/voice/try/video?v=${v}`,
  avatarPreview: (id: number, v: string | number) => `/api/voiceovers/${id}/avatar/preview?v=${v}`,
};
