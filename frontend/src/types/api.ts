export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled" | "interrupted";
export type HighlightReviewStatus = "pending_review" | "approved" | "rejected" | "dismissed";
export type EvidenceStatus = "measured" | "derived" | "suggested" | "requires_review";

export interface ProcessingConfigSummary {
  source_video: string;
  model_name: string;
  confidence: number | null;
  iou_threshold: number | null;
  detect_every: number | null;
  image_size: number | null;
  max_seconds: number | null;
  analysis_only: boolean | null;
  preview_max_seconds: number | null;
  device: string | null;
  use_ollama: boolean | null;
  ollama_model: string | null;
}

export interface JobSummary {
  id: string;
  project_id: string;
  project_name: string;
  match_id: string;
  match_title: string;
  video_filename: string;
  status: JobStatus;
  progress: number;
  current_stage: string;
  frames_processed: number;
  total_frames: number;
  elapsed_seconds: number;
  eta_seconds: number | null;
  error_type: string | null;
  error_message: string | null;
  profile_name: string;
  model_name: string;
  video_fps: number | null;
  video_width: number | null;
  video_height: number | null;
  video_duration_seconds: number | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  has_source_video: boolean;
  has_preview: boolean;
  has_tracking: boolean;
  config: ProcessingConfigSummary;
}

export interface JobEvent {
  id: number;
  timestamp: string;
  level: string;
  stage: string;
  message: string;
}

export interface PreviousJobRef {
  id: string;
  match_title: string;
  video_filename?: string | null;
  completed_at?: string | null;
}

export interface JobDetailResponse {
  job: JobSummary;
  events: JobEvent[];
  artifacts: { kind: string; filename: string; size_bytes: number; created_at: string }[];
  previous_successful_job: PreviousJobRef | null;
}

export interface TimelineSample {
  frame: number;
  timestamp_seconds: number;
  players_visible: number;
  ball_detections: number;
  ball_visible: boolean;
  mean_player_confidence: number;
  activity_pixels: number;
}

export interface TrackRow {
  track_id: number;
  visible_samples: number;
  visible_seconds_estimate: number;
  movement_pixels: number;
  average_confidence: number;
  first_seen_seconds: number;
  last_seen_seconds: number;
  quality: "high" | "medium" | "low";
  related_candidate_ids: string[];
  timestamps: number[];
}

export interface BallTimelinePoint {
  frame: number;
  timestamp_seconds: number;
  detections: number;
  visible: boolean;
  confidence: number | null;
}

export interface SampleInterval {
  start_seconds: number;
  end_seconds: number;
  start_frame: number;
  end_frame: number;
  sample_count: number;
}

export interface BallSummary {
  ball_detections: number;
  ball_visibility_percent: number;
  ball_average_confidence: number;
  timeline: BallTimelinePoint[];
  visible_intervals: SampleInterval[];
  missing_intervals: SampleInterval[];
  limitations: string[];
}

export interface EvidenceEvent {
  id: string;
  timestamp_seconds: number;
  frame: number;
  type: string;
  source: string;
  confidence: number | null;
  status: EvidenceStatus;
  description: string;
  track_ids: number[];
  evidence: Record<string, unknown>;
}

export interface TimelineMarker {
  id: string;
  timestamp_seconds: number;
  end_seconds: number;
  type: string;
  label: string;
  source: string;
  confidence: number | null;
  status: EvidenceStatus;
  review_status: HighlightReviewStatus | null;
  evidence: Record<string, unknown>;
}

export interface CandidateHighlight {
  id: string;
  job_id: string;
  rank: number;
  title: string;
  track_id: number;
  related_track_ids: number[];
  movement_pixels: number;
  window_movement_pixels: number | null;
  start_seconds: number | null;
  end_seconds: number | null;
  start_frame: number | null;
  end_frame: number | null;
  peak_frame: number | null;
  reason: string;
  confidence: number | null;
  review_status: HighlightReviewStatus;
  review_note: string;
  reviewed_at: string | null;
}

export interface ExportDescriptor {
  available: boolean;
  url: string | null;
  reason?: string | null;
}

export interface AnalysisResponse {
  job: JobSummary;
  metrics: {
    schema_version?: string;
    run_id?: string;
    generated_at?: string;
    duration_seconds: number;
    frames_analyzed: number;
    detection_interval: number;
    unique_player_tracks: number;
    ball_visibility_percent: number;
    ball_detections: number;
    ball_average_confidence: number;
    players: Array<{
      track_id: number;
      visible_samples: number;
      visible_seconds_estimate: number;
      movement_pixels: number;
      average_confidence: number;
    }>;
    warnings?: string[];
    limitations?: string[];
  };
  report: {
    schema_version?: string;
    provider?: string;
    model?: string | null;
    generated_at?: string;
    summary?: string;
    report?: string;
    ollama_report?: string;
    ollama_error?: string;
    evidence?: Record<string, unknown>;
    limitations?: string[];
    fallback?: {
      used: boolean;
      reason: string | null;
      requested_provider?: string;
      requested_model?: string | null;
      error?: string | null;
    };
    match_analysis_agent?: { summary: string; evidence: Record<string, unknown> };
    highlights_and_report_agent?: { report: string; candidate_highlights: unknown[] };
  };
  overview: {
    timeline: TimelineSample[];
    warnings: string[];
    limitations: string[];
  };
  tracks: TrackRow[];
  ball: BallSummary;
  events: EvidenceEvent[];
  timeline_markers: TimelineMarker[];
  highlights: CandidateHighlight[];
  media: {
    original_url: string | null;
    preview_url: string | null;
    overlays_url: string;
    has_source_video: boolean;
    has_preview: boolean;
    fps: number;
    width: number;
    height: number;
    total_frames: number;
    analyzed_duration_seconds: number;
  };
  exports: Record<"json" | "csv" | "markdown" | "annotated_video" | "pdf" | "clip", ExportDescriptor>;
}

export interface OverlayBox {
  track_id: number;
  x: number;
  y: number;
  w: number;
  h: number;
  conf: number;
  team?: number | null;
}

export interface OverlayData {
  width: number;
  height: number;
  fps: number;
  frames: Array<{
    frame: number;
    timestamp_seconds: number;
    players: OverlayBox[];
    ball: OverlayBox[];
  }>;
  teams?: Array<{ team: number; label: string; color: [number, number, number] }>;
}

export interface RawDataResponse {
  schema_version: string;
  metrics: Record<string, unknown>;
  agent_results: Record<string, unknown>;
  tracking_metadata: Record<string, unknown>;
  processing_config: ProcessingConfigSummary;
  job_metadata: JobSummary;
}

export interface TrackingFramesPage {
  total_records: number;
  offset: number;
  limit: number;
  records: Array<{
    frame: number;
    timestamp_seconds: number;
    players: unknown[];
    ball: unknown[];
  }>;
}

export interface HealthResponse {
  status: string;
  pipeline_version: string;
  db_schema_version: number;
  model: { ready: boolean; name: string; message: string };
  ollama: { available: boolean; models: string[]; message: string };
  profiles: Record<string, { label: string; description: string; detect_every: number; image_size: number }>;
}

export interface LocalVideoItem {
  name: string;
  readable: boolean;
  fps: number | null;
  width: number | null;
  height: number | null;
  total_frames: number | null;
  duration_seconds: number | null;
}

export interface HeatmapCell {
  x0: number;
  x1: number;
  y0: number;
  y1: number;
  count: number;
}

export interface HeatmapPoint {
  x: number;
  y: number;
  track_id: number;
  timestamp_seconds: number;
}

export interface HeatmapResponse {
  width: number;
  height: number;
  subject: "players" | "ball";
  track_id: number | null;
  bins_x: number;
  bins_y: number;
  total_positions: number;
  max_count: number;
  cells: HeatmapCell[];
  points: HeatmapPoint[];
  available_tracks: Array<{
    track_id: number;
    visible_samples: number;
    movement_pixels: number;
  }>;
  limitation: string;
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface MatchChatResponse {
  answer: string;
  provider: "ollama" | "local_fallback";
  model: string;
  fallback_used: boolean;
  fallback_reason: string | null;
  generated_at: string;
  grounded_in: string;
}

// ---- Tactical analysis (/api/jobs/{id}/tactics) ----

export interface TeamInfo {
  team: 0 | 1;
  label: string;
  color: [number, number, number];
  track_count: number;
}

export interface RadarPlayer {
  track_id: number;
  team: number | null;
  x: number;
  y: number;
}

export interface RadarFrame {
  frame: number;
  timestamp_seconds: number;
  segment: number;
  players: RadarPlayer[];
  ball: { x: number; y: number } | null;
}

export interface PhysicalPlayer {
  track_id: number;
  team: number | null;
  distance_m: number;
  tracked_seconds: number;
  top_speed_kmh: number;
  avg_speed_kmh: number;
}

export interface TacticsResponse {
  teams: {
    available: boolean;
    teams: TeamInfo[];
    other_track_count?: number;
    color_separation?: number;
    reason: string | null;
  };
  mapping: {
    mode: "homography" | "approximate" | "unavailable";
    note: string;
    pitch: [number, number];
    camera_compensated: boolean;
    camera_segments: number;
  };
  physical: {
    players: PhysicalPlayer[];
    teams: Array<{ team: 0 | 1; distance_m: number; top_speed_kmh: number; players: number }>;
  };
  possession: {
    available: boolean;
    percent: [number, number];
    samples: [number, number];
    controlled_samples: number;
    timeline: Array<{ timestamp_seconds: number; team: number | null; controlled: boolean }>;
    reason: string | null;
  };
  pitch_control: {
    available: boolean;
    percent: [number, number];
    frames: number;
    cols?: number;
    rows?: number;
    cell_m?: number;
    team_a_share: number[][];
    reason: string | null;
  };
  heatmaps: { cols: number; rows: number; cell_m: number; teams: [number[][], number[][]]; max_count: number };
  warnings: string[];
  radar_frames: RadarFrame[];
  radar_frame_step: number;
}
