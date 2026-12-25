"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useEffectEvent, useState } from "react";
import { useApp } from "./app";
import type { DataSource } from "./data/source";

export interface Loaded<V> {
  data: V | undefined;
  error: Error | undefined;
  loading: boolean;
  reload(): void;
}

/** Loads one thing from a source. A result belongs to the source and key that asked for it, so a
 *  result for another person is never returned. */
export function useLoad<V>(source: DataSource, key: string, load: (source: DataSource) => Promise<V>): Loaded<V> {
  const [state, setState] = useState<{ source: DataSource; key: string; data?: V; error?: Error }>();
  const [tick, setTick] = useState(0);
  const start = useEffectEvent(() => load(source));
  useEffect(() => {
    let on = true;
    const settle = (part: { data?: V; error?: Error }) => {
      if (on && !source.signal.aborted) setState({ source, key, ...part });
    };
    start().then(
      (data) => settle({ data }),
      (error: Error) => settle({ error }),
    );
    return () => {
      on = false;
    };
  }, [source, key, tick]);
  const current = state && state.source === source && state.key === key ? state : undefined;
  return {
    data: current?.data,
    error: current?.error,
    loading: !current,
    reload: () => setTick((n) => n + 1),
  };
}

/** Selections kept in the address (the export has no dynamic routes). Each is marked with the person
 *  it was made by, and ignored for anyone else. */
export function useSelection() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const { actor } = useApp();
  const theirs = params.get("as") !== null && params.get("as") !== actor;
  return {
    get: (name: string) => (theirs ? null : params.get(name)),
    set(values: Record<string, string | null>) {
      const next = new URLSearchParams(theirs ? undefined : params);
      for (const [name, value] of Object.entries(values)) {
        if (value === null) next.delete(name);
        else next.set(name, value);
      }
      next.set("as", actor);
      router.replace(`${pathname}?${next}`, { scroll: false });
    },
  };
}
