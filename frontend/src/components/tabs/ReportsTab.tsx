import { useState } from "react";
import { Copy } from "lucide-react";
import { ApiError, api } from "../../api/client";
import type { AnalysisResponse } from "../../types/api";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { useToast } from "../ui/Toast";

interface Props {
  analysis: AnalysisResponse;
}

function describeOrigin(provider: string | undefined, fallbackUsed: boolean | undefined): string {
  if (provider === "ollama") return "Ollama local model (generated interpretation from metrics JSON only)";
  if (fallbackUsed || provider === "local-rules-fallback") return "Deterministic local fallback (Ollama was unavailable)";
  return "Deterministic local rules (no LLM used)";
}

export function ReportsTab({ analysis }: Props) {
  const { pushToast } = useToast();
  const { job, metrics, report, overview, highlights, exports: exportMap } = analysis;
  const [downloadErr, setDownloadErr] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);

  const originLabel = describeOrigin(report.provider, report.fallback?.used);
  const fullCopyText = [
    `Match: ${job.match_title} (${job.video_filename})`,
    `Origin: ${originLabel}`,
    "",
    "Summary:",
    report.match_analysis_agent?.summary || report.summary || "",
    "",
    "Activity & Highlights:",
    report.highlights_and_report_agent?.report || report.report || "",
    ...(report.ollama_report ? ["", "Generated LLM Interpretation:", report.ollama_report] : []),
  ].join("\n");

  const handleCopy = async () => {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(fullCopyText);
      pushToast("Copied report text to clipboard.");
    }
  };

  const handleDownload = async (fmt: string, url: string, filename: string) => {
    setDownloadErr(null);
    setDownloading(fmt);
    try {
      await api.downloadExport(url, filename);
      pushToast(`Downloaded ${filename}.`);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Download failed.";
      setDownloadErr(msg);
      pushToast(msg, "err");
    } finally {
      setDownloading(null);
    }
  };

  return (
    <div className="pl-stack">
      <Card compact>
        <div className="pl-between">
          <div>
            <div className="pl-text-muted">Report origin</div>
            <strong>{originLabel}</strong>
            <div className="pl-text-muted pl-mono" style={{ marginTop: 4 }}>
              Generated {(report.generated_at || job.completed_at) ? (report.generated_at || job.completed_at)!.slice(0, 19).replace("T", " ") : "--"} · {job.profile_name} · {job.model_name}
            </div>
          </div>
          <div className="pl-row">
            <Badge status={report.provider === "ollama" ? "completed" : "derived"}>
              {report.provider || "local-rules"}
            </Badge>
            <Badge tone="neutral">{report.model || "deterministic"}</Badge>
            <Button size="sm" onClick={handleCopy}>
              <Copy size={14} strokeWidth={1.5} />
              <span>Copy report</span>
            </Button>
          </div>
        </div>
      </Card>

      {report.fallback?.used && (
        <div className="pl-banner pl-banner-warn">
          <strong>Ollama fallback active</strong>
          <span>{report.ollama_error || "Local Ollama service was unavailable; deterministic local rules were used."}</span>
        </div>
      )}

      {downloadErr && <div className="pl-banner pl-banner-err">{downloadErr}</div>}

      <div className="pl-grid pl-grid-2">
        {/* Measured & Deterministic Section */}
        <Card style={{ borderLeft: "3px solid var(--green)" }}>
          <div className="pl-between" style={{ marginBottom: 8 }}>
            <h3 className="pl-h3" style={{ margin: 0 }}>Measured observations & summary</h3>
            <Badge status="measured">Measured + deterministic</Badge>
          </div>
          <ul className="pl-text-sec" style={{ paddingLeft: 18, margin: "8px 0 12px" }}>
            <li className="pl-tabular">
              Duration analyzed: {metrics.duration_seconds.toFixed(1)}s ({metrics.frames_analyzed} sampled frames,{" "}
              {metrics.detection_interval === 1 ? "every frame" : `every ${metrics.detection_interval} frames`})
            </li>
            <li className="pl-tabular">Unique visual tracks: {metrics.unique_player_tracks}</li>
            <li className="pl-tabular">Ball detection visibility: {metrics.ball_visibility_percent.toFixed(1)}% ({metrics.ball_detections} detections)</li>
          </ul>
          <p className="pl-text-sec">{report.match_analysis_agent?.summary || report.summary}</p>
          <h4 className="pl-h3" style={{ marginTop: 14 }}>Candidate movement moments ({highlights.length})</h4>
          <p className="pl-text-sec" style={{ whiteSpace: "pre-line", marginBottom: 0 }}>
            {report.highlights_and_report_agent?.report || report.report}
          </p>
        </Card>

        {/* Generated Interpretation Section */}
        <Card raised style={{ borderLeft: "3px solid var(--border-strong)" }}>
          <div className="pl-between" style={{ marginBottom: 8 }}>
            <h3 className="pl-h3" style={{ margin: 0 }}>Generated interpretation</h3>
            <Badge status={report.provider === "ollama" ? "suggested" : "derived"}>
              {report.provider === "ollama" ? `LLM (${report.model})` : "Not run"}
            </Badge>
          </div>
          {report.ollama_report ? (
            <p className="pl-text-sec" style={{ whiteSpace: "pre-wrap" }}>{report.ollama_report}</p>
          ) : (
            <p className="pl-text-muted">
              No LLM interpretation was generated for this job ({originLabel}). Measured and deterministic sections remain complete.
            </p>
          )}

          {overview.warnings.length > 0 && (
            <div style={{ marginTop: 14 }}>
              <h4 className="pl-h3">Warnings</h4>
              <ul className="pl-text-sec" style={{ paddingLeft: 18, margin: 0 }}>
                {overview.warnings.map((w) => <li key={w}>{w}</li>)}
              </ul>
            </div>
          )}

          <div style={{ marginTop: 14 }}>
            <h4 className="pl-h3">Limitations</h4>
            <ul className="pl-text-muted" style={{ paddingLeft: 18, margin: 0 }}>
              {(report.limitations || overview.limitations).map((l) => <li key={l}>{l}</li>)}
            </ul>
          </div>
        </Card>
      </div>

      <Card compact>
        <div className="pl-between">
          <div className="pl-text-muted pl-mono">
            Job {job.id} · Source {job.video_filename} · Confidence {job.config.confidence} · Image size {job.config.image_size}px
          </div>
          <div className="pl-row">
            <Button
              size="sm"
              variant="primary"
              disabled={downloading !== null || !exportMap.markdown.available}
              onClick={() => handleDownload("markdown", exportMap.markdown.url!, `${job.id}_report.md`)}
            >
              {downloading === "markdown" ? "Downloading..." : "Download Markdown"}
            </Button>
            <Button
              size="sm"
              disabled={downloading !== null || !exportMap.json.available}
              onClick={() => handleDownload("json", exportMap.json.url!, `${job.id}_bundle.json`)}
            >
              {downloading === "json" ? "Downloading..." : "Download JSON bundle"}
            </Button>
            <Button size="sm" disabled title={exportMap.pdf.reason || "Unavailable"}>
              PDF (Unavailable)
            </Button>
          </div>
        </div>
      </Card>
    </div>
  );
}
