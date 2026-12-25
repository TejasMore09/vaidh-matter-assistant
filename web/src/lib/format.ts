import type { DocumentVersion } from "./api/types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const ISO = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:\d{2})?)?$/;

/** Shows the time as the record states it, not converted to the reader's time zone. */
export function formatDate(value: string): string {
  const found = ISO.exec(value);
  if (!found) return value;
  const [, year, month, day, hour, minute, zone] = found;
  const date = `${Number(day)} ${MONTHS[Number(month) - 1]} ${year}`;
  if (!hour) return date;
  const at = zone === "+05:30" ? "IST" : zone === "Z" || zone === "+00:00" ? "UTC" : (zone ?? "");
  return `${date}, ${hour}:${minute} ${at}`.trim();
}

export const capital = (value: string) => value.charAt(0).toUpperCase() + value.slice(1);
export const words = (value: string) => value.replaceAll("_", " ");

export function documentName(docId: string): string {
  return capital(docId.replace(/^matter-[a-z]-/, "").replaceAll("-", " "));
}

/** "O1/A/matter-a-court-notice" to "matter-a-court-notice". */
export const lastPart = (uid: string) => uid.split("/").at(-1) ?? uid;

export function labelOfVersion(documents: DocumentVersion[], docId: string, version: number): string {
  return documents.find((d) => d.doc_id === docId && d.version === version)?.label ?? `version ${version}`;
}

export const currentLabel = (documents: DocumentVersion[], docId: string) =>
  documents.find((d) => d.doc_id === docId && d.current)?.label;

export const VISIBILITY: Record<string, string> = {
  lawyer_private: "Lawyer private",
  team_internal: "Team internal",
  matter_shared: "Shared in matter",
};

const FIELD_LABELS: Record<string, string> = {
  title: "Title",
  hearing_at: "Hearing",
  remind_at: "Remind at",
  location: "Place",
  owner: "Owner",
  due: "Due",
  recipient: "Recipient",
  text: "Text",
  matter: "Matter",
  operation: "Operation",
};
export const fieldLabel = (key: string) => FIELD_LABELS[key] ?? capital(words(key));

const PEOPLE_FIELDS = new Set(["owner", "approver", "requested_by", "actor_id"]);
const WORD_FIELDS = new Set(["operation", "type", "priority", "status"]);

/** A field of a payload as a person reads it. The exact payload is shown separately, untouched. */
export function fieldValue(value: unknown, key = ""): string {
  if (value === null || value === undefined || value === "") return "Not set";
  if (typeof value === "string") {
    if (PEOPLE_FIELDS.has(key)) return capital(value);
    if (WORD_FIELDS.has(key)) return capital(words(value));
    return formatDate(value);
  }
  return JSON.stringify(value);
}

/** The payload in a fixed key order, as it is shown before approval. */
export function canonicalJson(value: unknown): string {
  const sort = (part: unknown): unknown =>
    Array.isArray(part)
      ? part.map(sort)
      : part && typeof part === "object"
        ? Object.fromEntries(
            Object.entries(part)
              .sort(([a], [b]) => (a < b ? -1 : 1))
              .map(([key, item]) => [key, sort(item)]),
          )
        : part;
  return JSON.stringify(sort(value), null, 2);
}

const EVENT_TYPES: Record<string, string> = {
  deliver_request: "Question or instruction",
  redeliver_request: "Message sent again",
  add_documents: "Documents arrived",
};

/** An event as a person reads it: what happened and when. Its ID goes in a tooltip. */
export function eventLabel(
  event: { type?: string | null; at?: string | null; event_id?: string },
  index: number,
): string {
  const plain = event.event_id === "start" ? "Start of the run" : "Event";
  const what = event.type ? (EVENT_TYPES[event.type] ?? capital(words(event.type))) : plain;
  return [`${index + 1}. ${what}`, event.at && formatDate(event.at)].filter(Boolean).join(" · ");
}
