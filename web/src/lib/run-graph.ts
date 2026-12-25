// The task graph, the counters and the timeline of one request, read from its trace rows.
import type { TraceRow } from "./api/types";
import { documentName, words } from "./format";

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
}

export function counters(rows: TraceRow[], turn: number): Counters {
  const own = rows.filter((r) => r.turn === turn);
  const sum: Counters = { modelCalls: 0, toolCalls: 0, inputTokens: 0, outputTokens: 0, seconds: 0 };
  for (const row of own) {
    if (row.kind === "llm" && row.name === "reserve") sum.modelCalls++;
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
}

const short = (values: unknown, max = 4) => {
  const items = list(values).map(text);
  return items.length > max ? `${items.slice(0, max).join(", ")} and ${items.length - max} more` : items.join(", ");
};

export function describe(row: TraceRow): Entry {
  const input = bag(row.input);
  const output = bag(row.output);
  const entry = (category: Category, title: string, detail = "", tone: Entry["tone"] = "plain"): Entry => ({
    n: row.n,
    category,
    tone,
    title,
    detail,
    taskId: row.task_id,
  });
  switch (row.kind) {
    case "request":
      return row.name === "started"
        ? entry("state", "Request started", `${text(input.request_id)} from ${text(input.actor)}`)
        : entry("state", "Request finished", words(text(output.outcome) || row.status), output.failure ? "bad" : "ok");
    case "worker":
      return entry("state", `Worker process ${row.name}`, "", row.name === "stopped" ? "warn" : "plain");
    case "plan": {
      const ids = list(output.tasks).map((t) => text(bag(t).id));
      return text(output.name) === "replan" || row.name === "replan"
        ? entry("state", "Replanned", `${ids.join(", ")} because of ${text(output.because)}`, "warn")
        : entry("state", "Plan made", `${ids.length} ${ids.length === 1 ? "task" : "tasks"}`);
    }
    case "task":
      return row.name === "started"
        ? entry("state", `Task ${row.task_id} started`)
        : entry(
            "state",
            `Task ${row.task_id} finished`,
            words(row.status),
            row.status === "done" || row.status === "evidence_only" ? "ok" : "bad",
          );
    case "tool": {
      const about = text(input.doc_id) || text(input.query) || text(input.action_id) || text(input.title);
      const ok = row.status === "ok";
      const found = list(output.passages).length || list(output.records).length;
      const detail = [about, ok ? (found ? `${found} returned` : "") : words(row.status)].filter(Boolean).join(" · ");
      return entry(ok && found ? "evidence" : "tool", row.name, detail, ok ? "plain" : "warn");
    }
    case "llm":
      return row.name === "reserve"
        ? entry("model", "Model call", `${text(input.module)} · ${text(output.mode)}`)
        : entry(
            "model",
            row.status === "ok" ? "Model answered" : "Model call failed",
            row.status === "ok"
              ? `${Number(output.input_tokens ?? 0)} in, ${Number(output.output_tokens ?? 0)} out`
              : text(output.error).split(":")[0]!,
            row.status === "ok" ? "plain" : "bad",
          );
    case "graph":
      return entry(
        "state",
        `${documentName(text(input.doc_id))} version ${String(input.version ?? "")} arrived`,
        list(output.stale).length ? `Made stale: ${short(output.stale)}` : "Nothing made stale",
        list(output.stale).length ? "warn" : "plain",
      );
    case "event":
      if (row.status === "duplicate_delivery_ignored") {
        return entry("check", "Repeated delivery ignored", text(input.delivery_id), "ok");
      }
      return input.milestone
        ? entry("state", "Milestone reached", words(text(input.milestone)))
        : entry("state", `Event ${text(input.event_id)}`.trim(), words(row.name));
    case "approval":
      return entry("state", "Approval recorded", `${text(input.approval_id)} by ${text(input.approver)}`, "ok");
    case "action":
      return entry("state", "Committed", `${text(input.action_id)} to ${text(output.table)}`, "ok");
    case "review":
      return entry("check", "Change reviewed", text(input.reason), output.material ? "warn" : "plain");
    case "memory":
      return entry("check", "Memory not saved", words(row.status), "warn");
    case "report":
      if (row.name === "followup_fields_withheld") {
        return entry("check", "Unsupported detail withheld", short(output.fields), "warn");
      }
      return entry(
        "check",
        row.status === "ok" ? "Results checked" : "Part not verified",
        row.status === "ok" ? "" : short(output.not_verified),
        row.status === "ok" ? "ok" : "warn",
      );
    case "audit":
      if (row.name === "policy_check") {
        const violations = list(output.violations).length;
        return entry("check", "Policy check", violations ? `${violations} violations` : "No violations", violations ? "bad" : "ok");
      }
      if (row.name === "facts_withheld") return entry("check", "Unsupported fact withheld", short(output.fields), "warn");
      return entry("check", "Answer sent back", short(output.problems), "warn");
    case "note":
      return entry("state", "No replan needed", `${text(input.because) || text(output.because)} was already used`);
    default:
      return entry("state", `${words(row.kind)}: ${words(row.name)}`, words(row.status));
  }
}
