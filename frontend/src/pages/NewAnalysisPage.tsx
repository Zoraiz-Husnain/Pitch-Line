import { useState } from "react";
import { motion } from "motion/react";
import { useNavigate } from "react-router-dom";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { MOTION_DURATION, PITCHLINE_EASE } from "../components/ui/motionTokens";
import { loadPreferences } from "../components/ui/preferences";
import { useToast } from "../components/ui/Toast";
import { UploadDropzone } from "../components/ui/UploadDropzone";
import { useCreateJob, useHealth, useLocalVideos, useUploadJob } from "../hooks/usePitchLine";

const PROFILES = [
  {
    id: "quick",
    name: "Quick",
    detail: "Every 5 frames · 640px inference",
    note: "Fastest overview pass on a laptop CPU",
    detectEvery: 5,
    imgsz: 640,
  },
  {
    id: "balanced",
    name: "Balanced",
    detail: "Every 5 frames · 960px inference",
    note: "Recommended for player tracks and ball recall",
    detectEvery: 5,
    imgsz: 960,
  },
  {
    id: "detailed",
    name: "Detailed",
    detail: "Every 2 frames · 960px inference",
    note: "Densest tracking pass; slowest on CPU",
    detectEvery: 2,
    imgsz: 960,
  },
] as const;

export function NewAnalysisPage() {
  const navigate = useNavigate();
  const { pushToast } = useToast();
  const prefs = loadPreferences();
  const health = useHealth();
  const localVideos = useLocalVideos();
  const createJob = useCreateJob();
  const uploadJob = useUploadJob();

  const [mode, setMode] = useState<"local" | "upload">("local");
  const [videoName, setVideoName] = useState("match_video.mp4");
  const [file, setFile] = useState<File | null>(null);
  const [matchTitle, setMatchTitle] = useState("");
  const [profile, setProfile] = useState<"quick" | "balanced" | "detailed">(prefs.defaultProfile);
  const [maxSecondsInput, setMaxSecondsInput] = useState("15");
  const maxSeconds = Number(maxSecondsInput) || 0;
  const [analysisOnly, setAnalysisOnly] = useState(true);
  const [useOllama, setUseOllama] = useState(true);
  const [ollamaModel, setOllamaModel] = useState("qwen2.5:0.5b");

  const selectedLocal = localVideos.data?.find((v) => v.name === videoName) ?? localVideos.data?.[0];
  const selectedProfile = PROFILES.find((p) => p.id === profile) ?? PROFILES[1];

  const effectiveMaxSeconds = maxSeconds > 0 ? maxSeconds : 15;
  const estimatedSamples = selectedLocal?.fps
    ? Math.ceil((Math.min(effectiveMaxSeconds, selectedLocal.duration_seconds || effectiveMaxSeconds) * selectedLocal.fps) / selectedProfile.detectEvery)
    : Math.ceil((effectiveMaxSeconds * 30) / selectedProfile.detectEvery);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (maxSeconds < 1 || maxSeconds > 3600) {
      pushToast("Duration must be between 1 and 3600 seconds.", "err");
      return;
    }

    if (mode === "upload") {
      if (!file) return;
      const form = new FormData();
      form.append("file", file);
      form.append("match_title", matchTitle);
      form.append("profile_name", profile);
      form.append("max_seconds", String(maxSeconds));
      form.append("analysis_only", String(analysisOnly));
      form.append("use_ollama", String(useOllama));
      form.append("ollama_model", ollamaModel);
      const job = await uploadJob.mutateAsync(form);
      pushToast(`Uploaded ${file.name} and started background job.`);
      navigate(`/jobs/${job.id}`);
      return;
    }

    const targetName = selectedLocal?.name || videoName;
    const job = await createJob.mutateAsync({
      video_name: targetName,
      match_title: matchTitle,
      profile_name: profile,
      max_seconds: maxSeconds,
      analysis_only: analysisOnly,
      use_ollama: useOllama,
      ollama_model: ollamaModel,
    });
    pushToast(`Started analysis job for ${targetName}.`);
    navigate(`/jobs/${job.id}`);
  };

  const submitting = createJob.isPending || uploadJob.isPending;
  const submitError = createJob.error || uploadJob.error;

  return (
    <motion.form
      className="pl-stack"
      onSubmit={handleSubmit}
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: MOTION_DURATION.base, ease: PITCHLINE_EASE }}
    >
      <div>
        <h1 className="pl-h1">New analysis</h1>
        <p className="pl-text-sec" style={{ margin: "4px 0 0" }}>
          Configure local detection, tracking, and report generation in four steps
        </p>
      </div>

      {/* Step 1: Select video */}
      <Card>
        <h2 className="pl-h2">1. Select video</h2>
        <div className="pl-row" style={{ margin: "12px 0" }}>
          <Button variant={mode === "local" ? "primary" : "secondary"} size="sm" onClick={() => setMode("local")}>
            Project folder video
          </Button>
          <Button variant={mode === "upload" ? "primary" : "secondary"} size="sm" onClick={() => setMode("upload")}>
            Upload from computer
          </Button>
        </div>

        {mode === "local" ? (
          <div className="pl-grid pl-grid-2">
            <div>
              <label className="pl-text-sec" htmlFor="na-local-video">Available local video</label>
              <select
                id="na-local-video"
                className="pl-select"
                style={{ width: "100%", marginTop: 6 }}
                value={selectedLocal?.name || videoName}
                onChange={(e) => setVideoName(e.target.value)}
              >
                {(localVideos.data || []).map((v) => (
                  <option key={v.name} value={v.name}>
                    {v.name} ({v.width}x{v.height}, {v.duration_seconds}s)
                  </option>
                ))}
              </select>
            </div>
            {selectedLocal && (
              <Card compact raised>
                <div className="pl-text-muted">Video metadata preview</div>
                <div className="pl-mono" style={{ marginTop: 6 }}>
                  {selectedLocal.width}x{selectedLocal.height} ·{" "}
                  {selectedLocal.fps ? Number(selectedLocal.fps).toFixed(1).replace(/\.0$/, "") : "--"} FPS ·{" "}
                  {selectedLocal.duration_seconds != null ? Number(selectedLocal.duration_seconds).toFixed(1) : "--"}s ({selectedLocal.total_frames} frames)
                </div>
              </Card>
            )}
          </div>
        ) : (
          <div>
            <UploadDropzone file={file} onFileSelected={setFile} />
            {uploadJob.isPending && (
              <div className="pl-banner pl-banner-ok" style={{ marginTop: 10 }}>
                Uploading video to local workspace and creating job...
              </div>
            )}
          </div>
        )}

        <div style={{ marginTop: 12 }}>
          <label className="pl-text-sec" htmlFor="na-match-title">Match label (optional)</label>
          <input
            id="na-match-title"
            className="pl-input"
            type="text"
            placeholder="Defaults to video filename"
            value={matchTitle}
            onChange={(e) => setMatchTitle(e.target.value)}
            style={{ width: "100%", maxWidth: 420, display: "block", marginTop: 6 }}
          />
        </div>
      </Card>

      {/* Step 2: Processing profile */}
      <Card>
        <h2 className="pl-h2">2. Choose processing profile</h2>
        <div className="pl-grid pl-grid-3" style={{ marginTop: 12 }}>
          {PROFILES.map((p) => {
            const active = profile === p.id;
            return (
              <button
                key={p.id}
                type="button"
                aria-pressed={active}
                onClick={() => setProfile(p.id)}
                className="pl-card pl-card-compact"
                style={{
                  textAlign: "left",
                  cursor: "pointer",
                  borderColor: active ? "var(--green)" : "var(--border)",
                  background: active ? "var(--green-soft)" : "var(--surface)",
                }}
              >
                <div style={{ fontWeight: 600, color: "var(--ink)" }}>{p.name}</div>
                <div className="pl-mono" style={{ marginTop: 4, color: "var(--ink-secondary)" }}>{p.detail}</div>
                <div className="pl-text-muted" style={{ marginTop: 4 }}>{p.note}</div>
              </button>
            );
          })}
        </div>

        <div style={{ marginTop: 14 }}>
          <label className="pl-text-sec" htmlFor="na-max-seconds">Maximum duration to analyze (seconds)</label>
          <div className="pl-row" style={{ marginTop: 6 }}>
            <input
              id="na-max-seconds"
              className="pl-input pl-mono"
              type="number"
              min={1}
              max={3600}
              value={maxSecondsInput}
              onChange={(e) => setMaxSecondsInput(e.target.value)}
              onBlur={() => {
                if (!maxSecondsInput.trim() || Number(maxSecondsInput) < 1) setMaxSecondsInput("15");
              }}
              style={{ width: 110 }}
            />
            <span className="pl-text-muted">Use 5–15s for a quick test, or 300s+ for longer clips</span>
          </div>
        </div>
      </Card>

      {/* Step 3: Outputs */}
      <Card>
        <h2 className="pl-h2">3. Choose outputs</h2>
        <div className="pl-stack" style={{ marginTop: 12, gap: 10 }}>
          <label className="pl-row">
            <input
              type="checkbox"
              checked={!analysisOnly}
              onChange={(e) => setAnalysisOnly(!e.target.checked)}
            />
            <span>Render annotated preview MP4 (boxes, IDs, and ball markers; adds encoding time)</span>
          </label>
          <div className="pl-row">
            <label className="pl-row">
              <input
                type="checkbox"
                checked={useOllama}
                onChange={(e) => setUseOllama(e.target.checked)}
              />
              <span>Generate plain-English summary with local Ollama model</span>
            </label>
            <input
              aria-label="Ollama model name"
              className="pl-input pl-mono"
              value={ollamaModel}
              disabled={!useOllama}
              onChange={(e) => setOllamaModel(e.target.value)}
              style={{ width: 160, height: 32 }}
            />
            <span className="pl-text-muted">
              {health.data?.ollama.available
                ? "Ollama is online"
                : "Ollama is currently offline — deterministic fallback will run automatically"}
            </span>
          </div>
        </div>
      </Card>

      {/* Step 4: Review and start */}
      <Card raised>
        <div className="pl-between">
          <div>
            <h2 className="pl-h2">4. Review and start</h2>
            <div className="pl-text-sec" style={{ marginTop: 4 }}>
              Source: <span className="pl-mono">{mode === "upload" ? file?.name || "No file chosen" : selectedLocal?.name || videoName}</span> ·{" "}
              Profile: {selectedProfile.name} · Estimated detections: <span className="pl-mono">~{estimatedSamples}</span> sampled frames
            </div>
          </div>
          <Button
            type="submit"
            variant="primary"
            loading={submitting}
            disabled={mode === "upload" && !file}
          >
            Start analysis
          </Button>
        </div>
        {submitError && (
          <div className="pl-banner pl-banner-err" style={{ marginTop: 12 }}>
            {submitError.message}
          </div>
        )}
      </Card>
    </motion.form>
  );
}
