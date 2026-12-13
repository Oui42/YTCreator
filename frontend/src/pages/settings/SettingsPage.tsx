import clsx from "clsx";
import { Database } from "lucide-react";
import { NavLink, Navigate, useParams } from "react-router";
import EmptyState from "../../components/EmptyState";
import PageHeader from "../../components/PageHeader";
import { t } from "../../i18n";
import AiHardwareTab from "./AiHardwareTab";
import AppTab from "./AppTab";
import ChannelsTab from "./ChannelsTab";
import ScheduleTab from "./ScheduleTab";
import SourcesTab from "./SourcesTab";
import YouTubeApiTab from "./YouTubeApiTab";

const tabs = [
  { id: "ai", label: t("settings.tabs.ai") },
  { id: "aplikacja", label: t("settings.tabs.app") },
  { id: "kanal", label: t("settings.tabs.channel") },
  { id: "zrodla", label: t("settings.tabs.sources") },
  { id: "harmonogram", label: t("settings.tabs.schedule") },
  { id: "youtube", label: t("settings.tabs.youtube") },
  { id: "dane", label: t("settings.tabs.data") },
];

export default function SettingsPage() {
  const { tab = "ai" } = useParams();
  if (!tabs.some((x) => x.id === tab)) return <Navigate to="/ustawienia/ai" replace />;

  return (
    <>
      <PageHeader title={t("settings.title")} subtitle={t("settings.subtitle")} />
      <nav className="mb-6 flex gap-1 border-b border-zinc-200 dark:border-zinc-800" aria-label={t("settings.title")}>
        {tabs.map((x) => (
          <NavLink
            key={x.id}
            to={`/ustawienia/${x.id}`}
            className={({ isActive }) =>
              clsx(
                "-mb-px border-b-2 px-4 py-2.5 text-[15px]",
                isActive
                  ? "border-accent-600 font-medium text-accent-700 dark:text-accent-100"
                  : "border-transparent muted hover:text-zinc-800 dark:hover:text-zinc-200",
              )
            }
          >
            {x.label}
          </NavLink>
        ))}
      </nav>
      {tab === "ai" && <AiHardwareTab />}
      {tab === "aplikacja" && <AppTab />}
      {tab === "kanal" && <ChannelsTab />}
      {tab === "zrodla" && <SourcesTab />}
      {tab === "harmonogram" && <ScheduleTab />}
      {tab === "youtube" && <YouTubeApiTab />}
      {tab === "dane" && <EmptyState icon={Database} text={t("settings.dataTab")} />}
    </>
  );
}
