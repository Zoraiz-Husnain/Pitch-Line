import { useState } from "react";
import { motion } from "motion/react";
import {
  ArrowRight,
  Monitor,
  Moon,
  PlusCircle,
  RotateCcw,
  SlidersHorizontal,
  Sun,
} from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { MOTION_DURATION, PITCHLINE_EASE } from "../components/ui/motionTokens";
import type { AccentPreset, TurfIntensity, TurfMotion, TurfStyle } from "../components/ui/preferences";
import { Skeleton } from "../components/ui/Skeleton";
import { useTheme } from "../components/ui/ThemeProvider";
import { useHealth, useJobs } from "../hooks/usePitchLine";

const TURF_PRESETS: Array<{ id: TurfStyle; label: string; sub: string; chip: string }> = [
  { id: "lush", label: "Matchday turf", sub: "Mown stadium stripes", chip: "linear-gradient(135deg, #5AA070 50%, #4A8F60 50%)" },
  { id: "floodlit", label: "Championship cut", sub: "Deep emerald pitch", chip: "linear-gradient(135deg, #3D8356 50%, #2D6F45 50%)" },
  { id: "chalkboard", label: "Tactics slate", sub: "Muted coaching board", chip: "linear-gradient(135deg, #8DA396 50%, #7B9285 50%)" },
  { id: "minimal", label: "Studio neutral", sub: "Flat surface, turf off", chip: "#D8DDD9" },
];

const ACCENT_PRESETS: Array<{ id: AccentPreset; label: string; color: string }> = [
  { id: "emerald", label: "Pitch emerald", color: "#176B4D" },
  { id: "turf", label: "Turf green", color: "#1E7A3A" },
  { id: "amber", label: "Floodlight amber", color: "#B8741A" },
];

export function HomePage() {
  const navigate = useNavigate();
  const health = useHealth();
  const jobsQuery = useJobs();
  const { prefs, updatePrefs, resetThemePrefs } = useTheme();
  const [studioOpen, setStudioOpen] = useState(true);

  const jobs = jobsQuery.data ?? [];
  const activeJob = jobs.find((j) => j.status === "queued" || j.status === "running");
  const lastCompleted = jobs.find((j) => j.status === "completed");

  return (
    <motion.div
      className="pl-stack"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: MOTION_DURATION.base, ease: PITCHLINE_EASE }}
    >
      <div className="pl-between">
        <div>
          <h1 className="pl-h1">Match analysis workstation</h1>
          <p className="pl-text-sec" style={{ margin: "4px 0 0" }}>
            Track anonymous player paths, ball visibility, and movement moments from local match video
          </p>
        </div>
        <div className="pl-row">
          <Button
            variant="secondary"
            onClick={() => setStudioOpen((open) => !open)}
            aria-expanded={studioOpen}
          >
            <SlidersHorizontal size={16} strokeWidth={1.5} />
            <span>{studioOpen ? "Hide pitch theme" : "Pitch & theme"}</span>
          </Button>
          <Button variant="primary" onClick={() => navigate("/new")}>
            <PlusCircle size={16} strokeWidth={1.5} />
            <span>New analysis</span>
          </Button>
        </div>
      </div>

      {/* Interactive Pitch & Theme Customization Studio on Home */}
      {studioOpen && (
        <Card>
          <div className="pl-between" style={{ marginBottom: 16 }}>
            <div>
              <h2 className="pl-h2">Pitch & appearance</h2>
              <p className="pl-text-muted" style={{ margin: "4px 0 0" }}>
                Move your cursor across the screen to part the turf blades and shift the pitch view
              </p>
            </div>
            <Button size="sm" variant="ghost" onClick={resetThemePrefs}>
              <RotateCcw size={14} strokeWidth={1.5} />
              <span>Reset look</span>
            </Button>
          </div>

          <div className="pl-stack" style={{ gap: 16 }}>
            <div>
              <div className="pl-text-muted" style={{ marginBottom: 8, fontWeight: 500 }}>
                Field surface
              </div>
              <div className="pl-swatch-grid">
                {TURF_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    className={`pl-swatch-btn ${prefs.turfStyle === preset.id ? "pl-swatch-btn-active" : ""}`}
                    aria-pressed={prefs.turfStyle === preset.id}
                    onClick={() => updatePrefs({ turfStyle: preset.id })}
                  >
                    <span className="pl-swatch-chip" style={{ background: preset.chip }} aria-hidden="true" />
                    <span>
                      <span style={{ display: "block", lineHeight: 1.2 }}>{preset.label}</span>
                      <span className="pl-text-muted" style={{ fontSize: "0.75rem", fontWeight: 400 }}>
                        {preset.sub}
                      </span>
                    </span>
                  </button>
                ))}
              </div>
            </div>

            <div className="pl-grid pl-grid-4" style={{ alignItems: "end" }}>
              <div className="pl-field">
                <label>Theme mode</label>
                <div className="pl-row" style={{ gap: 4 }}>
                  <Button
                    size="sm"
                    variant={prefs.themeMode === "light" ? "primary" : "secondary"}
                    onClick={() => updatePrefs({ themeMode: "light" })}
                  >
                    <Sun size={14} strokeWidth={1.5} />
                    <span>Light</span>
                  </Button>
                  <Button
                    size="sm"
                    variant={prefs.themeMode === "dark" ? "primary" : "secondary"}
                    onClick={() => updatePrefs({ themeMode: "dark" })}
                  >
                    <Moon size={14} strokeWidth={1.5} />
                    <span>Dark</span>
                  </Button>
                  <Button
                    size="sm"
                    variant={prefs.themeMode === "system" ? "primary" : "secondary"}
                    onClick={() => updatePrefs({ themeMode: "system" })}
                  >
                    <Monitor size={14} strokeWidth={1.5} />
                    <span>System</span>
                  </Button>
                </div>
              </div>

              <div className="pl-field">
                <label htmlFor="home-turf-motion">Cursor turf response</label>
                <select
                  id="home-turf-motion"
                  className="pl-select"
                  disabled={prefs.turfStyle === "minimal"}
                  value={prefs.turfMotion}
                  onChange={(e) => updatePrefs({ turfMotion: e.target.value as TurfMotion })}
                >
                  <option value="interactive">Interactive grass & parallax</option>
                  <option value="parallax">Field parallax only</option>
                  <option value="static">Static mown pitch</option>
                </select>
              </div>

              <div className="pl-field">
                <label htmlFor="home-turf-intensity">Turf visibility</label>
                <select
                  id="home-turf-intensity"
                  className="pl-select"
                  disabled={prefs.turfStyle === "minimal"}
                  value={prefs.turfIntensity}
                  onChange={(e) => updatePrefs({ turfIntensity: e.target.value as TurfIntensity })}
                >
                  <option value="subtle">Subtle backdrop</option>
                  <option value="balanced">Balanced field</option>
                  <option value="vivid">Vivid stadium turf</option>
                </select>
              </div>

              <div className="pl-field">
                <label>Accent ink</label>
                <div className="pl-row" style={{ gap: 6 }}>
                  {ACCENT_PRESETS.map((acc) => (
                    <button
                      key={acc.id}
                      type="button"
                      className={`pl-btn pl-btn-sm ${prefs.accentPreset === acc.id ? "pl-swatch-btn-active" : ""}`}
                      aria-pressed={prefs.accentPreset === acc.id}
                      onClick={() => updatePrefs({ accentPreset: acc.id })}
                    >
                      <span
                        aria-hidden="true"
                        style={{
                          width: 10,
                          height: 10,
                          borderRadius: "50%",
                          background: acc.color,
                        }}
                      />
                      <span>{acc.label.split(" ")[1]}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div className="pl-between" style={{ paddingTop: 4, borderTop: "1px solid var(--border)" }}>
              <div className="pl-row" style={{ gap: 20 }}>
                <label className="pl-row" style={{ fontSize: "0.8125rem", cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={prefs.pitchLines}
                    disabled={prefs.turfStyle === "minimal"}
                    onChange={(e) => updatePrefs({ pitchLines: e.target.checked })}
                  />
                  <span>Show chalk touchlines & center circle</span>
                </label>

                <label className="pl-row" style={{ fontSize: "0.8125rem", cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={prefs.density === "compact"}
                    onChange={(e) =>
                      updatePrefs({ density: e.target.checked ? "compact" : "comfortable" })
                    }
                  />
                  <span>Compact panel density</span>
                </label>
              </div>

              <span className="pl-text-muted">Saved automatically to this workstation</span>
            </div>
          </div>
        </Card>
      )}

      {/* System readiness strip */}
      <Card compact raised>
        <div className="pl-between">
          <div className="pl-row" style={{ gap: 24 }}>
            <div>
              <div className="pl-text-muted">Detection model</div>
              <div className="pl-row" style={{ marginTop: 4 }}>
                <Badge status={health.data?.model.ready ? "ready" : "failed"}>
                  {health.data?.model.ready ? "Ready" : health.isLoading ? "Checking" : "Missing"}
                </Badge>
                <span className="pl-mono">{health.data?.model.name ?? "yolo11s.pt"}</span>
              </div>
            </div>
            <div>
              <div className="pl-text-muted">Local Ollama LLM</div>
              <div className="pl-row" style={{ marginTop: 4 }}>
                <Badge status={health.data?.ollama.available ? "online" : "queued"}>
                  {health.data?.ollama.available ? "Online" : "Offline (local fallback)"}
                </Badge>
              </div>
            </div>
            <div>
              <div className="pl-text-muted">Local database</div>
              <div className="pl-tabular" style={{ marginTop: 4, fontWeight: 500, fontSize: "0.875rem" }}>
                SQLite v{health.data?.db_schema_version ?? "--"} · {jobs.length} stored job{jobs.length === 1 ? "" : "s"}
              </div>
            </div>
          </div>
          <Link to="/settings" className="pl-text-sec">Configure defaults</Link>
        </div>
      </Card>

      {/* Active job banner */}
      {activeJob && (
        <div className="pl-banner pl-banner-ok">
          <div className="pl-between">
            <div>
              <strong>Analysis in progress: {activeJob.match_title}</strong>
              <div className="pl-text-sec">
                Stage: <span style={{ textTransform: "capitalize" }}>{activeJob.current_stage.replace(/_/g, " ")}</span> · {activeJob.progress.toFixed(0)}% · {activeJob.video_filename}
              </div>
            </div>
            <Link className="pl-btn pl-btn-primary pl-btn-sm" to={`/jobs/${activeJob.id}`}>
              Monitor progress
            </Link>
          </div>
        </div>
      )}

      {/* Last successful analysis */}
      {lastCompleted && (
        <Card>
          <div className="pl-between">
            <div>
              <div className="pl-text-muted">Latest completed run</div>
              <div className="pl-row" style={{ marginTop: 4 }}>
                <h2 className="pl-h2">{lastCompleted.match_title}</h2>
                <Badge status="completed">Completed</Badge>
              </div>
              <div className="pl-text-sec" style={{ marginTop: 4 }}>
                <span className="pl-mono">{lastCompleted.video_filename}</span> · Profile: {lastCompleted.profile_name} · Elapsed{" "}
                <span className="pl-mono">{lastCompleted.elapsed_seconds.toFixed(1)}s</span>
              </div>
            </div>
            <div className="pl-row">
              <Link className="pl-btn pl-btn-sm" to={`/analysis/${lastCompleted.id}?tab=tactics`}>
                Tactics
              </Link>
              <Link className="pl-btn pl-btn-sm" to={`/analysis/${lastCompleted.id}?tab=heatmap`}>
                Heatmap
              </Link>
              <Link className="pl-btn pl-btn-sm" to={`/analysis/${lastCompleted.id}?tab=ask`}>
                Ask AI
              </Link>
              <Link className="pl-btn pl-btn-sm" to={`/analysis/${lastCompleted.id}?tab=reports`}>
                Report
              </Link>
              <Link className="pl-btn pl-btn-primary pl-btn-sm" to={`/analysis/${lastCompleted.id}`}>
                <span>Open workspace</span>
                <ArrowRight size={14} strokeWidth={1.5} />
              </Link>
            </div>
          </div>
        </Card>
      )}

      {/* Recent analyses */}
      <Card>
        <div className="pl-between" style={{ marginBottom: 12 }}>
          <div>
            <h2 className="pl-h2">Recent analyses</h2>
            <p className="pl-text-muted" style={{ margin: "4px 0 0" }}>
              Open a completed run to review footage, spatial heatmaps, and evidence markers
            </p>
          </div>
          {jobs.length > 0 && (
            <Link to="/recent" className="pl-text-sec">View all ({jobs.length})</Link>
          )}
        </div>

        {jobsQuery.isLoading ? (
          <div className="pl-stack">
            <Skeleton height={36} />
            <Skeleton height={36} />
            <Skeleton height={36} />
          </div>
        ) : jobs.length === 0 ? (
          <EmptyState
            title="No match analyses yet"
            description="Upload a football clip or run the sample video to measure visual tracks, ball detection visibility, and movement candidates."
            action={
              <Button variant="primary" onClick={() => navigate("/new")}>
                <PlusCircle size={16} strokeWidth={1.5} />
                <span>Start first analysis</span>
              </Button>
            }
          />
        ) : (
          <div className="pl-table-wrap">
            <table className="pl-table">
              <thead>
                <tr>
                  <th>Match</th>
                  <th>Source video</th>
                  <th>Profile</th>
                  <th>Status</th>
                  <th className="num">Progress</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {jobs.slice(0, 8).map((j) => (
                  <tr key={j.id}>
                    <td>
                      <div style={{ fontWeight: 500 }}>{j.match_title}</div>
                      <div className="pl-text-muted pl-mono">{j.id}</div>
                    </td>
                    <td className="pl-mono">{j.video_filename}</td>
                    <td>{j.profile_name}</td>
                    <td><Badge status={j.status}>{j.status}</Badge></td>
                    <td className="num pl-mono">{j.progress.toFixed(0)}%</td>
                    <td>
                      <div className="pl-row">
                        <Link className="pl-btn pl-btn-sm" to={`/jobs/${j.id}`}>Progress</Link>
                        {j.status === "completed" && (
                          <Link className="pl-btn pl-btn-primary pl-btn-sm" to={`/analysis/${j.id}`}>Workspace</Link>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </motion.div>
  );
}
