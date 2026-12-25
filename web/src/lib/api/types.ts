// Response types. Those the API declares come from schema.d.ts (generated from docs/openapi.json).
// The API declares many records as open objects; their shapes are written here by hand from
// docs/API.md and the recorded fixtures (see web/API_REQUESTS.md).
import type { components } from "./schema";

type Schemas = components["schemas"];

export type RunInfo = Schemas["RunInfo"];
export type Person = Schemas["PersonInfo"];
export type TimelineEntry = Schemas["TimelineEntry"];
export type RequestView = Schemas["RequestView"];
export type DocumentVersion = Schemas["DocumentVersion"];
export type DocumentText = Schemas["DocumentText"];
export type TraceRow = Schemas["TraceRow"];
export type Queued = Schemas["Queued"];
export type Approved = Schemas["Approved"];
export type ApproveBody = Schemas["ApproveBody"];
export type Started = Schemas["Started"];
export type BreakBody = Omit<Schemas["Break"], "model">;
export type KillPoint = NonNullable<Schemas["Break"]["kill_worker_at"]>;

export type Fields = Record<string, unknown>;

export interface SourceRef {
  doc_id: string;
  label: string;
  current?: boolean;
}

export interface Proposal {
  uid: string;
  version: number;
  type: string;
  fields: Fields;
  payload_hash: string;
  status: string;
  sources: SourceRef[];
  turn?: number;
  owner?: string | null;
  due?: string | null;
  about?: Fields;
}

export interface ApprovalRecord {
  approval_id: string;
  approver: string;
  action_id: string;
  type: string;
  fields: Fields;
  payload_hash: string;
  source_versions: { uid: string; version: number }[];
  seq: number;
}

export interface Approval extends ApprovalRecord {
  state: "approved" | "needs_approval" | "carried_out";
  reason: string;
}

export interface ApprovalList {
  proposals: Proposal[];
  approvals: Approval[];
  may_approve: boolean;
}

export interface Receipt {
  action_id: string;
  type: string;
  payload_hash: string;
  approval_id: string;
  actor_id: string;
  committed_seq: number;
  receipt: {
    action_id: string;
    payload_hash: string;
    approval_id: string;
    type: string;
    fields: Fields;
    committed_seq: number;
    committed_at: string;
  };
}

/** A point of the working brief. Offsets count Unicode code points. */
export interface Item {
  uid: string;
  item_id: string;
  section: string;
  label: string;
  text: string;
  source_type: string | null;
  source_version: string | null;
  span_start: number | null;
  span_end: number | null;
  quote: string | null;
  source?: string | null;
  status: string;
  turn: number;
}

export interface Claim {
  uid: string;
  statement: string;
  verdict: string;
  note: string | null;
  source_type: string | null;
  source_version: string | null;
  span_start: number | null;
  span_end: number | null;
  quote: string | null;
  source?: string | null;
  status: string;
  turn: number;
}

export interface Followup {
  uid: string;
  title: string;
  owner: string | null;
  due: string | null;
  status: string;
  source_uid: string | null;
  source_version: number | null;
  quote: string | null;
  turn: number;
}

export interface Memory {
  uid: string;
  key: string;
  value: string;
  visibility: string;
  status: string;
  assertion: string;
  source_uid: string | null;
  quote: string | null;
}

export interface LedgerRecord {
  record_id: string;
  body: Fields;
  origin: string;
  action_id: string | null;
}

export interface Review {
  review_id: number;
  uid: string;
  version: number;
  reviewer: string;
  reason: string;
  quote: string | null;
  seq: number;
}

export interface MatterState {
  event: { seq: number | null; event_id: string | null; at: string | null };
  documents: DocumentVersion[];
  artifacts: Fields[];
  items: Item[];
  claims: Claim[];
  followups: Followup[];
  memory: Memory[];
  proposals: Proposal[];
  approvals: ApprovalRecord[];
  receipts: Receipt[];
  tasks: LedgerRecord[];
  calendar: LedgerRecord[];
  outbox: LedgerRecord[];
  reviews: Review[];
  requests: RequestView[];
  research: Fields[];
}

export interface Impact {
  document: string;
  version: string;
  kind: string;
  event: string | null;
  seq: number;
  replaced: string[];
  stale: { ref: string; what: string; text: unknown; rests_on: string; now: string }[];
  reopened_conclusions: Fields[];
  approvals_no_longer_valid: { ref: string; what: string; text: string; why: string; used_later: boolean }[];
  left_alone: { what: string; count: number; refs: string[]; why: string }[];
}

export interface ObservationWindow {
  window_id: number;
  event_id: string;
  strategy: string;
  actor_id: string;
  decision: "wait" | "review" | "no_review";
  reason: string | null;
  seq: number;
  documents: { doc_id: string; label: string; reviewed: boolean; reasons: { material: boolean; why: string }[] }[];
  reviews: { doc_id: string; label: string; outcome: string; reason: string; quote: string | null }[];
}

export interface InvestigationInfo {
  inquiry: number;
  request_id: string | null;
  question: string | null;
  last_turn: number;
  issues: number;
  findings: number;
  conclusions: number;
  reopened: number;
}

export interface Issue {
  id: string;
  kind: string;
  question: string;
  side_for: string;
  side_against: string;
  status: string;
}

export interface CaseFact {
  id: string;
  proven: boolean;
  quote: string;
  source_id: string;
  standing: string;
  statement: string;
  version: string;
  status: string;
}

export interface Evidence {
  id: string;
  issue: string;
  side: string;
  role: string;
  title: string;
  decided: string;
  document_id: string;
  source_version: string;
  start: number;
  end: number;
  quote: string;
  shows: string;
  status: string;
}

export interface FindingSource {
  document_id: string;
  title: string;
  source_version: string;
  start: number;
  end: number;
  quote: string;
}

export interface Finding {
  claim: string;
  status: string;
  issue: string | null;
  side: string | null;
  role: string | null;
  statement: string;
  sources: FindingSource[];
  reason: string | null;
}

export interface Conclusion {
  id: string;
  issue: string;
  statement: string;
  strength: string;
  would_change: string;
  claims: string[];
  contrary: string[];
  facts: string[];
  status: string;
  effect?: { effect: string; turn: number; why: string };
}

export interface Authority {
  id: string;
  name: string;
  citation: string;
  year: string;
  status: string;
  cited_in: string;
  said: string;
}

export interface Challenge {
  id: string;
  target: string;
  opposing_reading: string;
  why: string;
  answer: string;
  strength: string;
  status: string;
}

export interface Investigation {
  inquiry: number | string;
  issues: Issue[];
  facts: CaseFact[];
  evidence: Evidence[];
  findings: Finding[];
  rejected: Finding[];
  authorities: Authority[];
  unavailable_authorities: Authority[];
  challenges: Challenge[];
  conclusions: Conclusion[];
  gaps: { id: string; issue: string; missing: string; matters: string; status: string }[];
}

export interface MissingEvidence {
  open_conclusions: { ref: string; statement: string; strength: string; would_change: string }[];
  missing: {
    rank: number;
    missing: string;
    matters: string;
    also_named: string[];
    conclusions: number;
    bears_on: {
      conclusion: string;
      statement: string;
      tests: { ref: string; side: string; text: string }[];
      could: string[];
      basis: string;
    }[];
  }[];
  without_a_named_gap: string[];
  note: string;
}

export interface BreakResult {
  requests: { request_id: string; kind: string; turn: number; status?: string; outcome?: string | null; failure: string | null }[];
  worker_killed: boolean | null;
  workers_used: number;
  tool_calls_refused: number | null;
  new_effects: Record<string, number>;
  duplicate_effects: number;
  audit_chain_intact: boolean;
}

export interface BreakReport {
  run: string;
  copy_of: string;
  change: BreakBody & { model?: string };
  status: "waiting" | "working" | "finished";
  result: BreakResult | null;
}
