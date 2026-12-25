// Plays recorded runs (scripts/copy-fixtures.mjs), with no backend. One file for each person. Nothing is written: asking answers only
// the recorded questions, and approving or breaking is refused with a plain reason.
import type * as T from "../api/types";
import { ApiError, type BreakRecord, type DataSource, type Recording } from "./source";

interface StoryFixture {
  run: T.RunInfo;
  actors: T.Person[];
  /** Present in recordings made with scripts/record.py. */
  tools?: T.ToolInfo[];
  limits?: T.RunLimits;
}

interface PersonFixture {
  events: T.TimelineEntry[];
  requests: T.RequestView[];
  approvals: T.ApprovalList;
  documents: T.DocumentVersion[];
  trace: T.TraceRow[];
  document_texts: Record<string, string>;
  states: Record<string, Partial<T.MatterState> & Pick<T.MatterState, "event">>;
}

interface WindowFixture {
  run: T.RunInfo;
  actor: string;
  windows: T.ObservationWindow[];
  impact: Record<string, T.Impact>;
  state: Record<string, T.MatterState>;
  break?: {
    body: T.BreakBody;
    report: T.BreakReport;
    rows?: T.TraceRow[];
    original?: BreakRecord["original"];
  };
}

interface InvestigationFixture {
  run: T.RunInfo | string;
  actor: string;
  investigations: T.InvestigationInfo[];
  investigation: Record<string, T.Investigation>;
  missing_evidence: T.MissingEvidence;
}

/** Gets one file of the split recording, by its name without ".json". */
export type FixtureLoader = (name: string, signal: AbortSignal) => Promise<unknown>;

export const fetchFixture: FixtureLoader = async (name, signal) => {
  const response = await fetch(`/fixtures/${name}.json`, { signal });
  if (!response.ok) throw new ApiError(response.status, "The recording could not be loaded.");
  return response.json() as Promise<unknown>;
};

const RECORDED_ONLY = "This is a recorded run. Nothing is sent from it.";
const notFound = () => new ApiError(404, "No such record is available to you.");

/** States leave out lists that did not change since the event before; carry them forward. */
export function carryForward(
  states: Record<string, Partial<T.MatterState> & Pick<T.MatterState, "event">>,
  event?: string,
): T.MatterState {
  const ordered = Object.entries(states).sort(([, a], [, b]) => (a.event.seq ?? 0) - (b.event.seq ?? 0));
  const state: Record<string, unknown> = {};
  for (const [name, part] of ordered) {
    Object.assign(state, part);
    if (name === event) return state as unknown as T.MatterState;
  }
  if (event) throw notFound();
  return state as unknown as T.MatterState;
}

export function createRecordedSource(
  actor: string,
  recording: Recording,
  load: FixtureLoader = fetchFixture,
): DataSource {
  const abort = new AbortController();
  const cache = new Map<string, Promise<unknown>>();

  const fixture = <T>(name: string): Promise<T> => {
    let found = cache.get(name) as Promise<T> | undefined;
    if (!found) {
      found = load(name, abort.signal) as Promise<T>;
      found.catch(() => cache.delete(name));
      cache.set(name, found);
    }
    return found;
  };
  const story = () => fixture<StoryFixture>("story");
  // Only the files of this person are ever asked for.
  const mine = async () => {
    if (!(await story()).actors.some((a) => a.actor_id === actor)) throw notFound();
    return fixture<PersonFixture>(`story.${actor}`);
  };
  /** A recording of one person: nothing of it is fetched for anyone else. */
  const own = async <T>(name: "window" | "investigation"): Promise<T> => {
    if ((await fixture<{ actor: string }>(name)).actor !== actor) throw notFound();
    return fixture<T>(`${name}.${actor}`);
  };
  const windowRun = () => own<WindowFixture>("window");
  const investigationRun = () => own<InvestigationFixture>("investigation");

  return {
    mode: "recorded",
    actor,
    run: recording,
    signal: abort.signal,
    dispose() {
      abort.abort();
      cache.clear();
    },
    async runInfo() {
      const { run: info } = await fixture<{ run: T.RunInfo | string }>(recording);
      // The investigation recording names its run and nothing else about it.
      return typeof info === "string" ? ({ run: info, clock: null } as unknown as T.RunInfo) : info;
    },
    async actors() {
      return (await story()).actors;
    },
    async events() {
      if (recording === "window") {
        const { state } = await windowRun();
        // The recording of the changes holds no event types. They are taken from the story recording
        // where it has the same event at the same time.
        const told = (await mine()).events;
        return Object.entries(state).map(([event_id, s]) => ({
          seq: s.event.seq ?? 0,
          event_id,
          at: s.event.at,
          type: told.find((e) => e.event_id === event_id && e.at === s.event.at)?.type,
        }));
      }
      return (await mine()).events;
    },
    async requests() {
      return (await mine()).requests;
    },
    async request(id) {
      const found = (await mine()).requests.find((r) => r.request_id === id);
      if (!found) throw notFound();
      return found;
    },
    async ask() {
      throw new ApiError(409, RECORDED_ONLY);
    },
    async approvals() {
      return (await mine()).approvals;
    },
    async approve() {
      throw new ApiError(409, RECORDED_ONLY);
    },
    async state(event) {
      if (recording === "window") {
        const { state } = await windowRun();
        const found = event ? state[event] : Object.values(state).at(-1);
        if (!found) throw notFound();
        return found;
      }
      return carryForward((await mine()).states, event);
    },
    async documents() {
      if (recording === "window") return Object.values((await windowRun()).state).at(-1)?.documents ?? [];
      return (await mine()).documents;
    },
    async documentText(docId, version) {
      const person = await mine();
      const line = person.documents
        .filter((d) => d.doc_id === docId && (!version || version === d.label || version === String(d.version)))
        .at(-1);
      const text = line && person.document_texts[`${line.doc_id}@${line.label}`];
      if (!line || text === undefined) throw notFound();
      return { ...line, text };
    },
    async trace() {
      return (await mine()).trace;
    },
    // The text of judgments is not copied into a recording: the recorded passage is shown instead.
    async judgment() {
      return null;
    },
    async tools() {
      return (await story()).tools ?? [];
    },
    async limits() {
      return (await story()).limits ?? null;
    },
    async windows() {
      return (await windowRun()).windows;
    },
    async impact(docId, version) {
      const found = (await windowRun()).impact[`${docId}@${version}`];
      if (!found) throw notFound();
      return found;
    },
    async investigations() {
      return (await investigationRun()).investigations;
    },
    async investigation(inquiry) {
      const found = (await investigationRun()).investigation[String(inquiry)];
      if (!found) throw notFound();
      return found;
    },
    async missingEvidence() {
      return (await investigationRun()).missing_evidence;
    },
    async breakIt() {
      throw new ApiError(409, RECORDED_ONLY);
    },
    async breakReport() {
      const example = (await windowRun()).break;
      if (!example) throw notFound();
      return { ...example.report, rows: example.rows, original: example.original };
    },
  };
}
