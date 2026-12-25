// What breaking a copy of a run should do, and the recorded examples of it.
import type { BreakReport, KillPoint, TraceRow } from "./api/types";
import { capital, words } from "./format";
import { describe, type Entry } from "./run-graph";

/** Expected state and recovery for each point, from the design (docs/DESIGN.md, section 8). */
export const KILL_POINTS: Record<KillPoint, { label: string; expected: string }> = {
  before_proposal_saved: { label: "Before a proposal is saved", expected: "Nothing is saved. The work is planned again." },
  during_proposal: {
    label: "While a proposal is being saved",
    expected: "The whole step or none of it. The same proposal twice is one proposal.",
  },
  before_write: { label: "After approval, before the write", expected: "Nothing is committed. The gate checks again, then writes." },
  before_commit: { label: "Just before the commit", expected: "Nothing is committed. It is safe to try again." },
  after_commit: {
    label: "After the commit, before the reply",
    expected: "One effect. The ledger is read first, so nothing is written twice.",
  },
  after_reply: { label: "After the reply, before finishing", expected: "One effect. It is reported from the ledger." },
  during_memory_write: { label: "While memory is being written", expected: "The whole step or none of it, then done again." },
  during_document_review: { label: "While a document is reviewed", expected: "The whole step or none of it, then done again." },
  parallel_branch: {
    label: "While a parallel branch runs",
    expected: "The other branches keep their saved results. Only the lost one runs again.",
  },
};

/** The tools of the run's gateway. The API does not list them (see web/API_REQUESTS.md). */
export const TOOLS = [
  "apply_action",
  "check_action",
  "list_documents",
  "list_tasks",
  "prepare_action",
  "read_document",
  "read_memory",
  "search_documents",
  "search_library",
  "write_memory",
];

export interface Step {
  key: string;
  title: string;
  detail: string;
  tone: Entry["tone"];
  ts?: string;
}

const stepsFrom = (rows: TraceRow[]): Step[] =>
  rows
    .filter((row) => row.kind !== "llm")
    .map((row) => {
      const entry = describe(row);
      return { key: String(row.n), title: entry.title, detail: entry.detail, tone: entry.tone, ts: row.ts };
    });

export interface Example {
  id: string;
  name: string;
  what: string;
  steps: Step[];
  /** Effects committed during the example. */
  committed: number;
}

const committed = (rows: TraceRow[]) => rows.filter((r) => r.kind === "action" && r.status === "committed").length;

/** Failures and repeats that happened in the recorded story run itself. */
export function storyExamples(trace: TraceRow[]): Example[] {
  const examples: Example[] = [];
  const add = (id: string, name: string, what: string, rows: TraceRow[]) =>
    examples.push({ id, name, what, steps: stepsFrom(rows), committed: committed(rows) });

  const lost = trace.find((r) => r.kind === "tool" && r.status === "timeout");
  if (lost) {
    add(
      "lost-reply",
      "Reply lost after a write",
      "The write was committed but the tool gave no answer, and the worker was restarted. It checked the ledger before doing anything else.",
      trace.filter((r) => r.turn === lost.turn),
    );
  }
  const amended = trace.find((r) => r.kind === "tool" && r.status === "source_changed");
  if (amended) {
    add(
      "amended",
      "Source amended after approval",
      "A new court notice arrived between the approval and the write. The write was refused and a new proposal was prepared.",
      trace.filter((r) => r.turn === amended.turn),
    );
  }
  const repeat = trace.find((r) => r.kind === "event" && r.status === "duplicate_delivery_ignored");
  const delivery = (repeat?.input as { delivery_id?: string } | null)?.delivery_id;
  const request = (repeat?.input as { request_id?: string } | null)?.request_id;
  if (repeat && request) {
    const started = trace.find(
      (r) => r.kind === "request" && (r.input as { request_id?: string } | null)?.request_id === request,
    );
    const first = trace.find(
      (r) => r.kind === "event" && r !== repeat && (r.input as { request_id?: string } | null)?.request_id === request,
    );
    add(
      "resent",
      "The same message delivered twice",
      `Delivery ${delivery} arrived again. It was ignored, so the request ran once.`,
      [...(first ? [first] : []), repeat, ...trace.filter((r) => started && r.turn === started.turn)],
    );
  }
  return examples;
}

/** The recorded sandbox example holds a report but no trace, so its steps are read from the report. */
export function reportSteps(report: BreakReport): Step[] {
  const { change, result } = report;
  const steps: Step[] = [];
  const add = (title: string, detail: string, tone: Step["tone"] = "plain") =>
    steps.push({ key: String(steps.length), title, detail, tone });
  add("Copy made", `${report.run}, from ${change.from_event ? `the state saved at ${change.from_event}` : "the run as it is"}`);
  if (change.kill_worker_at) add("Fault armed", `Kill the worker: ${KILL_POINTS[change.kill_worker_at].label.toLowerCase()}`, "warn");
  if (change.disable_tool) add("Fault armed", `Switch off ${change.disable_tool}`, "warn");
  if (change.amend_document) add("Document amended", change.amend_document.doc_id, "warn");
  if (!result) return steps;
  if (change.kill_worker_at) {
    add(
      result.worker_killed ? "Worker killed" : "Worker not killed",
      result.worker_killed ? "" : "The request never came to that point.",
      result.worker_killed ? "bad" : "plain",
    );
  }
  if (result.workers_used > 1) add("A new worker took over", `${result.workers_used} workers were used`, "ok");
  for (const request of result.requests) {
    add(
      `Request ${request.request_id} ${request.status ?? "ended"}`,
      request.failure ?? capital(words(request.outcome ?? "")),
      request.failure ? "bad" : "ok",
    );
  }
  return steps;
}
