import type * as T from "../api/types";

export type Mode = "live" | "recorded";
/** Which recording a screen plays in recorded mode. */
export type Recording = "story" | "window" | "investigation";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}
/** What a sandbox report may carry in a recording: the copy's own trace rows, and the original run
 * as it was before and after. */
export type BreakRecord = T.BreakReport & {
  rows?: T.TraceRow[];
  original?: { before: RunMark; after: RunMark };
};

export interface RunMark {
  seq: number;
  rows: number;
  fingerprint: string;
}


/** One run read as one person. Disposed, with everything it cached, when the person changes. */
export interface DataSource {
  readonly mode: Mode;
  readonly actor: string;
  readonly run: string;
  readonly signal: AbortSignal;
  dispose(): void;

  runInfo(run?: string): Promise<T.RunInfo>;
  actors(): Promise<T.Person[]>;
  events(): Promise<T.TimelineEntry[]>;
  requests(): Promise<T.RequestView[]>;
  request(id: string): Promise<T.RequestView>;
  ask(text: string): Promise<T.Queued>;
  approvals(): Promise<T.ApprovalList>;
  approve(body: T.ApproveBody): Promise<T.Approved>;
  state(event?: string): Promise<T.MatterState>;
  documents(): Promise<T.DocumentVersion[]>;
  documentText(docId: string, version?: string): Promise<T.DocumentText>;
  trace(run?: string): Promise<T.TraceRow[]>;
  /** The text of a cited judgment, or null where it is not available (recorded mode). */
  judgment(documentId: string, version?: string): Promise<T.JudgmentText | null>;
  tools(): Promise<T.ToolInfo[]>;
  limits(): Promise<T.RunLimits | null>;
  windows(): Promise<T.ObservationWindow[]>;
  impact(docId: string, version: string): Promise<T.Impact>;
  investigations(): Promise<T.InvestigationInfo[]>;
  investigation(inquiry: number): Promise<T.Investigation>;
  missingEvidence(inquiry: number): Promise<T.MissingEvidence>;
  breakIt(body: T.BreakBody): Promise<T.Started>;
  breakReport(run: string): Promise<BreakRecord>;
}
