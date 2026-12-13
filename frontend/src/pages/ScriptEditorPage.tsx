import { markdown, markdownLanguage } from "@codemirror/lang-markdown";
import { EditorView } from "@codemirror/view";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import CodeMirror, { type ReactCodeMirrorRef, type ViewUpdate } from "@uiw/react-codemirror";
import clsx from "clsx";
import { ArrowLeft, Copy, History, ImageIcon, Mic, MonitorPlay, Scissors, RefreshCw, Save, Sparkles, Wand2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import { Link, useParams } from "react-router";
import remarkGfm from "remark-gfm";
import AssistDialog, { DiffView, type AssistTarget } from "../components/AssistDialog";
import ExportMenu from "../components/ExportMenu";
import Prompter from "../components/Prompter";
import ScriptOptionsDialog from "../components/ScriptOptionsDialog";
import { Badge, ErrorNote, ExternalLink, Modal, ProgressBar, Segmented, Spinner } from "../components/ui";
import { t } from "../i18n";
import { content, type Script, type ScriptDetail, type ScriptOptions } from "../lib/api";
import { contentKeys, onScriptEvent, useActiveJob } from "../lib/events";
import { diffLines, diffStats, locate, scriptSections } from "../lib/diff";
import { formatDateTime } from "../lib/format";
import { useResolvedTheme } from "../lib/theme";

type View = "edit" | "split" | "preview";
type SaveState = "saved" | "dirty" | "saving";

export function Markdown({ text }: { text: string }) {
  return (
    <div className="md-preview">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noreferrer noopener">
              {children}
            </a>
          ),
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}

function countWords(text: string): number {
  return text
    .replace(/^#.*$/gm, "")
    .replace(/^>.*$/gm, "")
    .split(/\s+/)
    .filter((w) => /\p{L}/u.test(w)).length;
}

export default function ScriptEditorPage() {
  const id = Number(useParams().id);
  const qc = useQueryClient();
  const { data, isLoading, error } = useQuery({ queryKey: contentKeys.script(id), queryFn: () => content.script(id) });
  const job = useActiveJob("script", id);
  const generating = !!job || data?.script.status === "generating";

  const [text, setText] = useState("");
  const [streamed, setStreamed] = useState("");
  const [streamStatus, setStreamStatus] = useState("");
  const [view, setView] = useState<View>("split");
  const [saveState, setSaveState] = useState<SaveState>("saved");
  const [showHistory, setShowHistory] = useState(false);
  const [viewing, setViewing] = useState<number | null>(null);
  const [regen, setRegen] = useState(false);
  const [notice, setNotice] = useState("");
  const [assist, setAssist] = useState<AssistTarget | null>(null);
  const [prompter, setPrompter] = useState(false);
  const [selection, setSelection] = useState<[number, number]>([0, 0]);
  const editorRef = useRef<ReactCodeMirrorRef>(null);
  const loadedFor = useRef<string>("");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  // load server text once per script version (never overwrite local edits)
  useEffect(() => {
    if (!data) return;
    const key = `${data.script.id}:${data.script.current_version}:${data.script.status}`;
    if (loadedFor.current !== key && saveState === "saved") {
      loadedFor.current = key;
      setText(data.script.draft_md);
    }
  }, [data, saveState]);

  // live text while AI writes
  useEffect(
    () =>
      onScriptEvent((ev) => {
        if (ev.script_id !== id) return;
        if (ev.event === "reset") setStreamed(ev.text ?? "");
        else if (ev.event === "chunk") setStreamed((s) => s + (ev.text ?? ""));
        else if (ev.event === "status") setStreamStatus(ev.text ?? "");
        else if (ev.event === "done" || ev.event === "error") {
          setStreamed("");
          void qc.invalidateQueries({ queryKey: contentKeys.script(id) });
        }
      }),
    [id, qc],
  );

  const save = useMutation({
    mutationFn: (body: { draft_md: string; status?: Script["status"] }) => content.saveDraft(id, body),
    onSuccess: (script) => {
      qc.setQueryData<ScriptDetail>(contentKeys.script(id), (old) => (old ? { ...old, script } : old));
      void qc.invalidateQueries({ queryKey: contentKeys.scripts });
    },
  });

  const flush = useCallback(
    (value: string) => {
      clearTimeout(timer.current);
      setSaveState("saving");
      save.mutate({ draft_md: value }, { onSettled: () => setSaveState("saved") });
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [id],
  );

  const onChange = (value: string) => {
    setText(value);
    setSaveState("dirty");
    clearTimeout(timer.current);
    timer.current = setTimeout(() => flush(value), 1200);
  };

  useEffect(() => () => clearTimeout(timer.current), []);

  const snapshot = useMutation({
    mutationFn: (note?: string) => content.saveVersion(id, note),
    onSuccess: () => void qc.invalidateQueries({ queryKey: contentKeys.script(id) }),
  });
  const regenerate = useMutation({
    mutationFn: async (options: ScriptOptions) => {
      if (saveState !== "saved") await content.saveDraft(id, { draft_md: text });
      return content.regenerate(id, options);
    },
    onSuccess: () => {
      setRegen(false);
      setSaveState("saved");
      void qc.invalidateQueries({ queryKey: contentKeys.script(id) });
    },
  });
  const onEditorUpdate = useCallback((u: ViewUpdate) => {
    if (!u.selectionSet) return;
    const { from, to } = u.state.selection.main;
    setSelection([from, to]);
  }, []);
  const isDark = useResolvedTheme() === "dark";
  const extensions = useMemo(() => [markdown({ base: markdownLanguage }), EditorView.lineWrapping], []);

  if (isLoading) return <Spinner />;
  if (error || !data) return <ErrorNote error={error} />;
  const { script, versions, idea } = data;
  const words = countWords(text);

  const flashNotice = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 2500);
  };
  const sections = scriptSections(text);
  const hasSelection = view !== "preview" && selection[1] - selection[0] > 1;
  const openAssist = (from: number, to: number, extra?: Partial<AssistTarget>) =>
    setAssist({ from, to, selection: text.slice(from, to), before: text.slice(0, from), after: text.slice(to), ...extra });
  const applyAssist = (target: AssistTarget, replacement: string) => {
    const current = editorRef.current?.view?.state.doc.toString() ?? text;
    const range = locate(current, target.from, target.to, target.selection);
    if (!range) {
      flashNotice(t("assist.moved"));
      return;
    }
    const view = editorRef.current?.view;
    if (view) {
      // a normal editor change: autosaved, and Ctrl+Z brings the old text back
      view.dispatch({ changes: { from: range[0], to: range[1], insert: replacement } });
    } else {
      onChange(current.slice(0, range[0]) + replacement + current.slice(range[1]));
    }
    flashNotice(t("assist.applied"));
  };
  return (
    <div className="-mx-4">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Link to="/scenariusze" className="btn-ghost px-2">
          <ArrowLeft className="h-4 w-4" aria-hidden />
          {t("editor.back")}
        </Link>
        <h1 className="min-w-0 flex-1 truncate text-xl font-semibold">{script.title}</h1>
        <span className="text-xs muted" aria-live="polite">
          {notice ||
            (saveState === "saving" ? t("editor.saving") : saveState === "dirty" ? t("editor.unsaved") : t("editor.saved"))}
        </span>
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Segmented
          label={t("editor.edit")}
          value={view}
          onChange={setView}
          options={[
            { value: "edit", label: t("editor.edit") },
            { value: "split", label: t("editor.split") },
            { value: "preview", label: t("editor.preview") },
          ]}
        />
        <select
          className="input w-auto py-1.5"
          value={script.status === "generating" ? "draft" : script.status}
          disabled={generating}
          aria-label={t("editor.status")}
          onChange={(e) => save.mutate({ draft_md: text, status: e.target.value as Script["status"] })}
        >
          {(["draft", "ready", "recorded"] as const).map((s) => (
            <option key={s} value={s}>
              {t(`pages.scripts.status.${s}`)}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="btn-secondary"
          disabled={generating || !hasSelection}
          title={hasSelection ? undefined : t("assist.selectFirst")}
          onClick={() => openAssist(selection[0], selection[1])}
        >
          <Wand2 className="h-4 w-4" aria-hidden />
          {t("assist.button")}
        </button>
        {sections.length > 0 && (
          <select
            className="input w-auto py-1.5"
            value=""
            disabled={generating}
            aria-label={t("assist.section")}
            onChange={(e) => {
              const s = sections[Number(e.target.value)];
              if (s) openAssist(s.from, s.to, { action: "section", label: t("assist.sectionTitle", { title: s.title }) });
            }}
          >
            <option value="">{t("assist.section")}</option>
            {sections.map((s, k) => (
              <option key={s.from} value={k}>
                {s.title}
              </option>
            ))}
          </select>
        )}
        <div className="ml-auto flex flex-wrap gap-2">
          <button type="button" className="btn-secondary" disabled={generating} onClick={() => setRegen(true)}>
            <RefreshCw className="h-4 w-4" aria-hidden />
            {t("editor.regenerate")}
          </button>
          <button type="button" className="btn-secondary" disabled={generating || snapshot.isPending} onClick={() => snapshot.mutate(undefined)}>
            <Save className="h-4 w-4" aria-hidden />
            {t("editor.saveVersion")}
          </button>
          <button type="button" className="btn-secondary" onClick={() => setShowHistory((x) => !x)} aria-pressed={showHistory}>
            <History className="h-4 w-4" aria-hidden />
            {t("editor.history")}
          </button>
          <button
            type="button"
            className="btn-secondary"
            disabled={generating}
            onClick={() => void navigator.clipboard.writeText(text).then(() => flashNotice(t("common.copied")))}
          >
            <Copy className="h-4 w-4" aria-hidden />
            {t("editor.copy")}
          </button>
          <Link to={`/montaz?scenariusz=${script.id}`} className="btn-secondary">
            <Scissors className="h-4 w-4" aria-hidden />
            {t("editor.roughCut")}
          </Link>
          <Link to={`/scenariusze/${script.id}/lektor`} className="btn-secondary">
            <Mic className="h-4 w-4" aria-hidden />
            {t("editor.voice")}
          </Link>
          <Link to={`/scenariusze/${script.id}/miniatury`} className="btn-secondary">
            <ImageIcon className="h-4 w-4" aria-hidden />
            {t("editor.titleThumb")}
          </Link>
          <button type="button" className="btn-secondary" disabled={generating || !text.trim()} onClick={() => setPrompter(true)}>
            <MonitorPlay className="h-4 w-4" aria-hidden />
            {t("prompter.open")}
          </button>
          <ExportMenu
            scriptId={script.id}
            title={script.title}
            text={text}
            disabled={generating}
            onDone={() => flashNotice(t("editor.exported"))}
            onError={(m) => flashNotice(m)}
          />
        </div>
      </div>

      {generating && (
        <div className="mb-4 rounded-xl border border-accent-100 bg-accent-50 px-4 py-3 dark:border-accent-600/30 dark:bg-accent-600/10">
          <div className="flex items-center gap-2 text-sm font-medium">
            <Sparkles className="h-4 w-4 text-accent-600" aria-hidden />
            {t("editor.generating")}
            <span className="font-normal muted">{job?.message || streamStatus}</span>
          </div>
          {job && <ProgressBar value={job.progress} className="mt-2" />}
          <p className="mt-1.5 text-xs muted">{t("editor.generatingHint")}</p>
        </div>
      )}

      <div className={clsx("grid gap-4", showHistory ? "lg:grid-cols-[1fr_17rem]" : "")}>
        <div className="min-w-0">
          {generating ? (
            <div className="card min-h-[60vh]">
              <Markdown text={streamed || text} />
            </div>
          ) : (
            <div className={clsx("grid gap-4", view === "split" && "lg:grid-cols-2")}>
              {view !== "preview" && (
                <div className="card overflow-hidden p-0">
                  <CodeMirror
                    ref={editorRef}
                    value={text}
                    onChange={onChange}
                    onUpdate={onEditorUpdate}
                    extensions={extensions}
                    theme={isDark ? "dark" : "light"}
                    minHeight="65vh"
                    basicSetup={{ foldGutter: false, highlightActiveLine: false }}
                    aria-label={t("editor.edit")}
                    onBlur={() => saveState === "dirty" && flush(text)}
                  />
                </div>
              )}
              {view !== "edit" && (
                <div className="card max-h-[80vh] overflow-y-auto">
                  <Markdown text={text} />
                </div>
              )}
            </div>
          )}
          <p className="mt-2 text-xs muted">
            {t("editor.words", { words, minutes: Math.max(1, Math.round(words / 140)) })} · {t("editor.checkNote")}
          </p>
        </div>

        {showHistory && (
          <aside className="space-y-4">
            <section className="card p-4">
              <h2 className="mb-2 font-semibold">{t("editor.history")}</h2>
              <ul className="space-y-1">
                {versions.map((v) => (
                  <li key={v.id}>
                    <button
                      type="button"
                      className="w-full rounded-lg px-2 py-1.5 text-left text-sm hover:bg-zinc-100 dark:hover:bg-zinc-800"
                      onClick={() => setViewing(v.number)}
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-medium">#{v.number}</span>
                        <Badge tone={v.author === "ai" ? "accent" : "green"}>
                          {v.author === "ai" ? t("editor.versionAi") : t("editor.versionUser")}
                        </Badge>
                        {v.number === script.current_version && <span className="text-xs muted">{t("editor.current")}</span>}
                      </div>
                      <div className="text-xs muted">
                        {formatDateTime(v.created_at)}
                        {v.note && ` · ${v.note}`}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
            {idea && (
              <section className="card p-4 text-sm">
                <h2 className="mb-1 font-semibold">{t("editor.fromIdea")}</h2>
                <p className="muted">{idea.idea.angle}</p>
                {idea.sources.length > 0 && <h3 className="mb-1 mt-3 font-medium">{t("editor.sources")}</h3>}
                <ul className="space-y-1">
                  {idea.sources.map((s) => (
                    <li key={s.id}>
                      <ExternalLink href={s.url} icon>
                        {s.title_pl || s.title}
                      </ExternalLink>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </aside>
        )}
      </div>

      <AssistDialog scriptId={id} target={assist} onClose={() => setAssist(null)} onAccept={applyAssist} />
      {prompter && <Prompter markdown={text} onClose={() => setPrompter(false)} />}
      <VersionModal
        scriptId={id}
        current={text}
        number={viewing}
        onClose={() => setViewing(null)}
        onRestore={async (md) => {
          await content.saveVersion(id, t("editor.restoreNote", { n: viewing ?? 0 }));
          await content.saveDraft(id, { draft_md: md });
          setViewing(null);
          setText(md);
          setSaveState("saved");
          void qc.invalidateQueries({ queryKey: contentKeys.script(id) });
        }}
      />
      <ScriptOptionsDialog
        open={regen}
        regenerate
        initial={script.options}
        onClose={() => setRegen(false)}
        onSubmit={(o) => regenerate.mutate(o)}
        pending={regenerate.isPending}
        error={regenerate.error}
      />
    </div>
  );
}

function VersionModal({
  scriptId,
  current,
  number,
  onClose,
  onRestore,
}: {
  scriptId: number;
  current: string;
  number: number | null;
  onClose: () => void;
  onRestore: (md: string) => Promise<void>;
}) {
  const { data } = useQuery({
    queryKey: ["scripts", scriptId, "version", number],
    queryFn: () => content.version(scriptId, number ?? 0),
    enabled: number !== null,
  });
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"view" | "compare">("view");
  const ops = useMemo(() => (data && mode === "compare" ? diffLines(data.content_md, current) : []), [data, mode, current]);
  const stats = diffStats(ops);
  return (
    <Modal open={number !== null} onClose={onClose} title={t("editor.viewing", { n: number ?? 0 })} wide>
      {!data ? (
        <Spinner />
      ) : (
        <>
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <Segmented
              label={t("editor.compareMode")}
              value={mode}
              onChange={setMode}
              options={[
                { value: "view", label: t("editor.versionView") },
                { value: "compare", label: t("editor.compare") },
              ]}
            />
            {mode === "compare" && (
              <span className="text-sm muted">
                {data.content_md === current
                  ? t("editor.compareSame")
                  : t("editor.compareHelp", { n: data.number, added: stats.added, removed: stats.removed })}
              </span>
            )}
          </div>
          <div className="max-h-[60vh] overflow-y-auto rounded-lg border border-zinc-200 p-4 dark:border-zinc-800">
            {mode === "compare" ? <DiffView ops={ops} className="text-sm" /> : <Markdown text={data.content_md} />}
          </div>
          <div className="mt-4 flex justify-end gap-2">
            <button type="button" className="btn-ghost" onClick={onClose}>
              {t("editor.close")}
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={busy}
              onClick={() => {
                if (!window.confirm(t("editor.restoreConfirm", { n: data.number }))) return;
                setBusy(true);
                void onRestore(data.content_md).finally(() => setBusy(false));
              }}
            >
              {t("editor.restore")}
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}
