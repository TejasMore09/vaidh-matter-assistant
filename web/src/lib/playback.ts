"use client";

import { useEffect, useState } from "react";

export const SPEEDS = [0.5, 1, 2, 4, 16];

/** Time between two recorded rows as played: the recorded gap, kept between 120 ms and 1.5 s. */
export function gap(rows: { ts?: string }[], next: number, speed: number, floor = 120): number {
  const before = rows[next - 1];
  const after = rows[next];
  const recorded = before?.ts && after?.ts ? Date.parse(after.ts) - Date.parse(before.ts) : 0;
  return Math.min(1500, Math.max(floor, recorded)) / speed;
}

export function usePlayback<Row extends { ts?: string }>(rows: Row[], floor = 120) {
  const [shown, setShown] = useState(1);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState(1);
  const total = rows.length;
  const ended = total > 0 && shown >= total;

  useEffect(() => {
    if (!playing || ended || total === 0) return;
    const timer = setTimeout(() => setShown((n) => n + 1), gap(rows, shown, speed, floor));
    return () => clearTimeout(timer);
  }, [rows, shown, speed, playing, ended, total, floor]);

  return {
    rows: rows.slice(0, shown),
    shown: Math.min(shown, total),
    total,
    ended,
    playing: playing && !ended,
    speed,
    setSpeed,
    toggle() {
      if (ended) setShown(1);
      setPlaying(ended || !playing);
    },
    restart() {
      setShown(1);
      setPlaying(true);
    },
    skipToEnd() {
      setShown(total);
    },
  };
}
