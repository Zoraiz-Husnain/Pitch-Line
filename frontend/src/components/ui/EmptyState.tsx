import type { ReactNode } from "react";
import { Card } from "./Card";

interface EmptyStateProps {
  title: string;
  description: string;
  action?: ReactNode;
  tone?: "neutral" | "warn" | "err";
}

export function EmptyState({ title, description, action, tone = "neutral" }: EmptyStateProps) {
  return (
    <Card raised>
      <div className={tone === "neutral" ? "" : `pl-banner pl-banner-${tone}`} style={tone === "neutral" ? {} : { marginBottom: 12 }}>
        <div style={{ fontWeight: 600 }}>{title}</div>
        <div className="pl-text-sec" style={{ marginTop: 4 }}>{description}</div>
      </div>
      {action && <div className="pl-row" style={{ marginTop: 12 }}>{action}</div>}
    </Card>
  );
}
