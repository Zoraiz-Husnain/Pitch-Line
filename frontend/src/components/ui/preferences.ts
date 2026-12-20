export type ThemeMode = "light" | "dark" | "system";
export type TurfStyle = "lush" | "floodlit" | "chalkboard" | "minimal";
export type TurfMotion = "interactive" | "parallax" | "static";
export type TurfIntensity = "subtle" | "balanced" | "vivid";
export type AccentPreset = "emerald" | "turf" | "amber";
export type UiDensity = "comfortable" | "compact";

export interface UiPreferences {
  defaultProfile: "quick" | "balanced" | "detailed";
  soundFeedback: boolean;
  hapticFeedback: boolean;
  themeMode: ThemeMode;
  turfStyle: TurfStyle;
  turfMotion: TurfMotion;
  turfIntensity: TurfIntensity;
  pitchLines: boolean;
  accentPreset: AccentPreset;
  density: UiDensity;
}

const STORAGE_KEY = "pitchline.ui.preferences";

export const DEFAULT_PREFS: UiPreferences = {
  defaultProfile: "balanced",
  soundFeedback: false,
  hapticFeedback: false,
  themeMode: "light",
  turfStyle: "lush",
  turfMotion: "interactive",
  turfIntensity: "balanced",
  pitchLines: true,
  accentPreset: "emerald",
  density: "comfortable",
};

function canUseStorage(): boolean {
  try {
    return typeof window !== "undefined" && typeof window.localStorage?.getItem === "function";
  } catch {
    return false;
  }
}

export function loadPreferences(): UiPreferences {
  try {
    if (!canUseStorage()) return DEFAULT_PREFS;
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed = JSON.parse(raw) as Partial<UiPreferences>;
    return {
      defaultProfile:
        parsed.defaultProfile === "quick" || parsed.defaultProfile === "detailed"
          ? parsed.defaultProfile
          : "balanced",
      soundFeedback: Boolean(parsed.soundFeedback),
      hapticFeedback: Boolean(parsed.hapticFeedback),
      themeMode:
        parsed.themeMode === "dark" || parsed.themeMode === "system" || parsed.themeMode === "light"
          ? parsed.themeMode
          : DEFAULT_PREFS.themeMode,
      turfStyle:
        parsed.turfStyle === "lush" ||
        parsed.turfStyle === "floodlit" ||
        parsed.turfStyle === "chalkboard" ||
        parsed.turfStyle === "minimal"
          ? parsed.turfStyle
          : DEFAULT_PREFS.turfStyle,
      turfMotion:
        parsed.turfMotion === "interactive" ||
        parsed.turfMotion === "parallax" ||
        parsed.turfMotion === "static"
          ? parsed.turfMotion
          : DEFAULT_PREFS.turfMotion,
      turfIntensity:
        parsed.turfIntensity === "subtle" ||
        parsed.turfIntensity === "balanced" ||
        parsed.turfIntensity === "vivid"
          ? parsed.turfIntensity
          : DEFAULT_PREFS.turfIntensity,
      pitchLines: typeof parsed.pitchLines === "boolean" ? parsed.pitchLines : DEFAULT_PREFS.pitchLines,
      accentPreset:
        parsed.accentPreset === "emerald" ||
        parsed.accentPreset === "turf" ||
        parsed.accentPreset === "amber"
          ? parsed.accentPreset
          : DEFAULT_PREFS.accentPreset,
      density: parsed.density === "compact" ? "compact" : "comfortable",
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

export function savePreferences(prefs: UiPreferences): void {
  try {
    if (!canUseStorage()) return;
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
  } catch {
    // ignore storage quota errors
  }
}

export function triggerTactileFeedback(): void {
  const prefs = loadPreferences();
  if (prefs.hapticFeedback && typeof navigator !== "undefined" && typeof navigator.vibrate === "function") {
    navigator.vibrate(12);
  }
  if (prefs.soundFeedback && typeof window !== "undefined") {
    try {
      const AudioCtx =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = 520;
      gain.gain.value = 0.02;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.035);
    } catch {
      // audio feedback is strictly optional
    }
  }
}
