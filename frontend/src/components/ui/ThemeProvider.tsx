import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  DEFAULT_PREFS,
  loadPreferences,
  savePreferences,
  type UiPreferences,
} from "./preferences";

interface ThemeContextValue {
  prefs: UiPreferences;
  resolvedTheme: "light" | "dark";
  updatePrefs: (patch: Partial<UiPreferences>) => void;
  resetThemePrefs: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function detectSystemDark(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [prefs, setPrefs] = useState<UiPreferences>(() => loadPreferences());
  const [systemDark, setSystemDark] = useState<boolean>(() => detectSystemDark());

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = (e: MediaQueryListEvent) => setSystemDark(e.matches);
    mq.addEventListener("change", listener);
    return () => mq.removeEventListener("change", listener);
  }, []);

  const resolvedTheme: "light" | "dark" =
    prefs.themeMode === "system" ? (systemDark ? "dark" : "light") : prefs.themeMode;

  useEffect(() => {
    if (typeof document === "undefined") return;
    const root = document.documentElement;
    root.setAttribute("data-theme", resolvedTheme);
    root.setAttribute("data-turf", prefs.turfStyle);
    root.setAttribute("data-intensity", prefs.turfIntensity);
    root.setAttribute("data-accent", prefs.accentPreset);
    root.setAttribute("data-density", prefs.density);
  }, [
    prefs.accentPreset,
    prefs.density,
    prefs.turfIntensity,
    prefs.turfStyle,
    resolvedTheme,
  ]);

  const updatePrefs = useCallback((patch: Partial<UiPreferences>) => {
    setPrefs((prev) => {
      const next = { ...prev, ...patch };
      savePreferences(next);
      return next;
    });
  }, []);

  const resetThemePrefs = useCallback(() => {
    setPrefs((prev) => {
      const next: UiPreferences = {
        ...prev,
        themeMode: DEFAULT_PREFS.themeMode,
        turfStyle: DEFAULT_PREFS.turfStyle,
        turfMotion: DEFAULT_PREFS.turfMotion,
        turfIntensity: DEFAULT_PREFS.turfIntensity,
        pitchLines: DEFAULT_PREFS.pitchLines,
        accentPreset: DEFAULT_PREFS.accentPreset,
        density: DEFAULT_PREFS.density,
      };
      savePreferences(next);
      return next;
    });
  }, []);

  const value = useMemo(
    () => ({ prefs, resolvedTheme, updatePrefs, resetThemePrefs }),
    [prefs, resetThemePrefs, resolvedTheme, updatePrefs]
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    return {
      prefs: DEFAULT_PREFS,
      resolvedTheme: "light" as const,
      updatePrefs: () => undefined,
      resetThemePrefs: () => undefined,
    };
  }
  return ctx;
}
