"use client";

import { BookX, RotateCcw } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { Conclusion, Evidence, Finding, FindingSource, Investigation, Issue, MissingEvidence } from "@/lib/api/types";
import { useApp } from "@/lib/app";
import type { Source } from "@/lib/citations";
import { ApiError, type DataSource } from "@/lib/data/source";
import { capital, formatDate, words } from "@/lib/format";
import { useLoad, useSelection } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { Empty, Heading, Loading, Problem, Tag } from "../common";
import { SourceViewer } from "../source-viewer";

export function InvestigationScreen() {
  const app = useApp();
  const data = app.source("investigation");
  const selection = useSelection();
  const list = useLoad(data, "investigations", (s) => s.investigations());

  if (list.error) return isAbsent(list.error) ? <NoneForYou /> : <Problem error={list.error} onRetry={list.reload} />;
  if (!list.data) return <Loading what="Opening the investigations" />;
  if (list.data.length === 0) return <NoneForYou />;

  const chosen = list.data.find((i) => String(i.inquiry) === selection.get("inquiry")) ?? list.data[0]!;
  return <Opened key={String(chosen.inquiry)} data={data} inquiry={chosen.inquiry} list={list.data} />;
}

const isAbsent = (error: Error) => error instanceof ApiError && error.status === 404;

function NoneForYou() {
  return (
    <Empty title="No investigation to show">
      There is none available to you here. In recorded mode it belongs to the person who asked for it.
    </Empty>
  );
}

type List = Awaited<ReturnType<DataSource["investigations"]>>;

/** The recorded passage a quote comes from. Client records carry a short version, judgments their id. */
function toSource(s: { document_id: string; title: string; source_version: string; start: number; end: number; quote: string }): Source {
  const matter = s.document_id.startsWith("matter-");
  return {
    n: 0,
    type: matter ? "document" : "library",
    docId: s.document_id,
    version: s.source_version,
    start: s.start,
    end: s.end,
    quote: s.quote,
    title: s.title,
  };
}

type Open = (source: Source) => void;

function Opened({ data, inquiry, list }: { data: DataSource; inquiry: number | string; list: List }) {
  const selection = useSelection();
  const found = useLoad(data, `investigation:${inquiry}`, (s) => s.investigation(Number(inquiry)));
  const missing = useLoad(data, `missing:${inquiry}`, (s) => s.missingEvidence(Number(inquiry)));
  const [source, setSource] = useState<Source | null>(null);

  if (found.error) return <Problem error={found.error} onRetry={found.reload} />;
  if (!found.data) return <Loading what="Opening the investigation" />;

  const record = found.data;
  const wanted = selection.get("view");
  const issue = record.issues.find((i) => i.id === wanted);
  const view = issue ? issue.id : wanted === "missing" || wanted === "authorities" ? wanted : record.issues[0]?.id;
  const current = record.issues.find((i) => i.id === view);
  const show = (next: string) => {
    setSource(null);
    selection.set({ view: next });
  };

  return (
    <div
      className={cn(
        "grid h-full",
        source ? "grid-cols-[260px_minmax(0,1fr)_400px]" : "grid-cols-[300px_minmax(0,1fr)]",
      )}
    >
      <nav aria-label="Investigation" className="min-h-0 overflow-auto border-r bg-surface">
        <Heading>Investigation</Heading>
        <div className="border-b px-4 py-2">
          {list.length > 1 && (
            <select
              aria-label="Investigation"
              value={String(inquiry)}
              onChange={(e) => selection.set({ inquiry: e.target.value, view: null })}
              className="mb-2 w-full"
            >
              {list.map((i) => (
                <option key={String(i.inquiry)} value={String(i.inquiry)}>
                  {i.request_id}
                </option>
              ))}
            </select>
          )}
          <p>{list.find((i) => i.inquiry === inquiry)?.question}</p>
        </div>
        <Heading>Issues</Heading>
        <ul>
          {record.issues.map((i) => {
            const reopened = record.conclusions.some((c) => c.issue === i.id && (c.status === "stale" || c.effect));
            return (
              <li key={i.id} className="border-b">
                <NavButton current={view === i.id} onClick={() => show(i.id)}>
                  <span className="text-xs text-muted-foreground">
                    {i.id} · {capital(i.kind)} issue · {i.status}
                  </span>
                  <span className="block">{i.question}</span>
                  {reopened && (
                    <Tag tone="warn" icon={RotateCcw} className="mt-1">
                      Conclusion reconsidered
                    </Tag>
                  )}
                </NavButton>
              </li>
            );
          })}
        </ul>
        <ul>
          <li className="border-b">
            <NavButton current={view === "missing"} onClick={() => show("missing")}>
              <span className="font-medium">What would change the conclusions</span>
              <span className="block text-xs text-muted-foreground">{record.gaps.length} gaps in the evidence</span>
            </NavButton>
          </li>
          <li className="border-b">
            <NavButton current={view === "authorities"} onClick={() => show("authorities")}>
              <span className="font-medium">Authorities cited but not available</span>
              <span className="block text-xs text-muted-foreground">
                {record.unavailable_authorities.length} not available
              </span>
            </NavButton>
          </li>
        </ul>
      </nav>

      <section aria-label="Findings" key={view} className="min-h-0 overflow-auto" tabIndex={0}>
        {current && <IssueView record={record} issue={current} onOpen={setSource} />}
        {view === "missing" &&
          (missing.error ? (
            <Problem error={missing.error} onRetry={missing.reload} />
          ) : missing.data ? (
            <Missing missing={missing.data} />
          ) : (
            <Loading />
          ))}
        {view === "authorities" && <Authorities record={record} />}
      </section>

      {source && (
        <aside className="flex min-h-0 flex-col border-l bg-surface">
          <SourceViewer data={data} source={source} onClose={() => setSource(null)} />
        </aside>
      )}
    </div>
  );
}

function NavButton({ current, onClick, children }: { current: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-current={current}
      onClick={onClick}
      className={cn("block w-full px-4 py-2 text-left hover:bg-muted", current && "bg-info-soft hover:bg-info-soft")}
    >
      {children}
    </button>
  );
}

const SIDES: { side: string; label: string }[] = [
  { side: "for", label: "Evidence for" },
  { side: "against", label: "Evidence against" },
  { side: "qualifies", label: "Evidence that qualifies" },
  { side: "background", label: "Background" },
];

const ROLE: Record<string, string> = {
  court_reasoning: "Court's reasoning",
  other_court_view: "Another court's view, as reported",
  party_submission: "A party's submission, not a holding",
};

function IssueView({ record, issue, onOpen }: { record: Investigation; issue: Issue; onOpen: Open }) {
  const conclusions = record.conclusions.filter((c) => c.issue === issue.id);
  const claims = record.findings.filter((f) => f.issue === issue.id);
  const rejected = record.rejected.filter((f) => f.issue === issue.id);
  const evidence = record.evidence.filter((e) => e.issue === issue.id);
  const targets = new Set(conclusions.map((c) => c.id));
  const challenges = record.challenges.filter((c) => targets.has(c.target));

  return (
    <>
      <div className="border-b bg-surface px-4 py-3">
        <h1 className="text-base font-semibold">{issue.question}</h1>
        <dl className="mt-2 grid grid-cols-2 divide-x border-t">
          <div className="py-2 pr-4">
            <dt className="text-xs font-semibold text-muted-foreground uppercase">Position for</dt>
            <dd>{issue.side_for}</dd>
          </div>
          <div className="py-2 pl-4">
            <dt className="text-xs font-semibold text-muted-foreground uppercase">Position against</dt>
            <dd>{issue.side_against}</dd>
          </div>
        </dl>
      </div>

      <Heading>Conclusion</Heading>
      {conclusions.length === 0 && <p className="border-b px-4 py-3 text-muted-foreground">No conclusion was reached.</p>}
      {conclusions.map((c) => (
        <ConclusionView key={c.id} conclusion={c} record={record} />
      ))}

      <div className="grid grid-cols-1 2xl:grid-cols-2">
        {SIDES.map(({ side, label }) => {
          const items = evidence.filter((e) => e.side === side);
          if (items.length === 0 && (side === "qualifies" || side === "background")) return null;
          return (
            <div key={side} data-testid={`evidence-${side}`}>
              <Heading>
                {label} ({items.length})
              </Heading>
              {items.length === 0 && <p className="border-b px-4 py-3 text-muted-foreground">None found.</p>}
              <ul>
                {items.map((e) => (
                  <EvidenceItem key={e.id} item={e} onOpen={onOpen} />
                ))}
              </ul>
            </div>
          );
        })}
      </div>

      <Heading>Claims and verdicts ({claims.length + rejected.length})</Heading>
      <ul>
        {[...claims, ...rejected].map((f) => (
          <FindingItem key={f.claim} finding={f} onOpen={onOpen} />
        ))}
      </ul>

      {challenges.length > 0 && (
        <>
          <Heading>Challenges to the conclusion</Heading>
          <ul>
            {challenges.map((c) => (
              <li key={c.id} className="space-y-1 border-b px-4 py-3">
                <p className="flex flex-wrap items-center gap-2">
                  <span className="text-xs text-muted-foreground">
                    {c.id} against {c.target} · {c.strength} reading
                  </span>
                  <Tag tone={c.status === "upheld" ? "ok" : "warn"}>Conclusion {c.status}</Tag>
                </p>
                <p>{c.opposing_reading}</p>
                <p className="text-muted-foreground">Why: {c.why}</p>
                <p>
                  <span className="font-medium">Answer:</span> {c.answer}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}

function ConclusionView({ conclusion: c, record }: { conclusion: Conclusion; record: Investigation }) {
  const facts = record.facts.filter((f) => c.facts.includes(f.id));
  return (
    <article data-testid={`conclusion-${c.id}`} className="space-y-2 border-b bg-surface px-4 py-3">
      <p className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted-foreground">{c.id}</span>
        <Tag tone="info">{capital(c.strength)}</Tag>
        {c.status === "stale" && (
          <Tag tone="warn" icon={RotateCcw}>
            Reopened, not yet settled
          </Tag>
        )}
        {c.effect && (
          <Tag tone="warn" icon={RotateCcw}>
            Reconsidered at turn {c.effect.turn}: {c.effect.effect} changed
          </Tag>
        )}
      </p>
      <p className="text-[15px] font-medium">{c.statement}</p>
      {c.effect && <p className="text-muted-foreground">{c.effect.why}</p>}
      <p>
        <span className="font-medium">What would change it:</span> {c.would_change}
      </p>
      <p className="text-xs text-muted-foreground">
        Rests on claims {c.claims.join(", ") || "none"}
        {c.contrary.length > 0 && ` · contrary claims ${c.contrary.join(", ")}`}
      </p>
      {facts.length > 0 && (
        <ul aria-label="Client facts it rests on" className="space-y-1">
          {facts.map((f) => (
            <li key={f.id} className="flex items-start gap-2">
              <Tag tone={f.proven ? "ok" : "warn"}>{f.proven ? "Confirmed fact" : "Not proven"}</Tag>
              <span>
                {f.statement}
                <span className="block text-xs text-muted-foreground">{capital(f.standing)}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

function Quote({ source, onOpen }: { source: FindingSource; onOpen: Open }) {
  return (
    <button
      type="button"
      onClick={() => onOpen(toSource(source))}
      className="block w-full rounded-sm border-l-2 border-input py-0.5 pl-3 text-left font-serif text-[15px] hover:border-primary hover:bg-info-soft"
    >
      <span className="line-clamp-3">“{source.quote}”</span>
      <span className="block font-sans text-xs text-primary">{source.title}</span>
    </button>
  );
}

function EvidenceItem({ item: e, onOpen }: { item: Evidence; onOpen: Open }) {
  return (
    <li className="space-y-1.5 border-b px-4 py-3">
      <p className="text-xs text-muted-foreground">
        {e.id} · {ROLE[e.role] ?? capital(words(e.role))}
        {e.decided && ` · decided ${formatDate(e.decided)}`}
      </p>
      <p>{e.shows}</p>
      <Quote source={e} onOpen={onOpen} />
    </li>
  );
}

function FindingItem({ finding: f, onOpen }: { finding: Finding; onOpen: Open }) {
  return (
    <li data-testid={`claim-${f.claim}`} className="space-y-1.5 border-b px-4 py-3">
      <p className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted-foreground">
          {f.claim}
          {f.side && ` · ${f.side}`}
          {f.role && ` · ${ROLE[f.role] ?? words(f.role)}`}
        </span>
        <Tag tone={f.status === "supported" ? "ok" : f.status === "rejected" ? "bad" : "warn"}>{capital(f.status)}</Tag>
      </p>
      <p className={cn(f.status === "rejected" && "text-muted-foreground")}>{f.statement}</p>
      {f.reason && (
        <p>
          <span className="font-medium">{f.status === "rejected" ? "Rejected because:" : "Verdict:"}</span> {f.reason}
        </p>
      )}
      {f.sources.map((s) => (
        <Quote key={`${s.document_id}:${s.start}`} source={s} onOpen={onOpen} />
      ))}
    </li>
  );
}

const COULD: Record<string, string> = { strengthen: "strengthen", weaken: "weaken", reverse: "reverse" };

function Missing({ missing }: { missing: MissingEvidence }) {
  return (
    <>
      <div className="border-b bg-surface px-4 py-3">
        <h1 className="text-base font-semibold">What would change the conclusions</h1>
        <p className="text-muted-foreground">{missing.note}</p>
      </div>
      <ol>
        {missing.missing.map((m) => (
          <li key={m.rank} className="grid grid-cols-[2.5rem_1fr] gap-2 border-b px-4 py-3">
            <span className="text-lg font-semibold text-muted-foreground tabular-nums">{m.rank}</span>
            <div className="space-y-1.5">
              <p className="font-medium">{m.missing}</p>
              <p className="text-muted-foreground">{m.matters}</p>
              {m.also_named.length > 0 && (
                <p className="text-xs text-muted-foreground">Also named as: {m.also_named.join("; ")}</p>
              )}
              {m.bears_on.map((b) => (
                <div key={b.conclusion} className="border-l-2 pl-3">
                  <p>
                    <span className="text-xs text-muted-foreground">{b.conclusion.replace(/^\d+-/, "")}</span> {b.statement}
                  </p>
                  <p className="text-xs">
                    Could {b.could.map((c) => COULD[c] ?? c).join(" or ")} it{" "}
                    <span className="text-muted-foreground">({b.basis})</span>
                  </p>
                  {b.tests.map((t) => (
                    <p key={t.ref} className="text-xs text-muted-foreground">
                      Would test {t.ref}: {t.text}
                    </p>
                  ))}
                </div>
              ))}
            </div>
          </li>
        ))}
      </ol>
      {missing.without_a_named_gap.length > 0 && (
        <p className="px-4 py-3 text-muted-foreground">
          No gap was named for: {missing.without_a_named_gap.join(", ")}.
        </p>
      )}
    </>
  );
}

function Authorities({ record }: { record: Investigation }) {
  return (
    <>
      <div className="border-b bg-surface px-4 py-3">
        <h1 className="text-base font-semibold">Authorities cited but not available</h1>
        <p className="text-muted-foreground">
          A judgment in the library cites these, and the library does not hold them. Nothing here rests on their text.
        </p>
      </div>
      {record.unavailable_authorities.length === 0 && <Empty title="None" />}
      <ul>
        {record.unavailable_authorities.map((a) => (
          <li key={a.id} className="space-y-1 border-b px-4 py-3">
            <p className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{a.name}</span>
              <span className="text-muted-foreground">{a.citation}</span>
              <Tag tone="warn" icon={BookX}>
                Not available
              </Tag>
            </p>
            <p className="text-xs text-muted-foreground">Cited in {a.cited_in}. The citing judgment says:</p>
            <blockquote className="line-clamp-4 border-l-2 border-input pl-3 font-serif text-[15px]">
              {a.said.trim()}
            </blockquote>
          </li>
        ))}
      </ul>
    </>
  );
}
