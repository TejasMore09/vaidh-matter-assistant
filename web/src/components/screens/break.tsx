"use client";

import { AlertTriangle, CheckCircle2, CircleDot, Hammer, XCircle } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { BreakBody, BreakReport, BreakResult, KillPoint, RunInfo, TraceRow } from "@/lib/api/types";
import { useApp } from "@/lib/app";
import { KILL_POINTS, reportSteps, storyExamples, type Step } from "@/lib/break";
import type { BreakRecord, DataSource, RunMark } from "@/lib/data/source";
import { capital, documentName, eventLabel, words } from "@/lib/format";
import { useLoad, useSelection } from "@/lib/hooks";
import { plainText } from "@/lib/titles";
import { usePlayback } from "@/lib/playback";
import { actionNames, describe } from "@/lib/run-graph";
import { cn } from "@/lib/utils";
import { Empty, Heading, Loading, Note, Problem, Tag } from "../common";
import { PlaybackControls } from "../playback-controls";
import { Button } from "../ui/button";
import { Textarea } from "../ui/textarea";

export function BreakScreen() {
  const app = useApp();
  return app.mode === "live" ? <LiveBreak /> : <RecordedBreak />;
}

const TONE = {
  plain: [CircleDot, "text-muted-foreground"],
  ok: [CheckCircle2, "text-ok"],
  warn: [AlertTriangle, "text-warn"],
  bad: [XCircle, "text-bad"],
} as const;

function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol aria-label="Recovery, step by step">
      {steps.map((step, index) => {
        const [Icon, color] = TONE[step.tone];
        return (
          <li key={step.key} className="changed grid grid-cols-[2rem_1rem_1fr] gap-2 border-b px-4 py-2">
            <span className="text-xs text-muted-foreground tabular-nums">{index + 1}</span>
            <Icon aria-hidden className={cn("mt-0.5 size-4", color)} />
            <span>
              <span className="font-medium">{step.title}</span>
              {step.detail && <span className="block text-xs break-words text-muted-foreground">{step.detail}</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function Count({ label, value, bad }: { label: string; value: number | string; bad?: boolean }) {
  return (
    <div className="border-b px-4 py-2">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={cn("text-lg font-semibold tabular-nums", bad && "text-bad")}>{value}</dd>
    </div>
  );
}

const total = (effects: Record<string, number>) =>
  Object.entries(effects).reduce((sum, [name, n]) => (name === "ledger" ? sum : sum + n), 0);

function Effects({ result }: { result: BreakResult }) {
  return (
    <>
      {(result.worker_killed !== null || result.resent) && (
        <ul data-testid="fault" className="space-y-1 border-b px-4 py-2">
          {result.worker_killed === true && (
            <li>The worker was killed, and {result.workers_used} workers were used to finish.</li>
          )}
          {result.worker_killed === false && <li>The worker was not killed: the work never came to that point.</li>}
          {result.resent && (
            <li>
              {result.resent.accepted
                ? "The second delivery was taken as a new request."
                : `The second delivery was ignored: ${result.resent.requests_after} requests before and after.`}
            </li>
          )}
        </ul>
      )}
      <dl data-testid="effects">
        <Count label="Effects committed" value={total(result.new_effects)} />
        <Count label="Ledger entries added" value={result.new_effects.ledger ?? 0} />
        <Count label="Duplicate effects" value={result.duplicate_effects} bad={result.duplicate_effects > 0} />
        {result.tool_calls_refused !== null && <Count label="Tool calls refused" value={result.tool_calls_refused} />}
      </dl>
      <div className="space-y-2 px-4 py-3">
        <p className="text-xs text-muted-foreground">
          {Object.entries(result.new_effects)
            .filter(([name]) => name !== "ledger")
            .map(([name, n]) => `${capital(name)} ${n}`)
            .join(" · ")}
        </p>
        {result.audit_chain_intact ? <Tag tone="ok">Audit chain intact</Tag> : <Tag tone="bad">Audit chain broken</Tag>}
      </div>
    </>
  );
}

// --- recorded -----------------------------------------------------------------------------

function RecordedBreak() {
  const app = useApp();
  const sandbox = app.source("window");
  const story = app.source("story");
  const selection = useSelection();
  const report = useLoad(sandbox, "break", (s) => s.breakReport(""));
  const trace = useLoad(story, "trace", (s) => s.trace());

  if (trace.error) return <Problem error={trace.error} onRetry={trace.reload} />;
  if (!trace.data || (report.loading && !report.error)) return <Loading what="Opening the examples" />;

  const kill = report.data?.change.kill_worker_at;
  const examples = [
    ...(report.data
      ? [
          {
            id: "sandbox",
            name: kill ? `Worker killed: ${KILL_POINTS[kill].label.toLowerCase()}` : "A fault applied to a copy",
            what: "A copy of the run was broken on purpose with a stand-in model. The run itself was only read.",
            // A recording without the copy's own rows can only tell what its report says.
            steps: report.data.rows?.length ? toSteps(report.data.rows, new Set()) : reportSteps(report.data),
            from: "sandbox" as const,
            committed: total(report.data.result?.new_effects ?? {}),
          },
        ]
      : []),
    ...storyExamples(trace.data).map((e) => ({ ...e, from: "story" as const })),
  ];
  const example = examples.find((e) => e.id === selection.get("example")) ?? examples[0];

  return (
    <div className="grid h-full grid-cols-[340px_minmax(0,1fr)_320px]">
      <aside className="min-h-0 overflow-auto border-r bg-surface">
        <Heading>Recorded examples</Heading>
        {examples.length === 0 && <Empty title="None recorded for you" />}
        <ul>
          {examples.map((e) => (
            <li key={e.id} className="border-b">
              <button
                type="button"
                aria-current={e.id === example?.id}
                onClick={() => selection.set({ example: e.id })}
                className={cn("block w-full px-4 py-2 text-left hover:bg-muted", e.id === example?.id && "bg-info-soft hover:bg-info-soft")}
              >
                <span className="font-medium">{e.name}</span>
                <span className="block text-xs text-muted-foreground">
                  {e.from === "sandbox" ? "Sandbox copy" : "Happened in the story run"}
                </span>
              </button>
            </li>
          ))}
        </ul>
        <p className="px-4 py-3 text-xs text-muted-foreground">
          No recording switches a tool off. To choose a fault yourself, use live mode: each fault is applied to a copy,
          never to the run you are looking at.
        </p>
      </aside>
      {example ? (
        <Example key={example.id} example={example} report={example.from === "sandbox" ? report.data : undefined} />
      ) : (
        <Empty title="Nothing to show" />
      )}
    </div>
  );
}

function Example({
  example,
  report,
}: {
  example: { name: string; what: string; steps: Step[]; committed: number; from: "sandbox" | "story" };
  report?: BreakRecord;
}) {
  const play = usePlayback(example.steps, 700);
  return (
    <>
      <section className="flex min-h-0 flex-col">
        <div className="space-y-2 border-b bg-surface px-4 py-3">
          <h1 className="text-base font-semibold">{example.name}</h1>
          <p>{example.what}</p>
          <PlaybackControls play={play} />
          {report && (
            <p className="text-xs text-muted-foreground">
              {report.rows?.length
                ? "Steps as the copy itself recorded them."
                : "Steps put together from the report. This recording holds no trace of the copy."}
              {report.change.model === "stand_in" && " The copy ran with a stand-in model."}
            </p>
          )}
        </div>
        <div className="min-h-0 flex-1 overflow-auto" tabIndex={0} aria-label="Steps">
          <Steps steps={play.rows} />
        </div>
      </section>
      <aside className="min-h-0 overflow-auto border-l bg-surface">
        <Heading>Committed effects</Heading>
        {!play.ended ? (
          <p className="px-4 py-3 text-muted-foreground">Shown when the steps have played.</p>
        ) : report?.result ? (
          <Effects result={report.result} />
        ) : (
          <dl data-testid="effects">
            <Count label="Effects committed" value={example.committed} />
          </dl>
        )}
        <Heading>Original run</Heading>
        {report?.original ? (
          <Compared {...report.original} run={report.copy_of} />
        ) : (
          <p className="px-4 py-3 text-muted-foreground">
            {report
              ? `The sandbox only reads ${report.copy_of}; the fault is applied to the copy. This recording holds no before-and-after comparison.`
              : "Not a sandbox example: this is what the story run itself recorded."}
          </p>
        )}
      </aside>
    </>
  );
}

/** The original run as it was before a copy of it was broken, and after. */
function Compared({ before, after, run }: { before: RunMark; after: RunMark; run: string }) {
  const lines = [
    ["Events applied", before.seq, after.seq],
    ["Trace rows", before.rows, after.rows],
    // Enough of the fingerprint to see that the two are the same.
    ["State file", before.fingerprint.slice(0, 8), after.fingerprint.slice(0, 8)],
  ] as const;
  const same = before.seq === after.seq && before.rows === after.rows && before.fingerprint === after.fingerprint;
  return (
    <div className="px-4 py-3" data-testid="original">
      {same ? <Tag tone="ok">Unchanged</Tag> : <Tag tone="bad">Changed</Tag>}
      <table className="mt-2 w-full text-left tabular-nums">
        <caption className="sr-only">{run} before and after the copy was broken</caption>
        <thead className="text-xs text-muted-foreground">
          <tr>
            <th className="py-1 font-medium">{run}</th>
            <th className="py-1 pr-3 font-medium">Before</th>
            <th className="py-1 font-medium">After</th>
          </tr>
        </thead>
        <tbody>
          {lines.map(([name, was, is]) => (
            <tr key={name} className="border-t">
              <th className="py-1 font-normal">{name}</th>
              <td className="py-1 pr-3">{was}</td>
              <td className="py-1">{is}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// --- live ---------------------------------------------------------------------------------

interface Snapshot {
  info: RunInfo;
  last: number;
  /** The trace rows the original run already had. A copy of an earlier state holds some of them. */
  rows: Set<string>;
}

interface Attempt {
  copy: string;
  before: Snapshot;
  report: BreakReport | null;
  steps: Step[];
  after: Snapshot | null;
}

const rowKey = (row: TraceRow) => `${row.n}|${row.ts}`;

async function snapshot(data: DataSource): Promise<Snapshot> {
  const [info, trace] = await Promise.all([data.runInfo(), data.trace()]);
  return { info, last: trace.at(-1)?.n ?? 0, rows: new Set(trace.map(rowKey)) };
}

/** What happened in the copy: the rows the original does not have. */
const toSteps = (rows: TraceRow[], old: Set<string>): Step[] =>
  rows
    .filter((r) => !old.has(rowKey(r)) && r.kind !== "llm")
    .map((r) => {
      const entry = describe(r, { actions: actionNames(rows) });
      return { key: String(r.n), title: entry.title, detail: entry.detail, tone: entry.tone };
    });

function LiveBreak() {
  const app = useApp();
  const data = app.source("story");
  const events = useLoad(data, "events", (s) => s.events());
  const documents = useLoad(data, "documents", (s) => s.documents());
  const requests = useLoad(data, "requests", (s) => s.requests());
  const tools = useLoad(data, "tools", (s) => s.tools());
  const [resend, setResend] = useState("");
  const [kill, setKill] = useState<KillPoint | "">("");
  const [tool, setTool] = useState("");
  const [amend, setAmend] = useState("");
  const [amended, setAmended] = useState("");
  const [event, setEvent] = useState("");
  const [message, setMessage] = useState("");
  const [attempt, setAttempt] = useState<Attempt | null>(null);
  const [problem, setProblem] = useState<Error | null>(null);
  const [starting, setStarting] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  const fault = kill || tool || amend || resend;
  const mine = requests.data?.filter((r) => r.actor_id === data.actor && r.kind === "request") ?? [];
  const busy = starting || (attempt !== null && attempt.after === null);

  async function chooseDocument(docId: string) {
    setAmend(docId);
    setAmended("");
    if (!docId) return;
    try {
      const text = (await data.documentText(docId)).text;
      setAmended((now) => now || text);
    } catch (error) {
      if (!data.signal.aborted) setProblem(error as Error);
    }
  }

  function watch(current: Attempt) {
    timer.current = setTimeout(async () => {
      try {
        const report = await data.breakReport(current.copy);
        const rows = await data.trace(current.copy);
        if (data.signal.aborted) return;
        const next = { ...current, report, steps: toSteps(rows, current.before.rows) };
        if (report.status === "finished") next.after = await snapshot(data);
        setAttempt(next);
        if (report.status !== "finished") watch(next);
      } catch (error) {
        if (data.signal.aborted) return;
        // The copy may not be readable for a moment while it is being made.
        setProblem(error as Error);
        watch(current);
      }
    }, 800);
  }

  async function start(submit: FormEvent) {
    submit.preventDefault();
    setProblem(null);
    setStarting(true);
    const body: BreakBody = {};
    if (kill) body.kill_worker_at = kill;
    if (tool) body.disable_tool = tool;
    if (amend) body.amend_document = { doc_id: amend, text: amended };
    if (event) body.from_event = event;
    if (message) body.request = message;
    if (resend) body.resend_request = resend;
    try {
      const before = await snapshot(data);
      const copy = (await data.breakIt(body)).run;
      if (data.signal.aborted) return;
      const next: Attempt = { copy, before, report: null, steps: [], after: null };
      setAttempt(next);
      watch(next);
    } catch (error) {
      if (!data.signal.aborted) setProblem(error as Error);
    } finally {
      setStarting(false);
    }
  }

  const unchanged =
    attempt?.after &&
    attempt.after.info.seq === attempt.before.info.seq &&
    attempt.after.last === attempt.before.last;

  return (
    <div className="grid h-full grid-cols-[380px_minmax(0,1fr)_320px]">
      <form onSubmit={start} className="min-h-0 space-y-3 overflow-auto border-r bg-surface p-4">
        <p>
          The run is copied and the fault is applied to the copy. {app.run} is only read. The copy runs with a stand-in
          model, so no model quota is used.
        </p>
        <Field label="Copy the state">
          <select value={event} onChange={(e) => setEvent(e.target.value)} className="w-full">
            <option value="">As it is now</option>
            {events.data?.map((e, i) => (
              <option key={e.event_id} value={e.event_id}>
                After event {eventLabel(e, i)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Kill the worker">
          <select value={kill} onChange={(e) => setKill(e.target.value as KillPoint | "")} className="w-full">
            <option value="">Do not kill it</option>
            {Object.entries(KILL_POINTS).map(([id, point]) => (
              <option key={id} value={id}>
                {point.label}
              </option>
            ))}
          </select>
          {kill && <span className="mt-1 block text-xs text-muted-foreground">Expected: {KILL_POINTS[kill].expected}</span>}
        </Field>
        <Field label="Switch off a tool">
          <select value={tool} onChange={(e) => setTool(e.target.value)} className="w-full">
            <option value="">Keep all tools</option>
            {tools.data
              ?.filter((t) => t.can_be_switched_off)
              .map((t) => (
                <option key={t.name} value={t.name}>
                  {capital(words(t.name))}
                </option>
              ))}
          </select>
          {tool && (
            <span className="mt-1 block text-xs text-muted-foreground">
              {tools.data?.find((t) => t.name === tool)?.description}
            </span>
          )}
        </Field>
        <Field label="Amend a document">
          <select value={amend} onChange={(e) => void chooseDocument(e.target.value)} className="w-full">
            <option value="">Change nothing</option>
            {documents.data
              ?.filter((d) => d.current)
              .map((d) => (
                <option key={d.doc_id} value={d.doc_id}>
                  {documentName(d.doc_id)} {d.label}
                </option>
              ))}
          </select>
        </Field>
        {amend && (
          <Field label="New text of the document">
            <Textarea value={amended} onChange={(e) => setAmended(e.target.value)} rows={8} className="font-serif" />
          </Field>
        )}
        <Field label="Deliver a message twice">
          <select value={resend} onChange={(e) => setResend(e.target.value)} className="w-full">
            <option value="">Do not</option>
            {mine.map((r) => (
              <option key={r.request_id} value={r.request_id}>
                {plainText(r.text)}
              </option>
            ))}
          </select>
          {resend && (
            <span className="mt-1 block text-xs text-muted-foreground">
              Expected: the second delivery is ignored and the request runs once.
            </span>
          )}
        </Field>
        <Field label="Message to send in the copy">
          <select value={message} onChange={(e) => setMessage(e.target.value)} className="w-full">
            <option value="">What waits there, or your last one again</option>
            {mine.map((r) => (
              <option key={r.request_id} value={r.text}>
                As new: {plainText(r.text)}
              </option>
            ))}
          </select>
        </Field>
        <Button type="submit" disabled={!fault || busy || (Boolean(amend) && !amended.trim())}>
          <Hammer /> Break a copy
        </Button>
        {!fault && <p className="text-xs text-muted-foreground">Choose at least one fault.</p>}
        {problem && <Note tone="warn">{problem.message}</Note>}
      </form>

      <section className="min-h-0 overflow-auto">
        {!attempt ? (
          <Empty title="Nothing broken yet">The recovery is shown here, step by step.</Empty>
        ) : (
          <>
            <div role="status" className="flex items-center gap-2 border-b bg-surface px-4 py-2">
              <span className="font-medium" title={attempt.copy}>
                Sandbox copy
              </span>
              <Tag tone={attempt.after ? "ok" : "info"}>
                {attempt.after ? "Finished" : attempt.report?.status === "working" ? "Working" : "Waiting"}
              </Tag>
              <Link className="ml-auto text-primary underline" href="/run/" onClick={() => app.setRun(attempt.copy)}>
                Open the copy
              </Link>
            </div>
            <Steps steps={attempt.steps} />
          </>
        )}
      </section>

      <aside className="min-h-0 overflow-auto border-l bg-surface">
        <Heading>Committed effects</Heading>
        {attempt?.report?.result ? (
          <Effects result={attempt.report.result} />
        ) : (
          <p className="px-4 py-3 text-muted-foreground">Counted when the copy has finished.</p>
        )}
        <Heading>Original run</Heading>
        <div className="px-4 py-3">
          {!attempt?.after ? (
            <p className="text-muted-foreground">Compared before and after.</p>
          ) : unchanged ? (
            <Tag tone="ok">Unchanged</Tag>
          ) : (
            <Tag tone="warn">It moved on meanwhile</Tag>
          )}
          {attempt?.after && (
            <p className="mt-1 text-xs text-muted-foreground">
              Step {attempt.before.info.seq} and {attempt.before.last} trace rows before; step {attempt.after.info.seq}{" "}
              and {attempt.after.last} after.
            </p>
          )}
        </div>
      </aside>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block font-medium">{label}</span>
      {children}
    </label>
  );
}
