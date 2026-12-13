import clsx from "clsx";
import {
  Mic,
  FileText,
  LayoutDashboard,
  Lightbulb,
  Monitor,
  Moon,
  Newspaper,
  PlaySquare,
  Settings,
  Sun,
  TrendingUp,
  Tv,
  Scissors,
  type LucideIcon,
} from "lucide-react";
import { NavLink, Outlet } from "react-router";
import { t } from "../i18n";
import { useTheme, type Theme } from "../lib/theme";
import { useLiveEvents } from "../lib/events";
import AiStatusBadge from "./AiStatusBadge";
import CloseDialog from "./CloseDialog";
import JobBar from "./JobBar";
import ProfileSwitcher from "./ProfileSwitcher";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
}

const groups: NavItem[][] = [
  [
    { to: "/", label: t("nav.dashboard"), icon: LayoutDashboard },
    { to: "/pomysly", label: t("nav.ideas"), icon: Lightbulb },
    { to: "/scenariusze", label: t("nav.scripts"), icon: FileText },
    { to: "/montaz", label: t("nav.cut"), icon: Scissors },
  ],
  [
    { to: "/nowosci", label: t("nav.news"), icon: Newspaper },
    { to: "/filmy", label: t("nav.videos"), icon: PlaySquare },
    { to: "/trendy", label: t("nav.trends"), icon: TrendingUp },
    { to: "/kanal", label: t("nav.channel"), icon: Tv },
    { to: "/glos", label: t("nav.voice"), icon: Mic },
  ],
  [{ to: "/ustawienia", label: t("nav.settings"), icon: Settings }],
];

const themes: { value: Theme; label: string; icon: LucideIcon }[] = [
  { value: "light", label: t("theme.light"), icon: Sun },
  { value: "dark", label: t("theme.dark"), icon: Moon },
  { value: "system", label: t("theme.system"), icon: Monitor },
];

export default function Layout() {
  const [theme, setTheme] = useTheme();
  useLiveEvents();

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <img src="/favicon.svg" alt="" className="h-8 w-8" />
          <div>
            <div className="font-semibold leading-tight">{t("app.name")}</div>
            <div className="text-xs muted">{t("app.tagline")}</div>
          </div>
        </div>

        <ProfileSwitcher />

        <nav className="flex-1 space-y-4 overflow-y-auto px-3" aria-label={t("nav.mainMenu")}>
          {groups.map((group, i) => (
            <ul key={i} className={clsx("space-y-0.5", i > 0 && "border-t border-zinc-200 pt-4 dark:border-zinc-800")}>
              {group.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.to === "/"}
                    className={({ isActive }) =>
                      clsx(
                        "flex items-center gap-3 rounded-lg px-3 py-2 text-[15px] transition-colors",
                        isActive
                          ? "bg-accent-50 font-medium text-accent-700 dark:bg-accent-600/15 dark:text-accent-100"
                          : "text-zinc-700 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-800",
                      )
                    }
                  >
                    <item.icon className="h-[18px] w-[18px]" aria-hidden />
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
          ))}
        </nav>

        <div className="space-y-3 border-t border-zinc-200 p-3 dark:border-zinc-800">
          <AiStatusBadge />
          <div className="flex rounded-lg bg-zinc-100 p-0.5 dark:bg-zinc-800" role="group" aria-label={t("theme.label")}>
            {themes.map((th) => (
              <button
                key={th.value}
                type="button"
                title={th.label}
                aria-label={th.label}
                aria-pressed={theme === th.value}
                onClick={() => setTheme(th.value)}
                className={clsx(
                  "flex flex-1 items-center justify-center rounded-md py-1.5",
                  theme === th.value
                    ? "bg-white shadow-sm dark:bg-zinc-700"
                    : "text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200",
                )}
              >
                <th.icon className="h-4 w-4" aria-hidden />
              </button>
            ))}
          </div>
        </div>
      </aside>

      <main className="min-w-0 flex-1">
        <JobBar />
        <div className="mx-auto max-w-5xl px-8 py-8">
          <Outlet />
        </div>
      </main>
      <CloseDialog />
    </div>
  );
}
