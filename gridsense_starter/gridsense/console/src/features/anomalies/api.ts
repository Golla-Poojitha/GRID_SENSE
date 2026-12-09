import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, type ApiError } from "../../api/client";
import type { AnomalyDetail, AnomalyList, Feedback, FeedbackIn } from "./types";

export type AnomalyFilters = { feederId: string; topK: number };

export function useAnomalies({ feederId, topK }: AnomalyFilters) {
  const params = new URLSearchParams({ top_k: String(topK) });
  if (feederId) params.set("feeder_id", feederId);
  return useQuery<AnomalyList, ApiError>({
    queryKey: ["anomalies", { feederId, topK }],
    queryFn: () => apiGet<AnomalyList>(`/api/v1/anomalies?${params.toString()}`),
    staleTime: 5 * 60 * 1000,
  });
}

export function useAnomalyDetail(meterId: string | null) {
  return useQuery<AnomalyDetail, ApiError>({
    queryKey: ["anomaly-detail", meterId],
    queryFn: () => apiGet<AnomalyDetail>(`/api/v1/anomalies/${encodeURIComponent(meterId ?? "")}`),
    enabled: Boolean(meterId),
    staleTime: 5 * 60 * 1000,
  });
}

export function useSubmitFeedback() {
  const queryClient = useQueryClient();
  return useMutation<Feedback, ApiError, { meterId: string; body: FeedbackIn }>({
    mutationFn: ({ meterId, body }: { meterId: string; body: FeedbackIn }) =>
      apiPost<Feedback>(`/api/v1/anomalies/${encodeURIComponent(meterId)}/feedback`, body),
    onSuccess: (_feedback, variables) => {
      if (variables.body.outcome !== "access_denied") {
        queryClient.setQueriesData<AnomalyList>({ queryKey: ["anomalies"] }, (current) => {
          if (!current) return current;
          return {
            ...current,
            items: current.items.map((item) =>
              item.meter_id === variables.meterId ? { ...item, flagged: false } : item,
            ),
          };
        });
      }
      void queryClient.invalidateQueries({ queryKey: ["anomalies"] });
      void queryClient.invalidateQueries({ queryKey: ["anomaly-detail", variables.meterId] });
    },
  });
}
