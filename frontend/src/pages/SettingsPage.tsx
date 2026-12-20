import { motion } from "motion/react";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { MOTION_DURATION, PITCHLINE_EASE } from "../components/ui/motionTokens";
import type {
  ThemeMode,
  TurfIntensity,
  TurfMotion,
  TurfStyle,
  UiPreferences,
} from "../components/ui/preferences";
import { useTheme } from "../components/ui/ThemeProvider";
import { useToast } from "../components/ui/Toast";
import { useHealth } from "../hooks/usePitchLine";

export function SettingsPage() {
  const { pushToast } = useToast();
  const health = useHealth();
  const { prefs, updatePrefs, resetThemePrefs } = useTheme();

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    pushToast("Workstation preferences saved");
  };

  return (
    <motion.div
      className="pl-stack"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: MOTION_DURATION.base, ease: PITCHLINE_EASE }}
    >
      <div>
        <h1 className="pl-h1">Settings</h1>
        <p className="pl-text-sec" style={{ margin: "4px 0 0" }}>
          Local workstation defaults, pitch theme controls, and backend diagnostics
        </p>
      </div>

      <form className="pl-card pl-stack" onSubmit={handleSave}>
        <h2 className="pl-h2">Interface & feedback preferences</h2>

        <div className="pl-grid pl-grid-2">
          <div className="pl-field">
            <label htmlFor="set-profile">Default processing profile</label>
            <select
              id="set-profile"
              className="pl-select"
              value={prefs.defaultProfile}
              onChange={(e) =>
                updatePrefs({ defaultProfile: e.target.value as UiPreferences["defaultProfile"] })
              }
            >
              <option value="quick">Quick (every 5 frames, 640px)</option>
              <option value="balanced">Balanced (every 5 frames, 960px)</option>
              <option value="detailed">Detailed (every 2 frames, 960px)</option>
            </select>
          </div>

          <div className="pl-field">
            <label htmlFor="set-theme">Color theme</label>
            <select
              id="set-theme"
              className="pl-select"
              value={prefs.themeMode}
              onChange={(e) => updatePrefs({ themeMode: e.target.value as ThemeMode })}
            >
              <option value="light">Daylight (Light)</option>
              <option value="dark">Floodlit (Dark)</option>
              <option value="system">Follow system</option>
            </select>
          </div>

          <div className="pl-field">
            <label htmlFor="set-turf">Pitch backdrop style</label>
            <select
              id="set-turf"
              className="pl-select"
              value={prefs.turfStyle}
              onChange={(e) => updatePrefs({ turfStyle: e.target.value as TurfStyle })}
            >
              <option value="lush">Matchday turf (mown stripes)</option>
              <option value="floodlit">Championship cut (deep emerald)</option>
              <option value="chalkboard">Tactics slate</option>
              <option value="minimal">Studio neutral (turf off)</option>
            </select>
          </div>

          <div className="pl-field">
            <label htmlFor="set-motion">Cursor grass response</label>
            <select
              id="set-motion"
              className="pl-select"
              disabled={prefs.turfStyle === "minimal"}
              value={prefs.turfMotion}
              onChange={(e) => updatePrefs({ turfMotion: e.target.value as TurfMotion })}
            >
              <option value="interactive">Interactive grass blades & parallax</option>
              <option value="parallax">Field parallax only</option>
              <option value="static">Static mown pitch</option>
            </select>
          </div>

          <div className="pl-field">
            <label htmlFor="set-intensity">Turf visibility</label>
            <select
              id="set-intensity"
              className="pl-select"
              disabled={prefs.turfStyle === "minimal"}
              value={prefs.turfIntensity}
              onChange={(e) => updatePrefs({ turfIntensity: e.target.value as TurfIntensity })}
            >
              <option value="subtle">Subtle backdrop</option>
              <option value="balanced">Balanced field</option>
              <option value="vivid">Vivid stadium turf</option>
            </select>
          </div>

          <div className="pl-field">
            <label htmlFor="set-density">Panel density</label>
            <select
              id="set-density"
              className="pl-select"
              value={prefs.density}
              onChange={(e) =>
                updatePrefs({ density: e.target.value === "compact" ? "compact" : "comfortable" })
              }
            >
              <option value="comfortable">Comfortable</option>
              <option value="compact">Compact</option>
            </select>
          </div>
        </div>

        <label className="pl-row">
          <input
            type="checkbox"
            checked={prefs.pitchLines}
            disabled={prefs.turfStyle === "minimal"}
            onChange={(e) => updatePrefs({ pitchLines: e.target.checked })}
          />
          <span>Draw chalk touchlines, penalty boxes, and center circle on the pitch backdrop</span>
        </label>

        <label className="pl-row">
          <input
            type="checkbox"
            checked={prefs.soundFeedback}
            onChange={(e) => updatePrefs({ soundFeedback: e.target.checked })}
          />
          <span>Play subtle confirmation tone on upload and export completion</span>
        </label>

        <label className="pl-row">
          <input
            type="checkbox"
            checked={prefs.hapticFeedback}
            onChange={(e) => updatePrefs({ hapticFeedback: e.target.checked })}
          />
          <span>Use gentle device vibration on supported hardware</span>
        </label>

        <div className="pl-row">
          <Button type="submit" variant="primary">Save preferences</Button>
          <Button type="button" variant="ghost" onClick={resetThemePrefs}>Reset appearance</Button>
        </div>
      </form>

      <Card raised>
        <h2 className="pl-h2" style={{ marginBottom: 12 }}>Local backend & Ollama status</h2>
        <div className="pl-grid pl-grid-3">
          <div>
            <div className="pl-text-muted">Pipeline & DB</div>
            <div className="pl-mono" style={{ marginTop: 4 }}>
              v{health.data?.pipeline_version ?? "--"} · SQLite v{health.data?.db_schema_version ?? "--"}
            </div>
          </div>
          <div>
            <div className="pl-text-muted">YOLO weights</div>
            <div className="pl-row" style={{ marginTop: 4 }}>
              <Badge status={health.data?.model.ready ? "ready" : "failed"}>
                {health.data?.model.ready ? "Ready" : "Missing"}
              </Badge>
              <span className="pl-mono">{health.data?.model.name}</span>
            </div>
          </div>
          <div>
            <div className="pl-text-muted">Local Ollama service</div>
            <div className="pl-row" style={{ marginTop: 4 }}>
              <Badge status={health.data?.ollama.available ? "online" : "queued"}>
                {health.data?.ollama.available ? "Online" : "Offline"}
              </Badge>
              <span className="pl-text-muted">{health.data?.ollama.message}</span>
            </div>
          </div>
        </div>
        <p className="pl-text-muted" style={{ marginTop: 12, marginBottom: 0 }}>
          To enable local LLM reports and Q&A, run <span className="pl-mono">ollama serve</span> with{" "}
          <span className="pl-mono">qwen2.5:0.5b</span> installed. PitchLine falls back to deterministic local rules when Ollama is offline.
        </p>
      </Card>
    </motion.div>
  );
}
