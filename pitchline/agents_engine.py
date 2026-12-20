"""Deterministic analysis agents and optional Ollama reporting for PitchLine."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import requests

from pitchline.config import DEFAULT_OLLAMA_BASE_URL, DEFAULT_OLLAMA_MODEL, DEFAULT_OLLAMA_TIMEOUT
from pitchline.exceptions import ReportGenerationError, StorageError
from pitchline.logging_utils import get_logger, log_event
from pitchline.progress import PipelineStage
from pitchline.schemas import DEFAULT_LIMITATIONS, build_agent_payload, utc_now_iso, write_json_atomic

logger = get_logger("agents")


def load_metrics_data(path: str | Path) -> dict[str, Any]:
    """Load and validate a metrics JSON artifact from disk."""
    target = Path(path)
    if not target.exists() or not target.is_file():
        raise StorageError(
            f"Metrics file not found: {target}",
            stage=PipelineStage.GENERATING_REPORT.value,
            hint="Run metrics calculation first or verify the metrics JSON path.",
        )
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise StorageError(
            f"Failed to read metrics JSON from '{target}': {exc}",
            stage=PipelineStage.GENERATING_REPORT.value,
            hint="Ensure the file is valid UTF-8 JSON produced by PitchLine.",
        ) from exc

    if not isinstance(data, dict):
        raise StorageError(
            f"Metrics file '{target}' must contain a JSON object.",
            stage=PipelineStage.GENERATING_REPORT.value,
        )
    return data


def _extract_core_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    """Support both versioned (metrics['metrics']) and legacy flat metrics payloads."""
    nested = metrics.get("metrics")
    if isinstance(nested, dict):
        return nested
    return metrics


def match_analysis_agent(metrics: dict[str, Any]) -> dict[str, Any]:
    """Produce a deterministic, human-readable summary grounded in metrics only."""
    core = _extract_core_metrics(metrics)
    players = core.get("players", [])
    top_player = players[0] if players else None
    duration = float(core.get("duration_seconds", 0.0) or 0.0)
    frames_analyzed = int(core.get("frames_analyzed", 0) or 0)
    interval = int(core.get("detection_interval", 1) or 1)
    unique_tracks = int(core.get("unique_player_tracks", 0) or 0)
    ball_visibility = float(core.get("ball_visibility_percent", 0.0) or 0.0)
    ball_detections = int(core.get("ball_detections", 0) or 0)
    limitations = list(metrics.get("limitations") or DEFAULT_LIMITATIONS)

    summary = (
        f"The video was analyzed for {duration:.1f} seconds ({frames_analyzed} sampled frames, checked every {interval} frames). "
        f"PitchLine found {unique_tracks} unique player tracks "
        f"and detected the ball in {ball_visibility:.1f}% of sampled records ({ball_detections} detections)."
    )
    if top_player:
        summary += (
            f" Track #{top_player['track_id']} had the highest estimated image movement "
            f"({top_player['movement_pixels']:.0f} screen pixels across ~{top_player['visible_seconds_estimate']:.1f}s on screen)."
        )
    elif unique_tracks == 0:
        summary += " No player tracks were available to rank image movement."

    if ball_detections == 0 and frames_analyzed > 0:
        summary += (
            " Because the ball is very small in wide footage, no ball detections survived the filter; "
            "try Balanced/Detailed (960px) or lowering ball confidence if needed."
        )

    return {
        "agent": "match_analysis",
        "summary": summary,
        "evidence": {
            "unique_player_tracks": unique_tracks,
            "ball_visibility_percent": ball_visibility,
            "ball_detections": ball_detections,
            "frames_analyzed": frames_analyzed,
            "top_movement_track": top_player["track_id"] if top_player else None,
        },
        "limitations": limitations,
    }


def highlights_report_agent(metrics: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    """Produce a plain-English report and movement-based candidate highlights."""
    core = _extract_core_metrics(metrics)
    players = core.get("players", [])
    limitations = list(metrics.get("limitations") or DEFAULT_LIMITATIONS)
    candidates = []
    if players:
        for player in players[:3]:
            candidates.append(
                {
                    "reason": "High estimated movement among visible tracks (requires manual review)",
                    "track_id": player["track_id"],
                    "movement_pixels": player["movement_pixels"],
                }
            )

    sections = [analysis["summary"]]
    if players:
        top_lines = [
            f"- Visual track #{p['track_id']}: visible ~{p['visible_seconds_estimate']:.1f}s, "
            f"{p['movement_pixels']:.0f} px of screen movement (avg confidence {p['average_confidence']:.0%})."
            for p in players[:3]
        ]
        sections.append("Most active tracked players on screen:\n" + "\n".join(top_lines))
    sections.append(
        "Candidate highlights are ranked strictly by on-screen pixel movement and require manual review, "
        "because automatic detectors for goals, shots, possession, and fouls are not enabled."
    )
    report = "\n\n".join(sections)
    return {
        "agent": "highlights_and_report",
        "report": report,
        "candidate_highlights": candidates,
        "limitations": limitations,
    }


def build_ollama_prompt(metrics: dict[str, Any]) -> str:
    """Build a compact prompt containing summary metrics JSON only (never raw video)."""
    core = _extract_core_metrics(metrics)
    compact_core = {
        "duration_seconds": core.get("duration_seconds", 0),
        "frames_analyzed": core.get("frames_analyzed", 0),
        "detection_interval": core.get("detection_interval", 1),
        "unique_player_tracks": core.get("unique_player_tracks", 0),
        "ball_visibility_percent": core.get("ball_visibility_percent", 0),
        "ball_detections": core.get("ball_detections", 0),
        "ball_average_confidence": core.get("ball_average_confidence", 0),
        "top_5_tracks": list(core.get("players", []))[:5],
    }
    prompt_payload = {
        "metrics": compact_core,
        "warnings": metrics.get("warnings", []),
        "limitations": metrics.get("limitations", DEFAULT_LIMITATIONS),
    }
    facts = json.dumps(prompt_payload, indent=2)
    return (
        "You are PitchLine's football video assistant. Write a clear, plain-English summary for a coach or viewer "
        "using ONLY the JSON below. Do not invent goals, shots, possession, player names, or metres. "
        "Keep it under 180 words with 3 short headings: Match Overview, Key On-Screen Activity, and Limits.\n\n"
        "DATA:\n" + facts
    )


def run_ollama_agent(
    prompt: str,
    model: str = DEFAULT_OLLAMA_MODEL,
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    timeout: float = DEFAULT_OLLAMA_TIMEOUT,
) -> str:
    """Send a metrics-only prompt to a local Ollama instance and return generated text."""
    response = requests.post(
        f"{base_url.rstrip('/')}/api/generate",
        json={"model": model, "prompt": prompt, "stream": False},
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    text = str(payload.get("response", "")).strip()
    if not text:
        raise ReportGenerationError(
            f"Ollama model '{model}' returned an empty response.",
            stage=PipelineStage.GENERATING_REPORT.value,
            hint="Check the local Ollama model status or rely on the deterministic fallback.",
        )
    return text


def run_agents_from_metrics(
    metrics: dict[str, Any],
    *,
    output_path: str | Path | None = None,
    use_ollama: bool = False,
    ollama_model: str = DEFAULT_OLLAMA_MODEL,
    ollama_base_url: str = DEFAULT_OLLAMA_BASE_URL,
    ollama_timeout: float = DEFAULT_OLLAMA_TIMEOUT,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Run deterministic agents and optional Ollama reporting on in-memory metrics."""
    if not isinstance(metrics, dict):
        raise ReportGenerationError(
            "Metrics payload must be a dictionary.",
            stage=PipelineStage.GENERATING_REPORT.value,
        )

    resolved_run_id = run_id if run_id is not None else metrics.get("run_id")
    analysis = match_analysis_agent(metrics)
    report_agent = highlights_report_agent(metrics, analysis)
    limitations = list(metrics.get("limitations") or DEFAULT_LIMITATIONS)

    provider = "local-rules"
    model_used: str | None = None
    ollama_report: str | None = None
    ollama_error: str | None = None
    fallback_used = False
    fallback_reason: str | None = None
    requested_provider = "ollama" if use_ollama else "local-rules"
    requested_model = ollama_model if use_ollama else None

    if use_ollama:
        prompt = build_ollama_prompt(metrics)
        try:
            ollama_report = run_ollama_agent(
                prompt,
                model=ollama_model,
                base_url=ollama_base_url,
                timeout=ollama_timeout,
            )
            provider = "ollama"
            model_used = ollama_model
            log_event(
                logger,
                logging.INFO,
                "Generated Ollama report from structured metrics",
                run_id=resolved_run_id,
                stage=PipelineStage.GENERATING_REPORT.value,
                ollama_model=ollama_model,
            )
        except (requests.RequestException, ValueError, ReportGenerationError) as exc:
            ollama_error = str(exc)
            provider = "local-rules-fallback"
            model_used = None
            fallback_used = True
            fallback_reason = "ollama_unavailable"
            log_event(
                logger,
                logging.WARNING,
                "Ollama unavailable; falling back to deterministic local rules",
                run_id=resolved_run_id,
                stage=PipelineStage.GENERATING_REPORT.value,
                ollama_model=ollama_model,
                error=ollama_error,
            )

    payload = build_agent_payload(
        run_id=resolved_run_id,
        provider=provider,
        model=model_used,
        match_analysis=analysis,
        highlights_report=report_agent,
        limitations=limitations,
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
        requested_provider=requested_provider,
        requested_model=requested_model,
        ollama_report=ollama_report,
        ollama_error=ollama_error,
    )

    if output_path is not None:
        write_json_atomic(output_path, payload)

    return payload


def run_agents(
    metrics_path: str | Path,
    output_path: str | Path = "agent_results.json",
    use_ollama: bool = False,
    ollama_model: str = DEFAULT_OLLAMA_MODEL,
    ollama_base_url: str = DEFAULT_OLLAMA_BASE_URL,
    ollama_timeout: float = DEFAULT_OLLAMA_TIMEOUT,
) -> dict[str, Any]:
    """Load metrics JSON, run analysis agents + optional Ollama, and write results."""
    metrics = load_metrics_data(metrics_path)
    return run_agents_from_metrics(
        metrics,
        output_path=output_path,
        use_ollama=use_ollama,
        ollama_model=ollama_model,
        ollama_base_url=ollama_base_url,
        ollama_timeout=ollama_timeout,
    )


def _compact_match_context(
    metrics: dict[str, Any],
    highlights: list[dict[str, Any]],
    *,
    events: list[dict[str, Any]] | None = None,
    ball_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    core = _extract_core_metrics(metrics)
    compact_highlights = [
        {
            "rank": h.get("rank"),
            "title": h.get("title"),
            "track_id": h.get("track_id"),
            "start_seconds": h.get("start_seconds"),
            "end_seconds": h.get("end_seconds"),
            "movement_pixels": h.get("movement_pixels"),
            "review_status": h.get("review_status"),
        }
        for h in highlights[:8]
    ]
    ball_ctx: dict[str, Any] = {
        "ball_detections": core.get("ball_detections", 0),
        "ball_visibility_percent": core.get("ball_visibility_percent", 0),
        "ball_average_confidence": core.get("ball_average_confidence", 0),
    }
    if ball_summary:
        ball_ctx["visible_intervals_count"] = len(ball_summary.get("visible_intervals") or [])
        ball_ctx["missing_intervals_count"] = len(ball_summary.get("missing_intervals") or [])
        ball_ctx["sample_visible_windows"] = [
            {"start_s": iv.get("start_seconds"), "end_s": iv.get("end_seconds")}
            for iv in (ball_summary.get("visible_intervals") or [])[:5]
        ]

    context: dict[str, Any] = {
        "duration_seconds": core.get("duration_seconds", 0),
        "frames_analyzed": core.get("frames_analyzed", 0),
        "detection_interval": core.get("detection_interval", 1),
        "unique_player_tracks": core.get("unique_player_tracks", 0),
        "ball": ball_ctx,
        "top_10_tracks": list(core.get("players", []))[:10],
        "candidate_moments": compact_highlights,
        "warnings": metrics.get("warnings", []),
        "limitations": metrics.get("limitations", DEFAULT_LIMITATIONS),
    }
    if events:
        context["event_count"] = len(events)
    return context


def build_qa_prompt(
    question: str,
    metrics: dict[str, Any],
    highlights: list[dict[str, Any]],
    *,
    events: list[dict[str, Any]] | None = None,
    ball_summary: dict[str, Any] | None = None,
    history: list[dict[str, str]] | None = None,
) -> str:
    """Build a compact grounded Q&A prompt using measured metrics only (never raw video)."""
    context = _compact_match_context(metrics, highlights, events=events, ball_summary=ball_summary)
    lines = [
        "You are PitchLine's local football video assistant.",
        "Answer the user's question in clear, concise plain English using ONLY the JSON data below.",
        "Strict rules:",
        "- Never invent goals, shots, possession, fouls, team names, player names, or distances in metres.",
        "- If the user asks for something PitchLine does not measure (like goals, teams, speed in km/h, or player identities), say clearly that PitchLine only tracks anonymous visual tracks in image pixels and COCO sports-ball detections.",
        "- Keep answers concise (under 180 words) and cite exact numbers/timestamps when helpful.",
        "",
        "MEASURED_DATA:",
        json.dumps(context, indent=2),
    ]
    recent = [
        turn for turn in (history or [])[-4:]
        if turn.get("role") in {"user", "assistant"} and str(turn.get("content", "")).strip()
    ]
    if recent:
        lines.append("")
        lines.append("RECENT_CONVERSATION:")
        for turn in recent:
            speaker = "User" if turn["role"] == "user" else "Assistant"
            lines.append(f"{speaker}: {str(turn['content']).strip()[:400]}")

    lines.extend(["", f"USER_QUESTION: {question.strip()}", "ANSWER:"])
    return "\n".join(lines)


def deterministic_qa_fallback(
    question: str,
    metrics: dict[str, Any],
    highlights: list[dict[str, Any]],
    *,
    ball_summary: dict[str, Any] | None = None,
) -> str:
    """Generate a grounded plain-English answer without Ollama when local LLM is offline."""
    core = _extract_core_metrics(metrics)
    players = list(core.get("players", []))
    duration = float(core.get("duration_seconds", 0.0) or 0.0)
    frames = int(core.get("frames_analyzed", 0) or 0)
    interval = int(core.get("detection_interval", 1) or 1)
    unique_tracks = int(core.get("unique_player_tracks", 0) or 0)
    ball_det = int(core.get("ball_detections", 0) or 0)
    ball_vis = float(core.get("ball_visibility_percent", 0.0) or 0.0)
    ball_conf = float(core.get("ball_average_confidence", 0.0) or 0.0)

    q = question.lower()
    unsupported_terms = ("goal", "score", "shot", "foul", "offside", "corner", "possession", "team", "name", "who scored", "km/h", "mph", "metre", "meter")
    if any(term in q for term in unsupported_terms):
        return (
            f"PitchLine cannot answer '{question.strip()}' directly because it does not detect goals, shots, teams, player names, or distances in metres. "
            f"From the {duration:.1f}s analyzed ({frames} sampled records), PitchLine tracked {unique_tracks} anonymous visual tracks in screen pixels "
            f"and detected the ball in {ball_vis:.1f}% of sampled records ({ball_det} detections)."
        )

    if "ball" in q:
        windows = (ball_summary or {}).get("visible_intervals") or []
        missing = (ball_summary or {}).get("missing_intervals") or []
        detail = (
            f" The ball appeared in {len(windows)} visible interval(s) and dropped out in {len(missing)} gap(s)."
            if (windows or missing)
            else ""
        )
        if ball_det == 0:
            return (
                f"No surviving ball detections were recorded across the {frames} sampled records ({duration:.1f}s analyzed). "
                "Try the Balanced or Detailed profile (960px) if the ball appears very small in wide camera angles."
            )
        return (
            f"The ball was detected in {ball_vis:.1f}% of sampled records ({ball_det} detections, average confidence {ball_conf:.0%})."
            f"{detail}"
        )

    if any(word in q for word in ("highlight", "moment", "review", "peak", "action")):
        if not highlights:
            return f"No candidate movement moments were generated across the {duration:.1f}s clip ({unique_tracks} visual tracks)."
        lines = [
            f"- #{h.get('rank', '?')} {h.get('title')}: Track #{h.get('track_id')}, "
            f"{float(h.get('start_seconds') or 0.0):.1f}s–{float(h.get('end_seconds') or 0.0):.1f}s "
            f"({float(h.get('movement_pixels') or 0.0):.0f} px movement, status: {str(h.get('review_status', 'pending_review')).replace('_', ' ')})"
            for h in highlights[:5]
        ]
        return "Top movement-based candidate moments (require human review):\n" + "\n".join(lines)

    if any(word in q for word in ("player", "track", "move", "active", "fast")):
        if not players:
            return f"No player visual tracks were detected during the {duration:.1f}s analyzed."
        top_lines = [
            f"- Visual track #{p['track_id']}: {p['movement_pixels']:.0f} px screen movement over ~{p['visible_seconds_estimate']:.1f}s ({p['visible_samples']} samples, avg confidence {p['average_confidence']:.0%})"
            for p in players[:5]
        ]
        return f"{unique_tracks} anonymous visual tracks were observed. Highest screen-pixel movement tracks:\n" + "\n".join(top_lines)

    top = players[0] if players else None
    top_note = (
        f" Highest pixel movement came from visual track #{top['track_id']} ({top['movement_pixels']:.0f} px across ~{top['visible_seconds_estimate']:.1f}s)."
        if top
        else ""
    )
    return (
        f"Match clip summary ({duration:.1f}s, {frames} sampled frames every {interval} frames): "
        f"{unique_tracks} anonymous player tracks were observed, ball visibility was {ball_vis:.1f}% ({ball_det} detections), "
        f"and {len(highlights)} candidate movement moments were flagged for review.{top_note}"
    )


def answer_match_question(
    *,
    question: str,
    metrics: dict[str, Any],
    highlights: list[dict[str, Any]],
    events: list[dict[str, Any]] | None = None,
    ball_summary: dict[str, Any] | None = None,
    history: list[dict[str, str]] | None = None,
    ollama_model: str = DEFAULT_OLLAMA_MODEL,
    ollama_base_url: str = DEFAULT_OLLAMA_BASE_URL,
    timeout: float = DEFAULT_OLLAMA_TIMEOUT,
) -> dict[str, Any]:
    """Answer a user question grounded in measured match metrics via Ollama with local fallback."""
    cleaned = str(question or "").strip()
    if not cleaned:
        raise ReportGenerationError(
            "Question cannot be empty.",
            stage=PipelineStage.GENERATING_REPORT.value,
        )

    prompt = build_qa_prompt(
        cleaned,
        metrics,
        highlights,
        events=events,
        ball_summary=ball_summary,
        history=history,
    )
    try:
        answer = run_ollama_agent(
            prompt,
            model=ollama_model,
            base_url=ollama_base_url,
            timeout=timeout,
        )
        return {
            "answer": answer,
            "provider": "ollama",
            "model": ollama_model,
            "fallback_used": False,
            "fallback_reason": None,
            "generated_at": utc_now_iso(),
            "grounded_in": "Measured tracking metrics and candidate moments only (no raw video sent).",
        }
    except (requests.RequestException, ValueError, ReportGenerationError) as exc:
        log_event(
            logger,
            logging.WARNING,
            "Ollama chat unavailable; using deterministic local fallback",
            stage=PipelineStage.GENERATING_REPORT.value,
            ollama_model=ollama_model,
            error=str(exc),
        )
        fallback_answer = deterministic_qa_fallback(
            cleaned,
            metrics,
            highlights,
            ball_summary=ball_summary,
        )
        return {
            "answer": fallback_answer,
            "provider": "local_fallback",
            "model": "deterministic-v1",
            "fallback_used": True,
            "fallback_reason": str(exc),
            "generated_at": utc_now_iso(),
            "grounded_in": "Measured tracking metrics and candidate moments only (Ollama unavailable).",
        }
