"use client";

import { CircleDot, Moon, Radio, Sun } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useEffect, type ReactNode } from "react";
import { useApp } from "@/lib/app";
import { useLoad } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { Empty, Loading, Note, Tag } from "./common";
import { Button } from "./ui/button";

const SCREENS = [
  { href: "/", label: "Ask", recording: "story" },
  { href: "/run/", label: "Live run", recording: "story" },
  { href: "/approvals/", label: "Approvals", recording: "story" },
  { href: "/break/", label: "Break it", recording: "window" },
  { href: "/investigation/", label: "Investigation", recording: "investigation" },
  { href: "/time/", label: "Time travel", recording: "window" },
  { href: "/workspace/", label: "Workspace", recording: "story" },
  { href: "/experiments/", label: "Experiments", recording: "story" },
] as const;

export function Shell({ children }: { children: ReactNode }) {
  const app = useApp();
  const path = usePathname();
  const { ready, session } = app;
  // Nothing can be read in live mode until there is a run.
  const noRun = app.mode === "live" && !app.run && !/^\/(workspace|experiments)/.test(path);
  return (
    <div className="flex h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-surface focus:p-2">
        Skip to content
      </a>
      {ready ? <Header /> : <div className="h-12 border-b bg-surface" />}
      {/* The key drops all screen state when the person, run or mode changes. */}
      <main id="main" key={session} className="min-h-0 flex-1 overflow-hidden">
        {!ready ? <Loading /> : noRun ? <NoRun /> : <Suspense fallback={<Loading />}>{children}</Suspense>}
      </main>
    </div>
  );
}

function NoRun() {
  const { apiError, runs } = useApp();
  if (apiError) {
    return <Empty title="Disconnected">The API cannot be reached. Start it, or switch to the recorded run.</Empty>;
  }
  if (runs === null) return <Loading what="Looking for runs" />;
  return <Empty title="No run yet">Start a run first, or switch to the recorded run.</Empty>;
}

function Header() {
  const app = useApp();
  const path = usePathname();
  const screen = SCREENS.find((s) => s.href === path || s.href === `${path}/`) ?? SCREENS[0];
  const source = app.source(screen.recording);
  const live = app.mode === "live";
  const people = useLoad(source, `actors:${live && !app.run}`, (s) =>
    live && !app.run ? Promise.resolve([]) : s.actors(),
  );
  const info = useLoad(source, `run:${screen.recording}`, (s) =>
    live && !app.run ? Promise.resolve(null) : s.runInfo(),
  );
  const me = people.data?.find((p) => p.actor_id === app.actor);
  // A remembered person may not be part of the run now open.
  const fallback = people.data?.length && !me ? people.data[0]!.actor_id : null;
  const { setActor } = app;
  useEffect(() => {
    if (fallback) setActor(fallback);
  }, [fallback, setActor]);

  return (
    <header className="border-b bg-surface">
      <div className="flex h-12 items-center gap-3 px-4">
        <span className="font-semibold tracking-tight">VAIDH</span>
        <nav aria-label="Screens" className="flex h-full items-stretch">
          {SCREENS.map((s) => (
            <Link
              key={s.href}
              href={s.href}
              aria-current={s === screen ? "page" : undefined}
              className={cn(
                "flex items-center border-b-2 px-2 whitespace-nowrap",
                s === screen
                  ? "border-primary font-medium"
                  : "border-transparent text-muted-foreground hover:text-foreground",
              )}
            >
              {s.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-3">
          <label className="flex items-center gap-1.5">
            <span className="text-muted-foreground">Viewing as</span>
            <select
              value={app.actor}
              onChange={(e) => app.setActor(e.target.value)}
              className="w-[22rem]"
              aria-label="Viewing as"
            >
              {!me && <option value={app.actor}>{app.actor}</option>}
              {people.data?.map((p) => (
                <option key={p.actor_id} value={p.actor_id}>
                  {p.name} · {p.role}
                </option>
              ))}
            </select>
          </label>
          <div role="group" aria-label="Data mode" className="flex rounded-sm border">
            {(["recorded", "live"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                aria-pressed={app.mode === mode}
                onClick={() => app.setMode(mode)}
                className={cn(
                  "h-8 px-2.5 capitalize",
                  app.mode === mode ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted",
                )}
              >
                {mode}
              </button>
            ))}
          </div>
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={() => app.setTheme(app.theme === "light" ? "dark" : "light")}
            aria-label={app.theme === "light" ? "Use dark theme" : "Use light theme"}
          >
            {app.theme === "light" ? <Moon /> : <Sun />}
          </Button>
        </div>
      </div>
      <div className="flex h-8 items-center gap-3 border-t px-4 text-xs">
        {live ? (
          <>
            <Tag tone="info" icon={Radio}>
              Live
            </Tag>
            <label className="flex items-center gap-1.5">
              <span className="text-muted-foreground">Run</span>
              <select
                value={app.run}
                onChange={(e) => app.setRun(e.target.value)}
                className="!h-6 max-w-80 text-xs"
                aria-label="Run"
              >
                {app.runs?.map((r) => (
                  <option key={r.run} value={r.run}>
                    {r.run}
                    {r.sandbox_of ? " (sandbox copy)" : ""}
                  </option>
                ))}
              </select>
            </label>
          </>
        ) : (
          <>
            <Tag tone="warn" icon={CircleDot}>
              Recorded run
            </Tag>
            <span className="text-muted-foreground">
              A saved replay with no backend. Nothing is sent or changed.
            </span>
          </>
        )}
        {info.data?.llm_mode === "fake" && (
          <Tag tone="warn">Stand-in model, not a real one</Tag>
        )}
        {info.data && (
          <span className="ml-auto truncate text-muted-foreground">
            {live ? "" : <span className="font-mono">{info.data.run}</span>}
            {info.data.clock && `${live ? "" : " · "}matter clock ${info.data.clock.slice(0, 16).replace("T", " ")}`}
          </span>
        )}
      </div>
      {live && app.apiError && (
        <div className="px-4 pb-2">
          <Note tone="bad">
            Disconnected: {app.apiError}{" "}
            <button type="button" className="underline" onClick={app.refreshRuns}>
              Try again
            </button>
          </Note>
        </div>
      )}
    </header>
  );
}
