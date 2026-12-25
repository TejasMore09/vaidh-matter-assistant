"use client";

import { useEffect, useState } from "react";
import type { TraceRow } from "./api/types";
import { runPath } from "./data/live";
import type { DataSource } from "./data/source";
import { followStream, type StreamStatus } from "./sse";

/** The rows of a live run, followed over the API's stream. */
export function useLiveTrace(source: DataSource) {
  const [state, setState] = useState<{ source: DataSource; rows: TraceRow[]; busy: boolean; status: StreamStatus }>({
    source,
    rows: [],
    busy: false,
    status: "connecting",
  });

  useEffect(() => {
    if (source.mode !== "live" || !source.run) return;
    const stop = new AbortController();
    const signal = AbortSignal.any([stop.signal, source.signal]);
    const update = (change: (now: typeof state) => Partial<typeof state>) => {
      if (signal.aborted) return;
      setState((now) => {
        const base = now.source === source ? now : { source, rows: [], busy: false, status: "connecting" as const };
        return { ...base, ...change(base) };
      });
    };
    let last = 0;
    update(() => ({ rows: [] }));
    void followStream<TraceRow>({
      url: (after) => runPath(source.run, `/stream?after=${after}`),
      headers: { "X-Actor-Id": source.actor },
      signal,
      onRow: (row) => {
        if (row.n <= last) return;
        last = row.n;
        update((now) => ({ rows: [...now.rows, row] }));
      },
      onRun: (run) => update(() => ({ busy: run.busy })),
      onStatus: (status) => update(() => ({ status })),
    });
    return () => stop.abort();
  }, [source]);

  return state.source === source ? state : { source, rows: [], busy: false, status: "connecting" as const };
}
