import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export const queryKeys = {
  ai: ["system", "ai"] as const,
  hardware: ["system", "hardware"] as const,
  health: ["system", "health"] as const,
  appSettings: ["app", "settings"] as const,
};

export function useIsDesktop(): boolean {
  const { data } = useQuery({ queryKey: queryKeys.health, queryFn: api.health, staleTime: Infinity });
  return data?.desktop ?? false;
}

export function useAppSettings() {
  return useQuery({ queryKey: queryKeys.appSettings, queryFn: api.appSettings });
}

export function useAiStatus() {
  return useQuery({ queryKey: queryKeys.ai, queryFn: api.aiStatus, refetchInterval: 15_000 });
}

export function useHardware() {
  return useQuery({ queryKey: queryKeys.hardware, queryFn: api.hardware, staleTime: Infinity });
}

export type AiHealth = "loading" | "backend_down" | "no_ollama" | "missing_models" | "ready";

export function useAiHealth(): AiHealth {
  const { data, isLoading, isError } = useAiStatus();
  if (isLoading) return "loading";
  if (isError || !data) return "backend_down";
  if (!data.ollama.running) return "no_ollama";
  if (data.roles.some((r) => !r.installed && !r.optional)) return "missing_models";
  return "ready";
}
