import { useEffect, useMemo, useRef, useState } from "react";
import { useHeatmap } from "../../hooks/usePitchLine";
import type { HeatmapCell, HeatmapPoint } from "../../types/api";
import { Card } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { Skeleton } from "../ui/Skeleton";
import { useTheme } from "../ui/ThemeProvider";
import { formatTime } from "../VideoReviewPlayer";

interface Props {
  jobId: string;
  onSeek: (timestampSeconds: number) => void;
}

type GridPreset = "coarse" | "medium" | "fine";
type ViewMode = "smooth" | "grid";
type PaletteMode = "thermal" | "greens";

const GRID_BINS: Record<GridPreset, [number, number, string]> = {
  coarse: [12, 7, "Coarse (12×7)"],
  medium: [24, 14, "Medium (24×14)"],
  fine: [40, 23, "Fine (40×23)"],
};

function lerp(a: number, b: number, t: number): number {
  return Math.round(a + (b - a) * t);
}

function sampleColor(t: number, palette: PaletteMode): [number, number, number] {
  const clamped = Math.max(0, Math.min(1, t));
  const stops: Array<[number, [number, number, number]]> =
    palette === "greens"
      ? [
          [0.0, [228, 240, 234]],
          [0.35, [147, 197, 170]],
          [0.7, [23, 107, 77]],
          [1.0, [13, 81, 56]],
        ]
      : [
          [0.0, [23, 107, 77]],
          [0.35, [163, 210, 56]],
          [0.65, [245, 158, 11]],
          [1.0, [185, 28, 28]],
        ];

  for (let i = 0; i < stops.length - 1; i++) {
    const [t0, c0] = stops[i];
    const [t1, c1] = stops[i + 1];
    if (clamped >= t0 && clamped <= t1) {
      const local = (clamped - t0) / Math.max(0.0001, t1 - t0);
      return [lerp(c0[0], c1[0], local), lerp(c0[1], c1[1], local), lerp(c0[2], c1[2], local)];
    }
  }
  return stops[stops.length - 1][1];
}

function gaussianKernel1D(radius: number, sigma: number): Float32Array {
  const size = radius * 2 + 1;
  const kernel = new Float32Array(size);
  let sum = 0;
  for (let i = -radius; i <= radius; i++) {
    const w = Math.exp(-(i * i) / (2 * sigma * sigma));
    kernel[i + radius] = w;
    sum += w;
  }
  for (let i = 0; i < size; i++) kernel[i] /= sum;
  return kernel;
}

function buildSmoothDensityGrid(
  points: HeatmapPoint[],
  width: number,
  height: number,
  gw: number,
  gh: number
): Float32Array {
  const raw = new Float32Array(gw * gh);
  for (const pt of points) {
    const gx = Math.min(gw - 1, Math.max(0, Math.floor((pt.x / width) * gw)));
    const gy = Math.min(gh - 1, Math.max(0, Math.floor((pt.y / height) * gh)));
    raw[gy * gw + gx] += 1;
  }

  const radius = 7;
  const kernel = gaussianKernel1D(radius, 3.0);
  const horiz = new Float32Array(gw * gh);
  for (let y = 0; y < gh; y++) {
    const rowOffset = y * gw;
    for (let x = 0; x < gw; x++) {
      let acc = 0;
      for (let k = -radius; k <= radius; k++) {
        const sx = Math.min(gw - 1, Math.max(0, x + k));
        acc += raw[rowOffset + sx] * kernel[k + radius];
      }
      horiz[rowOffset + x] = acc;
    }
  }

  const blurred = new Float32Array(gw * gh);
  let maxVal = 0;
  for (let y = 0; y < gh; y++) {
    for (let x = 0; x < gw; x++) {
      let acc = 0;
      for (let k = -radius; k <= radius; k++) {
        const sy = Math.min(gh - 1, Math.max(0, y + k));
        acc += horiz[sy * gw + x] * kernel[k + radius];
      }
      blurred[y * gw + x] = acc;
      if (acc > maxVal) maxVal = acc;
    }
  }

  if (maxVal > 0) {
    for (let i = 0; i < blurred.length; i++) {
      blurred[i] /= maxVal;
    }
  }
  return blurred;
}

export function HeatmapTab({ jobId, onSeek }: Props) {
  const { resolvedTheme } = useTheme();
  const [subject, setSubject] = useState<"players" | "ball">("players");
  const [trackId, setTrackId] = useState<number | null>(null);
  const [gridPreset, setGridPreset] = useState<GridPreset>("medium");
  const [viewMode, setViewMode] = useState<ViewMode>("smooth");
  const [palette, setPalette] = useState<PaletteMode>("thermal");
  const [showPath, setShowPath] = useState<boolean>(false);
  const [hoverInfo, setHoverInfo] = useState<{
    x: number;
    y: number;
    count: number;
    sharePercent: number;
    nearestTime: number | null;
  } | null>(null);

  const [binsX, binsY] = GRID_BINS[gridPreset];
  const heatmapQuery = useHeatmap(jobId, { subject, binsX, binsY, trackId }, true);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const densityCanvasRef = useRef<HTMLCanvasElement | null>(null);

  const data = heatmapQuery.data;
  const canShowPath = subject === "ball" || trackId !== null;

  const cellMap = useMemo(() => {
    const map = new Map<string, HeatmapCell>();
    if (!data || data.width <= 0 || data.height <= 0) return map;
    const cellW = data.width / data.bins_x;
    const cellH = data.height / data.bins_y;
    for (const c of data.cells) {
      const bx = Math.min(data.bins_x - 1, Math.max(0, Math.floor((c.x0 + 0.5) / cellW)));
      const by = Math.min(data.bins_y - 1, Math.max(0, Math.floor((c.y0 + 0.5) / cellH)));
      map.set(`${bx}:${by}`, c);
    }
    return map;
  }, [data]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !data || data.total_positions === 0) return;

    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const displayWidth = 920;
    const aspect = data.height > 0 && data.width > 0 ? data.height / data.width : 9 / 16;
    const displayHeight = Math.round(displayWidth * aspect);

    canvas.width = Math.round(displayWidth * dpr);
    canvas.height = Math.round(displayHeight * dpr);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.save();
    ctx.scale(dpr, dpr);

    // Tactics-room field backdrop (theme-aware daylight or floodlit slate)
    const isDark = resolvedTheme === "dark";
    ctx.fillStyle = isDark ? "#111A15" : palette === "greens" ? "#F7FAF8" : "#F5F7F5";
    ctx.fillRect(0, 0, displayWidth, displayHeight);

    const pad = 12;
    const fw = displayWidth - pad * 2;
    const fh = displayHeight - pad * 2;
    ctx.strokeStyle = isDark ? "rgba(220, 238, 226, 0.14)" : "#D9E2DC";
    ctx.lineWidth = 1;
    ctx.strokeRect(pad, pad, fw, fh);
    ctx.beginPath();
    ctx.moveTo(displayWidth / 2, pad);
    ctx.lineTo(displayWidth / 2, displayHeight - pad);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(displayWidth / 2, displayHeight / 2, Math.min(fw, fh) * 0.14, 0, Math.PI * 2);
    ctx.stroke();

    if (viewMode === "smooth") {
      const gw = 160;
      const gh = Math.max(64, Math.round(gw * aspect));
      const density = buildSmoothDensityGrid(data.points, data.width, data.height, gw, gh);

      if (!densityCanvasRef.current) {
        densityCanvasRef.current = document.createElement("canvas");
      }
      const offscreen = densityCanvasRef.current;
      offscreen.width = gw;
      offscreen.height = gh;
      const octx = offscreen.getContext("2d");
      if (octx) {
        const img = octx.createImageData(gw, gh);
        for (let i = 0; i < density.length; i++) {
          const val = density[i];
          const pxIdx = i * 4;
          if (val < 0.03) {
            img.data[pxIdx + 3] = 0;
            continue;
          }
          const boosted = Math.pow(val, 0.72);
          const [r, g, b] = sampleColor(boosted, palette);
          img.data[pxIdx] = r;
          img.data[pxIdx + 1] = g;
          img.data[pxIdx + 2] = b;
          img.data[pxIdx + 3] = Math.round(Math.min(0.84, boosted * 0.92) * 255);
        }
        octx.putImageData(img, 0, 0);
        ctx.imageSmoothingEnabled = true;
        ctx.drawImage(offscreen, 0, 0, displayWidth, displayHeight);
      }
    } else {
      const scaleX = displayWidth / data.width;
      const scaleY = displayHeight / data.height;
      const maxC = Math.max(1, data.max_count);
      for (const cell of data.cells) {
        const ratio = cell.count / maxC;
        const [r, g, b] = sampleColor(Math.pow(ratio, 0.78), palette);
        const x = cell.x0 * scaleX;
        const y = cell.y0 * scaleY;
        const w = (cell.x1 - cell.x0) * scaleX;
        const h = (cell.y1 - cell.y0) * scaleY;
        ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${0.28 + 0.62 * ratio})`;
        ctx.fillRect(x, y, w, h);
        ctx.strokeStyle = isDark ? "#141D18" : "#F5F7F5";
        ctx.lineWidth = 0.75;
        ctx.strokeRect(x, y, w, h);
      }
    }

    if (showPath && canShowPath && data.points.length > 1) {
      const scaleX = displayWidth / data.width;
      const scaleY = displayHeight / data.height;
      ctx.beginPath();
      data.points.forEach((pt, idx) => {
        const px = pt.x * scaleX;
        const py = pt.y * scaleY;
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.strokeStyle = isDark ? "rgba(236, 242, 238, 0.78)" : "rgba(23, 35, 30, 0.72)";
      ctx.lineWidth = 1.6;
      ctx.stroke();

      const first = data.points[0];
      const last = data.points[data.points.length - 1];
      ctx.fillStyle = "#176B4D";
      ctx.beginPath();
      ctx.arc(first.x * scaleX, first.y * scaleY, 4.5, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = "#B54747";
      ctx.beginPath();
      ctx.arc(last.x * scaleX, last.y * scaleY, 4.5, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.restore();
  }, [canShowPath, data, palette, resolvedTheme, showPath, viewMode]);

  const handlePointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas || !data || data.width <= 0 || data.height <= 0) return;
    const rect = canvas.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    const px = nx * data.width;
    const py = ny * data.height;
    const cellW = data.width / data.bins_x;
    const cellH = data.height / data.bins_y;
    const bx = Math.min(data.bins_x - 1, Math.max(0, Math.floor(px / cellW)));
    const by = Math.min(data.bins_y - 1, Math.max(0, Math.floor(py / cellH)));
    const cell = cellMap.get(`${bx}:${by}`);
    const count = cell?.count ?? 0;

    let nearestTime: number | null = null;
    if (cell) {
      const hit = data.points.find(
        (pt) => pt.x >= cell.x0 && pt.x <= cell.x1 && pt.y >= cell.y0 && pt.y <= cell.y1
      );
      nearestTime = hit ? hit.timestamp_seconds : null;
    }

    setHoverInfo({
      x: Math.round(px),
      y: Math.round(py),
      count,
      sharePercent: data.total_positions > 0 ? (count / data.total_positions) * 100 : 0,
      nearestTime,
    });
  };

  const handleCanvasClick = () => {
    if (hoverInfo?.nearestTime != null) {
      onSeek(hoverInfo.nearestTime);
    }
  };

  return (
    <div className="pl-stack">
      <Card>
        <div className="pl-between" style={{ marginBottom: 14 }}>
          <div>
            <h3 className="pl-h3">Spatial detection heatmap</h3>
            <p className="pl-text-muted" style={{ margin: "4px 0 0" }}>
              2D frame density over {data ? `${data.width}×${data.height} px` : "video frame"}
            </p>
          </div>
          {data && (
            <div className="pl-mono pl-text-sec" style={{ fontSize: "0.82rem" }}>
              {data.total_positions} detections · peak bin {data.max_count}
            </div>
          )}
        </div>

        <div
          className="pl-row"
          style={{ flexWrap: "wrap", gap: 12, marginBottom: 14, alignItems: "flex-end" }}
        >
          <div className="pl-field" style={{ minWidth: 145 }}>
            <label htmlFor="hm-subject">Subject</label>
            <select
              id="hm-subject"
              className="pl-select"
              value={subject}
              onChange={(e) => {
                const next = e.target.value as "players" | "ball";
                setSubject(next);
                if (next === "ball") setTrackId(null);
              }}
            >
              <option value="players">Players (visual tracks)</option>
              <option value="ball">Ball detections</option>
            </select>
          </div>

          {subject === "players" && (
            <div className="pl-field" style={{ minWidth: 220 }}>
              <label htmlFor="hm-track">Track filter</label>
              <select
                id="hm-track"
                className="pl-select"
                value={trackId === null ? "all" : String(trackId)}
                onChange={(e) => setTrackId(e.target.value === "all" ? null : Number(e.target.value))}
              >
                <option value="all">All visual tracks</option>
                {(data?.available_tracks ?? []).map((t) => (
                  <option key={t.track_id} value={t.track_id}>
                    Track #{t.track_id} ({t.movement_pixels.toFixed(0)} px · {t.visible_samples} samples)
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="pl-field" style={{ minWidth: 160 }}>
            <label htmlFor="hm-grid">Grid resolution</label>
            <select
              id="hm-grid"
              className="pl-select"
              value={gridPreset}
              onChange={(e) => setGridPreset(e.target.value as GridPreset)}
            >
              {Object.entries(GRID_BINS).map(([k, [, , label]]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
          </div>

          <div className="pl-field" style={{ minWidth: 160 }}>
            <label htmlFor="hm-style">Style</label>
            <select
              id="hm-style"
              className="pl-select"
              value={viewMode}
              onChange={(e) => setViewMode(e.target.value as ViewMode)}
            >
              <option value="smooth">Smooth football heatmap</option>
              <option value="grid">Original grid cells</option>
            </select>
          </div>

          <div className="pl-field" style={{ minWidth: 150 }}>
            <label htmlFor="hm-palette">Color scale</label>
            <select
              id="hm-palette"
              className="pl-select"
              value={palette}
              onChange={(e) => setPalette(e.target.value as PaletteMode)}
            >
              <option value="thermal">Thermal heat</option>
              <option value="greens">Pitch green (original)</option>
            </select>
          </div>

          {canShowPath && (
            <label className="pl-row" style={{ gap: 6, fontSize: "0.85rem", paddingBottom: 8, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={showPath}
                onChange={(e) => setShowPath(e.target.checked)}
              />
              <span>Overlay path</span>
            </label>
          )}
        </div>

        {heatmapQuery.isLoading && <Skeleton height={340} />}

        {heatmapQuery.isError && (
          <EmptyState
            tone="err"
            title="Could not load heatmap"
            description={heatmapQuery.error.message}
          />
        )}

        {data && data.total_positions === 0 && (
          <EmptyState
            title={`No ${subject} detections available`}
            description={
              subject === "ball"
                ? "No ball detections survived filtering for this run. Try Balanced or Detailed profile (960px)."
                : "No player visual tracks were detected in the sampled frames."
            }
          />
        )}

        {data && data.total_positions > 0 && (
          <div className="pl-stack" style={{ gap: 10 }}>
            <div
              style={{
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-md)",
                overflow: "hidden",
                background: "var(--surface-raised)",
              }}
            >
              <canvas
                ref={canvasRef}
                onPointerMove={handlePointerMove}
                onPointerLeave={() => setHoverInfo(null)}
                onClick={handleCanvasClick}
                aria-label="2D spatial detection heatmap"
                style={{
                  display: "block",
                  width: "100%",
                  height: "auto",
                  cursor: hoverInfo?.nearestTime != null ? "pointer" : "crosshair",
                }}
              />
            </div>

            <div className="pl-between" style={{ flexWrap: "wrap", gap: 10, fontSize: "0.82rem" }}>
              <div className="pl-mono pl-text-sec">
                {hoverInfo ? (
                  <>
                    Position ({hoverInfo.x}, {hoverInfo.y}) px · Cell detections: {hoverInfo.count} (
                    {hoverInfo.sharePercent.toFixed(1)}%)
                    {hoverInfo.nearestTime != null
                      ? ` · Click to jump to ${formatTime(hoverInfo.nearestTime)}`
                      : ""}
                  </>
                ) : (
                  "Hover the heatmap to inspect cell detection counts; click an active cell to seek the video."
                )}
              </div>

              <div className="pl-row" style={{ gap: 8 }}>
                <span className="pl-text-muted">Low (1)</span>
                <div
                  style={{
                    width: 110,
                    height: 10,
                    borderRadius: 999,
                    border: "1px solid var(--border)",
                    background:
                      palette === "greens"
                        ? "linear-gradient(90deg, #E4F0EA 0%, #93C5AA 35%, #176B4D 70%, #0D5138 100%)"
                        : "linear-gradient(90deg, #176B4D 0%, #A3D238 35%, #F59E0B 65%, #B91C1C 100%)",
                  }}
                />
                <span className="pl-text-muted">High ({data.max_count})</span>
              </div>
            </div>

            <div className="pl-banner">
              <strong>Coordinate scope:</strong> {data.limitation}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
