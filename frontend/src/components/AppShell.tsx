import { useState, type ReactNode } from "react";
import {
  Activity,
  Compass,
  FileText,
  Film,
  Flag,
  Grid,
  History,
  Home,
  Menu,
  MessageSquare,
  Monitor,
  Moon,
  PlusCircle,
  Settings,
  Sun,
  Users,
  X,
} from "lucide-react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useJobs } from "../hooks/usePitchLine";
import { PitchLineLogo } from "./ui/PitchLineLogo";
import { useTheme } from "./ui/ThemeProvider";
import { TurfBackground } from "./ui/TurfBackground";

interface AppShellProps {
  children: ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const jobsQuery = useJobs();
  const { prefs, resolvedTheme, updatePrefs } = useTheme();

  const latestCompleted = jobsQuery.data?.find((j) => j.status === "completed");
  const currentAnalysisMatch = location.pathname.match(/^\/analysis\/([^/]+)/);
  const targetJobId = currentAnalysisMatch?.[1] || latestCompleted?.id;
  const activeTab = searchParams.get("tab") || "overview";

  const workspaceLink = (tab: string) =>
    targetJobId ? `/analysis/${targetJobId}?tab=${tab}` : `/recent?view=${tab}`;

  const navItems = [
    { label: "Home", to: "/", icon: Home, active: location.pathname === "/" },
    { label: "New analysis", to: "/new", icon: PlusCircle, active: location.pathname === "/new" },
    {
      label: "Recent analyses",
      to: "/recent",
      icon: History,
      active: location.pathname === "/recent" || location.pathname.startsWith("/jobs/"),
    },
  ];

  const workspaceItems = [
    {
      label: "Tactics",
      to: workspaceLink("tactics"),
      icon: Compass,
      active: Boolean(currentAnalysisMatch && activeTab === "tactics"),
    },
    {
      label: "Heatmap",
      to: workspaceLink("heatmap"),
      icon: Grid,
      active: Boolean(currentAnalysisMatch && activeTab === "heatmap"),
    },
    {
      label: "Reports",
      to: workspaceLink("reports"),
      icon: FileText,
      active: Boolean(currentAnalysisMatch && activeTab === "reports"),
    },
    {
      label: "Highlights",
      to: workspaceLink("highlights"),
      icon: Flag,
      active: Boolean(currentAnalysisMatch && activeTab === "highlights"),
    },
    {
      label: "Players",
      to: workspaceLink("players"),
      icon: Users,
      active: Boolean(currentAnalysisMatch && activeTab === "players"),
    },
    {
      label: "Events",
      to: workspaceLink("events"),
      icon: Activity,
      active: Boolean(currentAnalysisMatch && activeTab === "events"),
    },
    {
      label: "Ask AI",
      to: workspaceLink("ask"),
      icon: MessageSquare,
      active: Boolean(currentAnalysisMatch && activeTab === "ask"),
    },
  ];

  return (
    <>
      <TurfBackground />

      <div className="pl-shell">
        <a className="skip-link" href="#main-content">Skip to main content</a>

        <aside className={`pl-sidebar ${mobileOpen ? "pl-sidebar-open" : ""}`}>
          <div className="pl-between" style={{ alignItems: "flex-start" }}>
            <Link to="/" className="pl-brand" onClick={() => setMobileOpen(false)}>
              <PitchLineLogo size={28} />
              <div>
                <div className="pl-brand-name">PitchLine</div>
                <div className="pl-brand-sub">Tactics & tracking desk</div>
              </div>
            </Link>
            {mobileOpen && (
              <button
                type="button"
                className="pl-btn pl-btn-ghost pl-btn-icon pl-btn-sm"
                aria-label="Close navigation menu"
                onClick={() => setMobileOpen(false)}
              >
                <X size={16} strokeWidth={1.5} />
              </button>
            )}
          </div>

          <nav className="pl-nav" aria-label="Primary navigation">
            <div className="pl-nav-group-label">Workspace</div>
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <Link
                  key={item.label}
                  to={item.to}
                  className={`pl-nav-link ${item.active ? "pl-nav-link-active" : ""}`}
                  onClick={() => setMobileOpen(false)}
                >
                  <span className="pl-nav-icon" aria-hidden="true">
                    <Icon size={16} strokeWidth={1.5} />
                  </span>
                  <span>{item.label}</span>
                </Link>
              );
            })}

            <div className="pl-nav-group-label">Latest analysis</div>
            {targetJobId && (
              <Link
                to={`/analysis/${targetJobId}`}
                className={`pl-nav-link ${currentAnalysisMatch && activeTab === "overview" ? "pl-nav-link-active" : ""}`}
                onClick={() => setMobileOpen(false)}
              >
                <span className="pl-nav-icon" aria-hidden="true">
                  <Film size={16} strokeWidth={1.5} />
                </span>
                <span>Video & timeline</span>
              </Link>
            )}
            {workspaceItems.map((item) => {
              const Icon = item.icon;
              return (
                <Link
                  key={item.label}
                  to={item.to}
                  className={`pl-nav-link ${item.active ? "pl-nav-link-active" : ""}`}
                  onClick={() => setMobileOpen(false)}
                >
                  <span className="pl-nav-icon" aria-hidden="true">
                    <Icon size={16} strokeWidth={1.5} />
                  </span>
                  <span>{item.label}</span>
                </Link>
              );
            })}

            <div className="pl-nav-group-label">System</div>
            <Link
              to="/settings"
              className={`pl-nav-link ${location.pathname === "/settings" ? "pl-nav-link-active" : ""}`}
              onClick={() => setMobileOpen(false)}
            >
              <span className="pl-nav-icon" aria-hidden="true">
                <Settings size={16} strokeWidth={1.5} />
              </span>
              <span>Settings</span>
            </Link>
          </nav>

          <div className="pl-sidebar-footer">
            <div className="pl-theme-pill-group" role="group" aria-label="Theme mode">
              <button
                type="button"
                className={`pl-theme-pill ${prefs.themeMode === "light" ? "pl-theme-pill-active" : ""}`}
                aria-pressed={prefs.themeMode === "light"}
                onClick={() => updatePrefs({ themeMode: "light" })}
                title="Daylight theme"
              >
                <Sun size={13} strokeWidth={1.5} />
                <span>Light</span>
              </button>
              <button
                type="button"
                className={`pl-theme-pill ${prefs.themeMode === "dark" ? "pl-theme-pill-active" : ""}`}
                aria-pressed={prefs.themeMode === "dark"}
                onClick={() => updatePrefs({ themeMode: "dark" })}
                title="Floodlit dark theme"
              >
                <Moon size={13} strokeWidth={1.5} />
                <span>Dark</span>
              </button>
              <button
                type="button"
                className={`pl-theme-pill ${prefs.themeMode === "system" ? "pl-theme-pill-active" : ""}`}
                aria-pressed={prefs.themeMode === "system"}
                onClick={() => updatePrefs({ themeMode: "system" })}
                title="Follow OS theme"
              >
                <Monitor size={13} strokeWidth={1.5} />
                <span>Auto</span>
              </button>
            </div>
            <div>
              Local processing · pixel tracks for review
            </div>
          </div>
        </aside>

        <div className="pl-main-wrap">
          <div className="pl-mobile-bar">
            <Link to="/" className="pl-row" style={{ color: "var(--ink)", fontWeight: 500 }}>
              <PitchLineLogo size={24} />
              <span>PitchLine</span>
            </Link>
            <div className="pl-row">
              <button
                type="button"
                className="pl-btn pl-btn-sm pl-btn-icon"
                aria-label="Toggle dark mode"
                onClick={() => updatePrefs({ themeMode: resolvedTheme === "dark" ? "light" : "dark" })}
              >
                {resolvedTheme === "dark" ? <Sun size={15} strokeWidth={1.5} /> : <Moon size={15} strokeWidth={1.5} />}
              </button>
              <button
                type="button"
                className="pl-btn pl-btn-sm"
                aria-label="Open navigation menu"
                aria-expanded={mobileOpen}
                onClick={() => setMobileOpen(true)}
              >
                <Menu size={16} strokeWidth={1.5} />
                <span>Menu</span>
              </button>
            </div>
          </div>

          <main id="main-content" className="pl-main">
            {children}
          </main>
        </div>
      </div>
    </>
  );
}
