"""Metrics derived from PitchLine's sampled tracking records."""

from __future__ import annotations

import argparse
import json
import sys

from pitchline.exceptions import PitchLineError
from pitchline.logging_utils import configure_logging
from pitchline.metrics_engine import (
    calculate_metrics,
    load_tracking_data,
    write_metrics,
)

__all__ = ["calculate_metrics", "load_tracking_data", "write_metrics"]


def main() -> int:
    """CLI entrypoint for calculating metrics from tracking JSON."""
    configure_logging()
    parser = argparse.ArgumentParser(description="Calculate PitchLine tracking metrics")
    parser.add_argument("tracking_data", help="Path to tracking JSON file")
    parser.add_argument("-o", "--output", default="match_metrics.json", help="Metrics JSON output path")
    args = parser.parse_args()

    try:
        result = write_metrics(args.tracking_data, args.output)
    except PitchLineError as exc:
        print(f"[PitchLine Error] {exc.to_user_message()}", file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
