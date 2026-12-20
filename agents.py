"""Two deterministic analysis agents and optional Ollama reporting for PitchLine."""

from __future__ import annotations

import argparse
import json
import sys

from pitchline.agents_engine import (
    build_ollama_prompt,
    highlights_report_agent,
    load_metrics_data,
    match_analysis_agent,
    run_agents,
    run_agents_from_metrics,
    run_ollama_agent,
)
from pitchline.config import DEFAULT_OLLAMA_BASE_URL, DEFAULT_OLLAMA_MODEL
from pitchline.exceptions import PitchLineError
from pitchline.logging_utils import configure_logging

__all__ = [
    "build_ollama_prompt",
    "highlights_report_agent",
    "load_metrics_data",
    "match_analysis_agent",
    "run_agents",
    "run_agents_from_metrics",
    "run_ollama_agent",
]


def main() -> int:
    """CLI entrypoint for running PitchLine analysis agents on metrics JSON."""
    configure_logging()
    parser = argparse.ArgumentParser(description="Run PitchLine analysis agents")
    parser.add_argument("metrics_path", help="Path to metrics JSON file")
    parser.add_argument("-o", "--output", default="agent_results.json", help="Agent output JSON path")
    parser.add_argument("--use-ollama", action="store_true", help="Enable optional local Ollama report")
    parser.add_argument("--ollama-model", default=DEFAULT_OLLAMA_MODEL, help="Ollama model name")
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_BASE_URL, help="Ollama base URL")
    args = parser.parse_args()

    try:
        result = run_agents(
            args.metrics_path,
            args.output,
            use_ollama=args.use_ollama,
            ollama_model=args.ollama_model,
            ollama_base_url=args.ollama_url,
        )
    except PitchLineError as exc:
        print(f"[PitchLine Error] {exc.to_user_message()}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
