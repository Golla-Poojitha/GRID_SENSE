import { useQuery } from "@tanstack/react-query";
import { apiGet, type ApiError } from "../../api/client";

export type PipelineRun = {
  run_id: string;
  status: string;
  started: string | null;
  rows_in: number;
  rows_quarantined: number;
};

export type PipelineStatusResponse = {
  runs: PipelineRun[];
};

export type DriftItem = {
  model: string;
  feature: string;
  psi: number;
  status: string;
};

export type DriftResponse = {
  items: DriftItem[];
};

export type ModelItem = {
  name: string;
  champion: string | null;
  challenger: string | null;
  metric: number | null;
};

export type ModelListResponse = {
  models: ModelItem[];
};

export type ReadinessResponse = {
  status: string;
  database?: string;
};

export function usePipelineStatus(enabled = true) {
  return useQuery<PipelineStatusResponse, ApiError>({
    queryKey: ["platform", "pipeline-status"],
    queryFn: () => apiGet<PipelineStatusResponse>("/api/v1/platform/pipeline-status"),
    staleTime: 30_000,
    retry: false,
    enabled,
  });
}

export function usePlatformDrift(enabled = true) {
  return useQuery<DriftResponse, ApiError>({
    queryKey: ["platform", "drift"],
    queryFn: () => apiGet<DriftResponse>("/api/v1/platform/drift"),
    staleTime: 60_000,
    retry: false,
    enabled,
  });
}

export function usePlatformModels(enabled = true) {
  return useQuery<ModelListResponse, ApiError>({
    queryKey: ["platform", "models"],
    queryFn: () => apiGet<ModelListResponse>("/api/v1/platform/models"),
    staleTime: 60_000,
    retry: false,
    enabled,
  });
}

export function usePlatformReadiness() {
  return useQuery<ReadinessResponse, ApiError>({
    queryKey: ["platform", "ready"],
    queryFn: () => apiGet<ReadinessResponse>("/ready"),
    staleTime: 15_000,
    retry: false,
  });
}
