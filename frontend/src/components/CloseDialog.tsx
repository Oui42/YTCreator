import { Minimize2, Power } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { t } from "../i18n";

interface PywebviewApi {
  minimize_to_tray: (remember: boolean) => Promise<void>;
  quit_app: (remember: boolean) => Promise<void>;
  save_text_file: (filename: string, content: string) => Promise<boolean>;
  save_binary_file?: (filename: string, contentBase64: string) => Promise<boolean>;
  open_file?: (kind: "image" | "video" | "audio" | "folder") => Promise<string | null>;
}

declare global {
  interface Window {
    pywebview?: { api: PywebviewApi };
    __ytcShowCloseDialog?: () => void;
  }
}

/** Shown by the desktop shell (via evaluate_js) when the user closes the window. */
export default function CloseDialog() {
  const [open, setOpen] = useState(false);
  const [remember, setRemember] = useState(false);
  const trayButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    window.__ytcShowCloseDialog = () => {
      setRemember(false);
      setOpen(true);
    };
    return () => {
      delete window.__ytcShowCloseDialog;
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    trayButton.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  if (!open) return null;

  const choose = (action: "tray" | "quit") => {
    setOpen(false);
    const api = window.pywebview?.api;
    if (!api) return;
    void (action === "tray" ? api.minimize_to_tray(remember) : api.quit_app(remember));
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
      onMouseDown={(e) => e.target === e.currentTarget && setOpen(false)}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="close-dialog-title"
        className="w-full max-w-md rounded-2xl border border-zinc-200 bg-white p-6 shadow-2xl dark:border-zinc-800 dark:bg-zinc-900"
      >
        <h2 id="close-dialog-title" className="text-lg font-semibold">
          {t("closeDialog.title")}
        </h2>
        <p className="mt-2 text-sm muted">{t("closeDialog.text")}</p>

        <div className="mt-6 grid gap-2">
          <button ref={trayButton} className="btn-primary justify-start py-2.5" onClick={() => choose("tray")}>
            <Minimize2 className="h-4 w-4" /> {t("closeDialog.tray")}
          </button>
          <button className="btn-secondary justify-start py-2.5" onClick={() => choose("quit")}>
            <Power className="h-4 w-4" /> {t("closeDialog.quit")}
          </button>
          <button className="btn-ghost py-2.5" onClick={() => setOpen(false)}>
            {t("closeDialog.cancel")}
          </button>
        </div>

        <label className="mt-5 flex cursor-pointer items-start gap-2.5 text-sm muted">
          <input
            type="checkbox"
            className="mt-0.5 accent-accent-600"
            checked={remember}
            onChange={(e) => setRemember(e.target.checked)}
          />
          {t("closeDialog.remember")}
        </label>
      </div>
    </div>
  );
}
