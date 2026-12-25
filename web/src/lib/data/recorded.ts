// Plays the recorded runs of docs/fixtures, with no backend. Nothing is written: asking answers only
// the recorded questions, and approving or breaking is refused with a plain reason.
import type * as T from "../api/types";
import { ApiError, type DataSource, type Recording } from "./source";

interface StoryFixture {
  run: T.RunInfo;
  actors: T.Person[];
  people: Record<
    string,
    {
      events: T.TimelineEntry[];
      requests: T.RequestView[];
      approvals: T.ApprovalList;
      documents: T.DocumentVersion[];
      trace: T.TraceRow[];
      document_texts: Record<string, string>;
      states: Record<string, Partial<T.MatterState> & Pick<T.MatterState, "event">>;
    }
  >;
}

interface WindowFixture {
  run: T.RunInfo;
  actor: string;
  windows: T.ObservationWindow[];
  impact: Record<string, T.Impact>;
  state: Record<string, T.MatterState>;
  break: { body: T.BreakBody; report: T.BreakReport };
}

interface InvestigationFixture {
  run: T.RunInfo | string;
  actor: string;
  investigations: T.InvestigationInfo[];
  investigation: Record<string, T.Investigation>;
  missing_evidence: T.MissingEvidence;
}

interface Fixtures {
  story: StoryFixture;
  window: WindowFixture;
  investigation: InvestigationFixture;
}

export type FixtureLoader = <K extends Recording>(name: K, signal: AbortSignal) => Promise<Fixtures[K]>;

export const fetchFixture: FixtureLoader = async (name, signal) => {
  const response = await fetch(`/fixtures/${name}_run.json`, { signal });
  if (!response.ok) throw new ApiError(response.status, "The recording could not be loaded.");
  return (await response.json()) as Fixtures[typeof name];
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

  const fixture = <K extends Recording>(name: K): Promise<Fixtures[K]> => {
    let found = cache.get(name) as Promise<Fixtures[K]> | undefined;
    if (!found) {
      found = load(name, abort.signal);
      found.catch(() => cache.delete(name));
      cache.set(name, found);
    }
    return found;
  };
  // Everything handed out below belongs to this person only.
  const mine = async () => {
    const story = await fixture("story");
    const person = story.people[actor];
    if (!person) throw notFound();
    return person;
  };
  const windowRun = async () => {
    const found = await fixture("window");
    if (found.actor !== actor) throw notFound();
    return found;
  };
  const investigationRun = async () => {
    const found = await fixture("investigation");
    if (found.actor !== actor) throw notFound();
    return found;
  };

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
      const { run: info } = await fixture(recording);
      // The investigation recording names its run and nothing else about it.
      return typeof info === "string" ? ({ run: info, clock: null } as unknown as T.RunInfo) : info;
    },
    async actors() {
      return (await fixture("story")).actors;
    },
    async events() {
      if (recording === "window") {
        const { state } = await windowRun();
        return Object.entries(state).map(([event_id, s]) => ({
          seq: s.event.seq ?? 0,
          event_id,
          at: s.event.at,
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
      return (await windowRun()).break.report;
    },
  };
}
