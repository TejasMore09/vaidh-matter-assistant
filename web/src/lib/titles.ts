// A readable title for every internal ID a screen may have to show. The ID itself goes in a tooltip.
// Titles come only from records the reader was given, so nothing restricted can appear through one.
import type { Fields, MatterState } from "./api/types";
import { capital, documentName, lastPart, words } from "./format";

const KINDS: Record<string, string> = {
  memory: "Saved memory",
  item: "Point of the brief",
  tasks: "Task",
  task: "Task",
  calendar: "Calendar entry",
  outbox: "Message",
  ledger: "Ledger entry",
  claim: "Research claim",
  followup: "Agreed next step",
  proposal: "Proposed action",
  approval: "Approval",
  artifact: "Saved work",
  conclusion: "Conclusion",
};

const clip = (text: string, max = 110) => {
  const line = plainText(text).replace(/\s+/g, " ").trim();
  return line.length > max ? `${line.slice(0, max - 1).trimEnd()}…` : line;
};

const fieldsTitle = (fields: unknown) => String((fields as Fields | null)?.title ?? "");

/** The title of the action behind a proposal or an approval. */
export function actionTitle(state: MatterState | null | undefined, actionId: string): string {
  const found =
    state?.proposals.find((p) => p.uid === actionId) ??
    state?.approvals.find((a) => a.action_id === actionId) ??
    state?.receipts.find((r) => r.action_id === actionId)?.receipt;
  return fieldsTitle(found?.fields) || "Proposed action";
}

const is = (uid: string, id: string) => uid === id || lastPart(uid) === id || uid.endsWith(`#${id}`);

export function refTitle(ref: string, state?: MatterState | null): string {
  const approval = state?.approvals.find((a) => a.approval_id === ref);
  if (approval) return `Approval of ${actionTitle(state, approval.action_id)}`;
  if (/^AP-/.test(ref)) return "Approval";
  if (/^act-/.test(ref)) return actionTitle(state, ref);
  if (/^request-\d+$/.test(ref)) return "Earlier request";
  if (/^sc-[0-9a-f]+/.test(ref)) return "Judgment";

  const document = /^(matter-[a-z]-[a-z0-9-]+?)(?:[ @](v\d+))?$/.exec(ref);
  if (document) return [documentName(document[1]!), document[2]].filter(Boolean).join(" ");

  if (ref.startsWith("plan_task:")) return "Planned task";

  const colon = ref.indexOf(":");
  const kind = colon > 0 ? ref.slice(0, colon) : "";
  const id = colon > 0 ? ref.slice(colon + 1) : ref;
  const known = KINDS[kind] ?? "";

  const item = state?.items.find((i) => i.item_id === lastPart(id).split("#").at(-1) || i.uid === id);
  const claim = state?.claims.find((c) => is(c.uid, id));
  const followup = state?.followups.find((f) => is(f.uid, id) || is(f.uid, `followup-${id}`));
  const memory = state?.memory.find((m) => is(m.uid, id) || m.key === id);
  const effect = [...(state?.tasks ?? []), ...(state?.calendar ?? []), ...(state?.outbox ?? [])].find((r) => r.record_id === id);
  const proposal = state?.proposals.find((p) => p.uid === id);

  const of: Record<string, string | undefined> = {
    item: item?.text,
    claim: claim?.statement,
    followup: followup?.title,
    memory: memory && String(memory.value),
    tasks: effect && fieldsTitle(effect.body),
    calendar: effect && fieldsTitle(effect.body),
    outbox: effect && fieldsTitle(effect.body),
    proposal: state ? actionTitle(state, id) : undefined,
    approval: state?.approvals.some((a) => a.approval_id === id) ? refTitle(id, state) : undefined,
    artifact: lastPart(id) === "brief" ? "Working brief" : lastPart(id),
  };
  if (kind) return clip(of[kind] || known || capital(words(kind)));

  // A bare ID: look for it wherever it may be.
  const bare =
    followup?.title ??
    claim?.statement ??
    item?.text ??
    (effect && fieldsTitle(effect.body)) ??
    (proposal && fieldsTitle(proposal.fields)) ??
    (memory && String(memory.value));
  if (bare) return clip(bare);
  if (lastPart(id) === "brief") return "Working brief";
  return "Record";
}

/** Free text written by the run or its model, with internal names in it put into words. Quotes from
 *  sources are never passed through here: they are shown exactly. */
export const plainText = (text: string | null | undefined) =>
  (text ?? "")
    .replace(/\bmatter-[a-z]-[a-z0-9-]*[a-z0-9]/g, (id) => documentName(id))
    .replace(/\bsc-[0-9a-f]{8,}/g, "a judgment")
    .replace(/\b[a-z]+(?:_[a-z]+)+\b/g, (name) => words(name));

/** Titles may rest on a record that only the state before still holds. */
export function together(now: MatterState, before: MatterState | null): MatterState {
  if (!before) return now;
  return {
    ...now,
    items: [...now.items, ...before.items],
    proposals: [...now.proposals, ...before.proposals],
    approvals: [...now.approvals, ...before.approvals],
    claims: [...now.claims, ...before.claims],
    followups: [...now.followups, ...before.followups],
  };
}

const RECORDS: Record<string, string> = {
  I: "Issue",
  F: "Fact",
  E: "Passage",
  C: "Claim",
  K: "Conclusion",
  H: "Challenge",
  A: "Authority",
  G: "Gap",
  P: "Premise",
};

/** An investigation's short reference, such as "K1" or "1-K1", as words. */
export function recordName(id: string): string {
  const found = /^(?:\d+-)?([A-Z])(\d+)$/.exec(id);
  return found && RECORDS[found[1]!] ? `${RECORDS[found[1]!]} ${found[2]}` : id;
}
