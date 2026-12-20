# PitchLine — Session Handoff

Date: 2026-11-17

## Project summary

PitchLine is a football match analysis prototype. It processes recorded match video, detects players and sports balls with YOLO, tracks detections with ByteTrack, derives transparent prototype metrics, and presents results through a local Streamlit dashboard. A local Ollama model can generate a natural-language report from the structured metrics.

## Files implemented

- `main.py`
  - YOLO + ByteTrack player/ball detection and tracking.
  - Configurable sampled detection using `--detect-every`.
  - Configurable inference size using `--imgsz`.
  - Optional duration limit using `--max-seconds`.
  - Analysis-only mode using `--analysis-only`.
  - Structured tracking JSON export using `--data-output`.
  - Optional annotated output video with boxes, tracker IDs, labels, traces, and ball markers.

- `metrics.py`
  - Loads tracking JSON.
  - Calculates duration, analyzed frames, unique player tracks, estimated visible seconds, movement in image pixels, average confidence, ball visibility percentage, ball detection count, and ball average confidence.
  - Explicitly reports limitations.

- `agents.py`
  - Deterministic Match Analysis Agent.
  - Deterministic Highlights & Report Agent.
  - Ollama integration through `http://localhost:11434/api/generate`.
  - Default model: `qwen2.5:0.5b`.
  - Sends metrics JSON to Ollama, not raw video.
  - Falls back to deterministic local agents if Ollama is unavailable.

- `app.py`
  - Streamlit MVP dashboard.
  - Video upload or fallback to `match_video.mp4`.
  - Detection interval selector: every frame, every 5 frames, or every 10 frames.
  - Inference image-size selector: 480 or 640.
  - Maximum analysis duration.
  - Optional short annotated preview generation.
  - Local Ollama enable/disable control and model selector.
  - Metrics display.
  - Ollama report display.
  - Two deterministic agent result panels.
  - Candidate highlight table.
  - Tracked output video display when `runtime/preview.mp4` exists.
  - Warning when no ball detections survive the current filters.
  - Reloads the `agents` module to avoid stale Streamlit signatures.

- `requirements.txt`
  - Existing computer-vision dependencies.
  - Added `streamlit` and `requests`.

- `PROJECT_HANDOFF.md`
  - Updated with the current pipeline, dashboard commands, metrics, and agent integration.

## Installed/runtime facts verified

- Python environment used: `D:\Anaconda\python.exe`.
- Installed Ollama models:
  - `qwen2.5:0.5b`
  - `qwen3.5:397b-cloud`
- Ollama API was reachable at `http://localhost:11434`.
- Direct Ollama call using `qwen2.5:0.5b` was tested successfully.
- Python syntax compilation passed for `main.py`, `metrics.py`, `agents.py`, and `app.py` after the latest fix.
- The previous `run_agents() got an unexpected keyword argument 'use_ollama'` issue was caused by a stale module in Streamlit. The app now reloads the agents module. Restart Streamlit after code changes.

## How to run the MVP

From PowerShell:

```powershell
Set-Location "C:\Users\HP\Desktop\Software Engineering"
```

Start Ollama if it is not already running:

```powershell
ollama serve
```

Keep that terminal open. In another terminal, optionally test the model:

```powershell
ollama run qwen2.5:0.5b
```

Start the dashboard:

```powershell
streamlit run app.py
```

Open the local URL, normally `http://localhost:8501`.

## Recommended presentation settings

For a fast five-minute analysis:

- Detection interval: every 10 frames
- Inference image size: 480
- Maximum duration: 300 seconds
- Annotated preview: enabled if a visual demonstration is needed
- Preview duration: 20 seconds
- Use local Ollama: enabled
- Ollama model: `qwen2.5:0.5b`

For better ball detection, use:

- Detection interval: every 5 frames
- Inference image size: 640

This is slower but gives YOLO more opportunities to detect the ball.

## Runtime artifacts

The dashboard writes generated files under `runtime/`:

- `tracking_data.json`
- `match_metrics.json`
- `agent_results.json`
- `preview.mp4` when annotated preview is enabled

The `runtime/` directory may need to be created automatically by the dashboard; it is not a source-code deliverable.

## Current known limitations

- The COCO YOLO model is not football-specific, so small or blurred balls can be missed.
- Ball detection is currently filtered by a general confidence threshold and ByteTrack; a visible ball can still result in zero surviving detections.
- Player tracker IDs are visual track IDs, not player identities.
- No team classification, names, jersey numbers, roles, or tactical context.
- Movement is measured in image pixels, not metres.
- No reliable goals, shots, fouls, corners, possession, or event detector yet.
- Candidate highlights are movement-based suggestions and require manual review.
- Sampled tracking updates the tracker only on sampled detection frames; it is not frame-perfect continuous tracking.
- Dashboard processing is synchronous, so the browser waits while analysis runs.
- No automated test suite or formal accuracy evaluation exists yet.
- Ollama report quality from the 0.5B model may be limited; the structured metrics and deterministic fallback keep the demo reliable.

## Next work priorities

### Highest priority before presentation

1. Restart and rehearse the Streamlit dashboard end-to-end.
2. Verify that the selected uploaded video is processed and that `runtime/preview.mp4` appears when preview is enabled.
3. Verify the Ollama report is displayed and that fallback behavior is understandable.
4. Capture screenshots or prepare a live demonstration.
5. Prepare the 10–12 presentation slides explaining the pipeline, agents, metrics, limitations, and future work.

### Technical improvements after presentation

1. Add a ball-specific confidence threshold in the UI, separate from player confidence.
2. Improve ball detection using a football-specific model or fine-tuned weights.
3. Change tracking so detections are sampled but tracker state can be updated/interpolated more consistently.
4. Add a proper structured schema/version field to tracking JSON.
5. Add timestamp-based candidate highlights instead of only player movement records.
6. Add SQLite persistence and manual review/correction.
7. Add team classification and event detection.
8. Add background processing and progress updates.
9. Add focused automated tests for metrics, agents, validation, and dashboard helpers.
10. Consider replacing the very small Ollama model with a stronger local model if laptop performance allows.

## Presentation positioning

Use this wording:

> PitchLine is an explainable football-analysis prototype. Computer vision extracts player and ball tracks from recorded video. A metrics layer converts those tracks into structured data, and specialized agents generate match analysis, candidate highlight explanations, and a readable report. The current MVP explicitly distinguishes measured tracking data from interpretation and reports uncertainty where the current detector is insufficient.

Do not claim that the current system accurately identifies players, calculates official possession, detects every goal or shot, or measures distance in metres.
