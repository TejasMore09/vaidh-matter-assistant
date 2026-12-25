"use client";

import { CircleHelp, Gavel, ListChecks, MessageSquareQuote, Scale, Signature, StickyNote, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { cite, type Point, type Standing } from "@/lib/citations";
import { useApp } from "@/lib/app";
import type { RequestView } from "@/lib/api/types";
import type { DataSource } from "@/lib/data/source";
import { capital, formatDate, words } from "@/lib/format";
import { useLoad, useSelection } from "@/lib/hooks";
import { plainText, refTitle } from "@/lib/titles";
import { cn } from "@/lib/utils";
import { Cite } from "../citation";
import { Empty, Heading, Loading, Note, Problem, Tag, type Tone } from "../common";
import { SourceViewer } from "../source-viewer";
import { Button } from "../ui/button";
import { Textarea } from "../ui/textarea";

export const OUTCOME: Record<string, [Tone, string]> = {
  success: ["ok", "Answered"],
  needs_approval: ["warn", "Needs approval"],
  abstained: ["muted", "Not fully answered"],
  needs_clarification: ["warn", "Needs clarification"],
  failed: ["bad", "Not completed"],
};

export function OutcomeTag({ request }: { request: RequestView }) {
  if (request.status !== "finished") {
    return <Tag tone="info">{request.status === "queued" ? "Waiting" : "Working"}</Tag>;
  }
  const [tone, word] = OUTCOME[request.outcome ?? ""] ?? ["muted", words(request.outcome ?? "finished")];
  return <Tag tone={tone}>{word}</Tag>;
}

export function newestQuestion(requests: RequestView[], actor: string): RequestView | undefined {
  const latest = (some: RequestView[]) => some.toSorted((a, b) => a.turn - b.turn).at(-1);
  const questions = requests.filter((r) => r.kind === "request");
  return latest(questions.filter((r) => r.actor_id === actor)) ?? latest(questions) ?? latest(requests);
}

const same = (a: string, b: string) => a.replace(/\s+/g, " ").trim().toLowerCase() === b.replace(/\s+/g, " ").trim().toLowerCase();

export function AskScreen() {
  const app = useApp();
  const data = app.source("story");
  const selection = useSelection();
  const requests = useLoad(data, "requests", (s) => s.requests());
  const people = useLoad(data, "actors", (s) => s.actors());
  const [text, setText] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  // The question just sent: the list is read again before it can be shown.
  const [sent, setSent] = useState<string | null>(null);

  const name = (id: string) => people.data?.find((p) => p.actor_id === id)?.name ?? capital(id);
  const chosen = selection.get("request");
  // With nothing chosen, the screen opens on the newest question: the reader's own, else the newest they may see.
  const newest = newestQuestion(requests.data ?? [], data.actor);
  const request = chosen ? requests.data?.find((r) => r.request_id === chosen) : newest;

  // In live mode, a request that is still being worked on is read again until it finishes.
  const working = requests.data?.some((r) => r.status !== "finished") ?? false;
  const { reload } = requests;
  useEffect(() => {
    if (data.mode !== "live" || !working) return;
    const timer = setInterval(reload, 1500);
    return () => clearInterval(timer);
  }, [data, working, reload]);

  async function ask(event: FormEvent) {
    event.preventDefault();
    const question = text.trim();
    if (!question) return;
    setMessage(null);
    if (data.mode === "recorded") {
      const found = requests.data?.find((r) => same(r.text, question));
      if (found) selection.set({ request: found.request_id, source: null });
      else setMessage("The recording answers only the questions listed below. Choose one, or switch to live mode.");
      return;
    }
    setSending(true);
    try {
      const queued = await data.ask(question);
      if (data.signal.aborted) return;
      setText("");
      setSent(queued.request_id);
      requests.reload();
      selection.set({ request: queued.request_id, source: null });
    } catch (error) {
      if (!data.signal.aborted) setMessage((error as Error).message);
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="grid h-full grid-cols-[320px_minmax(0,1fr)_420px] 2xl:grid-cols-[360px_minmax(0,1fr)_520px]">
      <aside className="flex min-h-0 flex-col border-r bg-surface">
        <form onSubmit={ask} className="space-y-2 border-b p-3">
          <label htmlFor="question" className="font-medium">
            Ask about the matter
          </label>
          <Textarea
            id="question"
            rows={3}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="What is still open?"
          />
          <Button type="submit" size="sm" disabled={sending || !text.trim()}>
            {sending ? "Sending" : "Ask"}
          </Button>
          {message && (
            <p role="status" className="text-xs text-warn">
              {message}
            </p>
          )}
        </form>
        <Heading>{data.mode === "recorded" ? "Recorded questions" : "Questions in this run"}</Heading>
        <div className="min-h-0 flex-1 overflow-auto">
          {requests.error && <Problem error={requests.error} onRetry={requests.reload} />}
          {requests.loading && <Loading />}
          {requests.data?.length === 0 && (
            <Empty title="No questions yet">Questions you may see will be listed here.</Empty>
          )}
          <ul>
            {requests.data?.map((r) => (
              <li key={r.request_id} className="border-b">
                <button
                  type="button"
                  onClick={() => {
                    selection.set({ request: r.request_id, source: null });
                    setText(r.text);
                    setMessage(null);
                  }}
                  aria-current={r.request_id === request?.request_id}
                  className={cn(
                    "block w-full px-3 py-2 text-left hover:bg-muted",
                    r.request_id === request?.request_id && "bg-info-soft hover:bg-info-soft",
                  )}
                >
                  <span className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                    <span>
                      {name(r.actor_id)}
                      {r.at && ` · ${formatDate(r.at)}`}
                    </span>
                    <OutcomeTag request={r} />
                  </span>
                  <span className="mt-1 line-clamp-2">{plainText(r.text)}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </aside>

      {request ? (
        <Answer key={request.request_id} data={data} request={request} asker={name(request.actor_id)} />
      ) : (
        <>
          <div className="overflow-auto">
            {!requests.data ? (
              !requests.error && <Loading />
            ) : chosen && chosen === sent ? (
              <Loading what="Sending" />
            ) : chosen ? (
              <Empty title="Not available">No such question is available to you.</Empty>
            ) : (
              <Empty title="Nothing asked yet">
                The answer appears here with numbered sources. What you can see depends on who you are viewing as.
              </Empty>
            )}
          </div>
          <div className="border-l bg-surface">
            <Heading>Source</Heading>
            <Empty title="No source open" />
          </div>
        </>
      )}
    </div>
  );
}

const POINT: Record<Standing, { icon: LucideIcon; tone: Tone; border: string }> = {
  claim: { icon: MessageSquareQuote, tone: "warn", border: "border-l-2 border-dashed border-l-warn" },
  court: { icon: Gavel, tone: "ok", border: "border-l-4 border-solid border-l-ok" },
  authority: { icon: Scale, tone: "info", border: "border-l-2 border-solid border-l-info" },
  gap: { icon: CircleHelp, tone: "bad", border: "border-l-2 border-dotted border-l-bad" },
  step: { icon: ListChecks, tone: "muted", border: "border-l-2 border-solid border-l-input" },
  note: { icon: StickyNote, tone: "muted", border: "border-l-2 border-solid border-l-input" },
  proposal: { icon: Signature, tone: "warn", border: "border-l-2 border-double border-l-warn" },
};

function Answer({ data, request, asker }: { data: DataSource; request: RequestView; asker: string }) {
  const selection = useSelection();
  const done = request.status === "finished";
  // The records as they stood right after this request, when the run says which event that was.
  const saved = useLoad(data, `answer-state:${request.request_id}:${request.status}`, async (s) => {
    if (!done) return null;
    const event = (await s.events()).find((e) => e.request_id === request.request_id);
    return s.state(event?.event_id);
  });

  const found = saved.data ? cite(request, saved.data) : null;
  // Judgments are named by the library where it can be read, which is in live mode.
  const judgments = [...new Set(found?.sources.filter((s) => s.type === "library").map((s) => s.docId))].join(" ");
  const titles = useLoad(data, `titles:${judgments}`, async (s) =>
    Object.fromEntries(
      await Promise.all(
        judgments
          .split(" ")
          .filter(Boolean)
          .map(async (id) => [id, (await s.judgment(id).catch(() => null))?.title ?? null] as const),
      ),
    ),
  );
  const cited = found && {
    ...found,
    sources: found.sources.map((s) => ({ ...s, title: (s.type === "library" && titles.data?.[s.docId]) || s.title })),
  };
  // The first source is open unless another was chosen, or the pane was closed.
  const wanted = selection.get("source");
  const open = wanted === "none" ? undefined : (cited?.sources.find((s) => String(s.n) === wanted) ?? cited?.sources[0]);
  const show = (n: number) => selection.set({ source: String(n) });
  const marks = (numbers: number[]) =>
    numbers.map((n) => <Cite key={n} source={cited!.sources[n - 1]!} open={open?.n === n} onOpen={show} />);

  const confirmed = request.facts.confirmed_hearing;
  const proposed = request.facts.proposed_date;

  return (
    <>
      <article className="min-h-0 overflow-auto">
        <div className="max-w-3xl space-y-4 px-6 py-4">
          <header className="space-y-1">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <span>
                Asked by {asker}
                {request.at && ` · ${formatDate(request.at)}`}
              </span>
              <OutcomeTag request={request} />
              <Link className="text-primary underline" href={`/run/?request=${request.request_id}&as=${data.actor}`}>
                See how it was worked out
              </Link>
            </div>
            <h1 className="text-base font-semibold">{plainText(request.text)}</h1>
          </header>

          {!done && <Loading what="Working on it" />}
          {request.failure && <Note tone="bad">This request was not completed.</Note>}
          {saved.error && <Problem error={saved.error} onRetry={saved.reload} />}

          {request.answer && (
            <p data-testid="answer" className="text-[15px] leading-relaxed">
              {plainText(request.answer)} {cited && marks(cited.sources.map((s) => s.n))}
            </p>
          )}

          {request.clarification_questions.length > 0 && (
            <Note tone="warn">
              <p className="font-medium">Needed before this can be answered</p>
              <ul className="list-disc pl-4">
                {request.clarification_questions.map((q) => (
                  <li key={q}>{plainText(q)}</li>
                ))}
              </ul>
            </Note>
          )}

          {(typeof confirmed === "string" || typeof proposed === "string") && (
            <dl className="flex flex-wrap gap-3">
              {typeof confirmed === "string" && (
                <div className="rounded-sm border-l-4 border-ok bg-ok-soft px-3 py-2">
                  <dt className="flex items-center gap-1 text-xs font-medium text-ok">
                    <Gavel aria-hidden className="size-3.5" /> Confirmed hearing date
                  </dt>
                  <dd className="text-base font-semibold">{formatDate(confirmed)}</dd>
                </div>
              )}
              {typeof proposed === "string" && (
                <div className="rounded-sm border border-dashed border-warn px-3 py-2">
                  <dt className="flex items-center gap-1 text-xs font-medium text-warn">
                    <Signature aria-hidden className="size-3.5" /> Proposed reminder date, not a record
                  </dt>
                  <dd className="text-base font-semibold">{formatDate(proposed)}</dd>
                </div>
              )}
            </dl>
          )}

          {done && saved.loading && <Loading what="Reading the sources" />}

          {cited && cited.points.length > 0 && (
            <section aria-labelledby="points">
              <h2 id="points" className="mb-2 border-b pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                What the answer rests on
              </h2>
              <ul className="space-y-2">
                {cited.points.map((point: Point) => (
                  <li key={point.id} data-standing={point.standing} className={cn("bg-surface py-2 pr-3 pl-3", POINT[point.standing].border)}>
                    <Tag tone={POINT[point.standing].tone} icon={POINT[point.standing].icon}>
                      {point.word}
                    </Tag>
                    <p className="mt-1">
                      {plainText(point.text)} {marks(point.sources)}
                    </p>
                    {point.detail && <p className="mt-0.5 text-xs text-muted-foreground">{plainText(point.detail)}</p>}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {cited && cited.sources.length > 0 && (
            <section aria-labelledby="sources">
              <h2 id="sources" className="mb-1 border-b pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                Sources
              </h2>
              <ol>
                {cited.sources.map((source) => (
                  <li key={source.n} className="flex items-baseline gap-2 py-0.5">
                    <Cite source={source} open={open?.n === source.n} onOpen={show} />
                    <span className="whitespace-nowrap">{source.title}</span>
                    {source.quote && <span className="truncate text-xs text-muted-foreground">“{source.quote}”</span>}
                  </li>
                ))}
              </ol>
              {cited.others.length > 0 && (
                <p className="mt-2 text-xs text-muted-foreground">
                  Also read:{" "}
                  {cited.others.map((id, i) => (
                    <span key={id} title={id}>
                      {i > 0 && ", "}
                      {refTitle(id, saved.data)}
                    </span>
                  ))}
                </p>
              )}
            </section>
          )}
        </div>
      </article>
      <div className="flex min-h-0 flex-col border-l bg-surface">
        {open ? (
          <SourceViewer data={data} source={open} onClose={() => selection.set({ source: "none" })} />
        ) : (
          <>
            <Heading>Source</Heading>
            <Empty title="No source open">Choose a numbered citation to read the passage it rests on.</Empty>
          </>
        )}
      </div>
    </>
  );
}
