"use client";

// Who is looking, at which run, in which mode. Changing any of them disposes every data source (and
// its cache) before the next request is made, so one person's records never reach another's screen.
import { createContext, useContext, useEffect, useEffectEvent, useMemo, useState, type ReactNode } from "react";
import { API_BASE, createLiveSource, getJson } from "./data/live";
import { createRecordedSource } from "./data/recorded";
import type { DataSource, Mode, Recording } from "./data/source";
import type { RunInfo } from "./api/types";

class Sources {
  private made = new Map<string, DataSource>();
  constructor(
    readonly mode: Mode,
    readonly actor: string,
    readonly run: string,
  ) {}
  get(recording: Recording): DataSource {
    const key = this.mode === "live" ? "live" : recording;
    let source = this.made.get(key);
    if (!source || source.signal.aborted) {
      source =
        this.mode === "live"
          ? createLiveSource(this.actor, this.run)
          : createRecordedSource(this.actor, recording);
      this.made.set(key, source);
    }
    return source;
  }
  dispose() {
    for (const source of this.made.values()) source.dispose();
    this.made.clear();
  }
}

export type Theme = "light" | "dark";

interface App {
  ready: boolean;
  mode: Mode;
  actor: string;
  run: string;
  runs: RunInfo[] | null;
  apiError: string | null;
  theme: Theme;
  session: string;
  setMode(mode: Mode): void;
  setActor(actor: string): void;
  setRun(run: string): void;
  setTheme(theme: Theme): void;
  refreshRuns(): void;
  source(recording: Recording): DataSource;
}

const Context = createContext<App | null>(null);

export function useApp(): App {
  const app = useContext(Context);
  if (!app) throw new Error("useApp outside AppProvider");
  return app;
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [mode, setModeState] = useState<Mode>("recorded");
  const [actor, setActorState] = useState("nisha");
  const [run, setRunState] = useState("");
  const [runs, setRuns] = useState<RunInfo[] | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [theme, setThemeState] = useState<Theme>("light");
  const [runsTick, setRunsTick] = useState(0);

  const sources = useMemo(() => new Sources(mode, actor, run), [mode, actor, run]);

  // What the browser remembers is read once, before any screen asks for data.
  const restore = useEffectEvent(async () => {
    const asked = new URLSearchParams(window.location.search).get("mode") ?? localStorage.getItem("vaidh.mode");
    const chosen: Mode =
      asked === "live" || asked === "recorded"
        ? asked
        : await getJson(`${API_BASE}/api/health`, { signal: AbortSignal.timeout(1500) })
            .then((): Mode => "live")
            .catch((): Mode => "recorded");
    setModeState(chosen);
    setActorState(localStorage.getItem("vaidh.actor") ?? "nisha");
    setRunState(localStorage.getItem("vaidh.run") ?? "");
    setThemeState(document.documentElement.classList.contains("dark") ? "dark" : "light");
    setReady(true);
  });
  useEffect(() => {
    // Deferred a tick: the remembered choices are applied after the first paint.
    queueMicrotask(() => void restore());
  }, []);

  useEffect(() => {
    if (!ready || mode !== "live") return;
    let on = true;
    getJson<RunInfo[]>(`${API_BASE}/api/runs`)
      .then((found) => {
        if (!on) return;
        setRuns(found);
        setApiError(null);
        setRunState((now) =>
          found.some((r) => r.run === now) ? now : ((found.find((r) => !r.sandbox_of) ?? found[0])?.run ?? ""),
        );
      })
      .catch((error: Error) => {
        if (on) setApiError(error.message);
      });
    return () => {
      on = false;
    };
  }, [ready, mode, runsTick]);

  const app: App = {
    ready,
    mode,
    actor,
    run,
    runs,
    apiError,
    theme,
    session: `${mode}|${actor}|${mode === "live" ? run : ""}`,
    source: (recording) => sources.get(recording),
    setActor(next) {
      if (next === actor) return;
      sources.dispose();
      localStorage.setItem("vaidh.actor", next);
      setActorState(next);
    },
    setMode(next) {
      if (next === mode) return;
      sources.dispose();
      localStorage.setItem("vaidh.mode", next);
      setRuns(null);
      setApiError(null);
      setModeState(next);
    },
    setRun(next) {
      if (next === run) return;
      sources.dispose();
      localStorage.setItem("vaidh.run", next);
      setRunState(next);
    },
    setTheme(next) {
      document.documentElement.classList.toggle("dark", next === "dark");
      localStorage.setItem("vaidh.theme", next);
      setThemeState(next);
    },
    refreshRuns: () => setRunsTick((n) => n + 1),
  };

  return <Context.Provider value={app}>{children}</Context.Provider>;
}
