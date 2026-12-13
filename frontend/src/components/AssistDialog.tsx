import clsx from "clsx";
import { Check, RotateCcw, Sparkles, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { t } from "../i18n";
import { assistStream, type AssistAction, type AssistRequest } from "../lib/api";
import { diffStats, diffWords, similarity, type DiffOp } from "../lib/diff";
import { ErrorNote, Modal, Segmented, Spinner } from "./ui";

export interface AssistTarget {
  from: number;
  to: number;
  selection: string;
  before: string;
  after: string;
  /** set for "rewrite this section": skips the action choice */
  action?: AssistAction;
  label?: string;
}

const ACTIONS: AssistAction[] = ["improve", "shorten", "expand", "simplify", "style"];

export function DiffView({ ops, className }: { ops: DiffOp[]; className?: string }) {
  return (
    <div className={clsx("whitespace-pre-wrap break-words font-[inherit] text-[15px] leading-relaxed", className)}>
      {ops.map((op, k) =>
        op.type === "eq" ? (
          <span key={k}>{op.text}</span>
        ) : op.type === "del" ? (
          <del key={k} className="rounded bg-red-100 text-red-800 decoration-red-400 dark:bg-red-500/20 dark:text-red-200">
            {op.text}
          </del>
        ) : (
          <ins key={k} className="rounded bg-emerald-100 text-emerald-900 no-underline dark:bg-emerald-500/20 dark:text-emerald-100">
            {op.text}
          </ins>
        ),
      )}
    </div>
  );
}

/**
 * Select → choose what AI should do → watch it write → see the change as a diff → accept or not.
 * The script is changed only by "Zastąp" (and that change can be undone with Ctrl+Z).
 */
export default function AssistDialog({
  scriptId,
  target,
  onClose,
  onAccept,
}: {
  scriptId: number;
  target: AssistTarget | null;
  onClose: () => void;
  onAccept: (target: AssistTarget, text: string) => void;
}) {
  const [phase, setPhase] = useState<"choose" | "running" | "review">("choose");
  const [instruction, setInstruction] = useState("");
  const [streamed, setStreamed] = useState("");
  const [result, setResult] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [last, setLast] = useState<AssistRequest | null>(null);
  const [show, setShow] = useState<"changes" | "sideBySide">("changes");
  const abort = useRef<AbortController | null>(null);

  const run = (req: AssistRequest) => {
    abort.current?.abort();
    const ctrl = new AbortController();
    abort.current = ctrl;
    setLast(req);
    setPhase("running");
    setStreamed("");
    setError(null);
    assistStream(scriptId, req, (chunk) => setStreamed((s) => s + chunk), ctrl.signal)
      .then((text) => {
        setResult(text);
        // a full rewrite reads better as two texts than as a diff
        setShow(similarity(diffWords(req.selection, text)) < 0.5 ? "sideBySide" : "changes");
        setPhase("review");
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return;
        setError(e);
        setPhase("choose");
      });
  };

  // a section rewrite starts right away; a selection first asks what to do
  useEffect(() => {
    if (!target) return;
    setInstruction("");
    setResult("");
    setError(null);
    if (target.action) run({ action: target.action, selection: target.selection, before: target.before, after: target.after });
    else setPhase("choose");
    return () => abort.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target]);

  if (!target) return null;
  const close = () => {
    abort.current?.abort();
    onClose();
  };
  const request = (action: AssistAction) =>
    run({ action, selection: target.selection, before: target.before, after: target.after, instruction });
  const ops = phase === "review" ? diffWords(target.selection, result) : [];
  const stats = diffStats(ops);

  return (
    <Modal open onClose={close} title={target.label ?? t("assist.title")} wide>
      {phase === "choose" && (
        <div className="space-y-4">
          <div>
            <div className="mb-1 text-sm font-medium">{t("assist.selected")}</div>
            <div className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded-lg border border-zinc-200 bg-zinc-50 p-3 text-sm dark:border-zinc-800 dark:bg-zinc-900">
              {target.selection}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {ACTIONS.map((a) => (
              <button key={a} type="button" className="btn-secondary" onClick={() => request(a)}>
                {t(`assist.actions.${a}`)}
              </button>
            ))}
          </div>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (instruction.trim()) request("custom");
            }}
          >
            <input
              className="input flex-1"
              value={instruction}
              maxLength={500}
              placeholder={t("assist.customPlaceholder")}
              aria-label={t("assist.custom")}
              onChange={(e) => setInstruction(e.target.value)}
            />
            <button type="submit" className="btn-primary" disabled={!instruction.trim()}>
              <Sparkles className="h-4 w-4" aria-hidden />
              {t("assist.custom")}
            </button>
          </form>
          <ErrorNote error={error} />
        </div>
      )}

      {phase === "running" && (
        <div className="space-y-3">
          <div className="flex items-center gap-2 text-sm muted">
            <Spinner /> {t("assist.writing")}
          </div>
          <div className="max-h-[55vh] min-h-24 overflow-y-auto whitespace-pre-wrap rounded-lg border border-zinc-200 p-4 text-[15px] leading-relaxed dark:border-zinc-800">
            {streamed}
          </div>
          <div className="flex justify-end">
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                abort.current?.abort();
                if (target.action) close();
                else setPhase("choose");
              }}
            >
              <Square className="h-4 w-4" aria-hidden />
              {t("assist.stop")}
            </button>
          </div>
        </div>
      )}

      {phase === "review" && (
        <div className="space-y-3">
          <p className="text-sm muted">
            {t("assist.reviewHelp", { added: stats.added, removed: stats.removed })}
          </p>
          <Segmented
            label={t("assist.show")}
            value={show}
            onChange={setShow}
            options={[
              { value: "changes", label: t("assist.showChanges") },
              { value: "sideBySide", label: t("assist.showSideBySide") },
            ]}
          />
          {show === "changes" ? (
            <div className="max-h-[55vh] overflow-y-auto rounded-lg border border-zinc-200 p-4 dark:border-zinc-800">
              <DiffView ops={ops} />
            </div>
          ) : (
            <div className="grid max-h-[55vh] gap-3 overflow-y-auto md:grid-cols-2">
              {[
                { label: t("assist.before"), text: target.selection, muted: true },
                { label: t("assist.after"), text: result, muted: false },
              ].map((col) => (
                <div key={col.label} className="rounded-lg border border-zinc-200 p-4 dark:border-zinc-800">
                  <div className="mb-2 text-xs font-semibold uppercase tracking-wide muted">{col.label}</div>
                  <div className={clsx("whitespace-pre-wrap break-words text-[15px] leading-relaxed", col.muted && "muted")}>
                    {col.text}
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="btn-ghost" onClick={close}>
              {t("assist.keep")}
            </button>
            <button type="button" className="btn-secondary" onClick={() => last && run(last)}>
              <RotateCcw className="h-4 w-4" aria-hidden />
              {t("assist.retry")}
            </button>
            <button
              type="button"
              className="btn-primary"
              onClick={() => {
                onAccept(target, result);
                onClose();
              }}
            >
              <Check className="h-4 w-4" aria-hidden />
              {t("assist.accept")}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
}
