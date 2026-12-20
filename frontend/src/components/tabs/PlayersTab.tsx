import { useMemo, useState } from "react";
import type { CandidateHighlight, TrackRow } from "../../types/api";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { formatTime } from "../VideoReviewPlayer";

interface Props {
  tracks: TrackRow[];
  highlights: CandidateHighlight[];
  onSeek: (timestampSeconds: number) => void;
}

type SortKey = "movement_pixels" | "visible_samples" | "average_confidence" | "track_id";

export function PlayersTab({ tracks, highlights, onSeek }: Props) {
  const [sortBy, setSortBy] = useState<SortKey>("movement_pixels");
  const [qualityFilter, setQualityFilter] = useState<string>("all");
  const [minSamples, setMinSamples] = useState<number>(1);
  const [selectedTrackId, setSelectedTrackId] = useState<number | null>(tracks[0]?.track_id ?? null);

  const filtered = useMemo(() => {
    return tracks
      .filter((t) => (qualityFilter === "all" ? true : t.quality === qualityFilter))
      .filter((t) => t.visible_samples >= minSamples)
      .slice()
      .sort((a, b) => Number(b[sortBy]) - Number(a[sortBy]));
  }, [tracks, qualityFilter, minSamples, sortBy]);

  const selected = filtered.find((t) => t.track_id === selectedTrackId) ?? filtered[0] ?? null;

  return (
    <div className="pl-stack">
      <div className="pl-banner pl-banner-warn">
        <strong>Visual track IDs are temporary tracking labels, not verified player identities.</strong>
      </div>

      <Card compact>
        <div className="pl-between">
          <div className="pl-row">
            <label className="pl-text-sec">
              Sort by{" "}
              <select className="pl-select" style={{ height: 32 }} value={sortBy} onChange={(e) => setSortBy(e.target.value as SortKey)}>
                <option value="movement_pixels">Image-pixel movement</option>
                <option value="visible_samples">Visible samples</option>
                <option value="average_confidence">Average confidence</option>
                <option value="track_id">Track ID</option>
              </select>
            </label>
            <label className="pl-text-sec">
              Quality{" "}
              <select className="pl-select" style={{ height: 32 }} value={qualityFilter} onChange={(e) => setQualityFilter(e.target.value)}>
                <option value="all">All</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
            </label>
            <label className="pl-text-sec">
              Min samples{" "}
              <input
                className="pl-input pl-mono"
                type="number"
                min={1}
                max={500}
                value={minSamples}
                onChange={(e) => setMinSamples(Math.max(1, Number(e.target.value) || 1))}
                style={{ width: 72, height: 32 }}
              />
            </label>
          </div>
          <span className="pl-text-muted pl-tabular">
            Showing {filtered.length} of {tracks.length} visual tracks
          </span>
        </div>
      </Card>

      <div className="pl-grid pl-grid-2">
        <Card compact className="pl-table-wrap">
          {filtered.length === 0 ? (
            <p className="pl-text-muted">No visual tracks match the selected filters.</p>
          ) : (
            <table className="pl-table">
              <thead>
                <tr>
                  <th>Visual track</th>
                  <th className="num">Samples</th>
                  <th className="num">Visible</th>
                  <th className="num">Image-pixel movement</th>
                  <th className="num">Avg conf</th>
                  <th>Window</th>
                  <th>Quality</th>
                  <th className="num">Moments</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((t) => {
                  const isSelected = selected?.track_id === t.track_id;
                  return (
                    <tr
                      key={t.track_id}
                      tabIndex={0}
                      className={isSelected ? "pl-row-selected" : undefined}
                      style={{ cursor: "pointer" }}
                      onClick={() => setSelectedTrackId(t.track_id)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelectedTrackId(t.track_id);
                        }
                      }}
                    >
                      <td className="pl-mono">#{t.track_id}</td>
                      <td className="num">{t.visible_samples}</td>
                      <td className="num">{t.visible_seconds_estimate.toFixed(1)}s</td>
                      <td className="num">{t.movement_pixels.toFixed(1)} px</td>
                      <td className="num">{(t.average_confidence * 100).toFixed(0)}%</td>
                      <td className="pl-mono">
                        {formatTime(t.first_seen_seconds)}–{formatTime(t.last_seen_seconds)}
                      </td>
                      <td>
                        <Badge tone={t.quality === "high" ? "success" : t.quality === "low" ? "warn" : "neutral"}>
                          {t.quality}
                        </Badge>
                      </td>
                      <td className="num">{t.related_candidate_ids.length}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </Card>

        <Card raised>
          <h3 className="pl-h3">Visual track detail</h3>
          {!selected ? (
            <p className="pl-text-muted">Select a visual track row to inspect timestamps and candidate moments.</p>
          ) : (
            <div className="pl-stack" style={{ gap: 12 }}>
              <div className="pl-between">
                <strong className="pl-mono">Visual track #{selected.track_id}</strong>
                <Badge tone={selected.quality === "high" ? "success" : selected.quality === "low" ? "warn" : "neutral"}>
                  {selected.quality} quality
                </Badge>
              </div>
              <div className="pl-text-sec pl-tabular">
                Estimated visible duration: {selected.visible_seconds_estimate.toFixed(2)}s ·
                Image-pixel movement: {selected.movement_pixels.toFixed(1)} px ·
                Average confidence: {(selected.average_confidence * 100).toFixed(1)}%
              </div>
              <div className="pl-row">
                <Button size="sm" onClick={() => onSeek(selected.first_seen_seconds)}>
                  First seen ({formatTime(selected.first_seen_seconds)})
                </Button>
                <Button size="sm" onClick={() => onSeek(selected.last_seen_seconds)}>
                  Last seen ({formatTime(selected.last_seen_seconds)})
                </Button>
              </div>
              <div>
                <div className="pl-text-muted" style={{ marginBottom: 4 }}>Related candidate movement moments</div>
                {selected.related_candidate_ids.length === 0 ? (
                  <div className="pl-text-muted">None</div>
                ) : (
                  <ul style={{ margin: 0, paddingLeft: 18 }}>
                    {highlights
                      .filter((h) => selected.related_candidate_ids.includes(h.id))
                      .map((h) => (
                        <li key={h.id} className="pl-text-sec">
                          {h.title} ({h.review_status.replace(/_/g, " ")})
                        </li>
                      ))}
                  </ul>
                )}
              </div>
              <div>
                <div className="pl-text-muted" style={{ marginBottom: 6 }}>Sampled timestamps</div>
                <div className="pl-row">
                  {selected.timestamps.slice(0, 12).map((ts) => (
                    <Button key={ts} size="sm" className="pl-mono" onClick={() => onSeek(ts)}>
                      {formatTime(ts)}
                    </Button>
                  ))}
                </div>
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
