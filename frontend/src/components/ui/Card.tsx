import type { HTMLAttributes, ReactNode } from "react";

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  raised?: boolean;
  compact?: boolean;
  children: ReactNode;
}

export function Card({ raised = false, compact = false, className = "", children, ...rest }: CardProps) {
  const classes = [
    "pl-card",
    raised ? "pl-card-raised" : "",
    compact ? "pl-card-compact" : "",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <div className={classes} {...rest}>
      {children}
    </div>
  );
}
