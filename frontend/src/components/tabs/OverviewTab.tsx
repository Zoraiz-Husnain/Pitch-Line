import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { AnalysisResponse } from "../../types/api";
import { Badge } from "../ui/Badge";
import { Card } from "../ui/Card";

interface Props {
  analysis: AnalysisResponse;
}

const TOOLTIP_STYLE = {
  background: "var(--surface-solid)",
  border: "1px solid var(--border)",
  borderRadius: "8px",
  color: "var(--ink)",
  fontSize: "12px",
};

export function OverviewTab({ analysis }: Props) {
  const { metrics, overview, highlights } = analysis;
  const timeline = overview.timeline;
  const topTracks = metrics.players.slice(0, 8);
  const maxMovement = Math.max(1, topTracks[0]?.movement_pixels ?? 1);

  return (
    <div className="pl-stack">
      {/* Four aligned tabular stat figures */}
      <div className="pl-grid pl-grid-4">
        <Card compact>
          <div className="pl-text-muted">Duration analyzed</div>
          <div className="pl-stat-figure">{metrics.duration_seconds.toFixed(1)} s</div>
          <div className="pl-text-muted pl-mono">{metrics.frames_analyzed} sampled frames</div>
        </Card>
        <Card compact>
          <div className="pl-text-muted">Visual tracks</div>
          <div className="pl-stat-figure">{metrics.unique_player_tracks}</div>
          <div className="pl-text-muted">Temporary IDs, not identities</div>
        </Card>
        <Card compact>
          <div className="pl-text-muted">Ball detection visibility</div>
          <div className="pl-stat-figure">{metrics.ball_visibility_percent.toFixed(1)}%</div>
          <div className="pl-text-muted pl-mono">
            {metrics.ball_detections} detections · {(metrics.ball_average_confidence * 100).toFixed(0)}% avg
          </div>
        </Card>
        <Card compact>
          <div className="pl-text-muted">Sampling cadence</div>
          <div className="pl-stat-figure">
            {metrics.detection_interval === 1 ? "Every frame" : `Every ${metrics.detection_interval} frames`}
          </div>
          <div className="pl-text-muted">{highlights.length} candidate moments</div>
        </Card>
      </div>

      {overview.warnings.length > 0 && (
        <div className="pl-banner pl-banner-warn">
          <strong>Analysis quality warnings</strong>
          <ul style={{ margin: "4px 0 0 16px", padding: 0 }}>
            {overview.warnings.map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Unslop asymmetric hierarchy: one dominant 2/3-width chart paired with a narrow ranked bar list */}
      <div className="pl-grid pl-grid-asymmetric">
        <Card role="region" aria-label="Visible visual tracks over time chart">
          <div className="pl-between" style={{ marginBottom: 12 }}>
            <div>
              <h3 className="pl-h3" style={{ marginBottom: 2 }}>Visible visual tracks over time</h3>
              <p className="pl-text-muted" style={{ margin: 0 }}>
                Active person tracks (accent) and surviving ball detections per sampled frame
              </p>
            </div>
            <span className="pl-mono pl-text-muted">{timeline.length} samples</span>
          </div>
          {timeline.length === 0 ? (
            <p className="pl-text-muted">No sampled records available</p>
          ) : (
            <div style={{ width: "100%", height: 288 }}>
              <ResponsiveContainer>
                <LineChart data={timeline}>
                  <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="timestamp_seconds"
                    unit="s"
                    tick={{ fontSize: 12, fill: "var(--chart-axis)" }}
                    stroke="var(--border)"
                  />
                  <YAxis
                    tick={{ fontSize: 12, fill: "var(--chart-axis)" }}
                    stroke="var(--border)"
                  />
                  <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={(v) => `${Number(v).toFixed(1)}s`} />
                  <Line
                    isAnimationActive={false}
                    type="monotone"
                    dataKey="players_visible"
                    name="Visual tracks"
                    stroke="var(--green)"
                    strokeWidth={2}
                    dot={false}
                  />
                  <Line
                    isAnimationActive={false}
                    type="stepAfter"
                    dataKey="ball_detections"
                    name="Ball detections"
                    stroke="var(--ink-muted)"
                    strokeWidth={1.5}
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card role="region" aria-label="Visual track image-pixel movement ranking">
          <h3 className="pl-h3" style={{ marginBottom: 2 }}>Visual track image-pixel movement ranking</h3>
          <p className="pl-text-muted" style={{ margin: "0 0 16px" }}>
            Cumulative box-centre shift in screen pixels (px), not metres
          </p>
          {topTracks.length === 0 ? (
            <p className="pl-text-muted">No visual tracks detected</p>
          ) : (
            <div className="pl-rank-list">
              {topTracks.map((track, idx) => {
                const pct = Math.max(4, (track.movement_pixels / maxMovement) * 100);
                return (
                  <div key={track.track_id} className="pl-rank-row">
                    <div className="pl-between" style={{ fontSize: "0.8125rem" }}>
                      <span style={{ fontWeight: idx === 0 ? 500 : 400 }}>
                        Track <span className="pl-mono">#{track.track_id}</span>
                        <span className="pl-text-muted"> · ~{track.visible_seconds_estimate.toFixed(1)}s</span>
                      </span>
                      <span className="pl-mono">{track.movement_pixels.toFixed(0)} px</span>
                    </div>
                    <div className="pl-rank-track" aria-hidden="true">
                      <div
                        className="pl-rank-fill"
                        style={{
                          width: `${pct}%`,
                          opacity: idx === 0 ? 1 : 0.62,
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Card>
      </div>

      {/* Secondary row: detection confidence + candidate moments & scope */}
      <div className="pl-grid pl-grid-2">
        <Card role="region" aria-label="Average confidence over time chart">
          <h3 className="pl-h3" style={{ marginBottom: 2 }}>Detection confidence stability</h3>
          <p className="pl-text-muted" style={{ margin: "0 0 12px" }}>
            Mean player box confidence (0–1) across sampled frames
          </p>
          {timeline.length === 0 ? (
            <p className="pl-text-muted">No sampled records available</p>
          ) : (
            <div style={{ width: "100%", height: 200 }}>
              <ResponsiveContainer>
                <LineChart data={timeline}>
                  <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="timestamp_seconds"
                    unit="s"
                    tick={{ fontSize: 12, fill: "var(--chart-axis)" }}
                    stroke="var(--border)"
                  />
                  <YAxis
                    domain={[0, 1]}
                    tick={{ fontSize: 12, fill: "var(--chart-axis)" }}
                    stroke="var(--border)"
                  />
                  <Tooltip contentStyle={TOOLTIP_STYLE} labelFormatter={(v) => `${Number(v).toFixed(1)}s`} />
                  <Line
                    isAnimationActive={false}
                    type="monotone"
                    dataKey="mean_player_confidence"
                    name="Mean confidence"
                    stroke="var(--green)"
                    strokeWidth={1.75}
                    dot={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card raised>
          <h3 className="pl-h3">Candidate movement moments & scope</h3>
          {highlights.length === 0 ? (
            <p className="pl-text-muted">No candidate movement moments were generated</p>
          ) : (
            <div className="pl-stack" style={{ gap: 8, marginBottom: 16 }}>
              {highlights.map((h) => (
                <div key={h.id} className="pl-between">
                  <span style={{ fontSize: "0.875rem", fontWeight: 500 }}>{h.title}</span>
                  <div className="pl-row">
                    <span className="pl-mono">{h.movement_pixels.toFixed(0)} px</span>
                    <Badge status={h.review_status}>{h.review_status.replace(/_/g, " ")}</Badge>
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="pl-text-muted">
            <strong style={{ color: "var(--ink-secondary)", fontWeight: 500 }}>Measurement limits</strong>
            <ul style={{ margin: "4px 0 0 16px", padding: 0 }}>
              {overview.limitations.map((l) => (
                <li key={l}>{l}</li>
              ))}
            </ul>
          </div>
        </Card>
      </div>
    </div>
  );
}
