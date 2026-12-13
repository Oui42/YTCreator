import { useMutation } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, Cpu, Rocket, Sparkles, Tv, UserRoundCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { ErrorNote, ProgressBar, Spinner } from "../components/ui";
import { t } from "../i18n";
import { content } from "../lib/api";
import { useActiveJob, useLastJob, useProfile } from "../lib/events";
import { useAiStatus } from "../lib/queries";
import { ProfileEditor } from "./ChannelPage";
import { HardwareSection, ModelsSection, OllamaSection } from "./settings/AiHardwareTab";

export const WIZARD_DISMISSED = "ytc.wizardDismissed";

const STEPS = [
  { id: "ai", icon: Cpu },
  { id: "channel", icon: Tv },
  { id: "profile", icon: UserRoundCheck },
  { id: "start", icon: Rocket },
] as const;

type StepId = (typeof STEPS)[number]["id"];

/** First run (and "Dodaj kanał"): AI setup → channel link → profile → sources and the first analysis. */
export default function WizardPage() {
  const [params] = useSearchParams();
  const adding = params.get("nowy") === "1";
  const ai = useAiStatus();
  const profileQ = useProfile();
  const profile = profileQ.data?.profile;
  const aiReady = !!ai.data?.ollama.running && !!ai.data?.roles.every((r) => r.installed);
  const [step, setStep] = useState<StepId | null>(null);

  // start at the first step that is not done yet
  useEffect(() => {
    if (step || ai.isLoading || profileQ.isLoading) return;
    if (!aiReady) setStep("ai");
    else if (adding || !profile) setStep("channel");
    else if (profile.status !== "active") setStep("profile");
    else setStep("start");
  }, [step, ai.isLoading, profileQ.isLoading, aiReady, adding, profile]);

  useEffect(() => localStorage.setItem(WIZARD_DISMISSED, "1"), []);

  if (!step) return <Spinner />;
  const index = STEPS.findIndex((s) => s.id === step);

  return (
    <div className="mx-auto max-w-3xl">
      <header className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight">{t(adding ? "wizard.titleAdd" : "wizard.title")}</h1>
        <p className="mt-1 muted">{t("wizard.subtitle")}</p>
      </header>
      <ol className="mb-8 grid grid-cols-4 gap-2" aria-label={t("wizard.stepsLabel")}>
        {STEPS.map((s, i) => {
          const Icon = i < index ? Check : s.icon;
          return (
            <li
              key={s.id}
              aria-current={i === index ? "step" : undefined}
              className={clsx(
                "flex items-center gap-2 rounded-lg border px-3 py-2 text-sm",
                i === index
                  ? "border-accent-500 bg-accent-50 font-medium text-accent-700 dark:bg-accent-600/15 dark:text-accent-100"
                  : i < index
                    ? "border-emerald-200 text-emerald-700 dark:border-emerald-500/30 dark:text-emerald-300"
                    : "border-zinc-200 muted dark:border-zinc-800",
              )}
            >
              <Icon className="h-4 w-4 shrink-0" aria-hidden />
              <span className="truncate">
                {i + 1}. {t(`wizard.steps.${s.id}`)}
              </span>
            </li>
          );
        })}
      </ol>

      {step === "ai" && <AiStep ready={aiReady} onNext={() => setStep(adding || !profile ? "channel" : "profile")} />}
      {step === "channel" && <ChannelStep adding={adding} onDone={() => setStep("profile")} />}
      {step === "profile" && profileQ.data && profile && (
        <div>
          <p className="mb-4 text-[15px]">{t("wizard.profileIntro", { name: profile.name })}</p>
          <ProfileEditor
            data={profileQ.data}
            profile={profile}
            confirmLabel={t("wizard.confirmProfile")}
            onConfirmed={() => setStep("start")}
          />
        </div>
      )}
      {step === "start" && <StartStep />}
    </div>
  );
}

function AiStep({ ready, onNext }: { ready: boolean; onNext: () => void }) {
  const { data } = useAiStatus();
  if (!data) return <Spinner />;
  return (
    <div className="space-y-6">
      <p className="text-[15px]">{t("wizard.aiIntro")}</p>
      <HardwareSection />
      <OllamaSection status={data} />
      {!data.ollama.running && (
        <p className="text-sm muted">
          {t("wizard.ollamaHelp")}{" "}
          <a href="https://ollama.com/download" target="_blank" rel="noreferrer noopener" className="underline">
            ollama.com/download
          </a>
        </p>
      )}
      <ModelsSection status={data} />
      <div className="flex items-center gap-3">
        <button type="button" className="btn-primary" disabled={!ready} onClick={onNext}>
          {t("wizard.next")}
        </button>
        {!ready && <span className="text-sm muted">{t("wizard.aiWaiting")}</span>}
      </div>
    </div>
  );
}

function ChannelStep({ adding, onDone }: { adding: boolean; onDone: () => void }) {
  const [url, setUrl] = useState("");
  const job = useActiveJob("channel");
  const last = useLastJob("channel");
  const start = useMutation({ mutationFn: () => content.analyzeChannel(url.trim()) });
  const startedId = start.data?.id;

  useEffect(() => {
    if (startedId !== undefined && last?.id === startedId && last.status === "done") onDone();
  }, [startedId, last, onDone]);

  return (
    <section className="card p-8">
      <h2 className="text-xl font-semibold">{t(adding ? "pages.channel.addAnotherTitle" : "pages.channel.addTitle")}</h2>
      <p className="mt-2 muted">{t("pages.channel.addText")}</p>
      <form
        className="mt-6 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (url.trim()) start.mutate();
        }}
      >
        <input
          className="input text-[15px]"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder={t("pages.channel.urlPlaceholder")}
          aria-label={t("pages.channel.urlLabel")}
          disabled={!!job}
          autoFocus
        />
        <button type="submit" className="btn-primary shrink-0" disabled={!!job || !url.trim() || start.isPending}>
          {job ? <Spinner /> : <Sparkles className="h-4 w-4" aria-hidden />}
          {job ? t("pages.channel.analyzing") : t("pages.channel.analyze")}
        </button>
      </form>
      {job && (
        <div className="mt-5">
          <ProgressBar value={job.progress} />
          <p className="mt-2 text-sm muted">{job.message}</p>
          <p className="mt-1 text-xs muted">{t("wizard.channelTime")}</p>
        </div>
      )}
      <div className="mt-4">
        <ErrorNote error={start.error} />
        {!job && last?.status === "failed" && <ErrorNote error={last.error} />}
      </div>
    </section>
  );
}

function StartStep() {
  const navigate = useNavigate();
  const job = useActiveJob("run");
  const last = useLastJob("run");
  const profile = useProfile().data?.profile;
  const start = useMutation({ mutationFn: content.startRun });
  const done = !job && !!profile?.last_run_at;

  return (
    <section className="card p-8">
      <h2 className="text-xl font-semibold">{t(done ? "wizard.doneTitle" : "wizard.startTitle")}</h2>
      <p className="mt-2 text-[15px]">{t(done ? "wizard.doneText" : "wizard.startText")}</p>
      {job ? (
        <div className="mt-5">
          <ProgressBar value={job.progress} />
          <p className="mt-2 text-sm muted">{job.message}</p>
          <p className="mt-3 text-sm">{t("wizard.background")}</p>
        </div>
      ) : (
        !done && (
          <button type="button" className="btn-primary mt-5" disabled={start.isPending} onClick={() => start.mutate()}>
            {start.isPending ? <Spinner /> : <Rocket className="h-4 w-4" aria-hidden />}
            {t("wizard.startRun")}
          </button>
        )
      )}
      <div className="mt-4">
        <ErrorNote error={start.error} />
        {!job && last?.status === "failed" && <ErrorNote error={last.error} />}
      </div>
      <div className="mt-6 flex flex-wrap gap-2 border-t border-zinc-200 pt-4 dark:border-zinc-800">
        <button type="button" className={done ? "btn-primary" : "btn-secondary"} onClick={() => void navigate("/")}>
          {t("wizard.toDashboard")}
        </button>
        {done && (
          <Link to="/pomysly" className="btn-secondary">
            {t("wizard.toIdeas")}
          </Link>
        )}
      </div>
    </section>
  );
}
