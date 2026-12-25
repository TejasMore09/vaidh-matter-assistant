// The API counts offsets in Unicode code points (Python strings). JavaScript strings are UTF-16,
// where characters outside the basic plane take two units.

export function codePointToUtf16(text: string, offset: number): number {
  let units = 0;
  for (let seen = 0; seen < offset && units < text.length; seen++) {
    units += (text.codePointAt(units) ?? 0) > 0xffff ? 2 : 1;
  }
  return units;
}

export interface Split {
  before: string;
  passage: string;
  after: string;
  /** "offsets": the recorded position. "quote": found by the quoted words. "none": not located. */
  by: "offsets" | "quote" | "none";
}

const squash = (value: string) => value.replace(/\s+/g, " ").trim();

export function splitPassage(
  text: string,
  start: number | null | undefined,
  end: number | null | undefined,
  quote?: string | null,
): Split {
  if (start != null && end != null && start >= 0 && end > start) {
    const from = codePointToUtf16(text, start);
    const to = codePointToUtf16(text, end);
    const passage = text.slice(from, to);
    if (passage && (!quote || squash(passage) === squash(quote))) {
      return { before: text.slice(0, from), passage, after: text.slice(to), by: "offsets" };
    }
  }
  if (quote) {
    const words = quote.trim().split(/\s+/).map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const found = new RegExp(words.join("\\s+"), "u").exec(text);
    if (found) {
      const to = found.index + found[0].length;
      return { before: text.slice(0, found.index), passage: found[0], after: text.slice(to), by: "quote" };
    }
  }
  return { before: text, passage: "", after: "", by: "none" };
}
