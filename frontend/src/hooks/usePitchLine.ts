import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api } from "../api/client";
import type { AnalysisResponse } from "../types/api";

export const useHealth = () =>
  useQuery({ queryKey: ["health"], queryFn: api.getHealth });

export const useLocalVideos = () =>
  useQuery({ queryKey: ["local-videos"], queryFn: api.getLocalVideos });

export const useJobs = () =>
  useQuery({
    queryKey: ["jobs"],
    queryFn: api.listJobs,
    refetchInterval: (query) => {
      const jobs = query.state.data;
      return jobs?.some((j) => j.status === "queued" || j.status === "running") ? 2000 : false;
    },
  });

export const useJob = (jobId: string | undefined) =>
  useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.getJob(jobId!),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.job.status;
      return status === "queued" || status === "running" ? 1500 : false;
    },
  });

export const useAnalysis = (jobId: string | undefined) =>
  useQuery<AnalysisResponse, ApiError>({
    queryKey: ["analysis", jobId],
    queryFn: () => api.getAnalysis(jobId!),
    enabled: Boolean(jobId),
    retry: (count, error) => (error.status === 404 || error.status === 409 ? false : count < 1),
  });

export const useTrackingOverlays = (jobId: string | undefined, enabled: boolean) =>
  useQuery({
    queryKey: ["overlays", jobId],
    queryFn: () => api.getOverlays(jobId!),
    enabled: Boolean(jobId) && enabled,
  });

export const useRawData = (jobId: string | undefined, enabled: boolean) =>
  useQuery({
    queryKey: ["raw", jobId],
    queryFn: () => api.getRawData(jobId!),
    enabled: Boolean(jobId) && enabled,
  });

export const useTrackingFrames = (jobId: string | undefined, offset: number, limit: number, enabled: boolean) =>
  useQuery({
    queryKey: ["tracking-frames", jobId, offset, limit],
    queryFn: () => api.getTrackingFrames(jobId!, offset, limit),
    enabled: Boolean(jobId) && enabled,
  });

export const useCreateJob = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.createJob,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
};

export const useUploadJob = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: api.uploadJob,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
};

export const useCancelJob = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api.cancelJob(jobId),
    onSuccess: (_, jobId) => {
      qc.invalidateQueries({ queryKey: ["job", jobId] });
      qc.invalidateQueries({ queryKey: ["jobs"] });
    },
  });
};

export const useRerunJob = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => api.rerunJob(jobId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["jobs"] }),
  });
};

export const useUpdateHighlight = (jobId: string) => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (vars: { highlightId: string; review_status?: string; review_note?: string; title?: string }) =>
      api.updateHighlight(jobId, vars.highlightId, {
        review_status: vars.review_status,
        review_note: vars.review_note,
        title: vars.title,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["analysis", jobId] });
      qc.invalidateQueries({ queryKey: ["raw", jobId] });
    },
  });
};

export const useHeatmap = (
  jobId: string | undefined,
  params: { subject: "players" | "ball"; binsX: number; binsY: number; trackId: number | null },
  enabled: boolean
) =>
  useQuery({
    queryKey: ["heatmap", jobId, params.subject, params.binsX, params.binsY, params.trackId],
    queryFn: () => api.getHeatmap(jobId!, params),
    enabled: Boolean(jobId) && enabled,
  });

export const useAskMatchQuestion = (jobId: string) =>
  useMutation({
    mutationFn: (vars: { question: string; model?: string; history?: import("../types/api").ChatTurn[] }) =>
      api.askMatchQuestion(jobId, vars),
  });

export const useTactics = (jobId: string | undefined, enabled: boolean) =>
  useQuery({
    queryKey: ["tactics", jobId],
    queryFn: () => api.getTactics(jobId!),
    enabled: Boolean(jobId) && enabled,
    staleTime: 5 * 60 * 1000,
  });
