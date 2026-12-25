import type * as T from "../api/types";
import { ApiError, type DataSource } from "./source";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

export function runPath(run: string, rest = ""): string {
  return `${API_BASE}/api/runs/${encodeURIComponent(run)}${rest}`;
}

export async function getJson<V>(url: string, init?: RequestInit): Promise<V> {
  let response: Response;
  try {
    response = await fetch(url, { cache: "no-store", ...init });
  } catch (error) {
    if (init?.signal?.aborted) throw error;
    throw new ApiError(0, "The API cannot be reached.");
  }
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail = body && typeof body === "object" && "detail" in body ? body.detail : null;
    throw new ApiError(response.status, typeof detail === "string" ? detail : response.statusText);
  }
  return (await response.json()) as V;
}

export function createLiveSource(actor: string, run: string): DataSource {
  const abort = new AbortController();
  const cache = new Map<string, Promise<unknown>>();
  const headers = { "X-Actor-Id": actor };

  const read = <V>(url: string): Promise<V> => getJson<V>(url, { headers, signal: abort.signal });
  // Records that cannot change are kept; everything that can is read again each time.
  const keep = <V>(url: string): Promise<V> => {
    let found = cache.get(url) as Promise<V> | undefined;
    if (!found) {
      found = read<V>(url);
      found.catch(() => cache.delete(url));
      cache.set(url, found);
    }
    return found;
  };
  const send = <V>(url: string, body: unknown): Promise<V> =>
    getJson<V>(url, {
      method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: abort.signal,
    });
  const q = encodeURIComponent;

  return {
    mode: "live",
    actor,
    run,
    signal: abort.signal,
    dispose() {
      abort.abort();
      cache.clear();
    },
    runInfo: (name = run) => read(runPath(name)),
    actors: () => keep(runPath(run, "/actors")),
    events: () => read(runPath(run, "/events")),
    requests: () => read(runPath(run, "/requests")),
    request: (id) => read(runPath(run, `/requests/${q(id)}`)),
    ask: (text) => send(runPath(run, "/requests"), { text }),
    approvals: () => read(runPath(run, "/approvals")),
    approve: (body) => send(runPath(run, "/approvals"), body),
    state: (event) => read(runPath(run, `/state${event ? `?event=${q(event)}` : ""}`)),
    documents: () => read(runPath(run, "/documents")),
    documentText: (docId, version) =>
      keep(runPath(run, `/documents/${q(docId)}${version ? `?version=${q(version)}` : ""}`)),
    async trace(name = run) {
      const rows: T.TraceRow[] = [];
      for (;;) {
        const after = rows.at(-1)?.n ?? 0;
        const page = await read<T.TraceRow[]>(runPath(name, `/trace?after=${after}&limit=2000`));
        rows.push(...page);
        if (page.length < 2000) return rows;
      }
    },
    judgment: (documentId, version) =>
      keep(runPath(run, `/library/${q(documentId)}${version ? `?version=${q(version)}` : ""}`)),
    tools: () => keep(runPath(run, "/tools")),
    limits: () => keep(runPath(run, "/limits")),
    windows: () => read(runPath(run, "/windows")),
    impact: (docId, version) => read(runPath(run, `/documents/${q(docId)}/impact?version=${q(version)}`)),
    investigations: () => read(runPath(run, "/investigations")),
    investigation: (inquiry) => read(runPath(run, `/investigations/${inquiry}`)),
    missingEvidence: (inquiry) => read(runPath(run, `/missing-evidence?inquiry=${inquiry}`)),
    breakIt: (body) => send(runPath(run, "/break"), body),
    breakReport: (copy) => read(runPath(copy, "/break")),
  };
}
