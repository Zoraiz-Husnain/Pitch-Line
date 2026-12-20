# PitchLine

**Explainable Local Football Video Analysis & Tactical Intelligence Workstation**

PitchLine turns recorded football match footage into tracked player paths, a synced 2D tactical radar, Voronoi pitch control, spatial heatmaps, human-reviewed candidate moments, and voice-driven local AI reports — running **100% locally** on your machine with zero cloud uploads.

> **Explainable by design:** PitchLine strictly separates **measured computer-vision tracking data** from **derived tactical estimates** and **AI interpretation**, and explicitly reports detector limitations instead of fabricating match events.

---

## Screenshots

### Workstation Home & Interactive Pitch Theme Studio
One-click desktop launch with live system readiness (YOLO weights, Ollama LLM, SQLite jobs) and customizable Daylight / Dark / cursor-reactive mown-turf themes.

![PitchLine Home Workstation](docs/screenshots/home.png)

### Synced Video Player & Pitch-Line Evidence Timeline
Smoothly interpolated live bounding boxes on an HTML5 canvas, frame-by-frame stepping (`-1 frame` / `+1 frame`), and clickable evidence markers along the pitch-line timeline.

![Synced Video Player and Evidence Timeline](docs/screenshots/workspace.png)

### 2D Tactical Radar, Voronoi Pitch Control & Physical Metrics
Automatic jersey-color team clustering, bird's-eye 2D pitch radar synced to the video, live/average Voronoi territory control, possession split, distance (m), and top speed (km/h).

![2D Tactical Radar and Voronoi Pitch Control](docs/screenshots/tactics.png)

### Interactive 2D Spatial Detection Heatmap
Gaussian-smoothed or grid-bin heatmaps across all players, individual tracks, or ball detections — hover for detection counts and click any hotspot to seek the video.

![2D Spatial Detection Heatmap](docs/screenshots/heatmap.png)

### Voice-Driven Ask AI (Dictate + Spoken Replies)
Click **Dictate** to ask a question out loud; PitchLine queries your local Ollama model (or deterministic fallback) strictly on measured metrics JSON and speaks the answer back aloud.

![Voice-Driven Ask AI](docs/screenshots/ask_ai.png)

---

## Key Features

- **Computer Vision & Tracking (`pitchline/video.py`)** — Sampled YOLO11 detection, camera-motion-compensated BoT-SORT player tracking, and ByteTrack ball tracking with jump filtering.
- **2D Tactical Intelligence (`pitchline/tactics.py`)** — Shirt-color team clustering (Team A / Team B / Referee), 105m × 68m pitch projection, Voronoi pitch control, possession estimation, and track speed/distance metrics.
- **Spatial Heatmaps & Track Explorer (`pitchline/analytics.py`)** — Smooth or binned 2D heatmaps with path overlays, sortable visual tracks, ball visibility timelines, and evidence-only event logs.
- **Human-in-the-Loop Highlights & Reports (`pitchline/review.py`, `pitchline/agents_engine.py`)** — Approve, reject, rename, and annotate candidate movement moments; compare measured summaries side-by-side with local Ollama reports; export JSON, CSV, Markdown, or annotated MP4.
- **Voice Ask AI (`frontend/src/components/tabs/AskAiTab.tsx`)** — Browser-native Web Speech dictation (`Dictate`) and text-to-speech (`Voice replies on/off` + per-message `Speak`/`Stop`).
- **One-Click Local Desktop App (`pitchline/desktop.py`)** — Starts FastAPI + built React SPA, warms Ollama, and opens PitchLine in a dedicated desktop window with SQLite persistence.

---

## Architecture

```
Match Video (MP4/MOV/AVI/MKV)
        │
        ▼
YOLO11 + BoT-SORT / ByteTrack   ──►  tracking_data.json
        │
        ▼
Metrics & Tactics Engine        ──►  match_metrics.json (teams, radar, Voronoi, speed/distance)
        │
        ▼
SQLite Persistence + Worker     ──►  runtime/pitchline.db & job artifacts
        │
        ▼
FastAPI + React Desktop SPA     ──►  Synced Canvas Player, Heatmaps, Reports, Voice Ask AI (Ollama)
```

**Tech Stack:** Python 3.11+ · FastAPI · Ultralytics YOLO11 · Supervision · OpenCV · SQLite · React 19 · TypeScript · Vite · Recharts · Ollama (`qwen2.5:0.5b`) · Web Speech API

---

## Getting Started

### Prerequisites
- Python 3.10+
- Node.js 18+
- Optional: [Ollama](https://ollama.com/) with `qwen2.5:0.5b` (`ollama pull qwen2.5:0.5b`) for local LLM reports and Q&A (PitchLine automatically falls back to deterministic rules when Ollama is offline).
- Place a YOLO weights file (e.g. `yolo11s.pt`) and any local match `.mp4` clip in the repository root (Ultralytics can also download `yolo11s.pt` automatically on first run).

### 1. Install Backend Dependencies
```bash
pip install -r requirements.txt
```

### 2. Build the React Frontend
```bash
cd frontend
npm install
npm run build
cd ..
```

### 3. Launch PitchLine Desktop App
```bash
python -m pitchline.desktop
```

Or run the backend and Vite dev server separately during development:
```bash
# Terminal 1 (Backend API)
uvicorn pitchline.api:create_app --factory --reload --port 8765

# Terminal 2 (Frontend Dev Server)
cd frontend && npm run dev
```

---

## Running Tests

```bash
# Python backend & pipeline tests (76 tests)
pytest -q

# Frontend unit, workspace, and voice tests (8 tests)
cd frontend
npm test
npm run lint
```

---

## Transparent Prototype Limitations

- **Visual track IDs** are temporary tracker labels, not verified player identities.
- **Ball detection** uses generic COCO weights; small, fast, or blurred balls in wide broadcast footage can be missed.
- **Tactical distances & speeds** are pitch-mapping estimates; `movement_pixels` is measured in image pixels.
- **Shots, goals, and fouls** are not automatically inferred — candidate moments are ranked by movement and require human review.

---

## Authors

- **Farzeen Fatima** — `2024171`
- **Zoraiz Husnain** — `2024498`
