import clsx from "clsx";
import { Link } from "react-router";
import { t } from "../i18n";
import { useAiHealth, type AiHealth } from "../lib/queries";

const config: Record<AiHealth, { label: string; dot: string }> = {
  loading: { label: t("status.checking"), dot: "bg-zinc-400" },
  backend_down: { label: t("status.backendDown"), dot: "bg-red-500" },
  no_ollama: { label: t("status.aiNoOllama"), dot: "bg-red-500" },
  missing_models: { label: t("status.aiMissingModels"), dot: "bg-amber-500" },
  ready: { label: t("status.aiReady"), dot: "bg-emerald-500" },
};

export default function AiStatusBadge() {
  const health = useAiHealth();
  const { label, dot } = config[health];
  return (
    <Link
      to="/ustawienia/ai"
      className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm hover:bg-zinc-100 dark:hover:bg-zinc-800"
      title={t("common.goToSettings")}
    >
      <span className={clsx("h-2.5 w-2.5 shrink-0 rounded-full", dot)} aria-hidden />
      <span className="truncate">{label}</span>
    </Link>
  );
}
