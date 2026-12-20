"""Structured logging utilities for PitchLine.

All logs are written to stderr by default so CLI commands that emit JSON to
stdout (such as metrics.py and agents.py) remain clean and machine-readable.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any, TextIO

LOGGER_NAME = "pitchline"


def configure_logging(
    level: int = logging.INFO,
    stream: TextIO | None = None,
) -> logging.Logger:
    """Configure and return the root PitchLine logger."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    logger.propagate = False

    target_stream = stream if stream is not None else sys.stderr
    if target_stream is None:
        target_stream = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    formatter = logging.Formatter(
        fmt="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    pitchline_handler: logging.StreamHandler | None = None
    for handler in logger.handlers:
        if handler.get_name() == "pitchline_stream" and isinstance(handler, logging.StreamHandler):
            pitchline_handler = handler
            break

    if pitchline_handler is not None:
        if stream is not None or pitchline_handler.stream is None:
            pitchline_handler.setStream(target_stream)
        pitchline_handler.setFormatter(formatter)
        pitchline_handler.setLevel(level)
    else:
        handler = logging.StreamHandler(target_stream)
        handler.set_name("pitchline_stream")
        handler.setFormatter(formatter)
        handler.setLevel(level)
        logger.addHandler(handler)

    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a PitchLine logger, ensuring default configuration exists."""
    root_logger = logging.getLogger(LOGGER_NAME)
    if not root_logger.handlers:
        configure_logging()
    if not name or name == LOGGER_NAME:
        return root_logger
    return logging.getLogger(f"{LOGGER_NAME}.{name}")


def _format_context_value(value: Any) -> str:
    if isinstance(value, Path):
        return f'"{value}"'
    if isinstance(value, float):
        return f"{value:.3f}"
    text = str(value)
    if any(ch.isspace() for ch in text):
        return f'"{text}"'
    return text


def log_event(
    logger: logging.Logger,
    level: int,
    message: str,
    *,
    run_id: str | None = None,
    stage: str | None = None,
    input_path: str | Path | None = None,
    model_path: str | Path | None = None,
    elapsed_seconds: float | None = None,
    **extra: Any,
) -> None:
    """Emit a structured log record with consistent key=value context."""
    context: dict[str, Any] = {}
    if run_id is not None:
        context["run_id"] = run_id
    if stage is not None:
        context["stage"] = stage
    if input_path is not None:
        context["input_path"] = str(input_path)
    if model_path is not None:
        context["model_path"] = str(model_path)
    if elapsed_seconds is not None:
        context["elapsed_s"] = round(float(elapsed_seconds), 3)
    for key, value in extra.items():
        if value is not None:
            context[key] = value

    if context:
        formatted = " ".join(
            f"{key}={_format_context_value(value)}" for key, value in context.items()
        )
        full_message = f"{message} | {formatted}"
    else:
        full_message = message

    logger.log(level, full_message, extra={"pitchline_context": context})
