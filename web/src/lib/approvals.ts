import type { Approval, ApprovalRecord, DocumentVersion, Fields, MatterState, Proposal } from "./api/types";
import { currentLabel, lastPart } from "./format";

/** For a past moment of a recording: the saved state holds no approval status, so it is worked out
 *  by the write gate's own rules that can be read from it (carried out, or a source replaced). */
export function approvalsAt(state: MatterState): Approval[] {
  const done = new Set(state.receipts.map((r) => r.action_id));
  return state.approvals.map((record) => {
    if (done.has(record.action_id)) {
      return { ...record, state: "carried_out", reason: "the ledger has the receipt" };
    }
    const replaced = record.source_versions.some((source) => {
      const docId = lastPart(source.uid);
      const current = state.documents.find((d) => d.doc_id === docId && d.current);
      return current !== undefined && current.version !== source.version;
    });
    return replaced
      ? { ...record, state: "needs_approval", reason: "an approved source has been replaced since the approval" }
      : { ...record, state: "approved", reason: "the approval matches the current sources" };
  });
}

export function approvability(
  proposal: Proposal,
  documents: DocumentVersion[],
  mayApprove: boolean,
): { allowed: boolean; why: string } {
  if (!mayApprove) return { allowed: false, why: "You may not approve actions on this matter." };
  if (proposal.status !== "proposed") {
    return { allowed: false, why: `This proposal is ${proposal.status}, so it cannot be approved.` };
  }
  const old = proposal.sources.find((s) => {
    const now = currentLabel(documents, s.doc_id);
    return now !== undefined && now !== s.label;
  });
  if (old) {
    return { allowed: false, why: "A source of this proposal has been replaced since it was prepared." };
  }
  return { allowed: true, why: "You may approve. The server checks the payload and sources again." };
}

/** Proposals nobody has approved: one with an approval that still holds, or that was carried out,
 *  is shown with that approval instead. */
export function stillWaiting(proposals: Proposal[], approvals: Approval[]): Proposal[] {
  return proposals.filter(
    (p) =>
      !approvals.some((a) => a.action_id === p.uid && a.payload_hash === p.payload_hash && a.state !== "needs_approval"),
  );
}

/** The approval of the same kind of action that came before. */
export function previousApproval<A extends ApprovalRecord>(
  approvals: A[],
  type: string,
  before?: number,
): A | undefined {
  return approvals
    .filter((a) => a.type === type && (before === undefined || a.seq < before))
    .sort((a, b) => a.seq - b.seq)
    .at(-1);
}

const ORDER = ["title", "hearing_at", "remind_at", "due", "location", "owner", "recipient", "text", "matter", "operation"];

export interface FieldChange {
  key: string;
  before: unknown;
  after: unknown;
  /** "changed" only when both payloads state the field: an approval records more than a proposal. */
  change: "same" | "changed" | "only_before" | "only_after";
}

export function compareFields(before: Fields | undefined, after: Fields): FieldChange[] {
  const rank = (key: string) => (ORDER.indexOf(key) + 1 || ORDER.length + 1);
  const keys = [...new Set([...Object.keys(before ?? {}), ...Object.keys(after)])].sort(
    (a, b) => rank(a) - rank(b) || a.localeCompare(b),
  );
  return keys.map((key) => ({
    key,
    before: before?.[key],
    after: after[key],
    change:
      before === undefined
        ? "same"
        : !(key in before)
          ? "only_after"
          : !(key in after)
            ? "only_before"
            : JSON.stringify(before[key]) === JSON.stringify(after[key])
              ? "same"
              : "changed",
  }));
}
