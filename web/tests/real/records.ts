// Everything the API shows one person in one run, read directly, to tell what belongs to others only.
import type { APIRequestContext } from "@playwright/test";

export const PEOPLE = ["nisha", "arjun", "kavya", "dev", "meera", "farah"] as const;
export const RESTRICTED = ["meera", "farah"] as const;

type Json = Record<string, unknown>;

export async function runNames(api: APIRequestContext): Promise<string[]> {
  const found = (await (await api.get("/api/runs")).json()) as { run: string; sandbox_of: string | null }[];
  return found.filter((r) => !r.sandbox_of).map((r) => r.run);
}

/** Every response this person can get from a run, as one list of parsed bodies. */
export async function corpus(api: APIRequestContext, run: string, actor: string): Promise<unknown[]> {
  const bodies: unknown[] = [];
  const get = async (path: string) => {
    const response = await api.get(`/api/runs/${run}${path}`, { headers: { "X-Actor-Id": actor } });
    const body: unknown = await response.json().catch(() => null);
    if (response.ok()) bodies.push(body);
    return response.ok() ? body : null;
  };
  const events = ((await get("/events")) ?? []) as { event_id: string }[];
  for (const path of ["/requests", "/approvals", "/state", "/memory", "/graph", "/windows", "/proposals"]) await get(path);
  for (const event of events) await get(`/state?event=${event.event_id}`);
  for (let after = 0; ; ) {
    const page = ((await get(`/trace?after=${after}&limit=2000`)) ?? []) as { n: number }[];
    if (page.length < 2000) break;
    after = page.at(-1)!.n;
  }
  const documents = ((await get("/documents")) ?? []) as { doc_id: string; label: string }[];
  for (const d of documents) {
    await get(`/documents/${d.doc_id}?version=${d.label}`);
    await get(`/documents/${d.doc_id}/impact?version=${d.label}`);
  }
  const inquiries = ((await get("/investigations")) ?? []) as { inquiry: number }[];
  for (const i of inquiries) await get(`/investigations/${i.inquiry}`);
  if (inquiries.length) await get("/missing-evidence");
  return bodies;
}

/** The strings of a set of bodies that are specific enough to identify a record. */
export function strings(bodies: unknown[]): Set<string> {
  const found = new Set<string>();
  const walk = (value: unknown) => {
    if (typeof value === "string") {
      const text = value.replace(/\s+/g, " ").trim();
      const id = /^(act-|AP-|followup[-:]|claim-|MEM-|NOTE-|hearing-|T-|CAL-|sc-|matter-|O\d\/)/.test(text);
      // A time on the matter's clock is not a record.
      if (!/^\d{4}-\d\d-\d\dT[\d:+.-]+$/.test(text) && (text.length >= 24 || (id && text.length >= 4))) found.add(text);
    } else if (Array.isArray(value)) value.forEach(walk);
    else if (value && typeof value === "object") Object.values(value as Json).forEach(walk);
  };
  walk(bodies);
  return found;
}
