interface SkeletonProps {
  height?: number | string;
  width?: number | string;
}

export function Skeleton({ height = 16, width = "100%" }: SkeletonProps) {
  return <div className="pl-skeleton" style={{ height, width }} aria-hidden="true" />;
}
