import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Download,
  Gauge,
  HardDrive,
  Loader2,
  MemoryStick,
  Pencil,
  Play,
  RotateCcw,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { t } from "../../i18n";
import {
  api,
  pullModel,
  type AiStatus,
  type BenchmarkResult,
  type Role,
  type RoleStatus,
} from "../../lib/api";
import { queryKeys, useAiStatus, useHardware } from "../../lib/queries";
import AsrSection from "./AsrSection";
import ImagegenSection from "./ImagegenSection";
import VoiceAddonSection from "./VoiceAddonSection";

function Section({ title, help, children, aside }: { title: string; help?: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="card">
      <div className="mb-4 flex items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">{title}</h2>
          {help && <p className="mt-1 text-sm muted">{help}</p>}
        </div>
        {aside}
      </div>
      {children}
    </section>
  );
}

function ErrorText({ children }: { children: ReactNode }) {
  return (
    <p className="mt-3 flex items-start gap-2 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700 dark:bg-red-950/40 dark:text-red-300">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      {children}
    </p>
  );
}

export default function AiHardwareTab() {
  const { data, isLoading, isError, refetch } = useAiStatus();

  if (isLoading) {
    return (
      <div className="flex items-center gap-2 muted">
        <Loader2 className="h-4 w-4 animate-spin" /> {t("status.checking")}
      </div>
    );
  }
  if (isError || !data) {
    return (
      <div className="card">
        <ErrorText>{t("status.backendDown")}</ErrorText>
        <button className="btn-secondary mt-4" onClick={() => refetch()}>
          {t("common.retry")}
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <OllamaSection status={data} />
      <HardwareSection />
      <ProfileSection status={data} />
      <ModelsSection status={data} />
      <AsrSection />
      <ImagegenSection />
      <VoiceAddonSection />
    </div>
  );
}

/* ---------------- Ollama ---------------- */

export function OllamaSection({ status }: { status: AiStatus }) {
  const qc = useQueryClient();
  const start = useMutation({
    mutationFn: api.startOllama,
    onSettled: () => qc.invalidateQueries({ queryKey: queryKeys.ai }),
  });
  const running = status.ollama.running;

  return (
    <Section
      title={t("settings.ollama.title")}
      help={t("settings.ollama.help")}
      aside={
        !running && (
          <button className="btn-primary shrink-0" onClick={() => start.mutate()} disabled={start.isPending}>
            {start.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
            {start.isPending ? t("settings.ollama.starting") : t("settings.ollama.start")}
          </button>
        )
      }
    >
      <div className="flex items-center gap-2.5">
        <span className={clsx("h-2.5 w-2.5 rounded-full", running ? "bg-emerald-500" : "bg-red-500")} aria-hidden />
        <span className="font-medium">
          {running
            ? t("settings.ollama.running", { version: status.ollama.version ?? "?" })
            : t("settings.ollama.stopped")}
        </span>
      </div>
      {start.isError && <ErrorText>{(start.error as Error).message}</ErrorText>}
      {start.data && !start.data.running && <ErrorText>{t("settings.ollama.notInstalled")}</ErrorText>}
    </Section>
  );
}

/* ---------------- Hardware ---------------- */

export function HardwareSection() {
  const { data: hw } = useHardware();
  if (!hw) return null;
  const gpu = hw.best_gpu;
  const items = [
    { icon: Cpu, label: t("settings.hardware.cpu"), value: hw.cpu_name, sub: `${hw.cpu_cores} rdzeni / ${hw.cpu_threads} wątków` },
    { icon: MemoryStick, label: t("settings.hardware.ram"), value: `${Math.round(hw.ram_gb)} GB`, sub: null },
    {
      icon: HardDrive,
      label: t("settings.hardware.gpu"),
      value: gpu ? gpu.name : t("settings.hardware.noGpu"),
      sub: gpu?.vram_mb ? `${Math.round(gpu.vram_mb / 1024)} GB ${t("settings.hardware.vram")}` : null,
    },
  ];
  return (
    <Section title={t("settings.hardware.title")}>
      <dl className="grid gap-4 sm:grid-cols-3">
        {items.map((it) => (
          <div key={it.label} className="rounded-lg bg-zinc-50 p-4 dark:bg-zinc-800/60">
            <dt className="flex items-center gap-2 text-sm muted">
              <it.icon className="h-4 w-4" aria-hidden /> {it.label}
            </dt>
            <dd className="mt-1.5 font-medium">{it.value}</dd>
            {it.sub && <dd className="text-sm muted">{it.sub}</dd>}
          </div>
        ))}
      </dl>
    </Section>
  );
}

/* ---------------- Profile ---------------- */

function overridesOf(status: AiStatus): Partial<Record<Role, string>> {
  const out: Partial<Record<Role, string>> = {};
  for (const r of status.roles) if (r.custom) out[r.role] = r.model;
  return out;
}

export function ProfileSection({ status }: { status: AiStatus }) {
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: (profileId: string | null) => api.saveAi(profileId, overridesOf(status)),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.ai }),
  });
  const selected = status.profile_is_auto ? "auto" : status.profile_id;
  const recommended = status.profiles.find((p) => p.id === status.recommended_id);

  return (
    <Section title={t("settings.profile.title")} help={t("settings.profile.help")}>
      <div className="space-y-2" role="radiogroup" aria-label={t("settings.profile.title")}>
        <ProfileOption
          checked={selected === "auto"}
          onSelect={() => save.mutate(null)}
          title={t("settings.profile.auto")}
          description={`${recommended?.name_pl ?? ""} — ${t("settings.profile.because", { reason: status.recommended_reason })}`}
        />
        {status.profiles.map((p) => (
          <ProfileOption
            key={p.id}
            checked={selected === p.id}
            onSelect={() => save.mutate(p.id)}
            title={p.name_pl}
            badge={p.id === status.recommended_id ? t("settings.profile.recommended") : undefined}
            description={p.description_pl}
            meta={`${t("settings.profile.speed")}: ${p.speed_pl} · ${t("settings.profile.quality")}: ${p.quality_pl}`}
          />
        ))}
      </div>
      {save.isError && <ErrorText>{(save.error as Error).message}</ErrorText>}
    </Section>
  );
}

function ProfileOption(props: {
  checked: boolean;
  onSelect: () => void;
  title: string;
  description: string;
  badge?: string;
  meta?: string;
}) {
  return (
    <label
      className={clsx(
        "flex cursor-pointer items-start gap-3 rounded-lg border p-3.5 transition-colors",
        props.checked
          ? "border-accent-500 bg-accent-50/60 dark:bg-accent-600/10"
          : "border-zinc-200 hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-800/50",
      )}
    >
      <input type="radio" className="mt-1 accent-accent-600" checked={props.checked} onChange={props.onSelect} />
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2 font-medium">
          {props.title}
          {props.badge && (
            <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-200">
              {props.badge}
            </span>
          )}
        </div>
        <p className="text-sm muted">{props.description}</p>
        {props.meta && <p className="mt-0.5 text-xs muted">{props.meta}</p>}
      </div>
    </label>
  );
}

/* ---------------- Models ---------------- */

interface PullState {
  percent: number | null;
  status: string;
  error?: string;
}

export function ModelsSection({ status }: { status: AiStatus }) {
  const qc = useQueryClient();
  const [pulls, setPulls] = useState<Record<string, PullState>>({});
  const running = status.ollama.running;

  async function download(model: string) {
    setPulls((p) => ({ ...p, [model]: { percent: null, status: t("settings.models.downloading") } }));
    try {
      await pullModel(model, (ev) => {
        setPulls((p) => {
          if (ev.error) return { ...p, [model]: { percent: null, status: "", error: ev.error } };
          if (ev.done) {
            const { [model]: _done, ...rest } = p;
            return rest;
          }
          const percent = ev.total ? Math.round(((ev.completed ?? 0) / ev.total) * 100) : (p[model]?.percent ?? null);
          return { ...p, [model]: { percent, status: ev.status ?? "" } };
        });
      });
    } catch (e) {
      setPulls((p) => ({ ...p, [model]: { percent: null, status: "", error: (e as Error).message } }));
    }
    await qc.invalidateQueries({ queryKey: queryKeys.ai });
  }

  const required = status.roles.filter((r) => !r.optional || r.installed);
  const missing = [...new Set(required.filter((r) => !r.installed).map((r) => r.model))];
  const missingSize = required
    .filter((r, i, arr) => !r.installed && arr.findIndex((x) => x.model === r.model) === i)
    .reduce((sum, r) => sum + (r.size_gb ?? 0), 0);
  const anyPulling = Object.values(pulls).some((p) => !p.error);

  async function downloadAll() {
    for (const m of missing) await download(m);
  }

  return (
    <Section
      title={t("settings.models.title")}
      help={running ? t("settings.models.help") : t("settings.models.needOllama")}
      aside={
        running &&
        missing.length > 0 && (
          <button className="btn-primary shrink-0" onClick={downloadAll} disabled={anyPulling}>
            <Download className="h-4 w-4" />
            {t("settings.models.downloadAll", { size: missingSize.toFixed(1) })}
          </button>
        )
      }
    >
      <ul className="divide-y divide-zinc-200 dark:divide-zinc-800">
        {status.roles.map((r) => (
          <ModelRow
            key={r.role}
            role={r}
            status={status}
            running={running}
            pull={pulls[r.model]}
            onDownload={() => download(r.model)}
          />
        ))}
      </ul>
    </Section>
  );
}

function ModelRow({
  role,
  status,
  running,
  pull,
  onDownload,
}: {
  role: RoleStatus;
  status: AiStatus;
  running: boolean;
  pull?: PullState;
  onDownload: () => void;
}) {
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(role.model);
  const pulling = pull && !pull.error;

  const saveModel = useMutation({
    mutationFn: (model: string | null) => {
      const overrides: Partial<Record<Role, string | null>> = overridesOf(status);
      overrides[role.role] = model;
      return api.saveAi(status.profile_is_auto ? null : status.profile_id, overrides);
    },
    onSuccess: () => {
      setEditing(false);
      qc.invalidateQueries({ queryKey: queryKeys.ai });
    },
  });

  const bench = useMutation({
    mutationFn: () => api.benchmark(role.role),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.ai }),
  });
  const result = bench.data ?? role.benchmark;

  return (
    <li className="py-4 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1">
          <div className="font-medium">{t(`settings.roleNames.${role.role}`)}</div>
          {!editing ? (
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-sm">
              <code className="rounded bg-zinc-100 px-1.5 py-0.5 text-[13px] dark:bg-zinc-800">{role.model}</code>
              {role.custom && <span className="text-xs muted">({t("settings.models.custom")})</span>}
              {role.size_gb != null && <span className="muted">{role.size_gb} GB</span>}
              {role.note && <span className="muted">· {role.note}</span>}
            </div>
          ) : (
            <form
              className="mt-2 flex flex-wrap items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                saveModel.mutate(draft.trim() || null);
              }}
            >
              <input
                className="input max-w-xs"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                placeholder={t("settings.models.modelPlaceholder")}
                list={`models-${role.role}`}
                autoFocus
              />
              <datalist id={`models-${role.role}`}>
                {status.installed_models.map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
              <button type="submit" className="btn-primary" disabled={saveModel.isPending}>
                {t("common.save")}
              </button>
              <button type="button" className="btn-ghost" onClick={() => setEditing(false)}>
                {t("common.cancel")}
              </button>
            </form>
          )}
        </div>

        <div className="flex items-center gap-2">
          {role.installed ? (
            <span className="flex items-center gap-1.5 text-sm text-emerald-700 dark:text-emerald-400">
              <CheckCircle2 className="h-4 w-4" aria-hidden /> {t("settings.models.installed")}
            </span>
          ) : (
            <span className="text-sm text-amber-700 dark:text-amber-400">{t("settings.models.missing")}</span>
          )}
          {running && !role.installed && (
            <button className="btn-secondary" onClick={onDownload} disabled={pulling}>
              {pulling ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
              {t("settings.models.download")}
            </button>
          )}
          {running && role.installed && (
            <button className="btn-secondary" onClick={() => bench.mutate()} disabled={bench.isPending}>
              {bench.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Gauge className="h-4 w-4" />}
              {bench.isPending ? t("settings.models.testing") : t("settings.models.test")}
            </button>
          )}
          {!editing && (
            <button
              className="btn-ghost px-2"
              title={t("settings.models.change")}
              aria-label={t("settings.models.change")}
              onClick={() => {
                setDraft(role.model);
                setEditing(true);
              }}
            >
              <Pencil className="h-4 w-4" />
            </button>
          )}
          {role.custom && !editing && (
            <button
              className="btn-ghost px-2"
              title={t("settings.models.reset")}
              aria-label={t("settings.models.reset")}
              onClick={() => saveModel.mutate(null)}
            >
              <RotateCcw className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {pulling && (
        <div className="mt-3">
          <div className="h-2 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
            <div
              className={clsx("h-full bg-accent-600 transition-all", pull.percent == null && "w-1/3 animate-pulse")}
              style={pull.percent != null ? { width: `${pull.percent}%` } : undefined}
            />
          </div>
          <div className="mt-1 text-xs muted">
            {pull.percent != null ? `${pull.percent}% · ` : ""}
            {pull.status}
          </div>
        </div>
      )}
      {pull?.error && <ErrorText>{pull.error}</ErrorText>}
      {bench.isError && <ErrorText>{(bench.error as Error).message}</ErrorText>}
      {saveModel.isError && <ErrorText>{(saveModel.error as Error).message}</ErrorText>}
      {result && role.installed && <BenchmarkView role={role.role} result={result} />}
    </li>
  );
}

function BenchmarkView({ role, result }: { role: Role; result: BenchmarkResult }) {
  const gpu =
    result.gpu_fraction == null
      ? null
      : result.gpu_fraction >= 0.99
        ? { text: t("settings.models.onGpu"), cls: "text-emerald-700 dark:text-emerald-400" }
        : result.gpu_fraction > 0
          ? { text: t("settings.models.partlyCpu"), cls: "text-amber-700 dark:text-amber-400" }
          : { text: t("settings.models.onCpu"), cls: "muted" };

  let speed: string | null = null;
  if (role !== "embed" && result.tokens_per_s != null) {
    const tps = result.tokens_per_s;
    const label = tps >= 30 ? t("settings.models.speedFast") : tps >= 10 ? t("settings.models.speedOk") : t("settings.models.speedSlow");
    speed = `${label} (${t("settings.models.tps", { tps })})`;
  } else if (role === "embed") {
    speed = t("settings.models.embedTime", { s: result.total_s });
  }

  return (
    <div className="mt-3 rounded-lg bg-zinc-50 p-3 text-sm dark:bg-zinc-800/60">
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        {speed && <span className="font-medium">{speed}</span>}
        {gpu && <span className={gpu.cls}>{gpu.text}</span>}
      </div>
      {result.sample && (
        <details className="mt-2">
          <summary className="cursor-pointer muted">{t("settings.models.sample")}</summary>
          <p className="mt-2 whitespace-pre-wrap">{result.sample}</p>
        </details>
      )}
    </div>
  );
}
