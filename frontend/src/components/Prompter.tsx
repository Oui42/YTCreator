import clsx from "clsx";
import { FlipHorizontal2, Maximize2, Minus, Pause, Play, Plus, RotateCcw, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { t } from "../i18n";
import { prompterBlocks, wordCount } from "../lib/prompter";

const SETTINGS_KEY = "ytc.prompter";

interface Settings {
  size: number; // px
  wpm: number; // words per minute
  mirror: boolean;
  cues: boolean;
}

function loadSettings(): Settings {
  const fallback: Settings = { size: 44, wpm: 140, mirror: false, cues: false };
  try {
    return { ...fallback, ...(JSON.parse(localStorage.getItem(SETTINGS_KEY) ?? "{}") as Partial<Settings>) };
  } catch {
    return fallback;
  }
}

function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Full-screen teleprompter: scrolls at a reading speed, Space pauses, arrows change speed, Esc closes. */
export default function Prompter({ markdown, onClose }: { markdown: string; onClose: () => void }) {
  const [settings, setSettings] = useState<Settings>(loadSettings);
  const [playing, setPlaying] = useState(false);
  const [progress, setProgress] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const blocks = useMemo(() => prompterBlocks(markdown, settings.cues), [markdown, settings.cues]);
  const words = useMemo(() => wordCount(blocks), [blocks]);
  const totalSeconds = (words / settings.wpm) * 60;

  const update = useCallback((patch: Partial<Settings>) => {
    setSettings((s) => {
      const next = { ...s, ...patch };
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(next));
      return next;
    });
  }, []);

  // scroll speed in px/s so that the whole text takes words / wpm minutes
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    let last = performance.now();
    let carry = 0;
    const step = (now: number) => {
      const el = scroller.current;
      if (el) {
        const distance = el.scrollHeight - el.clientHeight;
        const pxPerSecond = totalSeconds > 0 ? distance / totalSeconds : 0;
        carry += (pxPerSecond * (now - last)) / 1000;
        const whole = Math.floor(carry);
        if (whole) {
          el.scrollTop += whole;
          carry -= whole;
        }
        if (el.scrollTop >= distance - 1) setPlaying(false);
      }
      last = now;
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [playing, totalSeconds]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      else if (e.key === " ") {
        e.preventDefault();
        setPlaying((p) => !p);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        update({ wpm: Math.min(260, settings.wpm + 10) });
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        update({ wpm: Math.max(60, settings.wpm - 10) });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, settings.wpm, update]);

  const onScroll = () => {
    const el = scroller.current;
    if (!el) return;
    const distance = el.scrollHeight - el.clientHeight;
    setProgress(distance > 0 ? el.scrollTop / distance : 0);
  };

  const restart = () => {
    setPlaying(false);
    if (scroller.current) scroller.current.scrollTop = 0;
  };

  return (
    <div ref={root} className="fixed inset-0 z-50 flex flex-col bg-black text-white" role="dialog" aria-modal="true" aria-label={t("prompter.title")}>
      <div className="flex flex-wrap items-center gap-2 border-b border-white/10 px-4 py-2 text-sm">
        <button type="button" className="prompter-btn" onClick={() => setPlaying((p) => !p)} aria-pressed={playing}>
          {playing ? <Pause className="h-4 w-4" aria-hidden /> : <Play className="h-4 w-4" aria-hidden />}
          {playing ? t("prompter.pause") : t("prompter.play")}
        </button>
        <button type="button" className="prompter-btn" onClick={restart} title={t("prompter.restart")}>
          <RotateCcw className="h-4 w-4" aria-hidden />
        </button>
        <span className="ml-2 text-white/60">{t("prompter.speed")}</span>
        <button type="button" className="prompter-btn" onClick={() => update({ wpm: Math.max(60, settings.wpm - 10) })} aria-label={t("prompter.slower")}>
          <Minus className="h-4 w-4" aria-hidden />
        </button>
        <span className="w-24 text-center tabular-nums">{t("prompter.wpm", { n: settings.wpm })}</span>
        <button type="button" className="prompter-btn" onClick={() => update({ wpm: Math.min(260, settings.wpm + 10) })} aria-label={t("prompter.faster")}>
          <Plus className="h-4 w-4" aria-hidden />
        </button>
        <label className="ml-2 flex items-center gap-2 text-white/80">
          {t("prompter.size")}
          <input type="range" min={24} max={96} step={2} value={settings.size} onChange={(e) => update({ size: Number(e.target.value) })} />
        </label>
        <button type="button" className="prompter-btn" aria-pressed={settings.mirror} onClick={() => update({ mirror: !settings.mirror })} title={t("prompter.mirrorHelp")}>
          <FlipHorizontal2 className="h-4 w-4" aria-hidden />
          {t("prompter.mirror")}
        </button>
        <label className="flex items-center gap-2 text-white/80">
          <input type="checkbox" checked={settings.cues} onChange={(e) => update({ cues: e.target.checked })} />
          {t("prompter.cues")}
        </label>
        <span className="ml-auto tabular-nums text-white/60">
          {clock(progress * totalSeconds)} / {clock(totalSeconds)}
        </span>
        <button type="button" className="prompter-btn" onClick={() => void root.current?.requestFullscreen?.()} title={t("prompter.fullscreen")}>
          <Maximize2 className="h-4 w-4" aria-hidden />
        </button>
        <button type="button" className="prompter-btn" onClick={onClose} aria-label={t("common.close")}>
          <X className="h-4 w-4" aria-hidden />
        </button>
      </div>
      <div className="relative flex-1 overflow-hidden">
        {/* reading line */}
        <div className="pointer-events-none absolute inset-x-0 top-1/3 z-10 border-t-2 border-accent-500/70" aria-hidden />
        <div
          ref={scroller}
          onScroll={onScroll}
          onClick={() => setPlaying((p) => !p)}
          className="h-full overflow-y-auto px-[8vw]"
          style={{ transform: settings.mirror ? "scaleX(-1)" : undefined }}
        >
          <div style={{ fontSize: settings.size, lineHeight: 1.45 }} className="mx-auto max-w-5xl pb-[70vh] pt-[33vh]">
            {blocks.map((b, i) => (
              <p
                key={i}
                className={clsx(
                  "mb-[0.8em]",
                  b.kind === "heading" && "text-[0.6em] font-semibold uppercase tracking-wide text-violet-300",
                  b.kind === "cue" && "text-[0.55em] italic text-amber-300",
                )}
              >
                {b.text}
              </p>
            ))}
            {!blocks.length && <p className="text-white/60">{t("prompter.empty")}</p>}
          </div>
        </div>
      </div>
      <p className="border-t border-white/10 px-4 py-1.5 text-xs text-white/50">{t("prompter.keys")}</p>
    </div>
  );
}
