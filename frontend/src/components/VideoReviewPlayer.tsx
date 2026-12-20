import { useEffect, useRef, useState } from "react";
import { Maximize2, Pause, Play, SkipBack, SkipForward } from "lucide-react";
import type { AnalysisResponse, OverlayData } from "../types/api";
import { Badge } from "./ui/Badge";
import { Button } from "./ui/Button";
import { Card } from "./ui/Card";

interface Props {
  media: AnalysisResponse["media"];
  overlays?: OverlayData;
  detectEvery: number;
  seekRequest: { time: number; seq: number } | null;
  onTimeChange?: (seconds: number) => void;
}

export function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "00:00.0";
  const mins = Math.floor(seconds / 60);
  const rem = seconds - mins * 60;
  return `${String(mins).padStart(2, "0")}:${rem.toFixed(1).padStart(4, "0")}`;
}

type OverlayFrame = OverlayData["frames"][number];
type OverlayBox = OverlayFrame["players"][number];

function lerpBoxes(a: OverlayBox[], b: OverlayBox[], t: number): OverlayBox[] {
  const next = new Map(b.map((box) => [box.track_id, box]));
  const out: OverlayBox[] = [];
  for (const box of a) {
    const other = next.get(box.track_id);
    if (other) {
      out.push({
        ...other,
        x: box.x + (other.x - box.x) * t,
        y: box.y + (other.y - box.y) * t,
        w: box.w + (other.w - box.w) * t,
        h: box.h + (other.h - box.h) * t,
      });
      next.delete(box.track_id);
    } else if (t < 0.5) {
      out.push(box); // track ends: keep it until halfway
    }
  }
  if (t >= 0.5) out.push(...next.values()); // track starts: show from halfway
  return out;
}

/** Overlay boxes at time ``t``, interpolated between the surrounding sampled frames. */
export function interpolateOverlay(frames: OverlayFrame[], t: number, maxGap: number): OverlayFrame | null {
  if (!frames.length) return null;
  let lo = 0;
  let hi = frames.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (frames[mid].timestamp_seconds <= t) lo = mid;
    else hi = mid - 1;
  }
  const prev = frames[lo];
  const next = frames[lo + 1];
  if (prev.timestamp_seconds > t) return t >= prev.timestamp_seconds - maxGap ? prev : null;
  if (!next || next.timestamp_seconds - prev.timestamp_seconds > maxGap) {
    return t - prev.timestamp_seconds <= maxGap ? prev : null;
  }
  const span = next.timestamp_seconds - prev.timestamp_seconds;
  const alpha = span > 0 ? (t - prev.timestamp_seconds) / span : 0;
  return {
    frame: Math.round(prev.frame + (next.frame - prev.frame) * alpha),
    timestamp_seconds: t,
    players: lerpBoxes(prev.players, next.players, alpha),
    ball: lerpBoxes(prev.ball, next.ball, alpha),
  };
}

export function VideoReviewPlayer({ media, overlays, detectEvery, seekRequest, onTimeChange }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);

  const [streamKind, setStreamKind] = useState<"original" | "preview">(media.has_preview ? "preview" : "original");
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(media.analyzed_duration_seconds || 0);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [showTracks, setShowTracks] = useState(true);
  const [showBall, setShowBall] = useState(true);
  const [showConf, setShowConf] = useState(true);

  const activeUrl = streamKind === "preview" ? media.preview_url : media.original_url;
  const fps = media.fps > 0 ? media.fps : 30;

  const maxGap = Math.max(0.5, detectEvery / fps + 0.15);

  useEffect(() => {
    if (!seekRequest || !videoRef.current) return;
    videoRef.current.currentTime = Math.max(0, seekRequest.time);
    setCurrentTime(Math.max(0, seekRequest.time));
  }, [seekRequest]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const video = videoRef.current;
    if (!canvas || !video) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const w = overlays?.width || media.width || 1280;
    const h = overlays?.height || media.height || 720;
    canvas.width = w;
    canvas.height = h;
    const teamColors = (overlays?.teams ?? []).map((t) => `rgb(${t.color[0]}, ${t.color[1]}, ${t.color[2]})`);

    // Draw from the video's own clock on every presented frame (timeupdate only fires ~4x/s),
    // interpolating boxes between sampled detections so they stay on the players.
    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      if (streamKind === "preview" || !overlays?.frames.length || (!showTracks && !showBall)) return;
      const frame = interpolateOverlay(overlays.frames, video.currentTime, maxGap);
      if (!frame) return;
      ctx.font = "13px IBM Plex Sans, system-ui, sans-serif";
      if (showTracks) {
        for (const p of frame.players) {
          ctx.strokeStyle =
            p.team === 0 || p.team === 1 ? teamColors[p.team] ?? "#176B4D" : p.team === -1 ? "#F0C828" : "#176B4D";
          ctx.lineWidth = 2;
          ctx.strokeRect(p.x, p.y, p.w, p.h);
          const label = showConf ? `#${p.track_id} ${(p.conf * 100).toFixed(0)}%` : `#${p.track_id}`;
          ctx.fillStyle = "rgba(23, 35, 30, 0.82)";
          ctx.fillRect(p.x, Math.max(0, p.y - 18), ctx.measureText(label).width + 8, 18);
          ctx.fillStyle = "#FFFFFF";
          ctx.fillText(label, p.x + 4, Math.max(13, p.y - 4));
        }
      }
      if (showBall) {
        for (const b of frame.ball) {
          ctx.strokeStyle = "#B7791F";
          ctx.lineWidth = 2.5;
          ctx.beginPath();
          ctx.arc(b.x + b.w / 2, b.y + b.h / 2, Math.max(8, Math.max(b.w, b.h) / 2 + 4), 0, Math.PI * 2);
          ctx.stroke();
          if (showConf) {
            ctx.fillStyle = "#B7791F";
            ctx.fillText(`Ball ${(b.conf * 100).toFixed(0)}%`, b.x, Math.max(14, b.y - 6));
          }
        }
      }
    };

    let handle = 0;
    let cancelled = false;
    const rvfc = (video as HTMLVideoElement & {
      requestVideoFrameCallback?: (cb: () => void) => number;
      cancelVideoFrameCallback?: (id: number) => void;
    });
    const loop = () => {
      if (cancelled) return;
      draw();
      handle = rvfc.requestVideoFrameCallback ? rvfc.requestVideoFrameCallback(loop) : requestAnimationFrame(loop);
    };
    loop();
    // requestVideoFrameCallback does not fire while paused, so also redraw on seeks.
    video.addEventListener("seeked", draw);
    return () => {
      cancelled = true;
      video.removeEventListener("seeked", draw);
      if (rvfc.cancelVideoFrameCallback) rvfc.cancelVideoFrameCallback(handle);
      else cancelAnimationFrame(handle);
    };
  }, [overlays, streamKind, showTracks, showBall, showConf, media.width, media.height, maxGap, activeUrl]);

  const togglePlay = () => {
    const el = videoRef.current;
    if (!el) return;
    if (el.paused) void el.play();
    else el.pause();
  };

  const stepFrames = (delta: number) => {
    const el = videoRef.current;
    if (!el) return;
    el.pause();
    const next = Math.max(0, Math.min(el.duration || duration, el.currentTime + delta / fps));
    el.currentTime = next;
    setCurrentTime(next);
    onTimeChange?.(next);
  };

  const setSpeed = (rate: number) => {
    setPlaybackRate(rate);
    if (videoRef.current) videoRef.current.playbackRate = rate;
  };

  const handleFullscreen = () => {
    if (stageRef.current?.requestFullscreen) void stageRef.current.requestFullscreen();
  };

  return (
    <Card>
      <div className="pl-between" style={{ marginBottom: 12 }}>
        <div className="pl-row">
          <Button
            size="sm"
            variant={streamKind === "original" ? "primary" : "secondary"}
            disabled={!media.has_source_video}
            onClick={() => setStreamKind("original")}
          >
            Original video
          </Button>
          <Button
            size="sm"
            variant={streamKind === "preview" ? "primary" : "secondary"}
            disabled={!media.has_preview}
            onClick={() => setStreamKind("preview")}
          >
            Annotated preview
          </Button>
          <Badge tone="neutral">
            Active: {streamKind === "preview" ? "Annotated preview" : "Original + synced canvas"}
          </Badge>
          {!media.has_preview && (
            <span className="pl-text-muted">
              Annotated preview artifact was not generated (job ran in analysis-only mode)
            </span>
          )}
        </div>

        <div className="pl-row pl-text-sec">
          <label className="pl-row">
            <input
              type="checkbox"
              checked={showTracks}
              disabled={streamKind === "preview" || !overlays}
              onChange={(e) => setShowTracks(e.target.checked)}
            />
            Track overlay
          </label>
          <label className="pl-row">
            <input
              type="checkbox"
              checked={showBall}
              disabled={streamKind === "preview" || !overlays}
              onChange={(e) => setShowBall(e.target.checked)}
            />
            Ball overlay
          </label>
          <label className="pl-row">
            <input
              type="checkbox"
              checked={showConf}
              disabled={streamKind === "preview" || !overlays}
              onChange={(e) => setShowConf(e.target.checked)}
            />
            Confidence
          </label>
        </div>
      </div>

      {!activeUrl ? (
        <div className="pl-banner pl-banner-warn">
          Video artifact is unavailable on the backend for playback. Metrics and reports remain inspectable below.
        </div>
      ) : (
        <div
          tabIndex={0}
          aria-label="Video player controls (Space to play or pause, Left and Right arrows to step frames)"
          onKeyDown={(e) => {
            if (e.target instanceof HTMLInputElement || e.target instanceof HTMLSelectElement || e.target instanceof HTMLButtonElement) {
              return;
            }
            if (e.code === "Space") {
              e.preventDefault();
              togglePlay();
            } else if (e.key === "ArrowLeft") {
              e.preventDefault();
              stepFrames(-1);
            } else if (e.key === "ArrowRight") {
              e.preventDefault();
              stepFrames(1);
            }
          }}
        >
          <div className="pl-video-stage" ref={stageRef}>
            <video
              ref={videoRef}
              src={activeUrl}
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || duration)}
              onTimeUpdate={(e) => {
                const t = e.currentTarget.currentTime;
                setCurrentTime(t);
                onTimeChange?.(t);
              }}
            />
            <canvas ref={canvasRef} aria-label="Sampled tracking overlay canvas" />
          </div>

          <div className="pl-row pl-between" style={{ marginTop: 12 }}>
            <div className="pl-row">
              <Button variant="primary" size="sm" onClick={togglePlay} aria-label={playing ? "Pause" : "Play"}>
                {playing ? <Pause size={15} strokeWidth={1.5} /> : <Play size={15} strokeWidth={1.5} />}
                <span>{playing ? "Pause" : "Play"}</span>
              </Button>
              <Button size="sm" onClick={() => stepFrames(-1)} title="Step back 1 frame">
                <SkipBack size={14} strokeWidth={1.5} />
                <span>-1 frame</span>
              </Button>
              <Button size="sm" onClick={() => stepFrames(1)} title="Step forward 1 frame">
                <span>+1 frame</span>
                <SkipForward size={14} strokeWidth={1.5} />
              </Button>
              <span className="pl-mono" style={{ paddingLeft: 4 }}>
                {formatTime(currentTime)} / {formatTime(duration)}
              </span>
            </div>

            <input
              type="range"
              aria-label="Seek video timestamp"
              min={0}
              max={duration || 1}
              step={0.1}
              value={Math.min(currentTime, duration || 1)}
              onChange={(e) => {
                const next = Number(e.target.value);
                if (videoRef.current) videoRef.current.currentTime = next;
                setCurrentTime(next);
                onTimeChange?.(next);
              }}
              style={{ flex: 1, minWidth: 160, accentColor: "var(--green)" }}
            />

            <div className="pl-row">
              <label className="pl-text-muted" htmlFor="pl-speed">Speed</label>
              <select
                id="pl-speed"
                className="pl-select"
                style={{ height: 32 }}
                value={playbackRate}
                onChange={(e) => setSpeed(Number(e.target.value))}
              >
                {[0.25, 0.5, 1, 1.5, 2].map((r) => (
                  <option key={r} value={r}>{r}x</option>
                ))}
              </select>
              <Button size="sm" iconOnly onClick={handleFullscreen} aria-label="Fullscreen">
                <Maximize2 size={14} strokeWidth={1.5} />
              </Button>
            </div>
          </div>

          {streamKind === "original" && (
            <p className="pl-text-muted" style={{ margin: "8px 0 0" }}>
              Live overlays are smoothly interpolated from detections sampled every {detectEvery === 1 ? "frame" : `${detectEvery} frames`} ({fps.toFixed(0)} FPS). Use Space to play/pause and Arrow keys to step frames.
            </p>
          )}
        </div>
      )}
    </Card>
  );
}
