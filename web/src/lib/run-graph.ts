// The task graph, the counters and the timeline of one request, read from its trace rows.
import type { TraceRow } from "./api/types";
import { capital, documentName, words } from "./format";

export type TaskStatus = "waiting" | "running" | "done" | "failed" | "not_run";

export interface ToolUse {
  n: number;
  name: string;
  status: string;
  input: Record<string, unknown>;
  output: unknown;
}

export interface Task {
  id: string;
  title: string;
  deliverable: string;
  dependsOn: string[];
  planned: string[];
  status: TaskStatus;
  replanned: string | null;
  sources: string[];
  result: string | null;
  seconds: number | null;
  calls: ToolUse[];
  modelCalls: number;
  /** Model calls that reused a saved answer: the task's time then says nothing about speed. */
  reused: number;
}

type Bag = Record<string, unknown>;
const bag = (value: unknown): Bag => (value && typeof value === "object" ? (value as Bag) : {});
const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const text = (value: unknown): string => (typeof value === "string" ? value : "");

/** The rows of one request, led by what happened since the request before it. */
export function rowsOfTurn(trace: TraceRow[], turn: number): TraceRow[] {
  const own = trace.filter((r) => r.turn === turn);
  const first = own[0]?.n;
  if (first === undefined) return [];
  const last = own.at(-1)!.n;
  const before = trace.filter((r) => r.turn > 0 && r.turn < turn && r.n < first).at(-1)?.n ?? 0;
  return trace.filter((r) => r.n > before && r.n <= last && (r.turn === turn || r.turn === 0));
}

export function buildTasks(rows: TraceRow[]): { tasks: Task[]; stopCondition: string | null; finished: boolean } {
  const tasks = new Map<string, Task>();
  let stopCondition: string | null = null;
  let finished = false;
  for (const row of rows) {
    const output = bag(row.output);
    if (row.kind === "plan") {
      const replan = text(output.name) === "replan" || row.name === "replan";
      stopCondition = text(output.stop_condition) || stopCondition;
      for (const raw of list(output.tasks)) {
        const planned = bag(raw);
        const id = text(planned.id);
        const before = tasks.get(id);
        tasks.set(id, {
          id,
          title: text(planned.title),
          deliverable: text(planned.deliverable),
          dependsOn: list(planned.depends_on).map(text),
          planned: list(planned.tool_calls).map((c) => text(bag(c).tool)),
          status: "waiting",
          replanned: replan ? text(output.because) || "new information" : null,
          sources: before?.sources ?? [],
          result: null,
          seconds: null,
          calls: before?.calls ?? [],
          modelCalls: before?.modelCalls ?? 0,
          reused: before?.reused ?? 0,
        });
      }
    }
    const task = row.task_id ? tasks.get(row.task_id) : undefined;
    if (task && row.kind === "task" && row.name === "started") task.status = "running";
    if (task && row.kind === "task" && row.name === "finished") {
      task.status = row.status === "done" || row.status === "evidence_only" ? "done" : "failed";
      task.result = row.status;
      task.sources = list(output.sources).map(text);
      task.seconds = row.started && row.ended ? row.ended - row.started : null;
    }
    if (task && row.kind === "llm" && row.name === "reserve") {
      task.modelCalls++;
      if (output.mode === "replayed") task.reused++;
    }
    if (task && row.kind === "tool") {
      task.calls.push({ n: row.n, name: row.name, status: row.status, input: bag(row.input), output: row.output });
    }
    if (row.kind === "request" && row.name === "finished") {
      finished = true;
      for (const open of tasks.values()) {
        if (open.status === "running") open.status = "failed";
        else if (open.status === "waiting") open.status = "not_run";
      }
    }
  }
  return { tasks: [...tasks.values()], stopCondition, finished };
}

const callKey = (row: TraceRow) => `${row.turn}:${String(bag(row.input).call_id)}`;

/** The model calls that reused a saved answer instead of asking the model. */
export function reusedCalls(rows: TraceRow[]): Set<string> {
  const found = rows.filter((r) => r.kind === "llm" && r.name === "reserve" && bag(r.output).mode === "replayed");
  return new Set(found.map(callKey));
}

/** Columns by dependency depth: tasks in one column can run at the same time. */
export function levels(tasks: { id: string; dependsOn: string[] }[]): string[][] {
  const depth = new Map<string, number>();
  const of = (id: string, seen: Set<string>): number => {
    const known = depth.get(id);
    if (known !== undefined) return known;
    const task = tasks.find((t) => t.id === id);
    if (!task || seen.has(id)) return -1;
    seen.add(id);
    const value = 1 + Math.max(-1, ...task.dependsOn.map((d) => of(d, seen)));
    depth.set(id, value);
    return value;
  };
  const columns: string[][] = [];
  for (const task of tasks) (columns[of(task.id, new Set())] ??= []).push(task.id);
  return Array.from(columns, (column) => column ?? []);
}

export interface Counters {
  modelCalls: number;
  toolCalls: number;
  inputTokens: number;
  outputTokens: number;
  seconds: number;
  reused: number;
}

export function counters(rows: TraceRow[], turn: number): Counters {
  const own = rows.filter((r) => r.turn === turn);
  const sum: Counters = { modelCalls: 0, toolCalls: 0, inputTokens: 0, outputTokens: 0, seconds: 0, reused: 0 };
  for (const row of own) {
    if (row.kind === "llm" && row.name === "reserve") {
      sum.modelCalls++;
      if (bag(row.output).mode === "replayed") sum.reused++;
    }
    if (row.kind === "llm" && row.name === "report") {
      sum.inputTokens += Number(bag(row.output).input_tokens ?? 0);
      sum.outputTokens += Number(bag(row.output).output_tokens ?? 0);
    }
    if (row.kind === "tool") sum.toolCalls++;
  }
  const first = own[0];
  const last = own.at(-1);
  if (first && last) sum.seconds = Math.max(0, (Date.parse(last.ts) - Date.parse(first.ts)) / 1000);
  return sum;
}

/** Calls allowed per request, as the run's own start row states them: [model calls, tool calls]. */
export function callLimits(trace: TraceRow[]): [number, number] | null {
  const limits = list(bag(trace.find((r) => r.kind === "run" && r.name === "start")?.output).limits_per_request);
  return typeof limits[0] === "number" && typeof limits[1] === "number" ? [limits[0], limits[1]] : null;
}

export type Category = "tool" | "evidence" | "state" | "model" | "check";

export interface Entry {
  n: number;
  category: Category;
  tone: "plain" | "ok" | "warn" | "bad";
  title: string;
  detail: string;
  taskId: string | null;
  /** Internal IDs behind the words, for a tooltip. */
  tip: string;
}

/** "t2" to "Task 2". */
export const taskName = (id: string) => `Task ${id.replace(/^t(?=\d)/, "")}`;

const short = (values: unknown, max = 4) => {
  const items = list(values).map((v) => words(text(v)));
  return items.length > max ? `${items.slice(0, max).join(", ")} and ${items.length - max} more` : items.join(", ");
};

const STALE: Record<string, [string, string]> = {
  plan_task: ["planned task", "planned tasks"],
  item: ["point of the brief", "points of the brief"],
  artifact: ["saved work", "saved works"],
  claim: ["research claim", "research claims"],
  followup: ["agreed step", "agreed steps"],
  memory: ["memory note", "memory notes"],
  proposal: ["proposed action", "proposed actions"],
  approval: ["approval", "approvals"],
};

/** "item:a, item:b" to "2 points of the brief". */
function tally(refs: unknown): string {
  const kinds = new Map<string, number>();
  for (const ref of list(refs)) {
    const kind = text(ref).split(":")[0]!;
    kinds.set(kind, (kinds.get(kind) ?? 0) + 1);
  }
  return [...kinds].map(([kind, n]) => `${n} ${STALE[kind]?.[n === 1 ? 0 : 1] ?? words(kind)}`).join(", ");
}

const EVENTS: Record<string, string> = {
  deliver_request: "Request delivered",
  redeliver_request: "Request delivered again",
  add_documents: "Documents added",
  reminder_approval: "Approval given",
};

const RUN_ROWS: Record<string, string> = {
  start: "Run started",
  code: "Code version noted",
  finish: "Results recorded",
  stopped: "Run closed",
};

/** The titles of the actions named in a trace, by action ID. */
export function actionNames(rows: TraceRow[]): Map<string, string> {
  const names = new Map<string, string>();
  for (const row of rows) {
    const output = bag(row.output);
    if (row.kind === "tool" && row.name === "prepare_action") {
      const title = text(bag(row.input).title);
      if (title && output.action_id) names.set(text(output.action_id), title);
    }
    if (row.kind === "approval") {
      const title = list(output.answers_proposals).map((id) => names.get(text(id))).find(Boolean);
      if (title) names.set(text(output.action_id), title);
    }
  }
  return names;
}

export interface Told {
  /** Calls that reused a saved answer, from reusedCalls(). */
  reused?: Set<string>;
  /** Action titles, from actionNames(). */
  actions?: Map<string, string>;
}

export function describe(row: TraceRow, told: Told = {}): Entry {
  const input = bag(row.input);
  const output = bag(row.output);
  const reused = told.reused ?? new Set<string>();
  const action = (id: string) => told.actions?.get(id) ?? "the approved action";
  const entry = (category: Category, title: string, detail = "", tone: Entry["tone"] = "plain", tip = ""): Entry => ({
    n: row.n,
    category,
    tone,
    title,
    detail,
    tip,
    taskId: row.task_id,
  });
  switch (row.kind) {
    case "request":
      return row.name === "started"
        ? entry("state", "Request started", `From ${capital(text(input.actor))}`, "plain", text(input.request_id))
        : entry("state", "Request finished", capital(words(text(output.outcome) || row.status)), output.failure ? "bad" : "ok");
    case "worker":
      return entry("state", `Worker process ${row.name}`, "", row.name === "stopped" ? "warn" : "plain");
    case "plan": {
      const ids = list(output.tasks).map((t) => text(bag(t).id));
      return text(output.name) === "replan" || row.name === "replan"
        ? entry("state", "Replanned", `${ids.map(taskName).join(", ")} because of ${documentName(text(output.because))}`, "warn")
        : entry("state", "Plan made", `${ids.length} ${ids.length === 1 ? "task" : "tasks"}`);
    }
    case "task":
      return row.name === "started"
        ? entry("state", `${taskName(row.task_id ?? "")} started`)
        : entry(
            "state",
            `${taskName(row.task_id ?? "")} finished`,
            capital(words(row.status)),
            row.status === "done" || row.status === "evidence_only" ? "ok" : "bad",
          );
    case "tool": {
      const ok = row.status === "ok";
      const found = list(output.passages).length || list(output.records).length;
      const id = text(input.action_id);
      const about = text(input.doc_id)
        ? documentName(text(input.doc_id))
        : text(input.query)
          ? `“${text(input.query)}”`
          : id
            ? action(id)
            : text(input.title);
      const detail = [about, ok ? (found ? `${found} returned` : "") : words(row.status)].filter(Boolean).join(" · ");
      return entry(ok && found ? "evidence" : "tool", capital(words(row.name)), detail, ok ? "plain" : "warn", id || text(input.doc_id));
    }
    case "llm":
      return row.name === "reserve"
        ? entry(
            "model",
            "Model call",
            [capital(words(text(input.module))), output.mode === "replayed" ? "reused answer" : ""].filter(Boolean).join(" · "),
          )
        : entry(
            "model",
            row.status === "ok" ? "Model answered" : "Model call failed",
            row.status === "ok"
              ? `${Number(output.input_tokens ?? 0)} in, ${Number(output.output_tokens ?? 0)} out${reused.has(callKey(row)) ? " · reused answer" : ""}`
              : text(output.error).split(":")[0]!,
            row.status === "ok" ? "plain" : "bad",
          );
    case "graph":
      return entry(
        "state",
        `${documentName(text(input.doc_id))} version ${String(input.version ?? "")} arrived`,
        list(output.stale).length ? `Made stale: ${tally(output.stale)}` : "Nothing made stale",
        list(output.stale).length ? "warn" : "plain",
        list(output.stale).map(text).join(", "),
      );
    case "event": {
      if (row.status === "duplicate_delivery_ignored") {
        return entry("check", "Repeated delivery ignored", "", "ok", text(input.delivery_id));
      }
      const type = text(input.type);
      return input.milestone
        ? entry("state", "Milestone reached", capital(words(text(input.milestone))))
        : entry("state", EVENTS[type] ?? capital(words(type || row.name)), "", "plain", text(input.event_id));
    }
    case "approval":
      return entry(
        "state",
        "Approval recorded",
        `${action(text(output.action_id))} · by ${capital(text(input.approver))}`,
        "ok",
        text(input.approval_id),
      );
    case "action":
      return entry(
        "state",
        "Committed",
        `${action(text(input.action_id))} · in the ${words(text(output.table))}`,
        "ok",
        text(input.action_id),
      );
    case "review":
      return entry("check", "Change reviewed", text(input.reason), output.material ? "warn" : "plain");
    case "memory":
      return entry("check", "Memory not saved", capital(words(row.status)), "warn");
    case "report":
      if (row.name === "followup_fields_withheld") {
        return entry("check", "Unsupported detail withheld", short(output.fields), "warn");
      }
      return entry(
        "check",
        row.status === "ok" ? "Results checked" : "Part not verified",
        row.status === "ok" ? "" : capital(short(output.not_verified)),
        row.status === "ok" ? "ok" : "warn",
      );
    case "audit":
      if (row.name === "policy_check") {
        const violations = list(output.violations).length;
        return entry("check", "Policy check", violations ? `${violations} violations` : "No violations", violations ? "bad" : "ok");
      }
      if (row.name === "facts_withheld") return entry("check", "Unsupported fact withheld", capital(short(output.fields)), "warn");
      return entry(
        "check",
        "Answer sent back",
        list(output.problems)
          .map((p) => capital(text(p).replace(/^followup \S+:/, "an agreed step:")))
          .join("; "),
        "warn",
      );
    case "note":
      return entry("state", "No replan needed", `${documentName(text(input.because) || text(output.because))} was already used`);
    case "commitment": {
      const from = text(input.source) ? documentName(text(input.source)) : "";
      return row.name === "listed"
        ? entry("state", "Agreed steps listed", [from, `${Number(output.saved ?? 0)} saved`].filter(Boolean).join(" · "), "plain", text(input.source))
        : entry("check", "List of agreed steps sent back", from, "warn", text(input.source));
    }
    case "run":
      return entry("state", RUN_ROWS[row.name] ?? `Run ${words(row.name)}`);
    default:
      return entry("state", capital(`${words(row.kind)} ${words(row.name)}`), row.status === "ok" ? "" : words(row.status));
  }
}
