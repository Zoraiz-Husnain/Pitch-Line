import { useMemo, useState } from "react";
import type { TimelineMarker } from "../types/api";
import { Badge } from "./ui/Badge";
import { Button } from "./ui/Button";
import { Card } from "./ui/Card";
import { formatTime } from "./VideoReviewPlayer";

interface Props {
  markers: TimelineMarker[];
  durationSeconds: number;
  currentTime?: number;
  onSeek: (timestampSeconds: number) => void;
}

const MARKER_COLOR: Record<string, string> = {
  candidate_movement_moment: "var(--warn)",
  ball_visible_interval: "var(--green)",
  confidence_drop: "var(--err)",
};

const SOURCE_LABELS: Record<string, string> = {
  tracking: "Ball tracker",
  highlights_and_report_agent: "Highlights agent",
  "yolo_coco_sports_ball + ByteTrack": "Ball detector",
  "ByteTrack person tracker": "Player tracker",
  sample_mean_confidence: "Confidence monitor",
  metrics_engine: "Metrics engine",
};

function formatLabel(raw: string): string {
  const clean = raw.replace(/_/g, " ");
  return clean.charAt(0).toUpperCase() + clean.slice(1);
}

function formatEvidence(evidence: Record<string, unknown>): string {
  const parts: string[] = [];
  if (evidence.track_id != null) parts.push(`Track #${evidence.track_id}`);
  if (typeof evidence.movement_pixels === "number") parts.push(`${evidence.movement_pixels.toFixed(0)} px movement`);
  if (typeof evidence.window_movement_pixels === "number") parts.push(`${evidence.window_movement_pixels.toFixed(0)} px peak window`);
  if (typeof evidence.sample_count === "number") parts.push(`${evidence.sample_count} sampled frames`);
  if (typeof evidence.detections === "number") parts.push(`${evidence.detections} detection${evidence.detections === 1 ? "" : "s"}`);
  if (typeof evidence.previous_confidence === "number" && typeof evidence.current_confidence === "number") {
    parts.push(`${(evidence.previous_confidence * 100).toFixed(0)}% → ${(evidence.current_confidence * 100).toFixed(0)}%`);
  }
  if (parts.length === 0 && evidence.frame != null) parts.push(`Frame ${evidence.frame}`);
  return parts.join(" · ");
}

export function EvidenceTimeline({ markers, durationSeconds, currentTime = 0, onSeek }: Props) {
  const [filterType, setFilterType] = useState<string>("all");
  const [selectedId, setSelectedId] = useState<string | null>(markers[0]?.id ?? null);

  const types = useMemo(() => Array.from(new Set(markers.map((m) => m.type))), [markers]);
  const filtered = useMemo(
    () => (filterType === "all" ? markers : markers.filter((m) => m.type === filterType)),
    [markers, filterType]
  );
  const selected = filtered.find((m) => m.id === selectedId) ?? filtered[0] ?? null;
  const denom = Math.max(durationSeconds, 0.1);
  const playheadPct = Math.min(100, Math.max(0, (currentTime / denom) * 100));

  return (
    <Card compact>
      <div className="pl-between" style={{ marginBottom: 8 }}>
        <div className="pl-row">
          <h2 className="pl-h2">Pitch-line evidence timeline</h2>
          <span className="pl-text-muted pl-tabular">
            {filtered.length} marker{filtered.length === 1 ? "" : "s"} · playhead {formatTime(currentTime)}
          </span>
        </div>
        <select
          className="pl-select"
          style={{ height: 32 }}
          aria-label="Filter timeline markers"
          value={filterType}
          onChange={(e) => setFilterType(e.target.value)}
        >
          <option value="all">All marker types ({markers.length})</option>
          {types.map((t) => (
            <option key={t} value={t}>{formatLabel(t)}</option>
          ))}
        </select>
      </div>

      {filtered.length === 0 ? (
        <p className="pl-text-muted" style={{ margin: 0 }}>No timeline markers match the active filter.</p>
      ) : (
        <>
          <div className="pl-pitch-rail" role="group" aria-label="Timestamp markers along pitch line">
            {/* Live video playhead needle */}
            <div
              aria-hidden="true"
              style={{
                position: "absolute",
                left: `${playheadPct}%`,
                top: 2,
                bottom: 2,
                width: 2,
                background: "var(--green)",
                zIndex: 3,
                pointerEvents: "none",
              }}
            />
            {filtered.slice(0, 80).map((m) => {
              const leftPct = Math.min(98, Math.max(1, (m.timestamp_seconds / denom) * 100));
              const isSelected = selected?.id === m.id;
              const bg = MARKER_COLOR[m.type] ?? "var(--ink-muted)";
              return (
                <button
                  key={m.id}
                  type="button"
                  aria-label={`${formatTime(m.timestamp_seconds)} — ${m.label}`}
                  aria-pressed={isSelected}
                  title={`${formatTime(m.timestamp_seconds)} — ${m.label}`}
                  onClick={() => {
                    setSelectedId(m.id);
                    onSeek(m.timestamp_seconds);
                  }}
                  style={{
                    position: "absolute",
                    left: `${leftPct}%`,
                    top: "50%",
                    transform: isSelected ? "translate(-50%, -50%) scale(1.18)" : "translate(-50%, -50%)",
                    width: isSelected ? 12 : 8,
                    height: isSelected ? 24 : 16,
                    borderRadius: 3,
                    border: isSelected ? "2px solid var(--ink)" : "1px solid var(--surface-solid)",
                    background: bg,
                    cursor: "pointer",
                    zIndex: isSelected ? 4 : 2,
                    transition: "transform 120ms cubic-bezier(0.22, 1, 0.36, 1)",
                  }}
                />
              );
            })}
          </div>

          <div className="pl-row" style={{ maxHeight: 92, overflowY: "auto", marginBottom: 12 }}>
            {filtered.slice(0, 40).map((m) => (
              <Button
                key={m.id}
                size="sm"
                variant={selected?.id === m.id ? "primary" : "secondary"}
                onClick={() => {
                  setSelectedId(m.id);
                  onSeek(m.timestamp_seconds);
                }}
              >
                <span className="pl-mono">{formatTime(m.timestamp_seconds)}</span>
                <span>{formatLabel(m.type)}</span>
              </Button>
            ))}
          </div>

          {selected && (
            <div className="pl-banner" style={{ borderLeftColor: "var(--green)" }}>
              <div className="pl-between">
                <div className="pl-row">
                  <span className="pl-mono" style={{ fontWeight: 500 }}>{formatTime(selected.timestamp_seconds)}</span>
                  <strong>{selected.label}</strong>
                  <Badge status={selected.status}>{selected.status.replace(/_/g, " ")}</Badge>
                  {selected.review_status && (
                    <Badge status={selected.review_status}>{selected.review_status.replace(/_/g, " ")}</Badge>
                  )}
                </div>
                <Button size="sm" onClick={() => onSeek(selected.timestamp_seconds)}>Seek video</Button>
              </div>
              <div className="pl-text-muted" style={{ marginTop: 4 }}>
                Source: <span>{SOURCE_LABELS[selected.source] ?? formatLabel(selected.source)}</span>
                {selected.confidence !== null && <> · Confidence {(selected.confidence * 100).toFixed(1)}%</>}
                {formatEvidence(selected.evidence) && <> · {formatEvidence(selected.evidence)}</>}
              </div>
            </div>
          )}
        </>
      )}
    </Card>
  );
}
