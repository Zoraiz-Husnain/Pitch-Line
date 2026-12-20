import { useState } from "react";
import { api } from "../../api/client";
import { useRawData, useTrackingFrames } from "../../hooks/usePitchLine";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Skeleton } from "../ui/Skeleton";
import { useToast } from "../ui/Toast";

interface Props {
  jobId: string;
}

type RawSection = "metrics" | "agent_results" | "tracking_metadata" | "processing_config" | "job_metadata";

export function RawDataTab({ jobId }: Props) {
  const { pushToast } = useToast();
  const { data, isLoading, error } = useRawData(jobId, true);
  const [section, setSection] = useState<RawSection>("metrics");
  const [offset, setOffset] = useState(0);
  const limit = 20;
  const framesQuery = useTrackingFrames(jobId, offset, limit, true);

  if (isLoading) {
    return (
      <Card>
        <div className="pl-stack">
          <Skeleton height={28} width="50%" />
          <Skeleton height={200} />
        </div>
      </Card>
    );
  }
  if (error || !data) {
    return <div className="pl-banner pl-banner-err">Failed to load raw data: {error?.message}</div>;
  }

  const activeObj = data[section];
  const formatted = JSON.stringify(activeObj, null, 2);
  const filenames: Record<RawSection, string> = {
    metrics: `${jobId}_metrics.json`,
    agent_results: `${jobId}_agent_results.json`,
    tracking_metadata: `${jobId}_tracking_metadata.json`,
    processing_config: `${jobId}_processing_config.json`,
    job_metadata: `${jobId}_job_metadata.json`,
  };

  const handleCopy = async () => {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(formatted);
      pushToast(`Copied ${filenames[section]} to clipboard.`);
    }
  };

  const handleDownloadSection = () => {
    const blob = new Blob([formatted], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filenames[section];
    a.click();
    URL.revokeObjectURL(url);
    pushToast(`Downloaded ${filenames[section]}.`);
  };

  return (
    <div className="pl-stack">
      <Card>
        <div className="pl-between" style={{ marginBottom: 12 }}>
          <div className="pl-row">
            {(Object.keys(filenames) as RawSection[]).map((key) => (
              <Button
                key={key}
                size="sm"
                variant={section === key ? "primary" : "secondary"}
                onClick={() => setSection(key)}
              >
                {key.replace(/_/g, " ")}
              </Button>
            ))}
          </div>
          <div className="pl-row">
            <Badge tone="neutral">schema v{data.schema_version}</Badge>
            <Button size="sm" onClick={handleCopy}>Copy JSON</Button>
            <Button size="sm" onClick={handleDownloadSection}>Download {filenames[section]}</Button>
          </div>
        </div>
        <pre className="pl-pre">{formatted}</pre>
      </Card>

      <Card>
        <div className="pl-between" style={{ marginBottom: 10 }}>
          <div>
            <strong>Paginated frame-level tracking records</strong>
            <span className="pl-text-muted pl-mono" style={{ marginLeft: 8 }}>
              {framesQuery.data ? `${framesQuery.data.total_records} total records` : "Loading..."}
            </span>
          </div>
          <div className="pl-row">
            <Button size="sm" disabled={offset === 0} onClick={() => setOffset((o) => Math.max(0, o - limit))}>
              Previous {limit}
            </Button>
            <Button
              size="sm"
              disabled={!framesQuery.data || offset + limit >= framesQuery.data.total_records}
              onClick={() => setOffset((o) => o + limit)}
            >
              Next {limit}
            </Button>
            <Button
              size="sm"
              onClick={() => api.downloadExport(`/api/jobs/${encodeURIComponent(jobId)}/exports/tracking-json`, `${jobId}_tracking.json`)}
            >
              Download full tracking JSON
            </Button>
          </div>
        </div>
        {framesQuery.isLoading ? (
          <Skeleton height={160} />
        ) : framesQuery.error ? (
          <div className="pl-banner pl-banner-err">{framesQuery.error.message}</div>
        ) : (
          <pre className="pl-pre">{JSON.stringify(framesQuery.data?.records ?? [], null, 2)}</pre>
        )}
      </Card>
    </div>
  );
}
