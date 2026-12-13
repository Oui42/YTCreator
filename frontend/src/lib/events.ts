import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { content, type Job } from "./api";

export const contentKeys = {
  jobs: ["jobs"] as const,
  profiles: ["profiles"] as const,
  profile: ["profile"] as const,
  sources: ["sources"] as const,
  materials: ["materials"] as const,
  ideas: ["ideas"] as const,
  scripts: ["scripts"] as const,
  trends: ["trends"] as const,
  script: (id: number) => ["scripts", id] as const,
  thumbnails: (scriptId: number) => ["thumbnails", scriptId] as const,
  thumbnailOptions: ["thumbnail-options"] as const,
  imagegen: ["imagegen"] as const,
  titlePatterns: ["title-patterns"] as const,
  roughCuts: ["roughcuts"] as const,
  voice: ["voice"] as const,
  voiceovers: (scriptId: number) => ["voiceovers", scriptId] as const,
};

export interface ScriptEvent {
  type: "script";
  script_id: number;
  event: "status" | "reset" | "chunk" | "done" | "error";
  text?: string;
  version?: number;
}

type ScriptListener = (ev: ScriptEvent) => void;
const scriptListeners = new Set<ScriptListener>();

export function onScriptEvent(fn: ScriptListener): () => void {
  scriptListeners.add(fn);
  return () => scriptListeners.delete(fn);
}

const FINISHED = new Set(["done", "failed", "cancelled"]);

/** What to refresh when a job of a given type finishes. */
function invalidateFor(qc: QueryClient, job: Job): void {
  if (job.type === "channel") {
    // analysing a channel may create a new profile and make it active — everything changes
    void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "jobs" });
    return;
  }
  const keys: readonly (readonly unknown[])[] = {
    channel: [contentKeys.profile],
    discovery: [contentKeys.sources, contentKeys.profile],
    run: [contentKeys.sources, contentKeys.materials, contentKeys.ideas, contentKeys.profile, contentKeys.trends],
    trends: [contentKeys.trends],
    script: [contentKeys.scripts, contentKeys.ideas, contentKeys.profile],
    titles: [contentKeys.script(job.ref_id ?? 0)],
    editing: [contentKeys.profile],
    roughcut: [contentKeys.roughCuts],
    broll: [contentKeys.roughCuts],
    thumbnails: [contentKeys.thumbnails(job.ref_id ?? 0)],
    imagegen: [contentKeys.imagegen, contentKeys.thumbnailOptions],
    "voice-install": [contentKeys.voice],
    voice: [contentKeys.voice, ["voiceovers"], contentKeys.roughCuts],
    avatar: [["voiceovers"], contentKeys.roughCuts],
    "avatar-install": [contentKeys.voice],
  }[job.type] ?? [contentKeys.profile];
  for (const key of keys) void qc.invalidateQueries({ queryKey: key });
}

function upsertJob(qc: QueryClient, job: Job): void {
  const prev = qc.getQueryData<Job[]>(contentKeys.jobs) ?? [];
  const old = prev.find((j) => j.id === job.id);
  const next = old ? prev.map((j) => (j.id === job.id ? job : j)) : [job, ...prev];
  qc.setQueryData(contentKeys.jobs, next);
  if (FINISHED.has(job.status) && (!old || !FINISHED.has(old.status))) invalidateFor(qc, job);
}

/** One EventSource for the whole app; reconnects automatically. */
export function useLiveEvents(): void {
  const qc = useQueryClient();
  useEffect(() => {
    let es: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const connect = () => {
      es = new EventSource("/api/events");
      es.onopen = () => void qc.invalidateQueries({ queryKey: contentKeys.jobs });
      es.onmessage = (msg) => {
        const data = JSON.parse(msg.data as string) as { type: "job"; job: Job } | ScriptEvent;
        if (data.type === "job") upsertJob(qc, data.job);
        else if (data.type === "script") scriptListeners.forEach((fn) => fn(data));
      };
      es.onerror = () => {
        es?.close();
        retry = setTimeout(connect, 3000);
      };
    };
    connect();
    return () => {
      clearTimeout(retry);
      es?.close();
    };
  }, [qc]);
}

export function useJobs() {
  return useQuery({ queryKey: contentKeys.jobs, queryFn: content.jobs, staleTime: 60_000 });
}

export function useActiveJob(type: string, refId?: number): Job | undefined {
  const { data } = useJobs();
  return data?.find(
    (j) => j.type === type && !FINISHED.has(j.status) && (refId === undefined || j.ref_id === refId),
  );
}

export function useLastJob(type: string): Job | undefined {
  const { data } = useJobs();
  return data?.find((j) => j.type === type);
}

export function useProfiles() {
  return useQuery({ queryKey: contentKeys.profiles, queryFn: content.profiles });
}

export function useProfile() {
  return useQuery({ queryKey: contentKeys.profile, queryFn: content.profile });
}
