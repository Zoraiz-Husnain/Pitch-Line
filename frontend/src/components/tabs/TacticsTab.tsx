import { useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";
import { useTactics } from "../../hooks/usePitchLine";
import type { RadarFrame, TacticsResponse } from "../../types/api";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { Skeleton } from "../ui/Skeleton";
import { formatTime } from "../VideoReviewPlayer";

interface Props {
  jobId: string;
  videoTime: number;
  onSeek: (timestampSeconds: number) => void;
}

type RGB = [number, number, number];

const PITCH_L = 105;
const PITCH_W = 68;
const SCALE = 8; // canvas px per metre
const MARGIN = 4; // metres around the pitch
const FALLBACK_COLORS: [RGB, RGB] = [
  [56, 132, 214],
  [214, 64, 69],
];
const OTHER_COLOR: RGB = [240, 200, 40];
const CONTROL_CELL = 1.5; // metres, client-side Voronoi resolution

const rgb = (c: RGB, a = 1) => `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${a})`;

const PITCH_RGB: RGB = [47, 122, 77];
const colorDist = (a: RGB, b: RGB) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/** Team colours from shirt clustering, swapped for a fallback when a kit would vanish on the
 *  green pitch (e.g. dark-green shirts) or the two kits look alike. */
function useTeamColors(data: TacticsResponse | undefined): [RGB, RGB] {
  return useMemo(() => {
    const teams = data?.teams.teams ?? [];
    if (teams.length < 2) return FALLBACK_COLORS;
    let a = teams[0].color as RGB;
    let b = teams[1].color as RGB;
    if (colorDist(a, PITCH_RGB) < 100) a = FALLBACK_COLORS[0];
    if (colorDist(b, PITCH_RGB) < 100) b = colorDist(a, FALLBACK_COLORS[1]) < 60 ? FALLBACK_COLORS[0] : FALLBACK_COLORS[1];
    return colorDist(a, b) < 60 ? FALLBACK_COLORS : [a, b];
  }, [data]);
}

function toCanvas(x: number, y: number): [number, number] {
  return [(x + MARGIN) * SCALE, (y + MARGIN) * SCALE];
}

function drawPitch(ctx: CanvasRenderingContext2D) {
  const w = (PITCH_L + 2 * MARGIN) * SCALE;
  const h = (PITCH_W + 2 * MARGIN) * SCALE;
  ctx.fillStyle = "#2F7A4D";
  ctx.fillRect(0, 0, w, h);
  for (let i = 0; i < 10; i++) {
    if (i % 2) continue;
    const [sx] = toCanvas((PITCH_L / 10) * i, 0);
    ctx.fillStyle = "rgba(255,255,255,0.035)";
    ctx.fillRect(sx, MARGIN * SCALE, (PITCH_L / 10) * SCALE, PITCH_W * SCALE);
  }
}

function drawLines(ctx: CanvasRenderingContext2D) {
  ctx.strokeStyle = "rgba(255,255,255,0.85)";
  ctx.lineWidth = 2;
  const rect = (x: number, y: number, w: number, h: number) => {
    const [cx, cy] = toCanvas(x, y);
    ctx.strokeRect(cx, cy, w * SCALE, h * SCALE);
  };
  rect(0, 0, PITCH_L, PITCH_W);
  const [hx0, hy0] = toCanvas(PITCH_L / 2, 0);
  const [, hy1] = toCanvas(PITCH_L / 2, PITCH_W);
  ctx.beginPath();
  ctx.moveTo(hx0, hy0);
  ctx.lineTo(hx0, hy1);
  ctx.stroke();
  const [ccx, ccy] = toCanvas(PITCH_L / 2, PITCH_W / 2);
  ctx.beginPath();
  ctx.arc(ccx, ccy, 9.15 * SCALE, 0, Math.PI * 2);
  ctx.stroke();
  const boxW = 40.32;
  const sixW = 18.32;
  rect(0, (PITCH_W - boxW) / 2, 16.5, boxW);
  rect(PITCH_L - 16.5, (PITCH_W - boxW) / 2, 16.5, boxW);
  rect(0, (PITCH_W - sixW) / 2, 5.5, sixW);
  rect(PITCH_L - 5.5, (PITCH_W - sixW) / 2, 5.5, sixW);
  ctx.fillStyle = "rgba(255,255,255,0.85)";
  for (const [px, py] of [toCanvas(11, PITCH_W / 2), toCanvas(PITCH_L - 11, PITCH_W / 2), [ccx, ccy]]) {
    ctx.beginPath();
    ctx.arc(px, py, 2.5, 0, Math.PI * 2);
    ctx.fill();
  }
}

function drawVoronoi(ctx: CanvasRenderingContext2D, frame: RadarFrame, colors: [RGB, RGB]) {
  const pts = frame.players.filter((p) => p.team === 0 || p.team === 1);
  if (!pts.some((p) => p.team === 0) || !pts.some((p) => p.team === 1)) return;
  for (let gx = 0; gx < PITCH_L; gx += CONTROL_CELL) {
    for (let gy = 0; gy < PITCH_W; gy += CONTROL_CELL) {
      const cx = gx + CONTROL_CELL / 2;
      const cy = gy + CONTROL_CELL / 2;
      let best = Infinity;
      let team = 0;
      for (const p of pts) {
        const d = (p.x - cx) ** 2 + (p.y - cy) ** 2;
        if (d < best) {
          best = d;
          team = p.team as number;
        }
      }
      const [sx, sy] = toCanvas(gx, gy);
      ctx.fillStyle = rgb(colors[team], 0.38);
      ctx.fillRect(sx, sy, CONTROL_CELL * SCALE + 0.5, CONTROL_CELL * SCALE + 0.5);
    }
  }
}

function drawAverageControl(ctx: CanvasRenderingContext2D, share: number[][], colors: [RGB, RGB]) {
  const rows = share.length;
  const cols = share[0]?.length ?? 0;
  if (!rows || !cols) return;
  const cw = PITCH_L / cols;
  const ch = PITCH_W / rows;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const a = share[r][c];
      const team = a >= 0.5 ? 0 : 1;
      const strength = Math.abs(a - 0.5) * 2; // 0 = contested, 1 = always one team
      const [sx, sy] = toCanvas(c * cw, r * ch);
      ctx.fillStyle = rgb(colors[team], 0.12 + 0.5 * strength);
      ctx.fillRect(sx, sy, cw * SCALE + 0.5, ch * SCALE + 0.5);
    }
  }
}

function drawPlayers(ctx: CanvasRenderingContext2D, frame: RadarFrame, colors: [RGB, RGB]) {
  ctx.font = "bold 11px IBM Plex Sans, system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const p of frame.players) {
    const [cx, cy] = toCanvas(p.x, p.y);
    const color = p.team === 0 || p.team === 1 ? colors[p.team] : OTHER_COLOR;
    ctx.beginPath();
    ctx.arc(cx, cy, 9, 0, Math.PI * 2);
    ctx.fillStyle = rgb(color);
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = "#10201A";
    ctx.stroke();
    const lum = 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2];
    ctx.fillStyle = lum > 140 ? "#10201A" : "#FFFFFF";
    ctx.fillText(String(p.track_id), cx, cy + 0.5);
  }
  if (frame.ball) {
    const [bx, by] = toCanvas(frame.ball.x, frame.ball.y);
    ctx.beginPath();
    ctx.arc(bx, by, 5, 0, Math.PI * 2);
    ctx.fillStyle = "#FFFFFF";
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = "#B7791F";
    ctx.stroke();
  }
}

function nearestFrameIndex(frames: RadarFrame[], t: number): number {
  let lo = 0;
  let hi = frames.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (frames[mid].timestamp_seconds < t) lo = mid + 1;
    else hi = mid;
  }
  if (lo > 0 && Math.abs(frames[lo - 1].timestamp_seconds - t) < Math.abs(frames[lo].timestamp_seconds - t)) lo -= 1;
  return lo;
}

function SplitBar({ percent, colors, labels }: { percent: [number, number]; colors: [RGB, RGB]; labels: string[] }) {
  return (
    <div>
      <div
        style={{ display: "flex", height: 12, borderRadius: 999, overflow: "hidden", border: "1px solid var(--border)" }}
        role="img"
        aria-label={`${labels[0]} ${percent[0]}%, ${labels[1]} ${percent[1]}%`}
      >
        <div style={{ width: `${percent[0]}%`, background: rgb(colors[0]) }} />
        <div style={{ width: `${percent[1]}%`, background: rgb(colors[1]) }} />
      </div>
      <div className="pl-between pl-mono pl-text-muted" style={{ fontSize: "0.8rem", marginTop: 4 }}>
        <span>
          {labels[0]} {percent[0].toFixed(1)}%
        </span>
        <span>
          {percent[1].toFixed(1)}% {labels[1]}
        </span>
      </div>
    </div>
  );
}

function TeamHeatmap({ grid, max, color, label }: { grid: number[][]; max: number; color: RGB; label: string }) {
  const ref = useRef<HTMLCanvasElement | null>(null);
  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    canvas.width = (PITCH_L + 2 * MARGIN) * SCALE;
    canvas.height = (PITCH_W + 2 * MARGIN) * SCALE;
    drawPitch(ctx);
    const rows = grid.length;
    const cols = grid[0]?.length ?? 0;
    const teamMax = Math.max(1, ...grid.flat());
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const v = grid[r][c];
        if (!v) continue;
        const [sx, sy] = toCanvas((c * PITCH_L) / cols, (r * PITCH_W) / rows);
        ctx.fillStyle = rgb(color, 0.15 + 0.75 * (v / teamMax));
        ctx.fillRect(sx, sy, (PITCH_L / cols) * SCALE + 0.5, (PITCH_W / rows) * SCALE + 0.5);
      }
    }
    drawLines(ctx);
  }, [grid, max, color]);
  return (
    <Card compact>
      <div className="pl-between" style={{ marginBottom: 8 }}>
        <span className="pl-h3">{label} heatmap</span>
        <span style={{ width: 14, height: 14, borderRadius: 999, background: rgb(color), border: "1px solid var(--border)" }} />
      </div>
      <canvas ref={ref} aria-label={`${label} positional heatmap on the pitch`} style={{ width: "100%", height: "auto", display: "block", borderRadius: 6 }} />
    </Card>
  );
}

export function TacticsTab({ jobId, videoTime, onSeek }: Props) {
  const query = useTactics(jobId, true);
  const data = query.data;
  const colors = useTeamColors(data);
  const labels = (data?.teams.teams ?? []).map((t) => t.label);
  const teamLabels = labels.length === 2 ? labels : ["Team A", "Team B"];

  const [followVideo, setFollowVideo] = useState(true);
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [controlView, setControlView] = useState<"live" | "average" | "off">("live");
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const frames = data?.radar_frames ?? [];
  let activeIndex = followVideo && frames.length ? nearestFrameIndex(frames, videoTime) : Math.min(index, Math.max(0, frames.length - 1));
  // Tracks need a few frames to be confirmed; skip empty opening frames instead of showing a blank radar.
  if (followVideo && frames[activeIndex]?.players.length === 0) {
    const next = frames.findIndex((f, i) => i > activeIndex && f.players.length > 0);
    if (next !== -1 && frames[next].timestamp_seconds - videoTime < 2) activeIndex = next;
  }
  const frame = frames[activeIndex];

  useEffect(() => {
    if (!playing || frames.length === 0) return;
    const id = window.setInterval(() => setIndex((i) => (i + 1) % frames.length), 200);
    return () => window.clearInterval(id);
  }, [playing, frames.length]);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx || !data) return;
    canvas.width = (PITCH_L + 2 * MARGIN) * SCALE;
    canvas.height = (PITCH_W + 2 * MARGIN) * SCALE;
    drawPitch(ctx);
    if (controlView === "average" && data.pitch_control.available) drawAverageControl(ctx, data.pitch_control.team_a_share, colors);
    if (controlView === "live" && frame) drawVoronoi(ctx, frame, colors);
    drawLines(ctx);
    if (frame) drawPlayers(ctx, frame, colors);
  }, [data, frame, colors, controlView]);

  if (query.isLoading) return <Skeleton height={420} />;
  if (query.isError) return <EmptyState tone="err" title="Could not load tactical analysis" description={query.error.message} />;
  if (!data) return null;

  const physicalTeams = data.physical.teams;
  const players = data.physical.players.filter((p) => p.tracked_seconds >= 1);
  const modeTone = data.mapping.mode === "homography" ? "success" : data.mapping.mode === "approximate" ? "warn" : "err";

  return (
    <div className="pl-stack">
      <div className="pl-banner">
        <Badge tone={modeTone}>{data.mapping.mode === "homography" ? "Calibrated" : data.mapping.mode === "approximate" ? "Approximate" : "Unavailable"}</Badge>{" "}
        {data.mapping.note}
        {data.mapping.camera_compensated && data.mapping.camera_segments > 1
          ? ` The camera cut ${data.mapping.camera_segments - 1} time(s); movement is not measured across cuts.`
          : ""}
      </div>
      {data.warnings.map((w) => (
        <div key={w} className="pl-banner pl-banner-warn">
          {w}
        </div>
      ))}

      <div className="pl-grid pl-grid-4">
        <Card compact>
          <div className="pl-text-muted">Ball possession</div>
          {data.possession.available ? (
            <>
              <div className="pl-stat-figure">{data.possession.percent[0].toFixed(0)}% – {data.possession.percent[1].toFixed(0)}%</div>
              <SplitBar percent={data.possession.percent} colors={colors} labels={teamLabels} />
            </>
          ) : (
            <div className="pl-text-muted">{data.possession.reason}</div>
          )}
        </Card>
        <Card compact>
          <div className="pl-text-muted">Pitch control (Voronoi)</div>
          {data.pitch_control.available ? (
            <>
              <div className="pl-stat-figure">{data.pitch_control.percent[0].toFixed(0)}% – {data.pitch_control.percent[1].toFixed(0)}%</div>
              <SplitBar percent={data.pitch_control.percent} colors={colors} labels={teamLabels} />
            </>
          ) : (
            <div className="pl-text-muted">{data.pitch_control.reason}</div>
          )}
        </Card>
        <Card compact>
          <div className="pl-text-muted">Distance covered</div>
          <div className="pl-stat-figure">
            {physicalTeams[0]?.distance_m.toFixed(0) ?? 0} / {physicalTeams[1]?.distance_m.toFixed(0) ?? 0} m
          </div>
          <div className="pl-text-muted">
            {teamLabels[0]} / {teamLabels[1]} (tracked players only)
          </div>
        </Card>
        <Card compact>
          <div className="pl-text-muted">Top speed</div>
          <div className="pl-stat-figure">
            {Math.max(physicalTeams[0]?.top_speed_kmh ?? 0, physicalTeams[1]?.top_speed_kmh ?? 0).toFixed(1)} km/h
          </div>
          <div className="pl-text-muted pl-mono">
            {teamLabels[0]} {physicalTeams[0]?.top_speed_kmh.toFixed(1) ?? "–"} · {teamLabels[1]} {physicalTeams[1]?.top_speed_kmh.toFixed(1) ?? "–"}
          </div>
        </Card>
      </div>

      <Card>
        <div className="pl-between" style={{ flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
          <div className="pl-row" style={{ gap: 12 }}>
            <span className="pl-h3">Tactical radar</span>
            {data.teams.teams.map((t) => (
              <span key={t.team} className="pl-row" style={{ gap: 6, fontSize: "0.85rem" }}>
                <span style={{ width: 12, height: 12, borderRadius: 999, background: rgb(colors[t.team]), border: "1px solid var(--border)" }} />
                {t.label} ({t.track_count})
              </span>
            ))}
            {(data.teams.other_track_count ?? 0) > 0 && (
              <span className="pl-row" style={{ gap: 6, fontSize: "0.85rem" }}>
                <span style={{ width: 12, height: 12, borderRadius: 999, background: rgb(OTHER_COLOR), border: "1px solid var(--border)" }} />
                Other / referee ({data.teams.other_track_count})
              </span>
            )}
          </div>
          <div className="pl-row" style={{ gap: 10 }}>
            <label className="pl-text-sec">
              Pitch control{" "}
              <select className="pl-select" style={{ height: 32 }} value={controlView} onChange={(e) => setControlView(e.target.value as typeof controlView)}>
                <option value="live">This moment (Voronoi)</option>
                <option value="average">Average over match</option>
                <option value="off">Hidden</option>
              </select>
            </label>
            <label className="pl-row" style={{ gap: 6, fontSize: "0.85rem", cursor: "pointer" }}>
              <input type="checkbox" checked={followVideo} onChange={(e) => { setFollowVideo(e.target.checked); setPlaying(false); setIndex(activeIndex); }} />
              Follow video
            </label>
          </div>
        </div>

        {frames.length === 0 ? (
          <EmptyState title="No radar positions" description="Pitch mapping needs player detections to place players on the pitch." />
        ) : (
          <>
            <canvas ref={canvasRef} aria-label="Bird's-eye tactical radar of player positions" style={{ width: "100%", height: "auto", display: "block", borderRadius: 8 }} />
            <div className="pl-row" style={{ gap: 10, marginTop: 10 }}>
              <Button
                size="sm"
                variant="secondary"
                disabled={followVideo}
                title={followVideo ? "Uncheck 'Follow video' to control the radar manually" : undefined}
                onClick={() => setPlaying((p) => !p)}
                aria-label={playing ? "Pause radar" : "Play radar"}
              >
                {playing ? <Pause size={14} /> : <Play size={14} />}
              </Button>
              <input
                type="range"
                min={0}
                max={Math.max(0, frames.length - 1)}
                value={activeIndex}
                disabled={followVideo}
                title={followVideo ? "Uncheck 'Follow video' to scrub the radar manually" : undefined}
                onChange={(e) => { setPlaying(false); setIndex(Number(e.target.value)); }}
                style={{ flex: 1 }}
                aria-label="Radar frame"
              />
              <span className="pl-mono pl-text-muted">{frame ? formatTime(frame.timestamp_seconds) : "–"}</span>
              <Button size="sm" variant="ghost" disabled={!frame} onClick={() => frame && onSeek(frame.timestamp_seconds)}>
                Show in video
              </Button>
            </div>
            {followVideo && (
              <p className="pl-text-muted" style={{ margin: "6px 0 0", fontSize: "0.8rem" }}>
                Synced to the video player above — uncheck &ldquo;Follow video&rdquo; to scrub the radar independently.
              </p>
            )}
          </>
        )}
      </Card>

      {data.teams.available && (
        <div className="pl-grid pl-grid-2">
          <TeamHeatmap grid={data.heatmaps.teams[0]} max={data.heatmaps.max_count} color={colors[0]} label={teamLabels[0]} />
          <TeamHeatmap grid={data.heatmaps.teams[1]} max={data.heatmaps.max_count} color={colors[1]} label={teamLabels[1]} />
        </div>
      )}

      <Card compact className="pl-table-wrap">
        <div className="pl-h3" style={{ marginBottom: 8 }}>Speed &amp; distance by visual track</div>
        {players.length === 0 ? (
          <p className="pl-text-muted">No track was followed long enough (1 s+) to measure speed.</p>
        ) : (
          <table className="pl-table">
            <thead>
              <tr>
                <th>Visual track</th>
                <th>Team</th>
                <th className="num">Distance</th>
                <th className="num">Top speed</th>
                <th className="num">Avg speed</th>
                <th className="num">Tracked</th>
              </tr>
            </thead>
            <tbody>
              {players.map((p) => (
                <tr key={p.track_id}>
                  <td className="pl-mono">#{p.track_id}</td>
                  <td>
                    <span className="pl-row" style={{ gap: 6 }}>
                      <span
                        style={{
                          width: 10,
                          height: 10,
                          borderRadius: 999,
                          background: rgb(p.team === 0 || p.team === 1 ? colors[p.team] : OTHER_COLOR),
                          border: "1px solid var(--border)",
                        }}
                      />
                      {p.team === 0 || p.team === 1 ? teamLabels[p.team] : "Other"}
                    </span>
                  </td>
                  <td className="num">{p.distance_m.toFixed(1)} m</td>
                  <td className="num">{p.top_speed_kmh.toFixed(1)} km/h</td>
                  <td className="num">{p.avg_speed_kmh.toFixed(1)} km/h</td>
                  <td className="num">{p.tracked_seconds.toFixed(1)} s</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
