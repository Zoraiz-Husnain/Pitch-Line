"""Candidate highlight review and job analytics loading for PitchLine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pitchline.analytics import compute_highlight_window, load_tracking_file
from pitchline.artifacts import ArtifactService
from pitchline.exceptions import OutputWriteError
from pitchline.repository import PitchLineRepository
from pitchline.schemas import utc_now_iso

HIGHLIGHT_WINDOW_SECONDS = 3.0


def attach_highlight_windows(
    tracking: dict[str, Any],
    highlights: list[dict[str, Any]],
    *,
    window_seconds: float = HIGHLIGHT_WINDOW_SECONDS,
) -> list[dict[str, Any]]:
    """Return copies of candidate highlights enriched with timestamp windows."""
    enriched: list[dict[str, Any]] = []
    for item in highlights:
        merged = dict(item)
        window = compute_highlight_window(tracking, int(item["track_id"]), window_seconds=window_seconds)
        if window:
            merged.update(window)
        enriched.append(merged)
    return enriched


def load_completed_tracking(view: dict[str, Any] | None) -> dict[str, Any] | None:
    """Return tracking data ONLY for a completed job view (stale-result guard).

    Non-completed jobs never load analytics, even if a partial tracking file exists.
    """
    if view is None or view["job"]["status"] != "completed":
        return None
    tracking_path = view["job"].get("tracking_output_path")
    if not tracking_path or not Path(tracking_path).exists():
        return None
    return load_tracking_file(tracking_path)


class HighlightReviewService:
    """Persists approve/dismiss decisions and keeps highlight review exports in sync."""

    def __init__(self, repo: PitchLineRepository, artifacts: ArtifactService) -> None:
        self.repo = repo
        self.artifacts = artifacts

    def ensure_timing(self, job_id: str, tracking: dict[str, Any]) -> list[dict[str, Any]]:
        """Backfill missing timestamp windows (for jobs created before schema v2)."""
        highlights = self.repo.list_candidate_highlights(job_id)
        changed = False
        for item in highlights:
            if item.get("start_seconds") is None:
                window = compute_highlight_window(tracking, int(item["track_id"]), window_seconds=HIGHLIGHT_WINDOW_SECONDS)
                if window:
                    self.repo.update_highlight_timing(item["id"], window)
                    changed = True
        return self.repo.list_candidate_highlights(job_id) if changed else highlights

    def set_review(
        self,
        job: dict[str, Any],
        highlight_id: str,
        *,
        review_status: str | None = None,
        review_note: str | None = None,
        title: str | None = None,
    ) -> dict[str, Any]:
        """Update review status/note/title and rewrite the job's highlights/review.json export."""
        updated = self.repo.update_highlight_review(
            highlight_id,
            review_status=review_status,
            review_note=review_note,
            title=title,
        )
        self.export_review(job)
        return updated

    def export_review(self, job: dict[str, Any]) -> Path:
        """Write the current review state to highlights/review.json inside the job folder."""
        paths = self.artifacts.get_job_paths(job["project_id"], job["match_id"], job["id"])
        highlights = self.repo.list_candidate_highlights(job["id"])
        payload = {
            "schema_version": "1.0.0",
            "job_id": job["id"],
            "exported_at": utc_now_iso(),
            "note": "Candidate highlights are movement-based suggestions requiring human review. "
            "They are not detected goals, shots, or fouls.",
            "highlights": [
                {
                    "rank": h["rank"],
                    "title": h.get("title") or "",
                    "track_id": h["track_id"],
                    "reason": h["reason"],
                    "movement_pixels": h["movement_pixels"],
                    "start_seconds": h.get("start_seconds"),
                    "end_seconds": h.get("end_seconds"),
                    "peak_frame": h.get("peak_frame"),
                    "review_status": h["review_status"],
                    "review_note": h.get("review_note") or "",
                    "reviewed_at": h.get("reviewed_at"),
                }
                for h in highlights
            ],
        }
        try:
            paths.highlights_dir.mkdir(parents=True, exist_ok=True)
            target = paths.highlights_dir / "review.json"
            target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError as exc:
            raise OutputWriteError(f"Failed to write highlight review export: {exc}") from exc
        self.repo.register_artifact(job["id"], "highlight_review", target)
        return target
