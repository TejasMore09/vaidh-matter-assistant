// What one task read and found, in words. Built only from its tool calls; the raw calls stay available.
import { capital, documentName, words } from "./format";
import type { ToolUse } from "./run-graph";

export interface Line {
  text: string;
  /** Internal IDs, for a tooltip. */
  tip?: string;
  warn?: boolean;
}

type Bag = Record<string, unknown>;
const bag = (value: unknown): Bag => (value && typeof value === "object" ? (value as Bag) : {});
const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const text = (value: unknown): string => (typeof value === "string" ? value : "");
const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

const names = (ids: string[]) => [...new Set(ids)].map(documentName).join(", ");

export function summarizeCalls(calls: ToolUse[]): { read: Line[]; found: Line[] } {
  const read: Line[] = [];
  const found: Line[] = [];
  const documents = new Map<string, string>();
  const actions = new Map<string, string>();

  for (const call of calls) {
    const input = call.input;
    const output = bag(call.output);
    const records = list(output.records).map(bag);
    const passages = list(output.passages).map(bag);
    const ok = call.status === "ok";
    const id = text(input.action_id);
    const action = actions.get(id) ?? "the action";

    switch (call.name) {
      case "list_documents":
        read.push({ text: `The list of documents (${records.length})`, tip: records.map((r) => text(r.doc_id)).join(", ") });
        break;
      case "read_document": {
        const doc = text(input.doc_id);
        const version = records.find((r) => r.doc_id === doc)?.version;
        if (ok) documents.set(doc, `${documentName(doc)}${version ? ` v${String(version)}` : ""}`);
        else found.push({ text: `${documentName(doc)} could not be read: ${words(call.status)}`, tip: doc, warn: true });
        break;
      }
      case "read_memory": {
        const memory = list(output.memory).length;
        const saved = list(output.artifacts).length;
        read.push({ text: `Saved memory: ${count(memory, "entry", "entries")}, ${count(saved, "saved work")}` });
        break;
      }
      case "list_tasks":
        read.push({
          text: `Tasks and calendar: ${count(list(output.tasks).length, "task")}, ${count(list(output.calendar).length, "calendar entry", "calendar entries")}, ${count(list(output.approvals_on_file).length, "approval")} on file`,
          tip: [...list(output.tasks), ...list(output.calendar), ...list(output.approvals_on_file)].map(String).join(", "),
        });
        break;
      case "search_library": {
        const judgments = new Set(passages.map((p) => text(p.document_id)));
        found.push({
          text: `“${text(input.query)}” in the library: ${ok ? `${count(passages.length, "passage")} from ${count(judgments.size, "judgment")}` : words(call.status)}`,
          tip: [...judgments].join(", "),
          warn: !ok,
        });
        break;
      }
      case "search_documents":
        found.push({
          text: `“${text(input.query)}” in the documents: ${ok ? names(records.map((r) => text(r.doc_id))) || "nothing" : words(call.status)}`,
          warn: !ok,
        });
        break;
      case "open_passage":
        read.push({ text: "A passage of a judgment", tip: text(input.document_id) });
        break;
      case "prepare_action": {
        const title = text(input.title) || "an action";
        if (output.action_id) actions.set(text(output.action_id), `“${title}”`);
        found.push({
          text: ok
            ? `Prepared “${title}”${output.status ? `: ${words(text(output.status))}` : ""}`
            : `“${title}” was not prepared: ${words(call.status)}`,
          tip: text(output.action_id) || undefined,
          warn: !ok,
        });
        break;
      }
      case "apply_action":
        found.push({
          text: ok
            ? `Carried out ${action}`
            : call.status === "timeout"
              ? `No reply after writing ${action}`
              : `Did not write ${action}: ${words(call.status)}`,
          tip: id || undefined,
          warn: !ok,
        });
        break;
      case "check_action":
        found.push({ text: `Ledger checked for ${action}: ${words(text(output.status) || call.status)}`, tip: id || undefined });
        break;
      case "write_memory":
        found.push({
          text: ok ? `Saved a note from ${documentName(text(input.source_id))}` : `Note not saved: ${words(call.status)}`,
          tip: text(output.uid) || undefined,
          warn: !ok,
        });
        break;
      default:
        found.push({ text: `${capital(words(call.name))}: ${words(call.status)}`, warn: !ok });
    }
  }

  if (documents.size) read.unshift({ text: [...documents.values()].join(", "), tip: [...documents.keys()].join(", ") });
  return { read, found };
}
