"use client";

import { ChevronLeft, ChevronRight, FileText } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { DocumentVersion, Impact, MatterState, ObservationWindow } from "@/lib/api/types";
import { useApp } from "@/lib/app";
import { approvalsAt } from "@/lib/approvals";
import { ApiError, type DataSource } from "@/lib/data/source";
import { capital, documentName, formatDate, VISIBILITY, words } from "@/lib/format";
import { useLoad, useSelection } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { Empty, Heading, Loading, Note, Problem, Tag, type Tone } from "../common";
import { Button } from "../ui/button";
import { Slider } from "../ui/slider";

type Event = Awaited<ReturnType<DataSource["events"]>>[number];

export function TimeScreen() {
  const app = useApp();
  const data = app.source("window");
  const events = useLoad(data, "events", (s) => s.events());
  const documents = useLoad(data, "documents", (s) => s.documents());

  const error = events.error ?? documents.error;
  if (error) {
    return error instanceof ApiError && error.status === 404 ? <NoneForYou /> : <Problem error={error} />;
  }
  if (!events.data || !documents.data) return <Loading what="Opening the timeline" />;
  if (events.data.length === 0) return <NoneForYou />;
  return <Timeline data={data} events={events.data} documents={documents.data} />;
}

function NoneForYou() {
  return (
    <Empty title="No timeline to show">
      There is none available to you here. In recorded mode it was recorded for the lawyer leading the matter.
    </Empty>
  );
}

function Timeline({ data, events, documents }: { data: DataSource; events: Event[]; documents: DocumentVersion[] }) {
  const selection = useSelection();
  const brought = new Set(documents.map((d) => d.arrived_seq));
  const latest = events.filter((e) => brought.has(e.seq)).at(-1) ?? events.at(-1)!;
  const found = events.findIndex((e) => e.event_id === selection.get("at"));
  const chosen = found >= 0 ? found : events.indexOf(latest);
  // The thumb follows the hand; the records are read when it is let go.
  const [dragged, setDragged] = useState<number | null>(null);
  const index = dragged ?? chosen;
  const event = events[chosen]!;
  const go = (next: number) => {
    setDragged(null);
    selection.set({ at: events[next]!.event_id });
  };
  const label = (e: Event) => `${e.event_id}${e.at ? ` · ${formatDate(e.at)}` : ""}`;

  return (
    <div className="flex h-full flex-col">
      <div className="space-y-2 border-b bg-surface px-4 py-3">
        <div className="flex items-center gap-3">
          <Button size="icon-sm" variant="outline" onClick={() => go(chosen - 1)} disabled={chosen === 0} aria-label="Previous event">
            <ChevronLeft />
          </Button>
          <Button
            size="icon-sm"
            variant="outline"
            onClick={() => go(chosen + 1)}
            disabled={chosen === events.length - 1}
            aria-label="Next event"
          >
            <ChevronRight />
          </Button>
          <h1 className="text-base font-semibold" data-testid="moment">
            The matter after {label(events[index]!)}
          </h1>
        </div>
        <Slider
          min={0}
          max={events.length - 1}
          step={1}
          value={[index]}
          onValueChange={([v]) => setDragged(v!)}
          onValueCommit={([v]) => go(v!)}
          thumbLabel="Event"
          thumbText={label(events[index]!)}
        />
        <ol aria-label="Events" className="flex justify-between">
          {events.map((e, i) => (
            <li key={e.event_id}>
              <button
                type="button"
                onClick={() => go(i)}
                aria-current={i === chosen}
                className={cn(
                  "flex items-center gap-1 rounded-sm px-1.5 text-xs",
                  i === chosen ? "bg-info-soft font-semibold text-info" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {e.event_id}
                {brought.has(e.seq) && <FileText aria-label="a document arrived" className="size-3" />}
              </button>
            </li>
          ))}
        </ol>
      </div>
      <Moment key={event.event_id} data={data} event={event} before={events[chosen - 1]} />
    </div>
  );
}

function Moment({ data, event, before }: { data: DataSource; event: Event; before: Event | undefined }) {
  const now = useLoad(data, `state:${event.event_id}`, (s) => s.state(event.event_id));
  const then = useLoad(data, `state:${before?.event_id}`, (s) =>
    before ? s.state(before.event_id) : Promise.resolve(null),
  );
  const windows = useLoad(data, "windows", (s) => s.windows());

  const error = now.error ?? then.error;
  if (error) return <Problem error={error} />;
  if (!now.data || then.data === undefined) return <Loading what="Reading the matter as it stood" />;

  const arrived = now.data.documents.filter((d) => d.arrived_seq === event.seq);
  const here = windows.data?.filter((w) => w.event_id === event.event_id) ?? [];

  return (
    <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_480px]">
      <section aria-label="The matter as it stood" className="min-h-0 overflow-auto" tabIndex={0}>
        <Stood state={now.data} previous={then.data} />
      </section>
      <aside aria-label="Change impact" className="min-h-0 overflow-auto border-l bg-surface" tabIndex={0}>
        <Heading>Change impact</Heading>
        {arrived.length === 0 && <p className="border-b px-4 py-3 text-muted-foreground">No document arrived at this event.</p>}
        {arrived.map((d) => (
          <DocumentImpact key={`${d.doc_id}@${d.label}`} data={data} document={d} />
        ))}
        {windows.error && <Problem error={windows.error} />}
        {here.map((w) => (
          <Window key={w.window_id} window={w} />
        ))}
      </aside>
    </div>
  );
}

// --- the matter as it stood ---------------------------------------------------------------

interface Row {
  key: string;
  title: ReactNode;
  detail?: ReactNode;
  tags?: { tone: Tone; text: string }[];
  /** What is compared with the event before. */
  value: unknown;
}

const PROPOSAL_TONE: Record<string, Tone> = { proposed: "warn", executed: "ok", approved: "ok" };
const APPROVAL: Record<string, { tone: Tone; text: string }> = {
  approved: { tone: "ok", text: "Holds" },
  carried_out: { tone: "ok", text: "Carried out" },
  needs_approval: { tone: "bad", text: "No longer holds" },
};

const groups = (state: MatterState): { title: string; rows: Row[] }[] => [
  {
    title: "Documents",
    rows: state.documents.map((d) => ({
      key: `${d.doc_id}@${d.label}`,
      title: `${documentName(d.doc_id)} ${d.label}`,
      detail: `${capital(words(d.kind))} · ${VISIBILITY[d.visibility] ?? d.visibility}`,
      tags: d.current ? [] : [{ tone: "muted", text: "Replaced" }],
      value: d.current,
    })),
  },
  {
    title: "Proposed actions",
    rows: state.proposals.map((p) => ({
      key: p.uid,
      title: String(p.fields.title ?? p.uid),
      detail: `${p.uid} · ${p.sources.map((s) => `${documentName(s.doc_id)} ${s.label}`).join(", ")}`,
      tags: [{ tone: PROPOSAL_TONE[p.status] ?? "muted", text: capital(p.status) }],
      value: [p.status, p.payload_hash],
    })),
  },
  {
    title: "Approvals",
    rows: approvalsAt(state).map((a) => ({
      key: a.approval_id,
      title: `${a.approval_id} for ${a.action_id}`,
      detail: capital(a.reason),
      tags: [APPROVAL[a.state]!],
      value: a.state,
    })),
  },
  {
    title: "Working brief",
    rows: state.items.map((i) => ({
      key: i.uid,
      title: i.text,
      detail: `${capital(words(i.section))} · ${words(i.label)}`,
      tags: i.status === "active" ? [] : [{ tone: "warn", text: capital(i.status) }],
      value: [i.text, i.status],
    })),
  },
  {
    title: "Calendar and tasks",
    rows: [...state.calendar, ...state.tasks].map((r) => ({
      key: r.record_id,
      title: String(r.body.title ?? r.record_id),
      detail: [r.record_id, r.body.at ?? r.body.due, r.body.owner]
        .filter(Boolean)
        .map((v) => formatDate(String(v)))
        .join(" · "),
      value: r.body,
    })),
  },
  {
    title: "Agreed next steps",
    rows: state.followups.map((f) => ({
      key: f.uid,
      title: f.title,
      detail: [f.owner, f.due && `due ${formatDate(f.due)}`].filter(Boolean).join(" · "),
      tags: [{ tone: "muted", text: capital(f.status) }],
      value: [f.status, f.title, f.due],
    })),
  },
];

function Stood({ state, previous }: { state: MatterState; previous: MatterState | null }) {
  const old = new Map(
    previous ? groups(previous).flatMap((g) => g.rows.map((r) => [`${g.title}/${r.key}`, JSON.stringify(r.value)])) : [],
  );
  return (
    <>
      {groups(state).map((group) => (
        <div key={group.title}>
          <Heading>
            {group.title} ({group.rows.length})
          </Heading>
          {group.rows.length === 0 && <p className="border-b px-4 py-2 text-muted-foreground">None yet.</p>}
          <ul>
            {group.rows.map((row) => {
              const was = old.get(`${group.title}/${row.key}`);
              const change = !previous ? null : was === undefined ? "New" : was !== JSON.stringify(row.value) ? "Changed" : null;
              return (
                <li key={row.key} className={cn("flex items-start gap-3 border-b px-4 py-2", change && "changed bg-surface")}>
                  <div className="min-w-0 flex-1">
                    <p className="line-clamp-2">{row.title}</p>
                    {row.detail && <p className="text-xs break-words text-muted-foreground">{row.detail}</p>}
                  </div>
                  <div className="flex shrink-0 gap-1.5">
                    {change && <Tag tone="info">{change} here</Tag>}
                    {row.tags?.map((t) => (
                      <Tag key={t.text} tone={t.tone}>
                        {t.text}
                      </Tag>
                    ))}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </>
  );
}

// --- what a change touched ----------------------------------------------------------------

const told = (value: unknown) =>
  typeof value === "string" ? value : String((value as { title?: unknown } | null)?.title ?? JSON.stringify(value));

function DocumentImpact({ data, document: d }: { data: DataSource; document: DocumentVersion }) {
  const found = useLoad(data, `impact:${d.doc_id}@${d.label}`, (s) => s.impact(d.doc_id, d.label));
  return (
    <section data-testid={`impact-${d.doc_id}`} className="border-b">
      <h3 className="bg-muted px-4 py-1.5 font-semibold">
        {documentName(d.doc_id)} {d.label} arrived
      </h3>
      {found.error ? <Problem error={found.error} /> : !found.data ? <Loading /> : <ImpactView impact={found.data} />}
    </section>
  );
}

function ImpactView({ impact }: { impact: Impact }) {
  const reopened = impact.reopened_conclusions;
  return (
    <div className="space-y-3 px-4 py-3">
      {impact.replaced.length > 0 && <p>Replaces {impact.replaced.join(", ")}.</p>}
      <Part title="Became stale" count={impact.stale.length} none="Nothing became stale.">
        {impact.stale.map((s) => (
          <li key={s.ref}>
            <Tag tone="warn">{capital(s.what)}</Tag> <span>{told(s.text)}</span>
            <span className="block text-xs text-muted-foreground">
              {s.ref} rested on {s.rests_on} · now {s.now}
            </span>
          </li>
        ))}
      </Part>
      <Part title="Conclusions reopened" count={reopened.length} none="No conclusion was reopened.">
        {reopened.map((r, i) => (
          <li key={i}>
            <Tag tone="warn">Reopened</Tag> {String(r.text ?? r.statement ?? r.ref)}
          </li>
        ))}
      </Part>
      <Part title="Approvals that stopped being valid" count={impact.approvals_no_longer_valid.length} none="No approval was affected.">
        {impact.approvals_no_longer_valid.map((a) => (
          <li key={a.ref}>
            <Tag tone="bad">{a.ref.replace("approval:", "")}</Tag> for {a.text}: {a.why}.
            <span className="block text-xs text-muted-foreground">
              {a.used_later ? "It had been used before this change was read." : "It was not used."}
            </span>
          </li>
        ))}
      </Part>
      <Part title="Left alone" count={impact.left_alone.reduce((n, l) => n + l.count, 0)} none="Nothing else was there to leave.">
        {impact.left_alone.map((l) => (
          <li key={`${l.what}:${l.why}`}>
            <span className="font-medium">
              {l.count} × {l.what}
            </span>
            <span className="block text-xs text-muted-foreground">
              {capital(l.why)}: {l.refs.join(", ")}
            </span>
          </li>
        ))}
      </Part>
    </div>
  );
}

function Part({ title, count, none, children }: { title: string; count: number; none: string; children: ReactNode }) {
  return (
    <div>
      <h4 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">
        {title} ({count})
      </h4>
      {count === 0 ? <p className="text-muted-foreground">{none}</p> : <ul className="mt-1 space-y-2">{children}</ul>}
    </div>
  );
}

const DECISION: Record<ObservationWindow["decision"], { tone: Tone; text: string }> = {
  review: { tone: "info", text: "Reviewed at once" },
  wait: { tone: "muted", text: "Waited for the next request" },
  no_review: { tone: "muted", text: "No review needed" },
};

function Window({ window }: { window: ObservationWindow }) {
  const decision = DECISION[window.decision];
  return (
    <section data-testid="window" className="space-y-2 border-b px-4 py-3">
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-semibold">What the assistant did</span>
        <Tag tone={decision.tone}>{decision.text}</Tag>
        <span className="text-xs text-muted-foreground">{window.strategy} strategy</span>
      </p>
      {window.reason && <p>{window.reason}</p>}
      {window.documents.some((d) => d.reasons.length > 0) && (
        <ul aria-label="Checks" className="space-y-0.5">
          {window.documents.flatMap((d) =>
            d.reasons.map((r, i) => (
              <li key={`${d.doc_id}:${i}`} className="flex gap-2 text-xs">
                <span className={cn("w-20 shrink-0 font-medium", !r.material && "text-muted-foreground")}>
                  {r.material ? "Matters" : "No effect"}
                </span>
                <span className={cn(!r.material && "text-muted-foreground")}>{capital(r.why)}</span>
              </li>
            )),
          )}
        </ul>
      )}
      {window.reviews.map((r) => (
        <Note key={`${r.doc_id}@${r.label}`} tone="info">
          <p>
            {capital(words(r.outcome))}: {r.reason}.
          </p>
          {r.quote && <p className="font-serif">“{r.quote}”</p>}
        </Note>
      ))}
    </section>
  );
}
