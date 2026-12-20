import { useMemo, useState } from "react";
import { motion } from "motion/react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { MOTION_DURATION, PITCHLINE_EASE } from "../components/ui/motionTokens";
import { Skeleton } from "../components/ui/Skeleton";
import { useJobs } from "../hooks/usePitchLine";

export function RecentAnalysesPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const targetView = searchParams.get("view");
  const jobsQuery = useJobs();
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (jobsQuery.data ?? []).filter((j) => {
      if (statusFilter !== "all" && j.status !== statusFilter) return false;
      if (!q) return true;
      return (
        j.match_title.toLowerCase().includes(q) ||
        j.video_filename.toLowerCase().includes(q) ||
        j.id.toLowerCase().includes(q)
      );
    });
  }, [jobsQuery.data, statusFilter, search]);

  return (
    <motion.div
      className="pl-stack"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: MOTION_DURATION.base, ease: PITCHLINE_EASE }}
    >
      <div className="pl-between">
        <div>
          <h1 className="pl-h1">Recent analyses</h1>
          <p className="pl-text-sec" style={{ margin: "4px 0 0" }}>
            {targetView
              ? `Select a completed job below to open its ${targetView} view`
              : "All analysis runs persisted in local SQLite storage"}
          </p>
        </div>
        <Button variant="primary" onClick={() => navigate("/new")}>New analysis</Button>
      </div>

      <Card compact>
        <div className="pl-between">
          <div className="pl-row">
            <label className="pl-text-sec" htmlFor="rec-search">Filter</label>
            <input
              id="rec-search"
              className="pl-input"
              type="text"
              placeholder="Search match, video, or job ID"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ width: 240 }}
            />
            <select
              aria-label="Filter jobs by status"
              className="pl-select"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="all">All statuses</option>
              <option value="completed">Completed</option>
              <option value="running">Running</option>
              <option value="queued">Queued</option>
              <option value="failed">Failed</option>
              <option value="cancelled">Cancelled</option>
              <option value="interrupted">Interrupted</option>
            </select>
          </div>
          <span className="pl-text-muted">{filtered.length} job{filtered.length === 1 ? "" : "s"}</span>
        </div>
      </Card>

      <Card>
        {jobsQuery.isLoading ? (
          <div className="pl-stack">
            <Skeleton height={38} />
            <Skeleton height={38} />
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState
            title="No matching analyses"
            description="Adjust the status filter or search query, or start a new analysis job."
            action={<Button variant="primary" onClick={() => navigate("/new")}>New analysis</Button>}
          />
        ) : (
          <div className="pl-table-wrap">
            <table className="pl-table">
              <thead>
                <tr>
                  <th>Match</th>
                  <th>Source video</th>
                  <th>Profile</th>
                  <th>Status</th>
                  <th className="num">Elapsed</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((j) => (
                  <tr key={j.id}>
                    <td>
                      <div style={{ fontWeight: 500 }}>{j.match_title}</div>
                      <div className="pl-text-muted pl-mono">{j.id}</div>
                    </td>
                    <td className="pl-mono">{j.video_filename}</td>
                    <td>{j.profile_name}</td>
                    <td><Badge status={j.status}>{j.status}</Badge></td>
                    <td className="num pl-mono">{j.elapsed_seconds.toFixed(1)}s</td>
                    <td>
                      <div className="pl-row">
                        <Link className="pl-btn pl-btn-sm" to={`/jobs/${j.id}`}>Progress</Link>
                        {j.status === "completed" && (
                          <Link
                            className="pl-btn pl-btn-primary pl-btn-sm"
                            to={`/analysis/${j.id}${targetView ? `?tab=${targetView}` : ""}`}
                          >
                            Open workspace
                          </Link>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </motion.div>
  );
}
