import { useEffect, useRef } from "react";
import { useTheme } from "./ThemeProvider";

interface GrassBlade {
  nx: number;
  ny: number;
  height: number;
  lean: number;
  bendX: number;
  bendY: number;
  shade: number;
}

const INTENSITY_OPACITY = {
  subtle: { light: 0.36, dark: 0.44 },
  balanced: { light: 0.68, dark: 0.76 },
  vivid: { light: 0.94, dark: 0.96 },
} as const;

export function TurfBackground() {
  const { prefs, resolvedTheme } = useTheme();
  const stageRef = useRef<HTMLDivElement | null>(null);
  const stripesRef = useRef<HTMLDivElement | null>(null);
  const linesRef = useRef<SVGSVGElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const isMinimal = prefs.turfStyle === "minimal";

  useEffect(() => {
    if (isMinimal || typeof window === "undefined") return;

    const reducedMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const activeMotion = reducedMotion ? "static" : prefs.turfMotion;

    const canvas = canvasRef.current;
    const ctx = canvas ? canvas.getContext("2d") : null;

    let width = window.innerWidth || 1280;
    let height = window.innerHeight || 800;
    const dpr = Math.min(1.5, window.devicePixelRatio || 1);

    const blades: GrassBlade[] = [];
    const cols = 34;
    const rows = 20;
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        // Deterministic pseudo-random jitter so layout never flickers
        const seed = (r * 37 + c * 17) % 97;
        const jx = ((seed % 11) - 5) / (cols * 14);
        const jy = (((seed * 3) % 11) - 5) / (rows * 14);
        blades.push({
          nx: Math.min(0.99, Math.max(0.01, (c + 0.5) / cols + jx)),
          ny: Math.min(0.99, Math.max(0.01, (r + 0.5) / rows + jy)),
          height: 12 + (seed % 9),
          lean: ((seed % 9) - 4) * 0.85,
          bendX: 0,
          bendY: 0,
          shade: (seed % 5) / 5,
        });
      }
    }

    const resize = () => {
      width = window.innerWidth || 1280;
      height = window.innerHeight || 800;
      if (canvas && ctx) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }
    };
    resize();

    let targetNormX = 0;
    let targetNormY = 0;
    let curNormX = 0;
    let curNormY = 0;
    let pointerX = width * 0.5;
    let pointerY = height * 0.45;
    let smoothPointerX = pointerX;
    let smoothPointerY = pointerY;
    let velX = 0;
    let velY = 0;
    let pointerEnergy = 0;
    let rafId: number | null = null;

    const renderCanvasFrame = () => {
      if (!canvas || !ctx) return;
      ctx.save();
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      if (activeMotion === "interactive" && pointerEnergy > 0.01) {
        const radius = Math.min(width, height) * 0.34;
        const grad = ctx.createRadialGradient(
          smoothPointerX,
          smoothPointerY,
          8,
          smoothPointerX,
          smoothPointerY,
          radius
        );
        if (resolvedTheme === "dark") {
          grad.addColorStop(0, `rgba(92, 184, 132, ${(0.15 * pointerEnergy).toFixed(3)})`);
          grad.addColorStop(1, "rgba(18, 46, 31, 0)");
        } else {
          grad.addColorStop(0, `rgba(255, 255, 240, ${(0.24 * pointerEnergy).toFixed(3)})`);
          grad.addColorStop(1, "rgba(255, 255, 240, 0)");
        }
        ctx.fillStyle = grad;
        ctx.fillRect(0, 0, width, height);
      }

      const reach = 230;
      const reachSq = reach * reach;
      ctx.lineWidth = 1.75;
      ctx.lineCap = "round";

      for (let i = 0; i < blades.length; i++) {
        const b = blades[i];
        const bx = b.nx * width + curNormX * -24;
        const by = b.ny * height + curNormY * -18;

        let desiredBendX = 0;
        let desiredBendY = 0;
        if (activeMotion === "interactive") {
          const dx = bx - smoothPointerX;
          const dy = by - smoothPointerY;
          const distSq = dx * dx + dy * dy;
          if (distSq < reachSq && distSq > 1) {
            const dist = Math.sqrt(distSq);
            const falloff = (1 - dist / reach) * (0.55 + 0.45 * pointerEnergy);
            // Blades part radially away from the cursor and sweep along cursor momentum
            desiredBendX = (dx / dist) * 16 * falloff + velX * 0.28 * falloff;
            desiredBendY = (dy / dist) * 10 * falloff + velY * 0.2 * falloff;
          }
        }

        b.bendX += (desiredBendX - b.bendX) * 0.2;
        b.bendY += (desiredBendY - b.bendY) * 0.2;

        const tipX = bx + b.lean + b.bendX;
        const tipY = by - b.height + b.bendY * 0.55;
        const ctrlX = bx + b.lean * 0.4 + b.bendX * 0.45;
        const ctrlY = by - b.height * 0.55;

        const alpha =
          resolvedTheme === "dark"
            ? 0.26 + b.shade * 0.18
            : prefs.turfStyle === "chalkboard"
              ? 0.16 + b.shade * 0.1
              : 0.34 + b.shade * 0.22;

        ctx.strokeStyle =
          resolvedTheme === "dark"
            ? `rgba(116, 206, 152, ${alpha.toFixed(3)})`
            : prefs.turfStyle === "chalkboard"
              ? `rgba(38, 74, 56, ${alpha.toFixed(3)})`
              : `rgba(22, 88, 52, ${alpha.toFixed(3)})`;

        ctx.beginPath();
        ctx.moveTo(bx, by);
        ctx.quadraticCurveTo(ctrlX, ctrlY, tipX, tipY);
        ctx.stroke();
      }

      ctx.restore();
    };

    const tick = () => {
      curNormX += (targetNormX - curNormX) * 0.09;
      curNormY += (targetNormY - curNormY) * 0.09;

      const nextSmoothX = smoothPointerX + (pointerX - smoothPointerX) * 0.16;
      const nextSmoothY = smoothPointerY + (pointerY - smoothPointerY) * 0.16;
      velX = nextSmoothX - smoothPointerX;
      velY = nextSmoothY - smoothPointerY;
      smoothPointerX = nextSmoothX;
      smoothPointerY = nextSmoothY;
      pointerEnergy *= 0.94;

      if (activeMotion !== "static") {
        if (stripesRef.current) {
          const sx = (curNormX * -22).toFixed(2);
          const sy = (curNormY * -16).toFixed(2);
          stripesRef.current.style.transform = `translate3d(${sx}px, ${sy}px, 0) scale(1.06)`;
        }
        if (linesRef.current) {
          const lx = (curNormX * -12).toFixed(2);
          const ly = (curNormY * -9).toFixed(2);
          linesRef.current.style.transform = `translate3d(${lx}px, ${ly}px, 0)`;
        }
      } else {
        if (stripesRef.current) stripesRef.current.style.transform = "scale(1.04)";
        if (linesRef.current) linesRef.current.style.transform = "none";
      }

      renderCanvasFrame();

      const stillMoving =
        Math.abs(targetNormX - curNormX) > 0.002 ||
        Math.abs(targetNormY - curNormY) > 0.002 ||
        pointerEnergy > 0.015;

      if (stillMoving && activeMotion !== "static") {
        rafId = window.requestAnimationFrame(tick);
      } else {
        rafId = null;
      }
    };

    // Initial static paint
    renderCanvasFrame();

    const onPointerMove = (e: PointerEvent) => {
      if (activeMotion === "static") return;
      pointerX = e.clientX;
      pointerY = e.clientY;
      targetNormX = (e.clientX / Math.max(1, width) - 0.5) * 2;
      targetNormY = (e.clientY / Math.max(1, height) - 0.5) * 2;
      pointerEnergy = 1;
      if (rafId === null) {
        rafId = window.requestAnimationFrame(tick);
      }
    };

    const onResize = () => {
      resize();
      renderCanvasFrame();
    };

    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("resize", onResize);

    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("resize", onResize);
      if (rafId !== null) window.cancelAnimationFrame(rafId);
    };
  }, [isMinimal, prefs.turfMotion, prefs.turfStyle, resolvedTheme]);

  if (isMinimal) return null;

  const opacity = INTENSITY_OPACITY[prefs.turfIntensity][resolvedTheme];

  return (
    <div
      ref={stageRef}
      className={`pl-turf-stage pl-turf-${prefs.turfStyle}`}
      style={{ opacity }}
      aria-hidden="true"
    >
      <div ref={stripesRef} className="pl-turf-stripes" />

      {prefs.pitchLines && (
        <svg
          ref={linesRef}
          className="pl-turf-lines"
          viewBox="0 0 1600 1000"
          preserveAspectRatio="xMidYMid slice"
        >
          <rect x="80" y="64" width="1440" height="872" rx="4" />
          <line x1="800" y1="64" x2="800" y2="936" />
          <circle cx="800" cy="500" r="128" />
          <circle cx="800" cy="500" r="4" fill="currentColor" />
          {/* Left penalty & six-yard box */}
          <rect x="80" y="276" width="220" height="448" />
          <rect x="80" y="388" width="76" height="224" />
          <path d="M 300 412 A 110 110 0 0 1 300 588" />
          {/* Right penalty & six-yard box */}
          <rect x="1300" y="276" width="220" height="448" />
          <rect x="1444" y="388" width="76" height="224" />
          <path d="M 1300 412 A 110 110 0 0 0 1300 588" />
          {/* Corner arcs */}
          <path d="M 80 92 A 28 28 0 0 0 108 64" />
          <path d="M 1492 64 A 28 28 0 0 0 1520 92" />
          <path d="M 80 908 A 28 28 0 0 1 108 936" />
          <path d="M 1492 936 A 28 28 0 0 1 1520 908" />
        </svg>
      )}

      <canvas ref={canvasRef} className="pl-turf-canvas" />
    </div>
  );
}
