import { useState } from "react";
import { motion } from "motion/react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { EmptyState } from "../components/ui/EmptyState";
import { MOTION_DURATION, PITCHLINE_EASE } from "../components/ui/motionTokens";
import { Skeleton } from "../components/ui/Skeleton";
import { useToast } from "../components/ui/Toast";
import { useCancelJob, useJob, useRerunJob } from "../hooks/usePitchLine";

export function JobProgressPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const navigate = useNavigate();
  const { pushToast } = useToast();
  const jobQuery = useJob(jobId);
  const cancelJob = useCancelJob();
  const rerunJob = useRerunJob();
  const [confirmCancel, setConfirmCancel] = useState(false);

  if (jobQuery.isLoading) {
    return (
      <Card>
        <div className="pl-stack">
          <Skeleton height={24} width="45%" />
          <Skeleton height={12} />
          <Skeleton height={80} />
        </div>
      </Card>
    );
  }

  if (jobQuery.error || !jobQuery.data) {
    return (
      <EmptyState
        tone="err"
        title="Job unavailable"
        description={jobQuery.error?.message || "This job could not be found in local storage."}
        action={<Link className="pl-btn" to="/">Return home</Link>}
      />
    );
  }

  const { job, events, previous_successful_job } = jobQuery.data;
  const active = job.status === "queued" || job.status === "running";

  const handleConfirmCancel = async () => {
    await cancelJob.mutateAsync(job.id);
    setConfirmCancel(false);
    pushToast("Cancellation requested.");
  };

  const handleRetry = async () => {
    const next = await rerunJob.mutateAsync(job.id);
    pushToast("Started a new run with the same configuration.");
    navigate(`/jobs/${next.id}`);
  };

  return (
    <motion.div
      className="pl-stack"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: MOTION_DURATION.base, ease: PITCHLINE_EASE }}
    >
      <Card>
        <div className="pl-between">
          <div>
            <h1 className="pl-h1">{job.match_title}</h1>
            <div className="pl-text-muted pl-mono" style={{ marginTop: 4 }}>
              {job.id} · {job.video_filename}
            </div>
          </div>
          <Badge status={job.status}>{job.status}</Badge>
        </div>

        <div
          role="progressbar"
          aria-valuenow={Math.round(job.progress)}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Job processing progress"
          style={{
            margin: "16px 0",
            height: 10,
            background: "var(--bg)",
            borderRadius: 6,
            border: "1px solid var(--border)",
            overflow: "hidden",
          }}
        >
          <motion.div
            initial={false}
            animate={{ scaleX: Math.min(1, Math.max(0, job.progress / 100)) }}
            transition={{ duration: MOTION_DURATION.progress, ease: PITCHLINE_EASE }}
            style={{ height: "100%", width: "100%", transformOrigin: "left", background: "var(--green)" }}
          />
        </div>

        <div className="pl-grid pl-grid-4">
          <div>
            <div className="pl-text-muted">Current stage</div>
            <div style={{ fontWeight: 500, marginTop: 2, textTransform: "capitalize" }}>{job.current_stage.replace(/_/g, " ")}</div>
          </div>
          <div>
            <div className="pl-text-muted">Progress</div>
            <div className="pl-mono" style={{ fontWeight: 500, marginTop: 2 }}>{job.progress.toFixed(1)}%</div>
          </div>
          <div>
            <div className="pl-text-muted">Video frames processed</div>
            <div className="pl-mono" style={{ fontWeight: 500, marginTop: 2 }}>
              {job.frames_processed} / {job.total_frames || "--"}
            </div>
          </div>
          <div>
            <div className="pl-text-muted">Elapsed / ETA</div>
            <div className="pl-mono" style={{ fontWeight: 500, marginTop: 2 }}>
              {job.elapsed_seconds.toFixed(1)}s / {job.eta_seconds != null && active ? `${job.eta_seconds.toFixed(0)}s` : "--"}
            </div>
          </div>
        </div>

        {job.error_message && (
          <div className={`pl-banner ${job.status === "failed" ? "pl-banner-err" : "pl-banner-warn"}`} style={{ marginTop: 16 }}>
            <strong>{job.error_type || job.status}</strong>
            <span>{job.error_message}</span>
          </div>
        )}

        <div className="pl-row" style={{ marginTop: 16 }}>
          {active && (
            <Button variant="danger" onClick={() => setConfirmCancel(true)}>
              Cancel analysis
            </Button>
          )}
          {job.status === "completed" && (
            <Link className="pl-btn pl-btn-primary" to={`/analysis/${job.id}`}>
              Open analysis workspace
            </Link>
          )}
          {(job.status === "failed" || job.status === "cancelled" || job.status === "interrupted") && (
            <Button variant="primary" loading={rerunJob.isPending} onClick={handleRetry}>
              Retry analysis
            </Button>
          )}
          <Link className="pl-btn" to="/recent">All analyses</Link>
        </div>
      </Card>

      {job.status !== "completed" && previous_successful_job && (
        <div className="pl-banner">
          <span>
            Previous completed analysis (separate job):{" "}
            <Link to={`/analysis/${previous_successful_job.id}`}>{previous_successful_job.match_title}</Link>
          </span>
        </div>
      )}

      <Card>
        <h2 className="pl-h2" style={{ marginBottom: 10 }}>Activity log</h2>
        {events.length === 0 ? (
          <p className="pl-text-muted">Waiting for worker events...</p>
        ) : (
          <pre className="pl-pre">
            {events.map((e) => `[${e.timestamp.slice(0, 19).replace("T", " ")}] [${e.level}] (${e.stage}) ${e.message}`).join("\n")}
          </pre>
        )}
      </Card>

      <ConfirmDialog
        open={confirmCancel}
        danger
        title="Cancel this analysis job?"
        description="The background worker will stop cleanly and no partial tracking metrics will be published as completed."
        confirmLabel="Cancel job"
        loading={cancelJob.isPending}
        onConfirm={handleConfirmCancel}
        onClose={() => setConfirmCancel(false)}
      />
    </motion.div>
  );
}
