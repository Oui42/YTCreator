import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";
import ScriptOptionsDialog from "../components/ScriptOptionsDialog";
import { Badge, ErrorNote, Spinner } from "../components/ui";
import { t } from "../i18n";
import { content, type ScriptOptions, type ScriptSummary } from "../lib/api";
import { contentKeys } from "../lib/events";
import { timeAgo } from "../lib/format";

export const STATUS_TONE: Record<ScriptSummary["status"], "accent" | "zinc" | "green" | "blue"> = {
  generating: "accent",
  draft: "zinc",
  ready: "green",
  recorded: "blue",
};

export default function ScriptsPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const { data, isLoading, error } = useQuery({ queryKey: contentKeys.scripts, queryFn: content.scripts });

  const create = useMutation({
    mutationFn: ({ options, topic }: { options: ScriptOptions; topic: string }) =>
      content.createScript({ title: topic, options }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: contentKeys.scripts });
      void navigate(`/scenariusze/${res.script.id}`);
    },
  });
  const remove = useMutation({
    mutationFn: (id: number) => content.deleteScript(id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: contentKeys.scripts }),
  });

  return (
    <>
      <PageHeader
        title={t("pages.scripts.title")}
        subtitle={t("pages.scripts.subtitle")}
        action={
          <button type="button" className="btn-secondary" onClick={() => setCreating(true)}>
            <Plus className="h-4 w-4" aria-hidden />
            {t("pages.scripts.own")}
          </button>
        }
      />
      {isLoading && <Spinner />}
      <ErrorNote error={error} />
      {data && !data.length && (
        <EmptyState icon={FileText} text={t("pages.scripts.empty")}>
          <Link to="/pomysly" className="btn-primary">
            {t("nav.ideas")}
          </Link>
        </EmptyState>
      )}
      {data && data.length > 0 && (
        <ul className="card divide-y divide-zinc-200 p-0 dark:divide-zinc-800">
          {data.map((s) => (
            <li key={s.id} className="group flex items-center gap-4 px-5 py-3.5">
              <FileText className="h-5 w-5 shrink-0 muted" aria-hidden />
              <Link to={`/scenariusze/${s.id}`} className="min-w-0 flex-1">
                <div className="truncate font-medium group-hover:underline">{s.title}</div>
                <div className="text-xs muted">
                  {t("pages.scripts.updated", { when: timeAgo(s.updated_at) })}
                  {s.current_version > 0 && ` · ${t("pages.scripts.versions", { n: s.current_version })}`}
                  {s.options.mode && ` · ${s.options.mode === "full" ? t("scriptOptions.modeFull") : t("scriptOptions.modeOutline")}`}
                </div>
              </Link>
              <Badge tone={STATUS_TONE[s.status]}>{t(`pages.scripts.status.${s.status}`)}</Badge>
              <button
                type="button"
                className="btn-ghost px-2 opacity-0 group-hover:opacity-100 focus:opacity-100"
                aria-label={t("common.delete")}
                onClick={() => {
                  if (window.confirm(t("pages.scripts.deleteConfirm", { title: s.title }))) remove.mutate(s.id);
                }}
              >
                <Trash2 className="h-4 w-4" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <ScriptOptionsDialog
        open={creating}
        askTopic
        onClose={() => setCreating(false)}
        onSubmit={(options, topic) => topic && create.mutate({ options, topic })}
        pending={create.isPending}
        error={create.error}
      />
    </>
  );
}
