export class ApiError extends Error {
  status: number;
  code: string;
  detail: Record<string, unknown>;

  constructor(status: number, message: string, code = "api_error", detail: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let payload: Record<string, unknown> = {};
    try {
      payload = (await response.json()) as Record<string, unknown>;
    } catch {
      payload = {};
    }
    const detail = (typeof payload.detail === "object" && payload.detail !== null
      ? payload.detail
      : payload) as Record<string, unknown>;
    const message =
      (typeof detail.message === "string" && detail.message) ||
      (typeof payload.detail === "string" && payload.detail) ||
      `Request failed with status ${response.status}`;
    const code = typeof detail.code === "string" ? detail.code : "api_error";
    throw new ApiError(response.status, message, code, detail);
  }
  return (await response.json()) as T;
}

export const api = {
  getHealth: () => requestJson<import("../types/api").HealthResponse>("/api/health"),
  getLocalVideos: () => requestJson<import("../types/api").LocalVideoItem[]>("/api/videos/local"),
  listJobs: () => requestJson<import("../types/api").JobSummary[]>("/api/jobs"),
  getJob: (jobId: string) => requestJson<import("../types/api").JobDetailResponse>(`/api/jobs/${encodeURIComponent(jobId)}`),
  createJob: (body: Record<string, unknown>) =>
    requestJson<import("../types/api").JobSummary>("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  uploadJob: (form: FormData) =>
    requestJson<import("../types/api").JobSummary>("/api/jobs/upload", {
      method: "POST",
      body: form,
    }),
  cancelJob: (jobId: string) =>
    requestJson<import("../types/api").JobSummary>(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
      method: "POST",
    }),
  rerunJob: (jobId: string) =>
    requestJson<import("../types/api").JobSummary>(`/api/jobs/${encodeURIComponent(jobId)}/rerun`, {
      method: "POST",
    }),
  getAnalysis: (jobId: string) =>
    requestJson<import("../types/api").AnalysisResponse>(`/api/jobs/${encodeURIComponent(jobId)}/analysis`),
  getOverlays: (jobId: string) =>
    requestJson<import("../types/api").OverlayData>(`/api/jobs/${encodeURIComponent(jobId)}/tracking/overlays`),
  getRawData: (jobId: string) =>
    requestJson<import("../types/api").RawDataResponse>(`/api/jobs/${encodeURIComponent(jobId)}/raw`),
  getTrackingFrames: (jobId: string, offset: number, limit: number) =>
    requestJson<import("../types/api").TrackingFramesPage>(
      `/api/jobs/${encodeURIComponent(jobId)}/tracking/frames?offset=${offset}&limit=${limit}`
    ),
  updateHighlight: (
    jobId: string,
    highlightId: string,
    patch: { review_status?: string; review_note?: string; title?: string }
  ) =>
    requestJson<import("../types/api").CandidateHighlight>(
      `/api/jobs/${encodeURIComponent(jobId)}/highlights/${encodeURIComponent(highlightId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      }
    ),
  getHeatmap: (
    jobId: string,
    params: { subject: "players" | "ball"; binsX: number; binsY: number; trackId?: number | null }
  ) => {
    const qs = new URLSearchParams({
      subject: params.subject,
      bins_x: String(params.binsX),
      bins_y: String(params.binsY),
    });
    if (params.subject === "players" && params.trackId != null) {
      qs.set("track_id", String(params.trackId));
    }
    return requestJson<import("../types/api").HeatmapResponse>(
      `/api/jobs/${encodeURIComponent(jobId)}/heatmap?${qs.toString()}`
    );
  },
  getTactics: (jobId: string) =>
    requestJson<import("../types/api").TacticsResponse>(`/api/jobs/${encodeURIComponent(jobId)}/tactics`),
  askMatchQuestion: (
    jobId: string,
    body: { question: string; model?: string; history?: import("../types/api").ChatTurn[] }
  ) =>
    requestJson<import("../types/api").MatchChatResponse>(
      `/api/jobs/${encodeURIComponent(jobId)}/chat`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }
    ),
  downloadExport: async (url: string, fallbackName: string): Promise<void> => {
    const response = await fetch(url);
    if (!response.ok) {
      let message = `Export failed with status ${response.status}`;
      try {
        const body = (await response.json()) as { detail?: { message?: string } | string };
        if (typeof body.detail === "string") message = body.detail;
        else if (body.detail?.message) message = body.detail.message;
      } catch {
        // ignore parse failure
      }
      throw new ApiError(response.status, message, "export_failed");
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="([^"]+)"/);
    const filename = match ? match[1] : fallbackName;
    const objUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = objUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(objUrl);
  },
};
