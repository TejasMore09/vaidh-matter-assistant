"use client";

import { Pause, Play, RotateCcw, SkipForward } from "lucide-react";
import { SPEEDS, type usePlayback } from "@/lib/playback";
import { Button } from "./ui/button";

export function PlaybackControls({ play }: { play: ReturnType<typeof usePlayback> }) {
  return (
    <div className="flex items-center gap-2" role="group" aria-label="Playback">
      <Button size="sm" variant="outline" onClick={play.toggle} className="w-24">
        {play.playing ? <Pause /> : <Play />}
        {play.playing ? "Pause" : play.ended ? "Replay" : "Play"}
      </Button>
      <Button size="icon-sm" variant="ghost" onClick={play.restart} aria-label="Restart">
        <RotateCcw />
      </Button>
      <Button size="sm" variant="ghost" onClick={play.skipToEnd} disabled={play.ended}>
        <SkipForward /> Skip to end
      </Button>
      <label className="flex items-center gap-1.5">
        <span className="text-muted-foreground">Speed</span>
        <select value={play.speed} onChange={(e) => play.setSpeed(Number(e.target.value))} aria-label="Speed">
          {SPEEDS.map((s) => (
            <option key={s} value={s}>
              {s}×
            </option>
          ))}
        </select>
      </label>
      <span className="w-28 text-xs text-muted-foreground tabular-nums" data-testid="progress">
        step {play.shown} of {play.total}
      </span>
    </div>
  );
}
