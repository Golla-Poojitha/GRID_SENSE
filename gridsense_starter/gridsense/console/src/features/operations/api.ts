import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, type ApiError } from "../../api/client";
import type { Briefing, ComplaintList, DecisionInput, Run, RunDetail, RunList, RunStatus } from "./types";

export function useComplaints(limit: number, offset: number) {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  return useQuery<ComplaintList, ApiError>({
    queryKey: ["agent-complaints", limit, offset],
    queryFn: () => apiGet<ComplaintList>(`/api/v1/complaints?${params.toString()}`),
  });
}

export function useRuns(status: RunStatus | "all") {
  const params = new URLSearchParams();
  if (status !== "all") params.set("status", status);
  const suffix = params.size ? `?${params.toString()}` : "";
  return useQuery<RunList, ApiError>({
    queryKey: ["agent-runs", status],
    queryFn: () => apiGet<RunList>(`/api/v1/runs${suffix}`),
  });
}

export function useRun(runId: string | null) {
  return useQuery<RunDetail, ApiError>({
    queryKey: ["agent-run", runId],
    queryFn: () => apiGet<RunDetail>(`/api/v1/runs/${encodeURIComponent(runId ?? "")}`),
    enabled: Boolean(runId),
  });
}

export function useTriage() {
  const queryClient = useQueryClient();
  return useMutation<Run, ApiError, { complaint_id?: string; text: string; consumer_ref?: string | null; area_text?: string | null; channel?: string | null }>({
    mutationFn: (body) => apiPost<Run>("/api/v1/triage", body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["agent-complaints"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });
}

export function useDecision() {
  const queryClient = useQueryClient();
  return useMutation<Run, ApiError, { runId: string; body: DecisionInput }>({
    mutationFn: ({ runId, body }) => apiPost<Run>(`/api/v1/runs/${encodeURIComponent(runId)}/approve`, body),
    onSuccess: (_run, variables) => {
      void queryClient.invalidateQueries({ queryKey: ["agent-run", variables.runId] });
      void queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });
}

export function useBriefing() {
  return useMutation<Briefing, ApiError, void>({
    mutationFn: () => apiPost<Briefing>("/api/v1/briefing", {}),
  });
}
