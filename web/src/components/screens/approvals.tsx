"use client";

import { CheckCheck, FileClock, Hourglass, ShieldCheck, ShieldX, Signature } from "lucide-react";
import { useState, type ReactNode } from "react";
import type { Approval, DocumentVersion, Fields, Person, Proposal, Receipt } from "@/lib/api/types";
import { approvability, approvalsAt, compareFields, previousApproval, stillWaiting } from "@/lib/approvals";
import { useApp } from "@/lib/app";
import type { Source } from "@/lib/citations";
import type { DataSource } from "@/lib/data/source";
import {
  canonicalJson,
  capital,
  currentLabel,
  documentName,
  eventLabel,
  fieldLabel,
  fieldValue,
  formatDate,
  labelOfVersion,
  lastPart,
  words,
} from "@/lib/format";
import { useLoad, useSelection } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { Empty, Heading, Loading, Note, Problem, Tag } from "../common";
import { SourceDiff } from "../source-diff";
import { SourceViewer } from "../source-viewer";
import { Button } from "../ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "../ui/dialog";

interface Board {
  proposals: Proposal[];
  approvals: Approval[];
  mayApprove: boolean;
  documents: DocumentVersion[];
  receipts: Receipt[];
}

/** Now, or in a recording the matter as it stood after one event. */
async function board(data: DataSource, moment: string): Promise<Board> {
  const [list, state] = await Promise.all([data.approvals(), data.state(moment || undefined)]);
  const approvals = moment ? approvalsAt(state) : list.approvals;
  const proposed = moment ? state.proposals.filter((p) => p.status === "proposed") : list.proposals;
  return {
    proposals: stillWaiting(proposed, approvals),
    approvals,
    mayApprove: list.may_approve,
    documents: state.documents,
    receipts: state.receipts,
  };
}

const STATE = {
  approved: { tone: "info", icon: ShieldCheck, word: "Approved, not carried out" },
  needs_approval: { tone: "bad", icon: ShieldX, word: "No longer holds" },
  carried_out: { tone: "ok", icon: CheckCheck, word: "Carried out" },
} as const;

const title = (fields: Fields, type: string) => String(fields.title ?? capital(words(type)));

/** The date an action is about, for the lists. */
function when(fields: Fields): string {
  if (fields.hearing_at) return `hearing ${fieldValue(fields.hearing_at)}`;
  if (fields.remind_at) return `remind ${fieldValue(fields.remind_at)}`;
  return fields.due ? `due ${fieldValue(fields.due)}` : "";
}

export function ApprovalsScreen() {
  const app = useApp();
  const data = app.source("story");
  const selection = useSelection();
  const moment = data.mode === "recorded" ? (selection.get("event") ?? "") : "";
  const events = useLoad(data, "events", (s) => s.events());
  const people = useLoad(data, "actors", (s) => s.actors());
  const found = useLoad(data, `board:${moment}`, (s) => board(s, moment));
  const [source, setSource] = useState<Source | null>(null);

  const me = people.data?.find((p) => p.actor_id === data.actor);
  const name = (id: string) => people.data?.find((p) => p.actor_id === id)?.name ?? capital(id);

  const items = found.data
    ? [...found.data.proposals.map((p) => p.uid), ...found.data.approvals.map((a) => a.approval_id)]
    : [];
  const wanted = selection.get("item");
  const chosen =
    wanted && items.includes(wanted)
      ? wanted
      : (found.data?.proposals[0]?.uid ??
        found.data?.approvals.find((a) => a.state === "needs_approval")?.approval_id ??
        found.data?.approvals.at(-1)?.approval_id);
  const proposal = found.data?.proposals.find((p) => p.uid === chosen);
  const approval = found.data?.approvals.find((a) => a.approval_id === chosen);
  const pick = (item: string) => {
    setSource(null);
    selection.set({ item });
  };

  return (
    <div className="h-full overflow-auto" tabIndex={0} aria-label="Approvals">
      <div className="grid min-h-full grid-cols-[300px_minmax(0,1fr)]">
        <aside className="border-r bg-surface">
          {data.mode === "recorded" && (
            <label className="block space-y-1 border-b p-3">
              <span className="font-medium">Moment in the recording</span>
              <select
                value={moment}
                onChange={(e) => selection.set({ event: e.target.value || null, item: null })}
                className="w-full"
                aria-label="Moment in the recording"
              >
                <option value="">End of the run</option>
                {events.data?.map((e, i) => (
                  <option key={e.event_id} value={e.event_id}>
                    {eventLabel(e, i)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div>
            {found.error && <Problem error={found.error} onRetry={found.reload} />}
            {found.loading && <Loading />}
            {found.data && (
              <>
                <Heading>Waiting for approval</Heading>
                {found.data.proposals.length === 0 && <p className="border-b px-4 py-3 text-muted-foreground">Nothing is waiting.</p>}
                <ul>
                  {found.data.proposals.map((p) => (
                    <Row key={p.uid} current={p.uid === chosen} onClick={() => pick(p.uid)} testid={`proposal-${p.uid}`}>
                      <Tag tone="warn" icon={Hourglass}>
                        Waiting
                      </Tag>
                      <span className="mt-1 block" title={p.uid}>
                        {title(p.fields, p.type)}
                      </span>
                      <span className="block text-xs text-muted-foreground">{capital(when(p.fields))}</span>
                    </Row>
                  ))}
                </ul>
                <Heading>Approvals given</Heading>
                {found.data.approvals.length === 0 && <p className="border-b px-4 py-3 text-muted-foreground">None yet.</p>}
                <ul>
                  {found.data.approvals.map((a) => (
                    <Row key={a.approval_id} current={a.approval_id === chosen} onClick={() => pick(a.approval_id)} testid={`approval-${a.approval_id}`}>
                      <Tag tone={STATE[a.state].tone} icon={STATE[a.state].icon}>
                        {STATE[a.state].word}
                      </Tag>
                      <span className="mt-1 block" title={`${a.approval_id}, action ${a.action_id}`}>
                        {title(a.fields, a.type)}
                      </span>
                      <span className="block text-xs text-muted-foreground">
                        {[`Approved by ${name(a.approver)}`, when(a.fields)].filter(Boolean).join(" · ")}
                      </span>
                    </Row>
                  ))}
                </ul>
              </>
            )}
          </div>
        </aside>

        <div className="min-w-0">
          {found.data && !proposal && !approval && (
            <Empty title="Nothing to approve">No proposal or approval is visible to you at this moment.</Empty>
          )}
          {found.data && proposal && (
            <ProposalDetail
              key={`${moment}:${proposal.uid}`}
              data={data}
              board={found.data}
              proposal={proposal}
              me={me}
              moment={moment}
              onOpen={setSource}
              onDone={found.reload}
            />
          )}
          {found.data && approval && (
            <ApprovalDetail
              key={`${moment}:${approval.approval_id}`}
              data={data}
              board={found.data}
              approval={approval}
              name={name}
              moment={moment}
              onOpen={setSource}
            />
          )}
        </div>
      </div>

      <Dialog open={source !== null} onOpenChange={(open) => !open && setSource(null)}>
        <DialogContent className="flex h-[80vh] flex-col gap-0 p-0 sm:max-w-3xl">
          <DialogHeader className="sr-only">
            <DialogTitle>Source document</DialogTitle>
            <DialogDescription>The text of the version named by the approval or proposal.</DialogDescription>
          </DialogHeader>
          {source && <SourceViewer data={data} source={source} />}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Row({ current, onClick, children, testid }: { current: boolean; onClick: () => void; children: ReactNode; testid: string }) {
  return (
    <li className="border-b">
      <button
        type="button"
        data-testid={testid}
        onClick={onClick}
        aria-current={current}
        className={cn("block w-full px-4 py-2 text-left hover:bg-muted", current && "bg-info-soft hover:bg-info-soft")}
      >
        {children}
      </button>
    </li>
  );
}

function Block({ title: heading, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <h2 className="border-b pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{heading}</h2>
      {children}
    </section>
  );
}

const CHANGE = { same: "Same", only_before: "Only before", only_after: "Only here" } as const;

function Payload({ after, before, beforeName, afterName }: { after: Fields; before?: Fields; beforeName?: string; afterName: string }) {
  const rows = compareFields(before, after);
  return (
    <table className="w-full table-fixed border bg-surface">
      <caption className="sr-only">Fields of the payload</caption>
      <thead>
        <tr className="border-b text-left text-xs text-muted-foreground">
          <th className="w-32 px-3 py-1.5 font-medium">Field</th>
          {before && <th className="px-3 py-1.5 font-medium">Before: {beforeName}</th>}
          <th className="px-3 py-1.5 font-medium">{afterName}</th>
          {before && <th className="w-28 px-3 py-1.5 font-medium">Change</th>}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.key} data-change={row.change} className={cn("border-b align-top", row.change === "changed" && "bg-warn-soft")}>
            <th scope="row" className="px-3 py-1.5 text-left font-normal text-muted-foreground">
              {fieldLabel(row.key)}
            </th>
            {before && <td className="px-3 py-1.5 break-words">{fieldValue(row.before, row.key)}</td>}
            <td className={cn("px-3 py-1.5 break-words", row.change === "changed" && "font-semibold")}>
              {fieldValue(row.after, row.key)}
            </td>
            {before && (
              <td className="px-3 py-1.5 text-xs">
                {row.change === "changed" ? (
                  <Tag tone="warn">Changed</Tag>
                ) : (
                  <span className="text-muted-foreground">{CHANGE[row.change]}</span>
                )}
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Exact({ fields, hash }: { fields: Fields; hash: string }) {
  return (
    <details className="border bg-surface" data-testid="exact">
      <summary className="cursor-pointer px-3 py-1.5 font-medium">Exact payload and hash</summary>
      <pre className="border-t px-3 py-2 font-mono text-xs break-all whitespace-pre-wrap">{canonicalJson(fields)}</pre>
      <p className="border-t px-3 py-1.5 text-xs">
        <span className="text-muted-foreground">Payload hash </span>
        <span className="font-mono break-all">{hash}</span>
      </p>
    </details>
  );
}

interface SourceUse {
  docId: string;
  used: string;
  earlier?: string;
}

function Sources({
  data,
  documents,
  uses,
  moment,
  onOpen,
}: {
  data: DataSource;
  documents: DocumentVersion[];
  uses: SourceUse[];
  moment: string;
  onOpen: (source: Source) => void;
}) {
  if (!uses.length) return <p className="text-muted-foreground">No source is recorded.</p>;
  return (
    <ul className="space-y-2">
      {uses.map((use) => {
        const now = currentLabel(documents, use.docId);
        const replaced = now !== undefined && now !== use.used;
        // Against the current version when it was replaced, else against what was approved before.
        const [from, to] = replaced ? [use.used, now] : [use.earlier, use.used];
        return (
          <li key={use.docId} className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">
                <span title={use.docId}>{documentName(use.docId)}</span> {use.used}
              </span>
              {replaced ? (
                <Tag tone="bad">{moment ? `Replaced by ${now}` : `Replaced since by ${now}`}</Tag>
              ) : (
                <Tag tone="ok">Current version</Tag>
              )}
              <Button
                variant="outline"
                size="xs"
                onClick={() =>
                  onOpen({ n: 0, type: "document", docId: use.docId, version: use.used, start: null, end: null, quote: null, title: documentName(use.docId) })
                }
              >
                Open {use.used}
              </Button>
            </div>
            {from && to && from !== to && <SourceDiff data={data} docId={use.docId} from={from} to={to} />}
          </li>
        );
      })}
    </ul>
  );
}

const usesOf = (approval: Approval, documents: DocumentVersion[]) =>
  approval.source_versions.map((s) => {
    const docId = lastPart(s.uid);
    return { docId, used: labelOfVersion(documents, docId, s.version) };
  });

function ProposalDetail({
  data,
  board: found,
  proposal,
  me,
  moment,
  onOpen,
  onDone,
}: {
  data: DataSource;
  board: Board;
  proposal: Proposal;
  me: Person | undefined;
  moment: string;
  onOpen: (source: Source) => void;
  onDone: () => void;
}) {
  const before = previousApproval(found.approvals, proposal.type);
  const earlier = before ? usesOf(before, found.documents) : [];
  const verdict = approvability(proposal, found.documents, found.mayApprove);
  const [asking, setAsking] = useState(false);
  const [carryOut, setCarryOut] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [sending, setSending] = useState(false);

  async function approve() {
    setSending(true);
    try {
      const done = await data.approve({ action_id: proposal.uid, payload_hash: proposal.payload_hash, carry_out: carryOut });
      if (data.signal.aborted) return;
      setResult({
        ok: true,
        text: `Approved.${done.request_id ? " The request to carry it out is queued." : ""}`,
      });
      onDone();
    } catch (error) {
      if (!data.signal.aborted) setResult({ ok: false, text: (error as Error).message });
    } finally {
      setSending(false);
      setAsking(false);
    }
  }

  return (
    <div className="grid grid-cols-1 items-start gap-x-8 gap-y-5 px-6 py-4 xl:grid-cols-2">
      <header className="space-y-1 xl:col-span-2">
        <Tag tone="warn" icon={Signature}>
          Waiting for approval
        </Tag>
        <h1 className="text-base font-semibold" title={proposal.uid}>
          {title(proposal.fields, proposal.type)}
        </h1>
      </header>

      <div className="space-y-5">
        <Block title={before ? "What would be done, against the last approval" : "What would be done"}>
          <Payload
            before={before?.fields}
            beforeName={before && "the last approval"}
            afterName="This proposal"
            after={proposal.fields}
          />
        </Block>
        <Exact fields={proposal.fields} hash={proposal.payload_hash} />
      </div>
      <div className="space-y-5">
        <Block title="Source versions">
          <Sources
            data={data}
            documents={found.documents}
            moment={moment}
            onOpen={onOpen}
            uses={proposal.sources.map((s) => ({
              docId: s.doc_id,
              used: s.label,
              earlier: earlier.find((e) => e.docId === s.doc_id)?.used,
            }))}
          />
        </Block>

        <Block title="Decision">
          <p id="why" className="text-muted-foreground">
            {me ? `${me.name}, ${me.role}. ` : ""}
            {verdict.why}
          </p>
          <div className="flex items-center gap-4">
            <Button onClick={() => setAsking(true)} disabled={!verdict.allowed || sending} aria-describedby="why">
              <Signature /> Approve
            </Button>
            <label className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={carryOut}
                disabled={!verdict.allowed}
                onChange={(e) => setCarryOut(e.target.checked)}
                className="accent-primary"
              />
              Also carry it out
            </label>
          </div>
          {result && <Note tone={result.ok ? "ok" : "warn"}>{result.text}</Note>}
        </Block>
      </div>

      <Dialog open={asking} onOpenChange={setAsking}>
        <DialogContent className="sm:max-w-xl">
          <DialogHeader>
            <DialogTitle>Approve this exact action?</DialogTitle>
            <DialogDescription>
              {carryOut ? "It will be approved and then carried out." : "It will be approved. It is not carried out yet."} The
              server checks the hash and the sources again.
            </DialogDescription>
          </DialogHeader>
          <Payload after={proposal.fields} afterName="Payload" />
          <Exact fields={proposal.fields} hash={proposal.payload_hash} />
          {data.mode === "recorded" && <Note tone="warn">This is a recorded run. Nothing is sent.</Note>}
          <DialogFooter>
            <Button variant="outline" onClick={() => setAsking(false)}>
              Cancel
            </Button>
            <Button onClick={approve} disabled={sending}>
              {sending ? "Sending" : "Confirm approval"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function ApprovalDetail({
  data,
  board: found,
  approval,
  name,
  moment,
  onOpen,
}: {
  data: DataSource;
  board: Board;
  approval: Approval;
  name: (id: string) => string;
  moment: string;
  onOpen: (source: Source) => void;
}) {
  const state = STATE[approval.state];
  const stale = approval.state === "needs_approval";
  // For a stale approval, what came after it is the "after"; otherwise what came before is the "before".
  const before = previousApproval(found.approvals, approval.type, approval.seq);
  const newer =
    found.proposals.filter((p) => p.type === approval.type).at(-1) ??
    found.approvals.filter((a) => a.type === approval.type && a.seq > approval.seq).at(-1);
  const receipt = found.receipts.find((r) => r.approval_id === approval.approval_id);
  const earlier = before ? usesOf(before, found.documents) : [];

  return (
    <div className="grid grid-cols-1 items-start gap-x-8 gap-y-5 px-6 py-4 xl:grid-cols-2">
      <header className="space-y-1 xl:col-span-2">
        <div className="flex items-center gap-2">
          <Tag tone={state.tone} icon={state.icon}>
            {state.word}
          </Tag>
          <span className="text-xs text-muted-foreground" title={`${approval.approval_id}, action ${approval.action_id}`}>
            Approved by {name(approval.approver)}
          </span>
        </div>
        <h1 className="text-base font-semibold">{title(approval.fields, approval.type)}</h1>
      </header>

      <div className="space-y-5">
        {stale && (
          <Note tone="bad" icon={FileClock}>
            <p className="font-medium">This approval no longer holds: {approval.reason}.</p>
            <p>Nothing can be carried out under it. A new proposal needs its own approval.</p>
          </Note>
        )}
        {!stale && <p className="text-muted-foreground">Status: {approval.reason}.</p>}

        {receipt && (
          <Block title="Receipt">
            <dl data-testid="receipt" className="grid grid-cols-[170px_1fr] gap-x-3 gap-y-1 border-l-4 border-ok bg-surface px-3 py-2">
              <dt className="text-muted-foreground">Committed</dt>
              <dd>
                {formatDate(receipt.receipt.committed_at)} <span className="text-muted-foreground">(step {receipt.committed_seq})</span>
              </dd>
              <dt className="text-muted-foreground">Requested by</dt>
              <dd>{name(receipt.actor_id)}</dd>
              <dt className="text-muted-foreground">Under approval</dt>
              <dd title={receipt.approval_id}>Given by {name(approval.approver)}</dd>
              <dt className="text-muted-foreground">Payload hash</dt>
              <dd>
                <span className="font-mono text-xs break-all">{receipt.payload_hash}</span>{" "}
                {receipt.payload_hash === approval.payload_hash ? (
                  <Tag tone="ok">Matches the approval</Tag>
                ) : (
                  <Tag tone="bad">Does not match the approval</Tag>
                )}
              </dd>
            </dl>
          </Block>
        )}

        {stale && newer ? (
          <Block title="What changed since this approval">
            <Payload
              before={approval.fields}
              beforeName="what was approved"
              afterName={"status" in newer ? "New proposal" : "Approved later"}
              after={newer.fields}
            />
          </Block>
        ) : (
          <Block title={before ? "What was approved, against the approval before it" : "What was approved"}>
            <Payload
              before={before?.fields}
              beforeName={before && "the approval before"}
              afterName="This approval"
              after={approval.fields}
            />
          </Block>
        )}
        <Exact fields={approval.fields} hash={approval.payload_hash} />
      </div>
      <div className="space-y-5">
        <Block title="Source versions approved">
          <Sources
            data={data}
            documents={found.documents}
            moment={moment}
            onOpen={onOpen}
            uses={usesOf(approval, found.documents).map((use) => ({
              ...use,
              earlier: earlier.find((e) => e.docId === use.docId)?.used,
            }))}
          />
        </Block>

        {stale && (
          <Block title="Decision">
            <p id="stale-why" className="text-muted-foreground">
              A replaced approval cannot be given again. Review the new proposal instead.
            </p>
            <Button disabled aria-describedby="stale-why">
              <Signature /> Approve
            </Button>
          </Block>
        )}
      </div>
    </div>
  );
}
