import { useState } from "react";
import { ApiError, api } from "../../api/client";
import { useUpdateHighlight } from "../../hooks/usePitchLine";
import type { CandidateHighlight, ExportDescriptor } from "../../types/api";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { useToast } from "../ui/Toast";
import { formatTime } from "../VideoReviewPlayer";

interface Props {
  jobId: string;
  highlights: CandidateHighlight[];
  clipExport: ExportDescriptor;
  onSeek: (timestampSeconds: number) => void;
}

export function HighlightsTab({ jobId, highlights, clipExport, onSeek }: Props) {
  const { pushToast } = useToast();
  const updateHighlight = useUpdateHighlight(jobId);
  const [selectedId, setSelectedId] = useState<string | null>(highlights[0]?.id ?? null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [titles, setTitles] = useState<Record<string, string>>({});
  const [clipNotice, setClipNotice] = useState<string | null>(null);

  const selected = highlights.find((h) => h.id === selectedId) ?? highlights[0] ?? null;

  const saveUpdate = async (vars: { highlightId: string; review_status?: string; review_note?: string; title?: string }, toastMsg: string) => {
    try {
      await updateHighlight.mutateAsync(vars);
      pushToast(toastMsg);
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : "Failed to save review.", "err");
    }
  };

  const handleClipExport = async () => {
    setClipNotice(null);
    if (!clipExport.available || !clipExport.url) {
      try {
        await api.downloadExport(`/api/jobs/${encodeURIComponent(jobId)}/exports/clip`, "clip.mp4");
      } catch (err) {
        const msg = err instanceof ApiError ? err.message : "Clip export is unavailable.";
        setClipNotice(msg);
        pushToast(msg, "err");
      }
    }
  };

  return (
    <div className="pl-stack">
      <div className="pl-banner pl-banner-warn">
        <strong>Candidate movement moment — manual review required.</strong>
        <span className="pl-text-sec">
          Ranked by estimated image-pixel movement, not confirmed goals, shots, or fouls.
        </span>
      </div>

      {clipNotice && <div className="pl-banner pl-banner-err">{clipNotice}</div>}

      {highlights.length === 0 ? (
        <Card>
          <p className="pl-text-muted">No candidate movement moments were generated from the available visual tracks.</p>
        </Card>
      ) : (
        <div className="pl-grid pl-grid-2">
          <div className="pl-stack">
            {highlights.map((h) => {
              const titleVal = titles[h.id] ?? h.title;
              const noteVal = notes[h.id] ?? h.review_note;
              const isSelected = selected?.id === h.id;
              return (
                <Card
                  key={h.id}
                  compact
                  style={{ borderColor: isSelected ? "var(--green)" : undefined }}
                >
                  <div className="pl-between">
                    <div>
                      <span className="pl-mono pl-text-muted">{h.id}</span>
                      <div style={{ fontWeight: 600, marginTop: 2 }}>{h.title}</div>
                    </div>
                    <Badge status={h.review_status}>{h.review_status.replace(/_/g, " ")}</Badge>
                  </div>

                  <div className="pl-text-sec pl-tabular" style={{ margin: "8px 0" }}>
                    <span className="pl-mono">{formatTime(h.start_seconds ?? 0)}–{formatTime(h.end_seconds ?? 0)}</span> ·{" "}
                    Tracks: {h.related_track_ids.map((id) => `#${id}`).join(", ")} ·{" "}
                    Movement: {h.movement_pixels.toFixed(0)} px
                    {h.window_movement_pixels !== null && ` (${h.window_movement_pixels.toFixed(0)} px peak)`} ·{" "}
                    Confidence: {h.confidence !== null ? `${(h.confidence * 100).toFixed(0)}%` : "N/A"}
                  </div>
                  <div className="pl-text-muted" style={{ marginBottom: 10 }}>{h.reason}</div>

                  <div className="pl-stack" style={{ gap: 8, marginBottom: 10 }}>
                    <div className="pl-row">
                      <input
                        className="pl-input"
                        type="text"
                        aria-label={`Rename ${h.id}`}
                        value={titleVal}
                        onChange={(e) => setTitles((prev) => ({ ...prev, [h.id]: e.target.value }))}
                        style={{ flex: 1, height: 32 }}
                      />
                      <Button
                        size="sm"
                        disabled={updateHighlight.isPending}
                        onClick={() => saveUpdate({ highlightId: h.id, title: titleVal }, "Renamed candidate moment.")}
                      >
                        Rename
                      </Button>
                    </div>
                    <div className="pl-row">
                      <input
                        className="pl-input"
                        type="text"
                        aria-label={`Reviewer note for ${h.id}`}
                        placeholder="Add reviewer note..."
                        value={noteVal}
                        onChange={(e) => setNotes((prev) => ({ ...prev, [h.id]: e.target.value }))}
                        style={{ flex: 1, height: 32 }}
                      />
                      <Button
                        size="sm"
                        disabled={updateHighlight.isPending}
                        onClick={() => saveUpdate({ highlightId: h.id, review_note: noteVal }, "Saved reviewer note.")}
                      >
                        Save note
                      </Button>
                    </div>
                  </div>

                  <div className="pl-row">
                    <Button size="sm" onClick={() => setSelectedId(h.id)}>Open candidate</Button>
                    <Button size="sm" onClick={() => onSeek(h.start_seconds ?? 0)}>Seek video</Button>
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={updateHighlight.isPending}
                      onClick={() =>
                        saveUpdate({ highlightId: h.id, review_status: "approved", review_note: noteVal }, "Candidate approved.")
                      }
                    >
                      Approve
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      disabled={updateHighlight.isPending}
                      onClick={() =>
                        saveUpdate({ highlightId: h.id, review_status: "rejected", review_note: noteVal }, "Candidate rejected.")
                      }
                    >
                      Reject
                    </Button>
                    <select
                      aria-label={`Change status for ${h.id}`}
                      className="pl-select"
                      style={{ height: 32 }}
                      value={h.review_status}
                      disabled={updateHighlight.isPending}
                      onChange={(e) =>
                        saveUpdate({ highlightId: h.id, review_status: e.target.value }, "Updated candidate status.")
                      }
                    >
                      <option value="pending_review">Pending review</option>
                      <option value="approved">Approved</option>
                      <option value="rejected">Rejected</option>
                      <option value="dismissed">Dismissed</option>
                    </select>
                  </div>
                </Card>
              );
            })}
          </div>

          <Card raised>
            <h3 className="pl-h3">Selected candidate movement moment</h3>
            {!selected ? (
              <p className="pl-text-muted">Select a candidate to inspect its evidence and export status.</p>
            ) : (
              <div className="pl-stack" style={{ gap: 10 }}>
                <div>
                  <strong>{selected.title}</strong>
                  <div className="pl-text-muted pl-mono" style={{ marginTop: 2 }}>{selected.id}</div>
                </div>
                <div className="pl-row">
                  <Badge status={selected.review_status}>{selected.review_status.replace(/_/g, " ")}</Badge>
                  <span className="pl-mono">
                    {formatTime(selected.start_seconds ?? 0)}–{formatTime(selected.end_seconds ?? 0)} (peak frame {selected.peak_frame ?? "--"})
                  </span>
                </div>
                <div className="pl-text-sec">
                  <strong>Reviewer note:</strong> {selected.review_note || "None recorded"}
                </div>
                <div>
                  <Button
                    size="sm"
                    disabled={!clipExport.available}
                    title={clipExport.reason || "Standalone clip export is not implemented yet."}
                    onClick={handleClipExport}
                  >
                    {clipExport.available ? "Export clip" : "Export clip (Unavailable)"}
                  </Button>
                  <p className="pl-text-muted" style={{ margin: "6px 0 0" }}>
                    {clipExport.reason || "Standalone clip export is not implemented in the backend."}
                  </p>
                </div>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
