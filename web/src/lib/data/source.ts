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
  windows(): Promise<T.ObservationWindow[]>;
  impact(docId: string, version: string): Promise<T.Impact>;
  investigations(): Promise<T.InvestigationInfo[]>;
  investigation(inquiry: number): Promise<T.Investigation>;
  missingEvidence(inquiry: number): Promise<T.MissingEvidence>;
  breakIt(body: T.BreakBody): Promise<T.Started>;
  breakReport(run: string): Promise<T.BreakReport>;
}
