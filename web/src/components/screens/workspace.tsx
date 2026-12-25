"use client";

import { CircleCheck, CircleHelp, CircleDot, Gavel, MessageSquareQuote, StickyNote } from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import type { Approval, DocumentVersion, MatterState, RequestView, TimelineEntry } from "@/lib/api/types";
import { useApp } from "@/lib/app";
import { stillWaiting } from "@/lib/approvals";
import { standingOf } from "@/lib/citations";
import type { Source } from "@/lib/citations";
import type { DataSource } from "@/lib/data/source";
import { capital, documentName, fieldValue, formatDate, labelOfVersion, lastPart, words } from "@/lib/format";
import { useLoad } from "@/lib/hooks";
import { lastVisit } from "@/lib/visits";
import { plainText } from "@/lib/titles";
import { cn } from "@/lib/utils";
import { Empty, Heading, Loading, Problem, Tag } from "../common";
import { SourceViewer } from "../source-viewer";

async function read(source: DataSource) {
  const [state, requests, documents, events, approvals, people] = await Promise.all([
    source.state(),
    source.requests(),
    source.documents(),
    source.events(),
    source.approvals(),
    source.actors(),
  ]);
  return { state, requests, documents, events, approvals, people };
}

type Bundle = Awaited<ReturnType<typeof read>>;

export function WorkspaceScreen() {
  const app = useApp();
  const data = app.source("story");
  const found = useLoad(data, "workspace", read);
  if (found.error) return <Problem error={found.error} onRetry={found.reload} />;
  if (!found.data) return <Loading what="Opening the workspace" />;
  return <Workspace data={data} bundle={found.data} />;
}

// --- sources ------------------------------------------------------------------------------

type Open = (source: Source) => void;

const documentSource = (docId: string, version: string, passage?: Partial<Source>): Source => ({
  n: 0,
  type: "document",
  docId,
  version,
  start: null,
  end: null,
  quote: null,
  title: `${documentName(docId)} ${version}`,
  ...passage,
});

function SourceLink({ source, open, children }: { source: Source; open: Open; children?: ReactNode }) {
  return (
    <button
      type="button"
      className="text-left text-primary underline underline-offset-2"
      title={source.quote ? `“${source.quote}”` : source.docId}
      onClick={() => open(source)}
    >
      {children ?? source.title}
    </button>
  );
}

function Panel({ title, children, className }: { title: string; children: ReactNode; className?: string }) {
  return (
    <section aria-label={title} className={cn("min-w-0 border-b", className)}>
      <Heading>{title}</Heading>
      {children}
    </section>
  );
}

const None = ({ children }: { children: ReactNode }) => (
  <p className="px-4 py-3 text-muted-foreground">{children}</p>
);

// --- the two accounts ---------------------------------------------------------------------

const MARK = {
  claim: { word: "Claim, not proven", tone: "warn", icon: MessageSquareQuote, border: "border-l-2 border-dashed border-l-warn" },
  court: { word: "Confirmed by court record", tone: "ok", icon: Gavel, border: "border-l-4 border-solid border-l-ok" },
  note: { word: "Team note, not confirmed", tone: "muted", icon: StickyNote, border: "border-l-2 border-solid border-l-input" },
} as const;

const markOf = (label: string, kind: string | undefined) => {
  const standing = standingOf(label, kind);
  return standing === "claim" || standing === "court" ? MARK[standing] : MARK.note;
};

type Item = MatterState["items"][number];

function itemSource(item: Item): Source | null {
  if (item.source_type !== "document" || !item.source) return null;
  const [docId = "", version = ""] = item.source.split(" ");
  return documentSource(docId, version, { start: item.span_start, end: item.span_end, quote: item.quote });
}

function Statement({ item, documents, open }: { item: Item; documents: DocumentVersion[]; open: Open }) {
  const source = itemSource(item);
  const cited = source && documents.find((d) => d.doc_id === source.docId && d.label === source.version);
  const now = source && documents.find((d) => d.doc_id === source.docId && d.current);
  const mark = markOf(item.label, cited?.kind);
  return (
    <li className={cn("bg-surface py-2 pr-3 pl-3", mark.border)}>
      <Tag tone={mark.tone} icon={mark.icon}>
        {mark.word}
      </Tag>
      <p className="mt-1">{plainText(item.text)}</p>
      <p className="mt-1 flex flex-wrap items-center gap-2 text-xs">
        {source ? <SourceLink source={source} open={open} /> : <span>No source recorded</span>}
        {now && source && now.label !== source.version && <Tag tone="warn">Now replaced by {now.label}</Tag>}
      </p>
    </li>
  );
}

const SIDES = [
  { section: "client_account", title: "The client's account", kind: "petition", filing: "The petition" },
  { section: "other_account", title: "The other side's account", kind: "filed_document", filing: "The response" },
] as const;

function Accounts({ bundle, open }: { bundle: Bundle; open: Open }) {
  const { state, documents } = bundle;
  const items = state.items.filter((i) => SIDES.some((s) => s.section === i.section));
  const disputed = state.items.filter((i) => i.section === "comparison");
  return (
    <>
      <div className="grid grid-cols-2 divide-x">
        {SIDES.map((side) => {
          const said = items.filter((i) => i.section === side.section);
          const filed = documents.filter((d) => d.kind === side.kind && d.current);
          return (
            <Panel key={side.section} title={items.length ? side.title : side.filing}>
              {said.length > 0 ? (
                <ul className="space-y-2 p-3">
                  {said.map((item) => (
                    <Statement key={item.uid} item={item} documents={documents} open={open} />
                  ))}
                </ul>
              ) : filed.length > 0 ? (
                <ul className="space-y-2 p-3">
                  {filed.map((d) => (
                    <li key={d.doc_id} className={cn("bg-surface py-2 pr-3 pl-3", MARK.claim.border)}>
                      <Tag tone="warn" icon={MessageSquareQuote}>
                        A party&apos;s account, not proven
                      </Tag>
                      <p className="mt-1">
                        <SourceLink source={documentSource(d.doc_id, d.label)} open={open} />
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <None>Nothing from this side is available to you.</None>
              )}
            </Panel>
          );
        })}
      </div>
      {disputed.length > 0 && (
        <Panel title="Where they conflict">
          <ul className="space-y-2 p-3">
            {disputed.map((item) => (
              <Statement key={item.uid} item={item} documents={documents} open={open} />
            ))}
          </ul>
        </Panel>
      )}
    </>
  );
}

// --- hearing, reminder, approvals ---------------------------------------------------------

const textField = (fields: Record<string, unknown>, key: string) =>
  typeof fields[key] === "string" ? (fields[key] as string) : null;

/** The hearing as the newest notice the person may read states it, never an older one. */
function hearingOf(bundle: Bundle, notice: DocumentVersion) {
  const { state, requests, events } = bundle;
  const cites = (sources: { doc_id: string; label: string }[]) =>
    sources.some((s) => s.doc_id === notice.doc_id && s.label === notice.label);
  const proposal = state.proposals
    .filter((p) => cites(p.sources) && textField(p.fields, "hearing_at"))
    .sort((a, b) => a.turn - b.turn)
    .at(-1);
  if (proposal) {
    return { date: textField(proposal.fields, "hearing_at")!, place: textField(proposal.fields, "location") };
  }
  const since = new Set(events.filter((e) => e.seq >= (notice.arrived_seq ?? 0)).map((e) => e.request_id));
  const told = requests
    .filter((r) => since.has(r.request_id) && typeof r.facts.confirmed_hearing === "string")
    .sort((a, b) => a.turn - b.turn)
    .at(-1);
  return told ? { date: String(told.facts.confirmed_hearing), place: null } : null;
}

const approvalsLink = (item: string, actor: string) => `/approvals/?item=${encodeURIComponent(item)}&as=${actor}`;

function Hearing({ bundle, actor, open }: { bundle: Bundle; actor: string; open: Open }) {
  const { state, documents, approvals } = bundle;
  const notice = documents.find((d) => d.kind === "court_notice" && d.current);
  const hearing = notice ? hearingOf(bundle, notice) : null;
  const quote = notice && state.reviews.find((r) => lastPart(r.uid) === notice.doc_id && r.version === notice.version)?.quote;
  const saved = state.calendar.filter((c) => !c.closed_by && typeof (c.body as Record<string, unknown>).hearing_at === "string");

  return (
    <Panel title="Hearing and reminder">
      <dl className="space-y-3 px-4 py-3">
        <div>
          <dt className="text-xs text-muted-foreground">Hearing</dt>
          <dd>
            {!notice ? (
              "No court notice is available to you."
            ) : (
              <>
                {hearing ? (
                  <span className="text-base font-semibold">
                    {formatDate(hearing.date)}
                    {hearing.place && `, ${hearing.place}`}
                  </span>
                ) : (
                  <span>{quote ? `“${quote}”` : "Read the date in the notice."}</span>
                )}
                <span className="mt-1 flex flex-wrap items-center gap-2 text-xs">
                  <Tag tone="ok" icon={Gavel}>
                    Court record
                  </Tag>
                  <SourceLink source={documentSource(notice.doc_id, notice.label)} open={open} />
                </span>
              </>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Reminder</dt>
          {saved.length === 0 && <dd>No reminder is saved.</dd>}
          {saved.map((entry) => {
            const body = entry.body as Record<string, unknown>;
            const moved = hearing && body.hearing_at !== hearing.date;
            const approval = approvals.approvals.find((a) => a.action_id === entry.action_id);
            return (
              <dd key={entry.record_id} className="space-y-1">
                <span className="font-medium">
                  {fieldValue(body.owner, "owner")}, {fieldValue(body.remind_at)}
                </span>
                <span className="flex flex-wrap items-center gap-2 text-xs">
                  {moved ? (
                    <Tag tone="bad">Saved for an earlier hearing date</Tag>
                  ) : (
                    <Tag tone="ok" icon={CircleCheck}>
                      Saved in the calendar
                    </Tag>
                  )}
                  {approval && (
                    <Link className="text-primary underline" href={approvalsLink(approval.approval_id, actor)}>
                      Approved by {capital(approval.approver)}
                    </Link>
                  )}
                </span>
              </dd>
            );
          })}
        </div>
      </dl>
    </Panel>
  );
}

function Waiting({ bundle, actor }: { bundle: Bundle; actor: string }) {
  const { approvals } = bundle;
  const proposals = stillWaiting(approvals.proposals, approvals.approvals).filter((p) => p.status === "proposed");
  // An approval that stopped holding waits too, unless the change already has its own proposal or receipt.
  const lapsed: Approval[] = proposals.length
    ? []
    : approvals.approvals.filter(
        (a) => a.state === "needs_approval" && !approvals.approvals.some((b) => b.type === a.type && b.seq > a.seq),
      );
  return (
    <Panel title="Waiting for approval">
      {proposals.length + lapsed.length === 0 ? (
        <None>Nothing waits for approval.</None>
      ) : (
        <>
          <ul>
            {proposals.map((p) => (
              <li key={p.uid} className="border-b px-4 py-2">
                <Link className="text-primary underline" href={approvalsLink(p.uid, actor)} title={p.uid}>
                  {textField(p.fields, "title") ?? capital(words(p.type))}
                </Link>
                <span className="block text-xs text-muted-foreground">
                  {textField(p.fields, "remind_at") && `Remind ${fieldValue(p.fields.remind_at)}`}
                </span>
              </li>
            ))}
            {lapsed.map((a) => (
              <li key={a.approval_id} className="border-b px-4 py-2">
                <Link className="text-primary underline" href={approvalsLink(a.approval_id, actor)} title={a.approval_id}>
                  {textField(a.fields, "title") ?? capital(words(a.type))}
                </Link>
                <span className="block text-xs text-bad">The approval no longer holds.</span>
              </li>
            ))}
          </ul>
          <p className="px-4 py-2 text-xs text-muted-foreground">
            {approvals.may_approve ? "You may approve these." : "Someone with the right to approve must decide."}
          </p>
        </>
      )}
    </Panel>
  );
}

// --- tasks --------------------------------------------------------------------------------

function StatusTag({ status }: { status: string }) {
  if (status === "open") return <Tag tone="warn" icon={CircleDot}>Open</Tag>;
  if (status === "done") return <Tag tone="ok" icon={CircleCheck}>Done</Tag>;
  return <Tag tone="muted">{status === "stale" ? "Out of date" : capital(words(status))}</Tag>;
}

function Tasks({ bundle, open }: { bundle: Bundle; open: Open }) {
  const { state, documents } = bundle;
  const agreed = state.followups.map((f) => {
    const docId = f.source_uid ? lastPart(f.source_uid) : null;
    const source = docId
      ? documentSource(docId, labelOfVersion(documents, docId, f.source_version), { quote: f.quote })
      : null;
    return { key: f.uid, title: f.title, owner: f.owner, due: f.due, status: f.status, source, record: null };
  });
  const filed = state.tasks.map((t) => {
    const body = t.body as Record<string, unknown>;
    return {
      key: t.record_id,
      title: textField(body, "title") ?? "Task",
      owner: textField(body, "owner"),
      due: textField(body, "due"),
      status: textField(body, "status") ?? (t.closed_by ? "done" : "open"),
      source: null,
      record: t.record_id,
    };
  });
  const rows = [...agreed, ...filed].sort(
    (a, b) => Number(a.status !== "open") - Number(b.status !== "open") || (a.due ?? "9").localeCompare(b.due ?? "9"),
  );
  return (
    <Panel title="Tasks">
      {rows.length === 0 ? (
        <None>No tasks are recorded for you.</None>
      ) : (
        <table className="w-full text-left">
          <thead className="border-b text-xs text-muted-foreground">
            <tr>
              {["Task", "Owner", "Due", "Status", "Source"].map((head) => (
                <th key={head} className="px-4 py-1.5 font-medium">
                  {head}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.key} className="border-b align-top">
                <td className="px-4 py-2">{plainText(row.title)}</td>
                <td className={cn("px-4 py-2 whitespace-nowrap", !row.owner && "text-warn")}>
                  {row.owner ? capital(row.owner) : "No owner named"}
                </td>
                <td className="px-4 py-2 whitespace-nowrap">{row.due ? formatDate(row.due) : "No date given"}</td>
                <td className="px-4 py-2 whitespace-nowrap">
                  <StatusTag status={row.status} />
                </td>
                <td className="px-4 py-2">
                  {row.source ? (
                    <SourceLink source={row.source} open={open} />
                  ) : (
                    <span className="text-muted-foreground" title={row.record ?? undefined}>
                      Office record
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

// --- missing, changed ---------------------------------------------------------------------

const answerLink = (request: RequestView, actor: string) => `/ask/?request=${request.request_id}&as=${actor}`;

function Missing({ bundle, actor }: { bundle: Bundle; actor: string }) {
  const { state, requests, people } = bundle;
  const name = (id: string) => people.find((p) => p.actor_id === id)?.name ?? capital(id);
  const gaps = state.items.filter((i) => i.label === "gap" || i.section === "missing_evidence");
  const asked = requests
    .filter((r) => r.actor_id === actor && Array.isArray(r.facts.required_documents))
    .sort((a, b) => a.turn - b.turn)
    .at(-1);
  const required = asked ? (asked.facts.required_documents as string[]) : [];
  const from = (request: RequestView) => (
    <Link className="text-primary underline" href={answerLink(request, actor)}>
      From {name(request.actor_id)}&apos;s question{request.at && ` of ${formatDate(request.at)}`}
    </Link>
  );
  return (
    <Panel title="What is missing">
      {gaps.length + required.length === 0 ? (
        <None>Nothing is listed as missing for you.</None>
      ) : (
        <ul>
          {required.map((what) => (
            <li key={what} className="border-b px-4 py-2">
              <p>{capital(plainText(what))}</p>
              <p className="text-xs">{from(asked!)}</p>
            </li>
          ))}
          {gaps.map((item) => {
            const request = requests.find((r) => r.turn === item.turn);
            return (
              <li key={item.uid} className="border-b px-4 py-2">
                <p className="flex gap-2">
                  <CircleHelp aria-hidden className="mt-0.5 size-4 shrink-0 text-bad" />
                  {plainText(item.text)}
                </p>
                <p className="pl-6 text-xs">{request ? from(request) : "In the working brief"}</p>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}

function Changed({
  bundle,
  actor,
  since,
  open,
}: {
  bundle: Bundle;
  actor: string;
  since: number | null;
  open: Open;
}) {
  const { state, documents, events, requests, approvals, people } = bundle;
  const name = (id: string) => people.find((p) => p.actor_id === id)?.name ?? capital(id);
  // With no earlier visit, the latest arrival of documents is where the news starts.
  const arrivals = documents.map((d) => d.arrived_seq ?? 0);
  const from = since ?? Math.max(0, ...arrivals) - 1;
  const last = events.filter((e: TimelineEntry) => e.seq <= from).at(-1);

  const changes: { key: string; seq: number; what: ReactNode }[] = [];
  for (const d of documents) {
    if ((d.arrived_seq ?? 0) <= from) continue;
    const before = documents.filter((o) => o.doc_id === d.doc_id && o.version < d.version).at(-1);
    changes.push({
      key: `${d.doc_id}@${d.label}`,
      seq: d.arrived_seq ?? 0,
      what: (
        <>
          <SourceLink source={documentSource(d.doc_id, d.label)} open={open} /> arrived
          {before && `, replacing ${before.label}`}
        </>
      ),
    });
  }
  for (const approval of approvals.approvals) {
    if (approval.seq <= from) continue;
    changes.push({
      key: approval.approval_id,
      seq: approval.seq,
      what: (
        <>
          {name(approval.approver)} approved{" "}
          <Link className="text-primary underline" href={approvalsLink(approval.approval_id, actor)}>
            {textField(approval.fields, "title") ?? "an action"}
          </Link>
        </>
      ),
    });
  }
  for (const review of state.reviews) {
    if ((review.seq ?? 0) <= from) continue;
    const docId = lastPart(review.uid);
    changes.push({
      key: `review-${review.review_id}`,
      seq: review.seq ?? 0,
      // The reason is not shown: the API sends it to anyone who can read the document, and it can
      // speak of the team's own records (see API_REQUESTS.md).
      what: (
        <>
          {name(review.reviewer)} reviewed{" "}
          <SourceLink source={documentSource(docId, labelOfVersion(documents, docId, review.version))} open={open} />
        </>
      ),
    });
  }
  for (const event of events) {
    const request = event.seq > from && requests.find((r) => r.request_id === event.request_id);
    if (!request || changes.some((c) => c.key === request.request_id)) continue;
    changes.push({
      key: request.request_id,
      seq: event.seq,
      what: (
        <>
          {name(request.actor_id)} wrote:{" "}
          <Link className="text-primary underline" href={answerLink(request, actor)}>
            {plainText(request.text)}
          </Link>
        </>
      ),
    });
  }
  changes.sort((a, b) => b.seq - a.seq);

  return (
    <Panel title="Since your last visit">
      <p className="border-b px-4 py-1.5 text-xs text-muted-foreground">
        {since === null
          ? "No earlier visit is recorded in this browser, so the latest arrival and what followed are shown."
          : last?.at
            ? `You last looked when the matter stood at ${formatDate(last.at)}.`
            : "You last looked at the start of the matter."}
      </p>
      {changes.length === 0 ? (
        <None>Nothing has changed.</None>
      ) : (
        <ul>
          {changes.map((change) => (
            <li key={change.key} className="border-b px-4 py-2 [&_a]:line-clamp-2">
              {change.what}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

// --- the screen ---------------------------------------------------------------------------

function Workspace({ data, bundle }: { data: DataSource; bundle: Bundle }) {
  const [source, setSource] = useState<Source | null>(null);
  const seq = Math.max(0, ...bundle.events.map((e) => e.seq));
  const [since] = useState(() => lastVisit(`${data.mode}.${data.run}.${data.actor}`, seq));
  const me = bundle.people.find((p) => p.actor_id === data.actor);
  const nothing = bundle.documents.length === 0 && bundle.requests.length === 0;

  return (
    <div className={cn("grid h-full", source ? "grid-cols-[minmax(0,1fr)_440px]" : "grid-cols-1")}>
      <div className="min-h-0 overflow-auto" tabIndex={0} aria-label="Workspace">
        <header className="border-b bg-surface px-4 py-2">
          <h1 className="text-base font-semibold">{me ? `Matter ${me.matter}` : "Your matter"}</h1>
          <p className="text-xs text-muted-foreground">
            What {me?.name ?? capital(data.actor)} may see. Claims are marked until a court record confirms them.
          </p>
        </header>
        {nothing ? (
          <Empty title="Nothing here yet">Documents and records you may see will appear here.</Empty>
        ) : (
          <>
            <Accounts bundle={bundle} open={setSource} />
            <div className="grid grid-cols-2 divide-x">
              <Hearing bundle={bundle} actor={data.actor} open={setSource} />
              <Waiting bundle={bundle} actor={data.actor} />
            </div>
            <Tasks bundle={bundle} open={setSource} />
            <div className="grid grid-cols-2 divide-x">
              <Missing bundle={bundle} actor={data.actor} />
              <Changed bundle={bundle} actor={data.actor} since={since} open={setSource} />
            </div>
          </>
        )}
      </div>
      {source && (
        <aside className="flex min-h-0 flex-col border-l bg-surface">
          <SourceViewer data={data} source={source} onClose={() => setSource(null)} />
        </aside>
      )}
    </div>
  );
}
