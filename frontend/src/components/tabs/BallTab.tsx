import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { BallSummary } from "../../types/api";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { formatTime } from "../VideoReviewPlayer";

interface Props {
  ball: BallSummary;
  onSeek: (timestampSeconds: number) => void;
}

export function BallTab({ ball, onSeek }: Props) {
  return (
    <div className="pl-stack">
      <div className="pl-banner pl-banner-warn">
        <strong>Zero surviving ball detections does not prove the ball was absent from the match.</strong>
        <span className="pl-text-sec">
          Ball detection visibility reflects where COCO sports-ball detections survived confidence and tracking filters.
        </span>
      </div>

      <div className="pl-grid pl-grid-4">
        <Card compact>
          <div className="pl-text-muted">Ball detection count</div>
          <div className="pl-stat-figure">{ball.ball_detections}</div>
        </Card>
        <Card compact>
          <div className="pl-text-muted">Ball detection visibility</div>
          <div className="pl-stat-figure">{ball.ball_visibility_percent.toFixed(1)}%</div>
        </Card>
        <Card compact>
          <div className="pl-text-muted">Average confidence</div>
          <div className="pl-stat-figure">{(ball.ball_average_confidence * 100).toFixed(1)}%</div>
        </Card>
        <Card compact>
          <div className="pl-text-muted">No-detection intervals</div>
          <div className="pl-stat-figure">{ball.missing_intervals.length}</div>
        </Card>
      </div>

      <Card role="region" aria-label="Ball detection visibility and confidence timeline">
        <h3 className="pl-h3">Ball detection visibility & confidence over time</h3>
        {ball.timeline.length === 0 ? (
          <p className="pl-text-muted">No sampled records available</p>
        ) : (
          <div style={{ width: "100%", height: 240 }}>
            <ResponsiveContainer>
              <LineChart data={ball.timeline}>
                <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
                <XAxis dataKey="timestamp_seconds" unit="s" tick={{ fontSize: 12, fill: "var(--chart-axis)" }} stroke="var(--border)" />
                <YAxis tick={{ fontSize: 12, fill: "var(--chart-axis)" }} stroke="var(--border)" />
                <Tooltip
                  labelFormatter={(v) => `${Number(v).toFixed(1)}s`}
                  contentStyle={{
                    background: "var(--surface-solid)",
                    border: "1px solid var(--border)",
                    borderRadius: "8px",
                    color: "var(--ink)",
                  }}
                />
                <Line isAnimationActive={false} type="stepAfter" dataKey="detections" name="Ball detections" stroke="var(--green)" strokeWidth={2} dot={false} />
                <Line isAnimationActive={false} type="monotone" dataKey="confidence" name="Confidence (0–1)" stroke="var(--warn)" connectNulls={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </Card>

      <div className="pl-grid pl-grid-2">
        <Card compact className="pl-table-wrap">
          <h3 className="pl-h3">Periods with no surviving ball detections</h3>
          {ball.missing_intervals.length === 0 ? (
            <p className="pl-text-muted">Surviving ball detections were present in every sampled frame.</p>
          ) : (
            <table className="pl-table">
              <thead>
                <tr>
                  <th>Start</th>
                  <th>End</th>
                  <th className="num">Samples</th>
                  <th>Inspect</th>
                </tr>
              </thead>
              <tbody>
                {ball.missing_intervals.slice(0, 20).map((iv, idx) => (
                  <tr key={`${iv.start_frame}-${idx}`}>
                    <td className="pl-mono">{formatTime(iv.start_seconds)}</td>
                    <td className="pl-mono">{formatTime(iv.end_seconds)}</td>
                    <td className="num">{iv.sample_count}</td>
                    <td>
                      <Button size="sm" onClick={() => onSeek(iv.start_seconds)}>Seek</Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>

        <Card raised>
          <h3 className="pl-h3">Ball tracking limitations</h3>
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {ball.limitations.map((lim) => (
              <li key={lim} className="pl-text-sec" style={{ marginBottom: 8 }}>{lim}</li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}
