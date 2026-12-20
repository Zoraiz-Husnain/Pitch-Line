"""Predictable artifact directory management for PitchLine."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pitchline.exceptions import OutputWriteError, StorageError

_UNSAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _sanitize_segment(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned or cleaned in {".", ".."} or "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise StorageError(f"Invalid {label} identifier for artifact path: {value!r}")
    safe = _UNSAFE_SEGMENT_RE.sub("-", cleaned).strip("-")
    if not safe:
        raise StorageError(f"Invalid {label} identifier after sanitization: {value!r}")
    return safe


@dataclass(frozen=True)
class JobArtifactPaths:
    """Canonical file paths for a single analysis job."""

    job_dir: Path
    tracking_path: Path
    metrics_path: Path
    agent_results_path: Path
    preview_path: Path
    reports_dir: Path
    highlights_dir: Path
    cancel_flag_path: Path
    worker_log_path: Path


class ArtifactService:
    """Manages job artifact folders, staged uploads, exports, and safe opt-in cleanup."""

    def __init__(self, base_dir: str | Path = Path("runtime")) -> None:
        self.base_dir = Path(base_dir)
        self.projects_dir = self.base_dir / "projects"

    def get_job_paths(self, project_id: str, match_id: str, job_id: str) -> JobArtifactPaths:
        """Return predictable artifact paths under runtime/projects/<pid>/matches/<mid>/jobs/<jid>/."""
        pid = _sanitize_segment(project_id, "project_id")
        mid = _sanitize_segment(match_id, "match_id")
        jid = _sanitize_segment(job_id, "job_id")
        job_dir = self.projects_dir / pid / "matches" / mid / "jobs" / jid
        return JobArtifactPaths(
            job_dir=job_dir,
            tracking_path=job_dir / "tracking.json",
            metrics_path=job_dir / "metrics.json",
            agent_results_path=job_dir / "agent_results.json",
            preview_path=job_dir / "preview.mp4",
            reports_dir=job_dir / "reports",
            highlights_dir=job_dir / "highlights",
            cancel_flag_path=job_dir / ".cancel",
            worker_log_path=job_dir / "worker.log",
        )

    def prepare_job_directories(self, project_id: str, match_id: str, job_id: str) -> JobArtifactPaths:
        """Create the canonical job artifact folder tree without deleting existing artifacts."""
        paths = self.get_job_paths(project_id, match_id, job_id)
        try:
            paths.job_dir.mkdir(parents=True, exist_ok=True)
            paths.reports_dir.mkdir(parents=True, exist_ok=True)
            paths.highlights_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise OutputWriteError(
                f"Unable to create artifact directory '{paths.job_dir}': {exc}",
                hint="Verify disk space and permissions for the runtime directory.",
            ) from exc
        return paths

    def save_uploaded_video(
        self,
        project_id: str,
        match_id: str,
        filename: str,
        raw_bytes: bytes | memoryview,
    ) -> Path:
        """Stage an uploaded video file under the match's uploads directory."""
        pid = _sanitize_segment(project_id, "project_id")
        mid = _sanitize_segment(match_id, "match_id")
        safe_name = Path(filename).name
        if not safe_name or safe_name in {".", ".."}:
            raise StorageError(f"Invalid uploaded filename: {filename!r}")
        uploads_dir = self.projects_dir / pid / "matches" / mid / "uploads"
        try:
            uploads_dir.mkdir(parents=True, exist_ok=True)
            target = uploads_dir / safe_name
            target.write_bytes(raw_bytes)
            return target
        except OSError as exc:
            raise OutputWriteError(
                f"Failed to save uploaded video '{safe_name}' to '{uploads_dir}': {exc}",
                hint="Verify disk space and write permissions.",
            ) from exc

    def export_markdown_report(
        self,
        job_paths: JobArtifactPaths,
        job: dict[str, Any],
        metrics_payload: dict[str, Any],
        agent_payload: dict[str, Any],
    ) -> Path:
        """Write an evidence-grounded Markdown report inside the job's reports/ directory."""
        core = (
            metrics_payload.get("metrics")
            if isinstance(metrics_payload.get("metrics"), dict)
            else metrics_payload
        )
        limitations = metrics_payload.get("limitations") or agent_payload.get("limitations") or []
        warnings = metrics_payload.get("warnings") or []
        highlights = agent_payload.get("candidate_highlights") or []

        lines = [
            f"# PitchLine Analysis Report — {job.get('match_title', 'Match')}",
            "",
            f"- **Job ID:** `{job.get('id')}`",
            f"- **Project:** {job.get('project_name', 'Local Matches')}",
            f"- **Source video:** `{job.get('video_filename', job.get('input_video_path'))}`",
            f"- **Report provider:** `{agent_payload.get('provider', 'local-rules')}`",
            f"- **Model:** `{agent_payload.get('model') or 'deterministic-local'}`",
            f"- **Generated at:** `{agent_payload.get('generated_at', '')}`",
            "",
            "## Measured Tracking Summary",
            "",
            f"- **Duration analyzed:** {float(core.get('duration_seconds', 0.0)):.1f} s",
            f"- **Sampled frames analyzed:** {int(core.get('frames_analyzed', 0))}",
            f"- **Detection interval:** every {int(core.get('detection_interval', 1))} frame(s)",
            f"- **Unique player tracks:** {int(core.get('unique_player_tracks', 0))}",
            f"- **Ball visibility:** {float(core.get('ball_visibility_percent', 0.0)):.1f}% ({int(core.get('ball_detections', 0))} detections)",
            "",
            "## Match Analysis",
            "",
            str(agent_payload.get("summary", "")),
            "",
            "## Highlights & Report",
            "",
            str(agent_payload.get("report", "")),
            "",
        ]

        if agent_payload.get("ollama_report"):
            lines.extend([
                "## Local LLM Report",
                "",
                str(agent_payload["ollama_report"]),
                "",
            ])
        elif agent_payload.get("ollama_error"):
            lines.extend([
                "## Local Fallback Notice",
                "",
                f"Ollama was unavailable ({agent_payload['ollama_error']}). Deterministic local rules were used.",
                "",
            ])

        lines.extend(["## Candidate Highlights (Manual Review Required)", ""])
        if highlights:
            for idx, item in enumerate(highlights, start=1):
                lines.append(
                    f"{idx}. **Track #{item['track_id']}** — {item['movement_pixels']} px estimated movement ({item['reason']})"
                )
        else:
            lines.append("No candidate highlights were generated from the available tracks.")
        lines.append("")

        if warnings:
            lines.extend(["## Warnings", ""])
            for warning in warnings:
                lines.append(f"- {warning}")
            lines.append("")

        lines.extend(["## Limitations", ""])
        for limitation in limitations:
            lines.append(f"- {limitation}")
        lines.append("")

        try:
            job_paths.reports_dir.mkdir(parents=True, exist_ok=True)
            report_file = job_paths.reports_dir / "report.md"
            report_file.write_text("\n".join(lines), encoding="utf-8")
            return report_file
        except OSError as exc:
            raise OutputWriteError(
                f"Failed to export Markdown report to '{job_paths.reports_dir}': {exc}"
            ) from exc

    def get_storage_summary(self) -> dict[str, Any]:
        """Calculate total disk usage and file/job counts under the runtime base directory."""
        if not self.base_dir.exists():
            return {"base_dir": str(self.base_dir), "total_bytes": 0, "total_mb": 0.0, "file_count": 0, "job_count": 0}

        total_bytes = 0
        file_count = 0
        for item in self.base_dir.rglob("*"):
            if item.is_file():
                file_count += 1
                try:
                    total_bytes += item.stat().st_size
                except OSError:
                    pass

        job_count = 0
        if self.projects_dir.exists():
            for path in self.projects_dir.glob("*/matches/*/jobs/*"):
                if path.is_dir():
                    job_count += 1

        return {
            "base_dir": str(self.base_dir),
            "total_bytes": total_bytes,
            "total_mb": round(total_bytes / (1024 * 1024), 2),
            "file_count": file_count,
            "job_count": job_count,
        }

    def delete_job_artifacts(self, project_id: str, match_id: str, job_id: str) -> bool:
        """Delete a single job's artifact directory ONLY when explicitly requested by the user."""
        paths = self.get_job_paths(project_id, match_id, job_id)
        resolved_root = self.projects_dir.resolve()
        resolved_target = paths.job_dir.resolve()
        if resolved_root not in resolved_target.parents:
            raise StorageError("Refusing to delete path outside managed projects directory.")
        if not resolved_target.exists():
            return False
        try:
            shutil.rmtree(resolved_target)
            return True
        except OSError as exc:
            raise OutputWriteError(
                f"Failed to delete job artifacts at '{resolved_target}': {exc}"
            ) from exc
