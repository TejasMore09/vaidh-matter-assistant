"use client";

import {
  CircleCheckBig,
  Cpu,
  FileSearch,
  GitCommitHorizontal,
  Unplug,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { RequestView, TraceRow } from "@/lib/api/types";
import { useApp } from "@/lib/app";
import type { DataSource } from "@/lib/data/source";
import { words } from "@/lib/format";
import { useLoad, useSelection } from "@/lib/hooks";
import { useLiveTrace } from "@/lib/live-trace";
import { usePlayback } from "@/lib/playback";
import { buildTasks, callLimits, counters, describe, rowsOfTurn, type Category, type Task } from "@/lib/run-graph";
import { cn } from "@/lib/utils";
import { Empty, Heading, Loading, Note, Problem, Tag } from "../common";
import { PlaybackControls } from "../playback-controls";
import { TASK_STATUS, TaskGraph } from "../task-graph";

/** Seconds allowed for one request in a living matter (config/default.toml; the API does not send it). */
const SECONDS_LIMIT = 900;

export function RunScreen() {
  const app = useApp();
  const data = app.source("story");
  const selection = useSelection();
  const live = data.mode === "live";
  const stream = useLiveTrace(data);
  const recorded = useLoad(data, `trace:${data.mode}`, (s) => (s.mode === "live" ? Promise.resolve([]) : s.trace()));
  // A new request in a live run shows up as a new turn in the stream.
  const newest = stream.rows.reduce((turn, row) => Math.max(turn, row.turn), 0);
  const requests = useLoad(data, `requests:${newest}:${stream.busy}`, (s) => s.requests());

  const chosen = selection.get("request");
  const request =
    requests.data?.find((r) => r.request_id === chosen) ??
    (chosen ? undefined : live ? requests.data?.at(-1) : requests.data?.[0]);
  const all = live ? stream.rows : (recorded.data ?? []);

  if (requests.error) return <Problem error={requests.error} onRetry={requests.reload} />;
  if (recorded.error) return <Problem error={recorded.error} onRetry={recorded.reload} />;
  if (!requests.data || (!live && !recorded.data)) return <Loading what="Opening the run" />;
  if (!request) {
    return (
      <Empty title={chosen ? "Not available" : "Nothing has run yet"}>
        {chosen ? "No such request is available to you." : "Ask a question and the work on it will be shown here."}
      </Empty>
    );
  }

  const picker = (
    <label className="flex min-w-0 items-center gap-2">
      <span className="text-muted-foreground">Request</span>
      <select
        value={request.request_id}
        onChange={(e) => selection.set({ request: e.target.value })}
        className="w-96"
        aria-label="Request"
      >
        {requests.data.map((r) => (
          <option key={r.request_id} value={r.request_id}>
            {r.request_id} · {r.text}
          </option>
        ))}
      </select>
    </label>
  );
  const rows = rowsOfTurn(all, request.turn);
  return live ? (
    <LiveRun
      key={request.request_id}
      data={data}
      request={request}
      rows={rows}
      all={all}
      picker={picker}
      status={stream.status}
      busy={stream.busy}
    />
  ) : (
    <RecordedRun key={request.request_id} data={data} request={request} rows={rows} all={all} picker={picker} />
  );
}

interface RunProps {
  data: DataSource;
  request: RequestView;
  rows: TraceRow[];
  all: TraceRow[];
  picker: ReactNode;
}

function RecordedRun(props: RunProps) {
  const play = usePlayback(props.rows);
  const controls = <PlaybackControls play={play} />;
  return <RunView {...props} rows={play.rows} controls={controls} following={play.playing} />;
}

function LiveRun({ status, busy, ...props }: RunProps & { status: string; busy: boolean }) {
  const controls = (
    <div role="status" className="flex items-center gap-2">
      {status === "disconnected" ? (
        <Tag tone="bad" icon={Unplug}>
          Disconnected, reconnecting
        </Tag>
      ) : status === "refused" ? (
        <Tag tone="bad">The stream was refused</Tag>
      ) : status === "connecting" ? (
        <Tag tone="muted">Connecting</Tag>
      ) : (
        <Tag tone={busy ? "info" : "ok"}>{busy ? "Working" : "Connected, idle"}</Tag>
      )}
    </div>
  );
  return <RunView {...props} controls={controls} following={busy} />;
}

function RunView({ data, request, rows, all, picker, controls, following }: RunProps & { controls: ReactNode; following: boolean }) {
  const [picked, setPicked] = useState<string | null>(null);
  const { tasks, stopCondition, finished } = buildTasks(rows);
  const count = counters(rows, request.turn);
  const limits = callLimits(all);
  const selected =
    tasks.find((t) => t.id === picked) ?? tasks.find((t) => t.status === "running") ?? tasks.at(0) ?? null;

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b bg-surface px-4 py-2">
        {picker}
        {controls}
        <Link className="text-primary underline" href={`/?request=${request.request_id}&as=${data.actor}`}>
          Read the answer
        </Link>
      </div>
      <dl className="grid grid-cols-4 divide-x border-b bg-surface" aria-label="Use against the budget">
        <Meter label="Model calls" value={count.modelCalls} limit={limits?.[0]} />
        <Meter label="Tool calls" value={count.toolCalls} limit={limits?.[1]} />
        <Meter
          label="Tokens"
          value={count.inputTokens + count.outputTokens}
          note={`${count.inputTokens.toLocaleString("en-IN")} in, ${count.outputTokens.toLocaleString("en-IN")} out · no token limit`}
        />
        <Meter label="Time, seconds" value={Math.round(count.seconds)} limit={SECONDS_LIMIT} />
      </dl>
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_400px] 2xl:grid-cols-[minmax(0,1fr)_480px]">
        <div className="flex min-h-0 flex-col">
          <section aria-label="Task graph" className="flex h-[46%] min-h-56 flex-col border-b">
            <Heading
              aside={
                finished ? (
                  <Tag tone={request.failure ? "bad" : "ok"}>{request.failure ? "Stopped with a failure" : "Finished"}</Tag>
                ) : (
                  <Tag tone="info">In progress</Tag>
                )
              }
            >
              Plan
            </Heading>
            {stopCondition && (
              <p className="truncate border-b px-4 py-1 text-xs text-muted-foreground" title={stopCondition}>
                Stops when: {stopCondition}
              </p>
            )}
            <div className="min-h-0 flex-1">
              {tasks.length ? (
                <TaskGraph tasks={tasks} selected={selected?.id ?? null} onSelect={setPicked} />
              ) : (
                <Empty title="No plan yet">Tasks appear here when the plan is made.</Empty>
              )}
            </div>
          </section>
          <TaskDetail task={selected} tasks={tasks} />
        </div>
        <Timeline rows={rows} following={following} onTask={setPicked} />
      </div>
    </div>
  );
}

function Meter({ label, value, limit, note }: { label: string; value: number; limit?: number; note?: string }) {
  const share = limit ? Math.min(1, value / limit) : 0;
  return (
    <div className="px-4 py-1.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="tabular-nums">
        <span className="text-base font-semibold">{value.toLocaleString("en-IN")}</span>
        {limit !== undefined && <span className="text-muted-foreground"> of {limit}</span>}
        {limit !== undefined && (
          <span aria-hidden className="mt-0.5 block h-1 bg-muted">
            <span
              className={cn("block h-full", share >= 0.8 ? "bg-warn" : "bg-primary")}
              style={{ width: `${share * 100}%` }}
            />
          </span>
        )}
        {note && <span className="block text-xs text-muted-foreground">{note}</span>}
      </dd>
    </div>
  );
}

function TaskDetail({ task, tasks }: { task: Task | null; tasks: Task[] }) {
  if (!task) {
    return (
      <section aria-label="Selected task" className="min-h-0 flex-1">
        <Heading>Selected task</Heading>
      </section>
    );
  }
  const usedBy = tasks.filter((t) => t.dependsOn.includes(task.id)).map((t) => t.id);
  const status = TASK_STATUS[task.status];
  return (
    <section aria-label="Selected task" className="flex min-h-0 flex-1 flex-col bg-surface">
      <Heading aside={<span className={cn("text-xs font-semibold", status.text)}>{status.word}</span>}>
        Task {task.id}
      </Heading>
      <div className="min-h-0 flex-1 space-y-3 overflow-auto px-4 py-3" tabIndex={0} aria-label={`Details of task ${task.id}`}>
        <p className="font-medium">{task.title}</p>
        {task.replanned && <Note tone="warn">Planned again because of {task.replanned}.</Note>}
        <dl className="grid grid-cols-[120px_1fr] gap-x-3 gap-y-1">
          <dt className="text-muted-foreground">Depends on</dt>
          <dd>{task.dependsOn.join(", ") || "Nothing: it can start at once"}</dd>
          <dt className="text-muted-foreground">Needed by</dt>
          <dd>{usedBy.join(", ") || "No other task"}</dd>
          <dt className="text-muted-foreground">Planned tools</dt>
          <dd className="font-mono text-xs">{task.planned.join(", ") || "none"}</dd>
          <dt className="text-muted-foreground">Delivers</dt>
          <dd>{words(task.deliverable)}</dd>
          <dt className="text-muted-foreground">Sources read</dt>
          <dd>{task.sources.join(", ") || "None recorded yet"}</dd>
          <dt className="text-muted-foreground">Result</dt>
          <dd>{task.result ? words(task.result) : "Not finished"}</dd>
        </dl>
        {task.calls.length > 0 && (
          <table className="w-full table-fixed border-t text-xs">
            <caption className="sr-only">Tool calls of task {task.id}</caption>
            <thead>
              <tr className="text-left text-muted-foreground">
                <th className="w-32 py-1 font-medium">Tool</th>
                <th className="py-1 font-medium">Input</th>
                <th className="py-1 font-medium">Output</th>
              </tr>
            </thead>
            <tbody className="font-mono">
              {task.calls.map((call) => (
                <tr key={call.n} className="border-t align-top">
                  <td className="py-1 pr-2">
                    {call.name}
                    {call.status !== "ok" && <span className="block text-warn">{words(call.status)}</span>}
                  </td>
                  <td className="py-1 pr-2 break-words">
                    <Value value={call.input} />
                  </td>
                  <td className="py-1 break-words">
                    <Value value={call.output} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

function Value({ value }: { value: unknown }) {
  const text = JSON.stringify(value) ?? "";
  if (text === "{}" || text === "null") return <span className="text-muted-foreground">none</span>;
  if (text.length <= 120) return <>{text}</>;
  return (
    <details>
      <summary className="cursor-pointer">{text.slice(0, 90)}…</summary>
      <pre className="mt-1 whitespace-pre-wrap">{JSON.stringify(value, null, 1)}</pre>
    </details>
  );
}

const FILTERS: { id: Category; label: string; icon: LucideIcon }[] = [
  { id: "tool", label: "Tools", icon: Wrench },
  { id: "evidence", label: "Evidence", icon: FileSearch },
  { id: "state", label: "State", icon: GitCommitHorizontal },
  { id: "check", label: "Checks", icon: CircleCheckBig },
  { id: "model", label: "Model", icon: Cpu },
];

function Timeline({ rows, following, onTask }: { rows: TraceRow[]; following: boolean; onTask: (id: string) => void }) {
  const [shown, setShown] = useState<Category[]>(["tool", "evidence", "state", "check"]);
  const end = useRef<HTMLDivElement>(null);
  // Times count from the start of the request; what happened before it is marked so.
  const began = rows.find((r) => r.kind === "request" && r.name === "started") ?? rows[0];
  const start = began ? Date.parse(began.ts) : 0;
  const entries = rows.map((row) => ({
    ...describe(row),
    at: began && row.n < began.n ? null : (Date.parse(row.ts) - start) / 1000,
  }));
  const visible = entries.filter((e) => shown.includes(e.category));

  useEffect(() => {
    if (following) end.current?.scrollIntoView({ block: "nearest" });
  }, [following, visible.length]);

  return (
    <section aria-label="Timeline" className="flex min-h-0 flex-col border-l bg-surface">
      <Heading>Timeline</Heading>
      <div className="flex flex-wrap gap-x-3 gap-y-1 border-b px-4 py-1.5 text-xs">
        {FILTERS.map((f) => (
          <label key={f.id} className="flex cursor-pointer items-center gap-1">
            <input
              type="checkbox"
              checked={shown.includes(f.id)}
              onChange={(e) => setShown(e.target.checked ? [...shown, f.id] : shown.filter((c) => c !== f.id))}
              className="accent-primary"
            />
            {f.label}
          </label>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-auto" tabIndex={0} aria-label="Timeline entries">
        {visible.length === 0 && <Empty title="Nothing to show">No entries of the chosen kinds yet.</Empty>}
        <ol>
          {visible.map((entry) => {
            const Icon = FILTERS.find((f) => f.id === entry.category)!.icon;
            return (
              <li key={entry.n} className="changed border-b">
                <button
                  type="button"
                  disabled={!entry.taskId}
                  onClick={() => entry.taskId && onTask(entry.taskId)}
                  className="flex w-full items-start gap-2 px-3 py-1.5 text-left enabled:hover:bg-muted"
                >
                  <Icon
                    aria-hidden
                    className={cn(
                      "mt-0.5 size-3.5 shrink-0",
                      entry.tone === "ok" && "text-ok",
                      entry.tone === "warn" && "text-warn",
                      entry.tone === "bad" && "text-bad",
                      entry.tone === "plain" && "text-muted-foreground",
                    )}
                  />
                  <span className="min-w-0 flex-1">
                    <span className="font-medium">{entry.title}</span>
                    {entry.taskId && <span className="ml-1.5 font-mono text-xs text-muted-foreground">{entry.taskId}</span>}
                    {entry.detail && (
                      <span className="block text-xs break-words text-muted-foreground">{entry.detail}</span>
                    )}
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                    {entry.at === null ? "before" : `+${entry.at.toFixed(1)} s`}
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
        <div ref={end} />
      </div>
    </section>
  );
}
