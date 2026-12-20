"""One-click Windows desktop launcher for PitchLine.

Silently ensures SQLite initialization, Ollama readiness (when installed),
and the local FastAPI + built React SPA server, then opens PitchLine inside a
dedicated native desktop window without requiring terminal commands.
"""

from __future__ import annotations

import argparse
import ctypes
import logging
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

import requests
import uvicorn

from pitchline.api import create_app
from pitchline.config import DEFAULT_OLLAMA_BASE_URL
from pitchline.db import DEFAULT_DB_PATH
from pitchline.desktop_icon import ensure_desktop_icon
from pitchline.logging_utils import configure_logging
from pitchline.repository import PitchLineRepository

DEFAULT_DESKTOP_HOST = "127.0.0.1"
DEFAULT_DESKTOP_PORT = 8765


def _setup_launcher_logging(log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # Under pythonw.exe on Windows, sys.stdout and sys.stderr are None.
    if sys.stdout is None:
        sys.stdout = open(log_path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(log_path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    configure_logging(stream=sys.stderr)

    logger = logging.getLogger("pitchline.desktop")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.handlers.clear()
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    return logger


def show_error_dialog(title: str, message: str) -> None:
    """Display a native Windows error dialog when running outside console mode."""
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, title, 0x10)
        except Exception:
            pass


def is_pitchline_running(host: str, port: int, timeout: float = 2.0) -> bool:
    """Return True if a PitchLine backend instance responds cleanly on host:port."""
    try:
        resp = requests.get(f"http://{host}:{port}/api/health", timeout=timeout)
        return resp.status_code == 200 and resp.json().get("status") == "ok"
    except Exception:
        return False


def find_available_port(host: str = DEFAULT_DESKTOP_HOST, preferred: int = DEFAULT_DESKTOP_PORT) -> int:
    """Return preferred port if free on host, otherwise an OS-assigned free port."""
    for candidate in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, candidate))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    return preferred


def find_ollama_binary() -> str | None:
    """Locate the local Ollama CLI executable if installed."""
    discovered = shutil.which("ollama")
    if discovered:
        return discovered
    if os.name == "nt":
        for candidate in (
            Path.home() / "AppData" / "Local" / "Programs" / "Ollama" / "ollama.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Ollama" / "ollama.exe",
        ):
            if str(candidate) and candidate.is_file():
                return str(candidate)
    return None


def ensure_ollama_running(
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    wait_seconds: float = 2.5,
) -> dict[str, Any]:
    """Ensure local Ollama server is running when installed; never fail startup if absent."""
    tags_url = f"{base_url.rstrip('/')}/api/tags"
    try:
        resp = requests.get(tags_url, timeout=0.6)
        if resp.status_code == 200:
            return {"available": True, "started_by_launcher": False, "binary": None}
    except Exception:
        pass

    binary = find_ollama_binary()
    if not binary:
        return {"available": False, "started_by_launcher": False, "binary": None}

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)

    try:
        subprocess.Popen(
            [binary, "serve"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
            close_fds=(os.name != "nt"),
        )
    except Exception:
        return {"available": False, "started_by_launcher": False, "binary": binary}

    deadline = time.monotonic() + max(0.0, wait_seconds)
    while time.monotonic() < deadline:
        try:
            resp = requests.get(tags_url, timeout=0.4)
            if resp.status_code == 200:
                return {"available": True, "started_by_launcher": True, "binary": binary}
        except Exception:
            pass
        time.sleep(0.25)

    return {"available": False, "started_by_launcher": True, "binary": binary}


def find_app_browser() -> str | None:
    """Locate Edge or Chrome so PitchLine can launch in chromeless --app window mode."""
    candidates: list[Path] = []
    if os.name == "nt":
        pf86 = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        candidates.extend([
            pf86 / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            pf / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            pf / "Google" / "Chrome" / "Application" / "chrome.exe",
            pf86 / "Google" / "Chrome" / "Application" / "chrome.exe",
            local_app / "Google" / "Chrome" / "Application" / "chrome.exe",
        ])

    for path in candidates:
        if str(path) and path.is_file():
            return str(path)

    for exe_name in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(exe_name)
        if found:
            return found
    return None


def start_server_in_thread(
    host: str,
    port: int,
    project_root: Path,
) -> tuple[uvicorn.Server, threading.Thread]:
    """Start PitchLine FastAPI (API + built React SPA) inside a background thread."""
    fastapi_app = create_app(project_root=project_root)
    config = uvicorn.Config(
        fastapi_app,
        host=host,
        port=port,
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="pitchline-uvicorn", daemon=True)
    thread.start()

    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        if is_pitchline_running(host, port, timeout=2.5):
            return server, thread
        if not thread.is_alive():
            break
        time.sleep(0.15)

    raise RuntimeError(f"PitchLine local server failed to start on http://{host}:{port}.")


def launch_desktop_window(
    url: str,
    profile_dir: Path,
    browser_path: str | None = None,
) -> subprocess.Popen[bytes] | None:
    """Open PitchLine in a dedicated desktop app window (or fallback browser tab)."""
    if browser_path:
        profile_dir.mkdir(parents=True, exist_ok=True)
        return subprocess.Popen(
            [
                browser_path,
                f"--app={url}",
                f"--user-data-dir={profile_dir}",
                "--window-size=1360,860",
                "--no-first-run",
                "--no-default-browser-check",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    webbrowser.open(url)
    return None


def _load_saved_ollama_url(project_root: Path) -> str:
    try:
        repo = PitchLineRepository(project_root / DEFAULT_DB_PATH)
        return str(repo.get_settings().get("ollama_url") or DEFAULT_OLLAMA_BASE_URL)
    except Exception:
        return DEFAULT_OLLAMA_BASE_URL


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PitchLine one-click desktop launcher.")
    parser.add_argument("--port", type=int, default=DEFAULT_DESKTOP_PORT, help="Preferred local port.")
    parser.add_argument("--no-ollama", action="store_true", help="Skip auto-starting Ollama.")
    parser.add_argument("--check-only", action="store_true", help="Start server, verify health & SPA, and exit.")
    parser.add_argument("--project-root", type=str, default=None, help="Override PitchLine repository root.")
    args = parser.parse_args(argv)

    project_root = (
        Path(args.project_root).resolve()
        if args.project_root
        else Path(__file__).resolve().parent.parent
    )
    log_path = project_root / "runtime" / "desktop_launcher.log"
    logger = _setup_launcher_logging(log_path)

    try:
        ensure_desktop_icon(project_root / "pitchline" / "assets" / "pitchline.ico")
    except Exception as exc:
        logger.warning("Could not ensure desktop icon: %s", exc)

    dist_index = project_root / "frontend" / "dist" / "index.html"
    if not dist_index.is_file():
        msg = (
            f"Built frontend bundle was not found at '{dist_index}'. "
            "Run 'npm run build' inside the frontend folder once, then relaunch PitchLine."
        )
        logger.error(msg)
        if not args.check_only:
            show_error_dialog("PitchLine — Build Required", msg)
        return 1

    # Single-instance fast path when desktop icon is clicked while already open.
    if not args.check_only and is_pitchline_running(DEFAULT_DESKTOP_HOST, args.port):
        url = f"http://{DEFAULT_DESKTOP_HOST}:{args.port}"
        logger.info("PitchLine already running at %s; opening window.", url)
        launch_desktop_window(url, project_root / "runtime" / "desktop_profile", find_app_browser())
        return 0

    ollama_thread: threading.Thread | None = None
    if not args.no_ollama:
        ollama_url = _load_saved_ollama_url(project_root)

        def _warm_ollama() -> None:
            result = ensure_ollama_running(ollama_url)
            logger.info("Ollama readiness: %s", result)

        ollama_thread = threading.Thread(target=_warm_ollama, name="pitchline-ollama", daemon=True)
        ollama_thread.start()

    port = find_available_port(DEFAULT_DESKTOP_HOST, args.port)
    url = f"http://{DEFAULT_DESKTOP_HOST}:{port}"
    logger.info("Starting PitchLine desktop server on %s", url)

    try:
        server, server_thread = start_server_in_thread(DEFAULT_DESKTOP_HOST, port, project_root)
    except Exception as exc:
        msg = f"PitchLine failed to start its local backend: {exc}"
        logger.exception(msg)
        if not args.check_only:
            show_error_dialog("PitchLine — Startup Failed", msg)
        return 1

    if args.check_only:
        try:
            health_resp = requests.get(f"{url}/api/health", timeout=2.0)
            spa_resp = requests.get(f"{url}/", timeout=2.0)
            ok = (
                health_resp.status_code == 200
                and health_resp.json().get("status") == "ok"
                and spa_resp.status_code == 200
                and "text/html" in spa_resp.headers.get("content-type", "")
            )
            logger.info("Desktop check-only result: ok=%s health=%s spa=%s", ok, health_resp.status_code, spa_resp.status_code)
            if ollama_thread is not None:
                ollama_thread.join(timeout=1.0)
            return 0 if ok else 1
        finally:
            server.should_exit = True
            server_thread.join(timeout=5.0)

    browser_path = find_app_browser()
    logger.info("Launching UI window via browser=%s", browser_path or "system-default")
    proc = launch_desktop_window(url, project_root / "runtime" / "desktop_profile", browser_path)

    try:
        if proc is not None:
            proc.wait()
            logger.info("Desktop window closed (exit=%s); shutting down local server.", proc.returncode)
        else:
            while server_thread.is_alive():
                time.sleep(0.5)
    except KeyboardInterrupt:
        logger.info("Interrupted; shutting down PitchLine.")
    finally:
        server.should_exit = True
        server_thread.join(timeout=5.0)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
