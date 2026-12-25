import { describe, expect, it } from "vitest";
import { codePointToUtf16, splitPassage } from "@/lib/offsets";

// The API's offsets count code points: "ﬁ" (a ligature) is one, and so is an emoji,
// although the emoji takes two units in a JavaScript string.
const text = "A ﬁled note 📎 says INR 400,000 is unpaid.\nA second line.";
const points = [...text];
const at = (needle: string) => points.join("").slice(0, text.indexOf(needle));
const codePointIndex = (needle: string) => [...at(needle)].length;

describe("code-point offsets", () => {
  it("leaves a ligature as one unit", () => {
    expect(codePointToUtf16(text, codePointIndex("led"))).toBe(text.indexOf("led"));
  });

  it("counts an emoji as one point and two units", () => {
    const start = codePointIndex("says");
    expect(start).toBe(text.indexOf("says") - 1);
    expect(codePointToUtf16(text, start)).toBe(text.indexOf("says"));
  });

  it("marks exactly the cited passage after both", () => {
    const quote = "INR 400,000 is unpaid.";
    const start = codePointIndex(quote);
    const split = splitPassage(text, start, start + [...quote].length, quote);
    expect(split).toMatchObject({ passage: quote, by: "offsets" });
    expect(split.before + split.passage + split.after).toBe(text);
  });

  it("does not cut an emoji in half at either end", () => {
    const start = codePointIndex("📎");
    expect(splitPassage(text, start, start + 1).passage).toBe("📎");
  });

  it("stops at the end of the text", () => {
    expect(codePointToUtf16(text, 10_000)).toBe(text.length);
  });

  it("finds the quoted words when the offsets do not hold them", () => {
    const split = splitPassage(text, 0, 5, "unpaid. A second line.");
    expect(split).toMatchObject({ passage: "unpaid.\nA second line.", by: "quote" });
  });

  it("says so when the words are not there", () => {
    expect(splitPassage(text, null, null, "not in the text").by).toBe("none");
  });
});
