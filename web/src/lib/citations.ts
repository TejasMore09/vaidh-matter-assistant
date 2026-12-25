import type { DocumentVersion, MatterState, RequestView } from "./api/types";
import { documentName, labelOfVersion, lastPart, words } from "./format";

export interface Source {
  n: number;
  type: "document" | "library";
  docId: string;
  /** Version label, such as "v2". */
  version: string;
  start: number | null;
  end: number | null;
  quote: string | null;
  title: string;
}

export type Standing = "claim" | "court" | "authority" | "gap" | "step" | "note" | "proposal";

export interface Point {
  id: string;
  standing: Standing;
  word: string;
  text: string;
  detail?: string;
  sources: number[];
}

export interface Cited {
  points: Point[];
  sources: Source[];
  /** Records the answer rests on that are not documents, such as an approval. */
  others: string[];
}

export const STANDING_WORD: Record<Standing, string> = {
  claim: "Party claim, not proven",
  court: "Confirmed by court record",
  authority: "Court reasoning",
  gap: "Missing evidence",
  step: "Agreed next step",
  note: "Team note",
  proposal: "Proposed, needs approval",
};

export function standingOf(label: string, kind: string | undefined): Standing {
  if (label === "gap") return "gap";
  if (label === "commitment") return "step";
  if (label === "reasoning") return "authority";
  if (label === "allegation" || label === "submission") return "claim";
  if (kind === "court_notice") return "court";
  return "note";
}

export const isLibraryId = (id: string) => /^sc-[0-9a-f]+$/.test(id);

/** Builds the numbered points and sources of one answer from what the run saved. */
export function cite(request: RequestView, state: MatterState): Cited {
  const sources: Source[] = [];
  const keys = new Map<string, number>();
  const points: Point[] = [];
  const documents: DocumentVersion[] = state.documents;

  const add = (source: Omit<Source, "n" | "title"> & { title?: string }): number => {
    const key = `${source.docId}|${source.version}|${source.start}|${source.end}|${source.quote ?? ""}`;
    const found = keys.get(key);
    if (found) return found;
    const n = sources.length + 1;
    // Judgments have no names in the run's records, so they are numbered until the library gives one.
    const judgments = [...new Set(sources.filter((s) => s.type === "library").map((s) => s.docId))];
    const at = judgments.indexOf(source.docId);
    const judgment = `Judgment ${at >= 0 ? at + 1 : judgments.length + 1}`;
    const title =
      source.title ??
      (source.type === "library" ? judgment : `${documentName(source.docId)} ${source.version}`);
    sources.push({ ...source, n, title });
    keys.set(key, n);
    return n;
  };

  const whole = (docId: string, version: string) =>
    add({ type: "document", docId, version, start: null, end: null, quote: null });

  const saved = (record: {
    source_type: string | null;
    source?: string | null;
    source_version: string | null;
    span_start: number | null;
    span_end: number | null;
    quote: string | null;
  }): number[] => {
    if (!record.source_type || !record.source) return [];
    const [docId = "", second = ""] = record.source.split(" ");
    const library = record.source_type === "library";
    return [
      add({
        type: library ? "library" : "document",
        docId,
        version: library ? (record.source_version ?? "") : second,
        start: record.span_start,
        end: record.span_end,
        quote: record.quote,
      }),
    ];
  };

  const kindOf = (docId: string) => documents.find((d) => d.doc_id === docId)?.kind;

  for (const deliverable of request.deliverables) {
    const proof = Array.isArray(deliverable.proof) ? (deliverable.proof as string[]) : [];
    for (const ref of proof) {
      if (points.some((p) => p.id === ref)) continue;
      const item = state.items.find((i) => i.item_id === ref);
      const claim = state.claims.find((c) => c.statement === ref);
      const proposal = state.proposals.find((p) => p.uid === ref);
      if (item) {
        const standing = standingOf(item.label, kindOf(item.source?.split(" ")[0] ?? ""));
        points.push({ id: ref, standing, word: STANDING_WORD[standing], text: item.text, sources: saved(item) });
      } else if (claim) {
        const supported = claim.verdict === "supported";
        points.push({
          id: ref,
          standing: "authority",
          word: supported ? "Checked: supported by the passage" : `Checked: ${words(claim.verdict)}`,
          text: claim.statement,
          detail: claim.note ?? undefined,
          sources: saved(claim),
        });
      } else if (proposal) {
        const fields = proposal.fields;
        const done = proposal.status === "executed";
        points.push({
          id: ref,
          standing: "proposal",
          word: done ? "Carried out" : proposal.status === "proposed" ? STANDING_WORD.proposal : `Proposal ${proposal.status}`,
          text: String(fields.title ?? proposal.type),
          sources: proposal.sources.map((s) => whole(s.doc_id, s.label)),
        });
      }
    }
  }

  for (const followup of state.followups.filter((f) => f.turn === request.turn)) {
    const docId = followup.source_uid ? lastPart(followup.source_uid) : null;
    const owner = followup.owner ?? "No owner named";
    points.push({
      id: followup.uid,
      standing: "step",
      word: STANDING_WORD.step,
      text: followup.title,
      detail: `${owner}${followup.due ? `, due ${followup.due}` : ""}`,
      sources:
        docId && followup.source_version != null
          ? [
              add({
                type: "document",
                docId,
                version: labelOfVersion(documents, docId, followup.source_version),
                start: null,
                end: null,
                quote: followup.quote,
              }),
            ]
          : [],
    });
  }

  const others: string[] = [];
  for (const id of request.evidence_ids) {
    if (sources.some((s) => s.docId === id)) continue;
    const current = documents.find((d) => d.doc_id === id && d.current);
    if (current) whole(id, current.label);
    else if (isLibraryId(id)) add({ type: "library", docId: id, version: "", start: null, end: null, quote: null });
    else others.push(id);
  }

  return { points, sources, others };
}
