import { describe, expect, it } from "vitest";
import { interpolateOverlay } from "../components/VideoReviewPlayer";

const box = (track_id: number, x: number) => ({ track_id, x, y: 100, w: 20, h: 40, conf: 0.9 });
const frames = [
  { frame: 0, timestamp_seconds: 0, players: [box(1, 0), box(2, 500)], ball: [] },
  { frame: 5, timestamp_seconds: 1 / 6, players: [box(1, 60), box(3, 900)], ball: [] },
];

describe("interpolateOverlay", () => {
  it("moves boxes smoothly between sampled frames", () => {
    const mid = interpolateOverlay(frames, 1 / 12, 0.5)!;
    expect(mid.players.find((p) => p.track_id === 1)!.x).toBeCloseTo(30);
  });

  it("hands over ending and starting tracks at the halfway point", () => {
    const early = interpolateOverlay(frames, 0.04, 0.5)!.players.map((p) => p.track_id).sort();
    const late = interpolateOverlay(frames, 0.13, 0.5)!.players.map((p) => p.track_id).sort();
    expect(early).toEqual([1, 2]);
    expect(late).toEqual([1, 3]);
  });

  it("shows nothing far outside the sampled range", () => {
    expect(interpolateOverlay(frames, 5, 0.5)).toBeNull();
  });
});
