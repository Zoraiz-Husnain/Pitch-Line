import { useState } from "react";
import { motion } from "motion/react";
import { RotateCcw } from "lucide-react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { EvidenceTimeline } from "../components/EvidenceTimeline";
import { AskAiTab } from "../components/tabs/AskAiTab";
import { BallTab } from "../components/tabs/BallTab";
import { EventsTab } from "../components/tabs/EventsTab";
import { HeatmapTab } from "../components/tabs/HeatmapTab";
import { HighlightsTab } from "../components/tabs/HighlightsTab";
import { OverviewTab } from "../components/tabs/OverviewTab";
import { PlayersTab } from "../components/tabs/PlayersTab";
import { RawDataTab } from "../components/tabs/RawDataTab";
import { TacticsTab } from "../components/tabs/TacticsTab";
import { ReportsTab } from "../components/tabs/ReportsTab";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { DropdownMenu } from "../components/ui/DropdownMenu";
import { EmptyState } from "../components/ui/EmptyState";
import { MOTION_DURATION, PITCHLINE_EASE } from "../components/ui/motionTokens";
import { Skeleton } from "../components/ui/Skeleton";
import { useToast } from "../components/ui/Toast";
import { VideoReviewPlayer } from "../components/VideoReviewPlayer";
import { useAnalysis, useRerunJob, useTrackingOverlays } from "../hooks/usePitchLine";
import type { JobSummary, PreviousJobRef } from "../types/api";

type TabKey = "overview" | "tactics" | "heatmap" | "players" | "ball" | "events" | "highlights" | "reports" | "ask" | "raw";

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: "overview", label: "Overview" },
  { key: "tactics", label: "Tactics" },
  { key: "heatmap", label: "Heatmap" },
  { key: "players", label: "Players" },
  { key: "ball", label: "Ball" },
  { key: "events", label: "Events" },
  { key: "highlights", label: "Highlights" },
  { key: "reports", label: "Reports" },
  { key: "ask", label: "Ask AI" },
  { key: "raw", label: "Raw data" },
];

export function AnalysisWorkspacePage() {
  const { jobId } = useParams<{ jobId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const { pushToast } = useToast();
  const analysisQuery = useAnalysis(jobId);
  const rerunMutation = useRerunJob();

  const paramTab = searchParams.get("tab") as TabKey | null;
  const activeTab: TabKey = paramTab && TABS.some((t) => t.key === paramTab) ? paramTab : "overview";

  const [seekRequest, setSeekRequest] = useState<{ time: number; seq: number } | null>(null);
  const [videoTime, setVideoTime] = useState(0);
  const [exportState, setExportState] = useState<{ status: "idle" | "loading" | "success" | "error"; message?: string }>({
    status: "idle",
  });

  const isCompleted = analysisQuery.data?.job.status === "completed";
  const overlaysQuery = useTrackingOverlays(jobId, Boolean(isCompleted));

  const setActiveTab = (tab: TabKey) => {
    setSearchParams({ tab }, { replace: true });
  };

  const handleSeek = (seconds: number) => {
    setSeekRequest((prev) => ({ time: Math.max(0, seconds), seq: (prev?.seq ?? 0) + 1 }));
    setVideoTime(Math.max(0, seconds));
  };

  const handleRerun = async () => {
    if (!jobId) return;
    const next = await rerunMutation.mutateAsync(jobId);
    pushToast("Started rerun job.");
    navigate(`/jobs/${next.id}`);
  };

  const handleExport = async (fmt: string, url: string | null, filename: string, unavailableReason?: string | null) => {
    if (!url) {
      const msg = unavailableReason || `${fmt.toUpperCase()} export is unavailable.`;
      setExportState({ status: "error", message: msg });
      pushToast(msg, "err");
      return;
    }
    setExportState({ status: "loading", message: `Exporting ${fmt}...` });
    try {
      await api.downloadExport(url, filename);
      const okMsg = `Downloaded ${filename}.`;
      setExportState({ status: "success", message: okMsg });
      pushToast(okMsg);
    } catch (err) {
      const errMsg = err instanceof ApiError ? err.message : `Failed exporting ${fmt}.`;
      setExportState({ status: "error", message: errMsg });
      pushToast(errMsg, "err");
    }
  };

  if (analysisQuery.isLoading) {
    return (
      <Card>
        <div className="pl-stack">
          <div className="pl-text-sec">Loading analysis workspace...</div>
          <Skeleton height={28} width="40%" />
          <Skeleton height={280} />
          <Skeleton height={64} />
        </div>
      </Card>
    );
  }

  if (analysisQuery.error) {
    const err = analysisQuery.error;
    const detailJob = err.detail.job as JobSummary | undefined;
    const prevJob = err.detail.previous_successful_job as PreviousJobRef | undefined;

    if (err.status === 404 && err.code === "job_not_found") {
      return (
        <EmptyState
          tone="err"
          title="Job not found"
          description={err.message}
          action={<Link className="pl-btn" to="/">Return home</Link>}
        />
      );
    }

    if (err.code === "artifact_missing" || err.code === "artifact_unreadable") {
      return (
        <EmptyState
          tone="err"
          title="Artifact unavailable"
          description={err.message}
          action={
            <>
              <Button variant="primary" loading={rerunMutation.isPending} onClick={handleRerun}>
                Rerun analysis
              </Button>
              <Link className="pl-btn" to="/">Back to jobs</Link>
            </>
          }
        />
      );
    }

    return (
      <Card>
        <div className={`pl-banner ${detailJob?.status === "failed" ? "pl-banner-err" : "pl-banner-warn"}`}>
          <div className="pl-between">
            <strong>Analysis unavailable ({detailJob?.status || "incomplete"}): {err.message}</strong>
            {detailJob && <Badge status={detailJob.status}>{detailJob.status}</Badge>}
          </div>
          {detailJob?.error_message && <div className="pl-text-sec">{detailJob.error_message}</div>}
        </div>

        <div className="pl-row" style={{ marginTop: 14 }}>
          {detailJob && (detailJob.status === "queued" || detailJob.status === "running") && (
            <Link className="pl-btn pl-btn-primary" to={`/jobs/${detailJob.id}`}>
              Monitor live progress
            </Link>
          )}
          <Button loading={rerunMutation.isPending} onClick={handleRerun}>Rerun job</Button>
          <Link className="pl-btn" to="/">Back to jobs</Link>
        </div>

        {prevJob && (
          <div className="pl-banner" style={{ marginTop: 14 }}>
            <span>
              Previous successful analysis (separate job):{" "}
              <Link to={`/analysis/${prevJob.id}`}>{prevJob.match_title}</Link>{" "}
              <span className="pl-text-muted pl-mono">({prevJob.id})</span>
            </span>
          </div>
        )}
      </Card>
    );
  }

  const analysis = analysisQuery.data;
  if (!analysis || analysis.job.status !== "completed") {
    return <div className="pl-banner pl-banner-err">Analysis payload is unavailable.</div>;
  }

  const { job, metrics, exports: exp } = analysis;

  return (
    <motion.div
      className="pl-stack"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: MOTION_DURATION.base, ease: PITCHLINE_EASE }}
    >
      {/* Workspace Header */}
      <Card compact>
        <div className="pl-between">
          <div>
            <div className="pl-text-muted">
              {job.project_name} · Source <span className="pl-mono">{job.video_filename}</span> · Job{" "}
              <span className="pl-mono">{job.id.slice(0, 20)}</span>
            </div>
            <h1 className="pl-h1" style={{ marginTop: 4 }}>{job.match_title}</h1>
            <div className="pl-row pl-text-sec" style={{ marginTop: 6 }}>
              <Badge status={job.status}>{job.status}</Badge>
              <span className="pl-tabular">Duration {metrics.duration_seconds.toFixed(1)}s</span>
              <span>Profile: {job.profile_name}</span>
              <span className="pl-mono">{job.model_name}</span>
              <span className="pl-mono">
                {job.completed_at ? job.completed_at.slice(0, 19).replace("T", " ") : "--"}
              </span>
            </div>
          </div>

          <div className="pl-row">
            <DropdownMenu
              label={exportState.status === "loading" ? "Exporting..." : "Export"}
              disabled={exportState.status === "loading"}
              items={[
                {
                  id: "json",
                  label: "JSON bundle",
                  available: exp.json.available,
                  onSelect: () => handleExport("json", exp.json.url, `${job.id}_bundle.json`),
                },
                {
                  id: "csv",
                  label: "Visual tracks CSV",
                  available: exp.csv.available,
                  onSelect: () => handleExport("csv", exp.csv.url, `${job.id}_tracks.csv`),
                },
                {
                  id: "markdown",
                  label: "Markdown report",
                  available: exp.markdown.available,
                  onSelect: () => handleExport("markdown", exp.markdown.url, `${job.id}_report.md`),
                },
                {
                  id: "annotated_video",
                  label: "Annotated preview MP4",
                  available: exp.annotated_video.available,
                  hint: exp.annotated_video.reason,
                  onSelect: () =>
                    handleExport(
                      "annotated video",
                      exp.annotated_video.url,
                      `${job.id}_preview.mp4`,
                      exp.annotated_video.reason
                    ),
                },
                {
                  id: "pdf",
                  label: "PDF report",
                  available: false,
                  hint: exp.pdf.reason,
                  onSelect: () => handleExport("pdf", null, `${job.id}.pdf`, exp.pdf.reason),
                },
              ]}
            />
            <Button size="sm" loading={rerunMutation.isPending} onClick={handleRerun}>
              <RotateCcw size={14} strokeWidth={1.5} />
              <span>Rerun</span>
            </Button>
          </div>
        </div>

        {exportState.status !== "idle" && (
          <div
            className={`pl-banner ${
              exportState.status === "error" ? "pl-banner-err" : exportState.status === "success" ? "pl-banner-ok" : ""
            }`}
            style={{ marginTop: 12 }}
          >
            {exportState.message}
          </div>
        )}
      </Card>

      {/* Primary Video Review Area */}
      <VideoReviewPlayer
        media={analysis.media}
        overlays={overlaysQuery.data}
        detectEvery={metrics.detection_interval}
        seekRequest={seekRequest}
        onTimeChange={setVideoTime}
      />

      {/* Signature Pitch-Line Evidence Timeline */}
      <EvidenceTimeline
        markers={analysis.timeline_markers}
        durationSeconds={metrics.duration_seconds}
        currentTime={videoTime}
        onSeek={handleSeek}
      />

      {/* Section Tabs */}
      <div className="pl-tabs" role="tablist" aria-label="Analysis workspace sections">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={activeTab === t.key}
            className={`pl-tab ${activeTab === t.key ? "pl-tab-active" : ""}`}
            onClick={() => setActiveTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>

      <motion.div
        key={activeTab}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: MOTION_DURATION.fast, ease: PITCHLINE_EASE }}
      >
        {activeTab === "overview" && <OverviewTab analysis={analysis} />}
        {activeTab === "tactics" && <TacticsTab jobId={job.id} videoTime={videoTime} onSeek={handleSeek} />}
        {activeTab === "heatmap" && <HeatmapTab jobId={job.id} onSeek={handleSeek} />}
        {activeTab === "players" && (
          <PlayersTab tracks={analysis.tracks} highlights={analysis.highlights} onSeek={handleSeek} />
        )}
        {activeTab === "ball" && <BallTab ball={analysis.ball} onSeek={handleSeek} />}
        {activeTab === "events" && <EventsTab events={analysis.events} onSeek={handleSeek} />}
        {activeTab === "highlights" && (
          <HighlightsTab
            jobId={job.id}
            highlights={analysis.highlights}
            clipExport={exp.clip}
            onSeek={handleSeek}
          />
        )}
        {activeTab === "reports" && <ReportsTab analysis={analysis} />}
        {activeTab === "ask" && <AskAiTab jobId={job.id} defaultModel={job.config.ollama_model} />}
        {activeTab === "raw" && <RawDataTab jobId={job.id} />}
      </motion.div>
    </motion.div>
  );
}
