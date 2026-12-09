import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiDelete, apiGet, apiPost, type ApiError } from "../../api/client";
import type { Briefing, ComplaintList, DecisionInput, Run, RunDetail, RunList, RunStatus, TicketList } from "./types";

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

export function useTickets() {
  return useQuery<TicketList, ApiError>({
    queryKey: ["agent-tickets"],
    queryFn: () => apiGet<TicketList>("/api/v1/tickets"),
  });
}

export function useTriage() {
  const queryClient = useQueryClient();
  return useMutation<Run, ApiError, { complaint_id?: string; text: string; consumer_ref?: string | null; area_text?: string | null; channel?: string | null }>({
    mutationFn: (body) => apiPost<Run>("/api/v1/triage", body),
    onSuccess: (createdRun, variables) => {
      if (variables.complaint_id) {
        queryClient.setQueriesData<ComplaintList>({ queryKey: ["agent-complaints"] }, (current) => {
          if (!current) return current;
          return {
            ...current,
            items: current.items.map((item) =>
              item.complaint_id === variables.complaint_id
                ? { ...item, run_id: createdRun.run_id, run_status: createdRun.status }
                : item,
            ),
          };
        });
      }
      void queryClient.invalidateQueries({ queryKey: ["agent-complaints"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-tickets"] });
    },
  });
}

export function useDecision() {
  const queryClient = useQueryClient();
  return useMutation<Run, ApiError, { runId: string; body: DecisionInput }>({
    mutationFn: ({ runId, body }) => apiPost<Run>(`/api/v1/runs/${encodeURIComponent(runId)}/approve`, body),
    onSuccess: (updatedRun, variables) => {
      queryClient.setQueryData<RunDetail>(["agent-run", variables.runId], (current) =>
        current ? { ...current, status: updatedRun.status } : current,
      );
      queryClient.setQueriesData<ComplaintList>({ queryKey: ["agent-complaints"] }, (current) => {
        if (!current) return current;
        return {
          ...current,
          items: current.items.map((item) =>
            item.run_id === variables.runId ? { ...item, run_status: updatedRun.status } : item,
          ),
        };
      });
      void queryClient.invalidateQueries({ queryKey: ["agent-run", variables.runId] });
      void queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-complaints"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-tickets"] });
    },
  });
}

export function useDeleteRun() {
  const queryClient = useQueryClient();
  return useMutation<{ run_id: string; deleted: boolean }, ApiError, string>({
    mutationFn: (runId) => apiDelete<{ run_id: string; deleted: boolean }>(`/api/v1/runs/${encodeURIComponent(runId)}`),
    onSuccess: (_result, runId) => {
      queryClient.setQueriesData<ComplaintList>({ queryKey: ["agent-complaints"] }, (current) => {
        if (!current) return current;
        return {
          ...current,
          items: current.items.map((item) =>
            item.run_id === runId ? { ...item, run_id: null, run_status: null } : item,
          ),
        };
      });
      queryClient.removeQueries({ queryKey: ["agent-run", runId] });
      void queryClient.invalidateQueries({ queryKey: ["agent-runs"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-complaints"] });
      void queryClient.invalidateQueries({ queryKey: ["agent-tickets"] });
    },
  });
}

export function useBriefing() {
  return useMutation<Briefing, ApiError, void>({
    mutationFn: () => apiPost<Briefing>("/api/v1/briefing", {}),
  });
}
