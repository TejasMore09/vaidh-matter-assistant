// Response types, all taken from schema.d.ts (generated from docs/openapi.json by `npm run types`).
import type { components } from "./schema";

type Schemas = components["schemas"];

export type RunInfo = Schemas["RunInfo"];
export type Person = Schemas["PersonInfo"];
export type TimelineEntry = Schemas["TimelineEntry"];
export type RequestView = Schemas["RequestView"];
export type DocumentVersion = Schemas["DocumentVersion"];
export type DocumentText = Schemas["DocumentText"];
export type JudgmentText = Schemas["JudgmentText"];
export type ToolInfo = Schemas["ToolInfo"];
export type RunLimits = Schemas["RunLimits"];
export type TraceRow = Schemas["TraceRow"];
export type Queued = Schemas["Queued"];
export type Approved = Schemas["Approved"];
export type ApproveBody = Schemas["ApproveBody"];
export type Started = Schemas["Started"];
export type BreakBody = Omit<Schemas["Break"], "model">;
export type KillPoint = NonNullable<Schemas["Break"]["kill_worker_at"]>;

export type Proposal = Schemas["ProposalView"];
export type ApprovalRecord = Schemas["ApprovalRecord"];
export type Approval = Schemas["ApprovalView"];
export type ApprovalList = Schemas["ApprovalList"];
export type Receipt = Schemas["Receipt"];
export type SourceRef = Schemas["SourceName"] & { current?: boolean };
export type Fields = Record<string, unknown>;

/** Offsets of items, claims and passages count Unicode code points. */
export type Item = Schemas["Item"];
export type Claim = Schemas["Claim"];
export type Followup = Schemas["Followup"];
export type Memory = Schemas["MemoryRecord"];
export type LedgerRecord = Schemas["Effect"];
export type Review = Schemas["Review"];
export type MatterState = Schemas["State"];
export type Impact = Schemas["Impact"];
export type ObservationWindow = Schemas["WindowView"];

export type InvestigationInfo = Schemas["InvestigationInfo"];
export type Issue = Schemas["Issue"];
export type CaseFact = Schemas["CaseFact"];
export type Evidence = Schemas["Evidence"];
export type Finding = Schemas["Finding"];
export type FindingSource = Schemas["FindingSource"];
export type Conclusion = Schemas["Conclusion"];
export type Authority = Schemas["Authority"];
export type Challenge = Schemas["Challenge"];
export type Investigation = Schemas["Investigation"];
export type MissingEvidence = Schemas["MissingEvidence"];

export type BreakResult = Schemas["BreakResult"];
export type BreakReport = Schemas["BreakReport"];
