import { describe, expect, it } from "vitest";
import { axisFloor, compare, percent, show, spread, type Row, type Section } from "@/lib/experiments";

const section: Section = { key: "T", title: "T", metrics: ["right"], notes: {}, clean: true, final: true };

const row = (approach: string, trial: number, count: number, extra: Partial<Row> = {}): Row => ({
  section: "T",
  phase: "development",
  case: "c1",
  approach,
  trial,
  affected: false,
  metric: "right",
  value: count / 4,
  count,
  of: 4,
  calls: 2,
  inputTokens: 100,
  outputTokens: 10,
  seconds: 5,
  usd: 0.01,
  raw: null,
  ...extra,
});

const verdictOf = (rows: Row[]) => compare(section, rows, "development", "right")!.verdict;

describe("experiments", () => {
  it("shows a range only when trials differ", () => {
    expect(show(spread([7, 7]))).toBe("7");
    expect(show(spread([6, 8]))).toBe("7 (6 to 8)");
    expect(show(spread([null]))).toBe("-");
  });

  it("rounds halves as the summary does", () => {
    expect([percent(1 / 8), percent(5 / 8), percent(3 / 8), percent(1)]).toEqual(["12%", "62%", "38%", "100%"]);
  });

  it("calls neither approach better on one trial, or when the trials overlap", () => {
    expect(verdictOf([row("a", 1, 4), row("b", 1, 1)])).toContain("One trial each");
    expect(verdictOf([row("a", 1, 4), row("a", 2, 2), row("b", 1, 2), row("b", 2, 1)])).toContain(
      "neither is called better",
    );
    expect(verdictOf([row("a", 1, 4), row("a", 2, 2), row("b", 1, 2), row("b", 2, 1)])).not.toContain("above");
  });

  it("says which is above only when every trial is", () => {
    expect(verdictOf([row("a", 1, 4), row("a", 2, 3), row("b", 1, 2), row("b", 2, 1)])).toContain("a is above b");
  });

  it("adds up only the cases every approach ran, and leaves affected runs out", () => {
    const found = compare(
      section,
      [row("a", 1, 4), row("b", 1, 2), row("a", 1, 0, { case: "c2" }), row("b", 1, 0, { affected: true, case: "c2" })],
      "development",
      "right",
    )!;
    expect(found.compared).toEqual(["c1"]);
    expect(found.leftOut).toEqual(["c2"]);
    expect(found.lines.map((l) => l.counts)).toEqual([["4/4"], ["2/4"]]);
    expect(compare(section, [row("a", 1, 4)], "final", "right")).toBeNull();
  });
});

describe("the scale of the chart", () => {
  it("starts at the quarter below the lowest share", () => {
    expect(axisFloor([1, 0.83])).toBe(0.75);
    expect(axisFloor([1, 0.75])).toBe(0.5);
    expect(axisFloor([0.6, 0.3])).toBe(0.25);
    expect(axisFloor([1, 0])).toBe(0);
    expect(axisFloor([1, 1])).toBe(0.75);
  });
});
