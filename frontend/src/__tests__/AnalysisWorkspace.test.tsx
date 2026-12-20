import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import type { AnalysisResponse, RawDataResponse } from "../types/api";

function makeCompletedAnalysis(): AnalysisResponse {
  return {
    job: {
      id: "job-123",
      project_id: "default-project",
      project_name: "Local Matches",
      match_id: "match-1",
      match_title: "Test Match",
      video_filename: "match_video.mp4",
      status: "completed",
      progress: 100,
      current_stage: "complete",
      frames_processed: 30,
      total_frames: 30,
      elapsed_seconds: 4.5,
      eta_seconds: 0,
      error_type: null,
      error_message: null,
      profile_name: "balanced",
      model_name: "yolo11n.pt",
      video_fps: 30,
      video_width: 1280,
      video_height: 720,
      video_duration_seconds: 10,
      created_at: "2026-12-09T10:00:00Z",
      started_at: "2026-12-09T10:00:01Z",
      completed_at: "2026-12-09T10:00:05Z",
      has_source_video: true,
      has_preview: false,
      has_tracking: true,
      config: {
        source_video: "match_video.mp4",
        model_name: "yolo11n.pt",
        confidence: 0.3,
        iou_threshold: 0.5,
        detect_every: 5,
        image_size: 960,
        max_seconds: 10,
        analysis_only: true,
        preview_max_seconds: null,
        device: "cpu",
        use_ollama: false,
        ollama_model: "qwen2.5:0.5b",
      },
    },
    metrics: {
      schema_version: "1.0.0",
      duration_seconds: 10,
      frames_analyzed: 6,
      detection_interval: 5,
      unique_player_tracks: 1,
      ball_visibility_percent: 0,
      ball_detections: 0,
      ball_average_confidence: 0,
      players: [
        {
          track_id: 8,
          visible_samples: 6,
          visible_seconds_estimate: 1.0,
          movement_pixels: 120.5,
          average_confidence: 0.72,
        },
      ],
    },
    report: {
      schema_version: "1.0.0",
      provider: "local-rules-fallback",
      model: null,
      generated_at: "2026-12-09T10:00:05Z",
      summary: "The video was analyzed for 10.0 seconds.",
      report: "Candidate highlights require manual review.",
      ollama_error: "Connection refused",
      fallback: { used: true, reason: "ollama_unavailable" },
      limitations: ["Track IDs are not player identities."],
    },
    overview: {
      timeline: [
        {
          frame: 0,
          timestamp_seconds: 0,
          players_visible: 1,
          ball_detections: 0,
          ball_visible: false,
          mean_player_confidence: 0.72,
          activity_pixels: 0,
        },
      ],
      warnings: ["No ball detections survived the current confidence and tracking filters."],
      limitations: ["Track IDs are not player identities."],
    },
    tracks: [
      {
        track_id: 8,
        visible_samples: 6,
        visible_seconds_estimate: 1.0,
        movement_pixels: 120.5,
        average_confidence: 0.72,
        first_seen_seconds: 0.0,
        last_seen_seconds: 4.5,
        quality: "medium",
        related_candidate_ids: ["hl-1"],
        timestamps: [0.0, 1.0],
      },
    ],
    ball: {
      ball_detections: 0,
      ball_visibility_percent: 0,
      ball_average_confidence: 0,
      timeline: [{ frame: 0, timestamp_seconds: 0, detections: 0, visible: false, confidence: null }],
      visible_intervals: [],
      missing_intervals: [{ start_seconds: 0, end_seconds: 4.5, start_frame: 0, end_frame: 135, sample_count: 6 }],
      limitations: ["Zero surviving ball detections does not prove the ball was absent."],
    },
    events: [
      {
        id: "ev-1",
        timestamp_seconds: 0,
        frame: 0,
        type: "visual_track_created",
        source: "ByteTrack",
        confidence: 0.72,
        status: "measured",
        description: "Visual track #8 first appeared.",
        track_ids: [8],
        evidence: { track_id: 8 },
      },
    ],
    timeline_markers: [
      {
        id: "mk-1",
        timestamp_seconds: 2.5,
        end_seconds: 4.5,
        type: "candidate_movement_moment",
        label: "Candidate movement moment #1 (Track #8)",
        source: "highlights_and_report_agent",
        confidence: null,
        status: "requires_review",
        review_status: "pending_review",
        evidence: { track_id: 8, movement_pixels: 120.5 },
      },
    ],
    highlights: [
      {
        id: "hl-1",
        job_id: "job-123",
        rank: 1,
        title: "Candidate movement moment #1 (Track #8)",
        track_id: 8,
        related_track_ids: [8],
        movement_pixels: 120.5,
        window_movement_pixels: 90,
        start_seconds: 2.5,
        end_seconds: 4.5,
        start_frame: 75,
        end_frame: 135,
        peak_frame: 90,
        reason: "High estimated movement among visible tracks",
        confidence: null,
        review_status: "pending_review",
        review_note: "",
        reviewed_at: null,
      },
    ],
    media: {
      original_url: "/api/jobs/job-123/media/original",
      preview_url: null,
      overlays_url: "/api/jobs/job-123/tracking/overlays",
      has_source_video: true,
      has_preview: false,
      fps: 30,
      width: 1280,
      height: 720,
      total_frames: 300,
      analyzed_duration_seconds: 10,
    },
    exports: {
      json: { available: true, url: "/api/jobs/job-123/exports/json" },
      csv: { available: true, url: "/api/jobs/job-123/exports/csv" },
      markdown: { available: true, url: "/api/jobs/job-123/exports/markdown" },
      annotated_video: { available: false, url: null, reason: "Annotated preview video was not generated." },
      pdf: { available: false, url: null, reason: "PDF report export is not implemented in the backend." },
      clip: { available: false, url: null, reason: "Standalone clip export is not implemented in the backend." },
    },
  };
}

function renderRoute(path = "/analysis/job-123") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("PitchLine polished UI & AnalysisWorkspace", () => {
  it("renders sidebar navigation, completed workspace, pitch-line timeline, export menu, and all 7 tabs", async () => {
    const analysis = makeCompletedAnalysis();
    const raw: RawDataResponse = {
      schema_version: "1.0.0",
      metrics: analysis.metrics,
      agent_results: analysis.report,
      tracking_metadata: { total_records: 6 },
      processing_config: analysis.job.config,
      job_metadata: analysis.job,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/jobs")) return new Response(JSON.stringify([analysis.job]), { status: 200 });
      if (url.endsWith("/api/health")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            pipeline_version: "0.2.0",
            db_schema_version: 3,
            model: { ready: true, name: "yolo11n.pt", message: "Ready" },
            ollama: { available: true, models: ["qwen2.5:0.5b"], message: "Connected" },
            profiles: {},
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/analysis")) return new Response(JSON.stringify(analysis), { status: 200 });
      if (url.endsWith("/tracking/overlays")) {
        return new Response(JSON.stringify({ width: 1280, height: 720, fps: 30, frames: [] }), { status: 200 });
      }
      if (url.includes("/highlights/hl-1") && init?.method === "PATCH") {
        const body = JSON.parse(String(init.body));
        return new Response(JSON.stringify({ ...analysis.highlights[0], ...body }), { status: 200 });
      }
      if (url.includes("/heatmap")) {
        return new Response(
          JSON.stringify({
            width: 1280,
            height: 720,
            subject: "players",
            track_id: null,
            bins_x: 24,
            bins_y: 14,
            total_positions: 2,
            max_count: 2,
            cells: [{ x0: 100, x1: 153.3, y0: 200, y1: 251.4, count: 2 }],
            points: [
              { x: 120, y: 220, track_id: 8, timestamp_seconds: 0.5 },
              { x: 130, y: 230, track_id: 8, timestamp_seconds: 1.0 },
            ],
            available_tracks: [{ track_id: 8, visible_samples: 6, movement_pixels: 120.5 }],
            limitation: "Camera pans shift the frame, so heatmap density reflects image-pixel screen position.",
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/chat") && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            answer: "Track #8 moved 120.5 px across ~1.0s.",
            provider: "ollama",
            model: "qwen2.5:0.5b",
            fallback_used: false,
            fallback_reason: null,
            generated_at: "2026-12-09T10:01:00Z",
            grounded_in: "Measured tracking metrics only.",
          }),
          { status: 200 }
        );
      }
      if (url.endsWith("/raw")) return new Response(JSON.stringify(raw), { status: 200 });
      if (url.includes("/tracking/frames")) {
        return new Response(JSON.stringify({ total_records: 1, offset: 0, limit: 20, records: [{ frame: 0 }] }), {
          status: 200,
        });
      }
      if (url.endsWith("/exports/json")) {
        return new Response(JSON.stringify({ detail: { message: "Export failed for test" } }), { status: 500 });
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    renderRoute("/analysis/job-123");
    expect(screen.getByText(/Loading analysis workspace/i)).toBeInTheDocument();

    expect(await screen.findByText("Test Match")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: /Primary navigation/i })).toBeInTheDocument();
    expect(screen.getByText("Pitch-line evidence timeline")).toBeInTheDocument();
    expect(screen.getAllByText("Candidate movement moment #1 (Track #8)").length).toBeGreaterThanOrEqual(1);

    // Export dropdown: unavailable PDF + failing JSON export
    fireEvent.click(screen.getByRole("button", { name: /^Export$/i }));
    fireEvent.click(screen.getByRole("menuitem", { name: /PDF report/i }));
    expect((await screen.findAllByText(/PDF report export is not implemented/i)).length).toBeGreaterThanOrEqual(1);

    fireEvent.click(screen.getByRole("button", { name: /^Export$/i }));
    fireEvent.click(screen.getByRole("menuitem", { name: /JSON bundle/i }));
    expect((await screen.findAllByText(/Export failed for test/i)).length).toBeGreaterThanOrEqual(1);

    // Players tab
    fireEvent.click(screen.getByRole("tab", { name: "Players" }));
    expect(await screen.findByText(/Visual track IDs are temporary tracking labels, not verified player identities/i)).toBeInTheDocument();

    // Ball tab
    fireEvent.click(screen.getByRole("tab", { name: "Ball" }));
    expect(await screen.findByText(/Zero surviving ball detections does not prove the ball was absent from the match/i)).toBeInTheDocument();

    // Events tab
    fireEvent.click(screen.getByRole("tab", { name: "Events" }));
    expect(await screen.findByText(/Visual track #8 first appeared/i)).toBeInTheDocument();

    // Highlights tab + status mutation
    fireEvent.click(screen.getByRole("tab", { name: "Highlights" }));
    expect(await screen.findByText(/Candidate movement moment — manual review required/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/jobs/job-123/highlights/hl-1",
        expect.objectContaining({ method: "PATCH" })
      );
    });

    // Reports tab + measured vs generated separation
    fireEvent.click(screen.getByRole("tab", { name: "Reports" }));
    expect(await screen.findByText(/Measured observations & summary/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Deterministic local fallback/i).length).toBeGreaterThanOrEqual(1);

    // Heatmap tab
    fireEvent.click(screen.getByRole("tab", { name: "Heatmap" }));
    expect(await screen.findByText(/Spatial detection heatmap/i)).toBeInTheDocument();
    expect(await screen.findByLabelText(/2D spatial detection heatmap/i)).toBeInTheDocument();

    // Ask AI tab + interactive question
    fireEvent.click(screen.getByRole("tab", { name: "Ask AI" }));
    expect(await screen.findByText(/Ask PitchLine AI about this clip/i)).toBeInTheDocument();
    const qInput = screen.getByLabelText(/Your question/i);
    fireEvent.change(qInput, { target: { value: "Which track moved the most?" } });
    fireEvent.click(screen.getByRole("button", { name: /^Ask$/i }));
    expect(await screen.findByText(/Track #8 moved 120\.5 px across ~1\.0s/i)).toBeInTheDocument();

    // Raw data tab
    fireEvent.click(screen.getByRole("tab", { name: "Raw data" }));
    expect(await screen.findByText(/Paginated frame-level tracking records/i)).toBeInTheDocument();
    expect(screen.queryByText(/C:\\Users/i)).not.toBeInTheDocument();
  });

  it("renders failed, cancelled, and missing artifact states without showing completed metrics", async () => {
    for (const [code, status, msg] of [
      ["job_failed", "failed", "Input video not found"],
      ["job_cancelled", "cancelled", "Cancelled by user"],
      ["artifact_missing", "completed", "Tracking JSON artifact is missing"],
    ] as const) {
      vi.stubGlobal(
        "fetch",
        vi.fn(async (input: RequestInfo | URL) => {
          const url = String(input);
          if (url.endsWith("/api/jobs")) return new Response("[]", { status: 200 });
          if (url.endsWith("/api/health")) return new Response("{}", { status: 200 });
          return new Response(
            JSON.stringify({
              detail: {
                code,
                message: msg,
                job: { id: "job-bad", status, error_message: msg },
                previous_successful_job: { id: "job-prev", match_title: "Earlier Match" },
              },
            }),
            { status: code === "artifact_missing" ? 404 : 409 }
          );
        })
      );

      const { unmount } = renderRoute("/analysis/job-bad");
      expect((await screen.findAllByText(new RegExp(msg, "i"))).length).toBeGreaterThanOrEqual(1);
      expect(screen.queryByText(/Visual track image-pixel movement ranking/i)).not.toBeInTheDocument();
      unmount();
    }
  });

  it("renders guided New analysis and Settings pages cleanly", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/jobs")) return new Response("[]", { status: 200 });
        if (url.endsWith("/api/videos/local")) {
          return new Response(
            JSON.stringify([{ name: "match_video.mp4", readable: true, fps: 30, width: 1280, height: 720, total_frames: 407, duration_seconds: 13.57 }]),
            { status: 200 }
          );
        }
        if (url.endsWith("/api/health")) {
          return new Response(
            JSON.stringify({
              status: "ok",
              pipeline_version: "0.2.0",
              db_schema_version: 3,
              model: { ready: true, name: "yolo11n.pt", message: "Ready" },
              ollama: { available: true, models: ["qwen2.5:0.5b"], message: "Connected" },
              profiles: {},
            }),
            { status: 200 }
          );
        }
        return new Response("{}", { status: 200 });
      })
    );

    const { unmount } = renderRoute("/new");
    expect(await screen.findByText("1. Select video")).toBeInTheDocument();
    expect(screen.getByText("2. Choose processing profile")).toBeInTheDocument();
    expect(screen.getByText("3. Choose outputs")).toBeInTheDocument();
    expect(screen.getByText("4. Review and start")).toBeInTheDocument();
    unmount();

    renderRoute("/settings");
    expect(await screen.findByText("Interface & feedback preferences")).toBeInTheDocument();
  });

  it("supports Home pitch & theme customizations, dark/light switching, and cursor-reactive turf", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/api/jobs")) return new Response("[]", { status: 200 });
        if (url.endsWith("/api/health")) {
          return new Response(
            JSON.stringify({
              status: "ok",
              pipeline_version: "0.2.0",
              db_schema_version: 3,
              model: { ready: true, name: "yolo11n.pt", message: "Ready" },
              ollama: { available: true, models: ["qwen2.5:0.5b"], message: "Connected" },
              profiles: {},
            }),
            { status: 200 }
          );
        }
        return new Response("{}", { status: 200 });
      })
    );

    const { container } = renderRoute("/");
    expect(await screen.findByText("Pitch & appearance")).toBeInTheDocument();
    expect(container.querySelector(".pl-turf-stage")).not.toBeNull();

    // Switch to Dark theme
    fireEvent.click(screen.getAllByRole("button", { name: /^Dark$/i })[0]);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");

    // Trigger pointermove over window for cursor-reactive turf parallax
    fireEvent.pointerMove(window, { clientX: 420, clientY: 280 });

    // Switch turf surface to Championship cut, then Studio neutral (turf off)
    fireEvent.click(screen.getByRole("button", { name: /Championship cut/i }));
    expect(document.documentElement.getAttribute("data-turf")).toBe("floodlit");

    fireEvent.click(screen.getByRole("button", { name: /Studio neutral/i }));
    expect(document.documentElement.getAttribute("data-turf")).toBe("minimal");
    expect(container.querySelector(".pl-turf-stage")).toBeNull();
  });

  it("supports voice dictation and spoken AI replies in Ask AI", async () => {
    const analysis = makeCompletedAnalysis();
    const spokenTexts: string[] = [];
    const speakMock = vi.fn((u: { text: string }) => spokenTexts.push(u.text));
    const cancelMock = vi.fn();

    class FakeUtterance {
      text: string;
      lang = "";
      rate = 1;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(text: string) {
        this.text = text;
      }
    }

    let triggerResult: ((ev: unknown) => void) | null = null;
    class FakeRecognition {
      lang = "";
      interimResults = false;
      continuous = false;
      onresult: ((ev: unknown) => void) | null = null;
      onerror: ((ev: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      start() {
        triggerResult = (ev: unknown) => this.onresult?.(ev);
      }
      stop() {
        this.onend?.();
      }
      abort() {
        this.onend?.();
      }
    }

    vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance);
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      value: { speak: speakMock, cancel: cancelMock },
    });
    Object.defineProperty(window, "SpeechRecognition", {
      configurable: true,
      value: FakeRecognition,
    });

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/jobs")) return new Response(JSON.stringify([analysis.job]), { status: 200 });
        if (url.endsWith("/api/health")) {
          return new Response(
            JSON.stringify({
              status: "ok",
              pipeline_version: "0.2.0",
              db_schema_version: 3,
              model: { ready: true, name: "yolo11n.pt", message: "Ready" },
              ollama: { available: true, models: ["qwen2.5:0.5b"], message: "Connected" },
              profiles: {},
            }),
            { status: 200 }
          );
        }
        if (url.endsWith("/analysis")) return new Response(JSON.stringify(analysis), { status: 200 });
        if (url.endsWith("/tracking/overlays")) {
          return new Response(JSON.stringify({ width: 1280, height: 720, fps: 30, frames: [] }), { status: 200 });
        }
        if (url.endsWith("/chat") && init?.method === "POST") {
          return new Response(
            JSON.stringify({
              answer: "Track #8 moved 120 pixels.",
              provider: "ollama",
              model: "qwen2.5:0.5b",
              fallback_used: false,
              fallback_reason: null,
              generated_at: "2026-12-09T10:01:00Z",
              grounded_in: "Measured tracking metrics only.",
            }),
            { status: 200 }
          );
        }
        return new Response("{}", { status: 200 });
      })
    );

    renderRoute("/analysis/job-123?tab=ask");
    const dictateBtn = await screen.findByRole("button", { name: /Dictate/i });
    fireEvent.click(dictateBtn);
    expect(triggerResult).not.toBeNull();

    triggerResult!({
      results: [{ isFinal: true, length: 1, 0: { transcript: "Summarize this clip" } }],
    });

    expect(await screen.findByText(/Track #8 moved 120 pixels\./i)).toBeInTheDocument();
    await waitFor(() => expect(speakMock).toHaveBeenCalled());
    expect(spokenTexts[0]).toContain("Track 8 moved 120 pixels.");
  });
});
