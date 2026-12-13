import { ChevronDown, Download, FileText, FileType2, FileCode2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { t } from "../i18n";
import { exportScript } from "../lib/api";
import { slugify } from "../lib/format";
import { Spinner } from "./ui";

type Format = "md" | "docx" | "pdf";

function toBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(reader.error ?? new Error("read"));
    reader.readAsDataURL(blob);
  });
}

function download(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** "Eksportuj ▾": Markdown, Word or PDF — a native save dialog in the desktop program, a download in the browser. */
export default function ExportMenu({
  scriptId,
  title,
  text,
  disabled,
  onDone,
  onError,
}: {
  scriptId: number;
  title: string;
  text: string;
  disabled?: boolean;
  onDone: () => void;
  onError: (message: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<Format | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  async function run(format: Format) {
    setOpen(false);
    setBusy(format);
    const filename = `${slugify(title) || "scenariusz"}.${format}`;
    const api = window.pywebview?.api;
    try {
      if (format === "md") {
        if (api?.save_text_file) {
          if (await api.save_text_file(filename, text)) onDone();
        } else {
          download(new Blob([text], { type: "text/markdown;charset=utf-8" }), filename);
        }
        return;
      }
      const blob = await exportScript(scriptId, format, text);
      if (api?.save_binary_file) {
        if (await api.save_binary_file(filename, await toBase64(blob))) onDone();
      } else {
        download(blob, filename);
      }
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  const items: { format: Format; icon: typeof FileText; label: string }[] = [
    { format: "docx", icon: FileText, label: t("editor.exportDocx") },
    { format: "pdf", icon: FileType2, label: t("editor.exportPdf") },
    { format: "md", icon: FileCode2, label: t("editor.exportMd") },
  ];

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        className="btn-primary"
        disabled={disabled || !!busy}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        {busy ? <Spinner /> : <Download className="h-4 w-4" aria-hidden />}
        {t("editor.export")}
        <ChevronDown className="h-4 w-4" aria-hidden />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-20 mt-1 w-56 rounded-lg border border-zinc-200 bg-white py-1 shadow-lg dark:border-zinc-700 dark:bg-zinc-900">
          {items.map(({ format, icon: Icon, label }) => (
            <button
              key={format}
              type="button"
              role="menuitem"
              className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-zinc-100 dark:hover:bg-zinc-800"
              onClick={() => void run(format)}
            >
              <Icon className="h-4 w-4 muted" aria-hidden />
              {label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
