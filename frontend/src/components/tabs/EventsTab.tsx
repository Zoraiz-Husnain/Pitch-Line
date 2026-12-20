import { useMemo, useState } from "react";
import type { EvidenceEvent } from "../../types/api";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { formatTime } from "../VideoReviewPlayer";

interface Props {
  events: EvidenceEvent[];
  onSeek: (timestampSeconds: number) => void;
}

const SOURCE_LABELS: Record<string, string> = {
  "yolo_coco_sports_ball + ByteTrack": "Ball detector",
  "ByteTrack person tracker": "Player tracker",
  sample_mean_confidence: "Confidence monitor",
  highlights_and_report_agent: "Highlights agent",
  metrics_engine: "Metrics engine",
};

function formatLabel(raw: string): string {
  const clean = raw.replace(/_/g, " ");
  return clean.charAt(0).toUpperCase() + clean.slice(1);
}

export function EventsTab({ events, onSeek }: Props) {
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const types = useMemo(() => Array.from(new Set(events.map((e) => e.type))), [events]);
  const filtered = useMemo(
    () => (typeFilter === "all" ? events : events.filter((e) => e.type === typeFilter)),
    [events, typeFilter]
  );

  return (
    <Card>
      <div className="pl-between" style={{ marginBottom: 12 }}>
        <div>
          <h3 className="pl-h3" style={{ marginBottom: 2 }}>Evidence-based events</h3>
          <p className="pl-text-muted" style={{ margin: 0 }}>
            Tracking and quality observations only — goals, shots, fouls, and corners are not inferred
          </p>
        </div>
        <select
          aria-label="Filter events by type"
          className="pl-select"
          style={{ height: 32 }}
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
        >
          <option value="all">All event types ({events.length})</option>
          {types.map((t) => (
            <option key={t} value={t}>{formatLabel(t)}</option>
          ))}
        </select>
      </div>

      {filtered.length === 0 ? (
        <p className="pl-text-muted">No evidence events recorded.</p>
      ) : (
        <div className="pl-table-wrap">
          <table className="pl-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Type</th>
                <th>Source</th>
                <th className="num">Confidence</th>
                <th>Status</th>
                <th>Observation</th>
                <th>Seek</th>
              </tr>
            </thead>
            <tbody>
              {filtered.slice(0, 120).map((ev) => (
                <tr key={ev.id}>
                  <td className="pl-mono">{formatTime(ev.timestamp_seconds)}</td>
                  <td>{formatLabel(ev.type)}</td>
                  <td className="pl-text-muted">{SOURCE_LABELS[ev.source] ?? formatLabel(ev.source)}</td>
                  <td className="num pl-mono">
                    {ev.confidence !== null ? `${(ev.confidence * 100).toFixed(0)}%` : "--"}
                  </td>
                  <td><Badge status={ev.status}>{ev.status.replace(/_/g, " ")}</Badge></td>
                  <td className="pl-text-sec">{ev.description}</td>
                  <td>
                    <Button size="sm" onClick={() => onSeek(ev.timestamp_seconds)}>Seek</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
