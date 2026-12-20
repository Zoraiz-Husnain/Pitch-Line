import type { ReactNode } from "react";

export type BadgeTone = "neutral" | "success" | "warn" | "err";

const STATUS_TONE: Record<string, BadgeTone> = {
  completed: "success",
  approved: "success",
  measured: "success",
  running: "success",
  ready: "success",
  online: "success",
  queued: "neutral",
  derived: "neutral",
  suggested: "neutral",
  pending_review: "warn",
  requires_review: "warn",
  warning: "warn",
  cancelled: "warn",
  interrupted: "warn",
  dismissed: "warn",
  failed: "err",
  rejected: "err",
};

interface BadgeProps {
  tone?: BadgeTone;
  status?: string;
  children: ReactNode;
}

export function Badge({ tone, status, children }: BadgeProps) {
  const resolved = tone ?? (status ? STATUS_TONE[status] ?? "neutral" : "neutral");
  const toneClass = resolved === "neutral" ? "" : `pl-badge-${resolved}`;
  return (
    <span className={`pl-badge ${toneClass}`.trim()}>
      <span className="pl-badge-dot" aria-hidden="true" />
      <span>{children}</span>
    </span>
  );
}
