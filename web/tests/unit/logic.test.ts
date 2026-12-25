import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import type { TraceRow } from "@/lib/api/types";
import { approvability, approvalsAt } from "@/lib/approvals";
import { cite } from "@/lib/citations";
import { carryForward, createRecordedSource, type FixtureLoader } from "@/lib/data/recorded";
import { split } from "../../scripts/split.mjs";
import { diffLines } from "@/lib/diff";
import { formatDate } from "@/lib/format";
import { buildTasks, levels } from "@/lib/run-graph";

const read = (name: string) =>
  JSON.parse(readFileSync(new URL(`../fixtures/${name}_run.json`, import.meta.url), "utf-8")) as unknown;
const files = split(read("story"), read("window"), read("investigation"));
const asked: string[] = [];
const load: FixtureLoader = async (name) => {
  asked.push(name);
  return structuredClone(files[name]);
};

const row = (n: number, part: Partial<TraceRow>): TraceRow => ({
  n,
  ts: new Date(n * 1000).toISOString(),
  seq: 1,
  turn: 1,
  task_id: null,
  kind: "task",
  name: "",
  status: "ok",
  started: null,
  ended: null,
  input: null,
  output: null,
  ...part,
});

const plan = (n: number, name: string, tasks: [string, string[]][], because?: string) =>
  row(n, {
    kind: "plan",
    name,
    output: { name, because, tasks: tasks.map(([id, depends_on]) => ({ id, depends_on, title: id, tool_calls: [] })) },
  });

describe("task graph", () => {
  const rows = [
    plan(1, "plan", [
      ["t1", []],
      ["t2", []],
      ["t3", ["t1", "t2"]],
    ]),
    row(2, { name: "started", task_id: "t1" }),
    row(3, { name: "started", task_id: "t2" }),
  ];

  it("puts tasks that can run together in one column", () => {
    const { tasks } = buildTasks(rows);
    expect(tasks.map((t) => t.status)).toEqual(["running", "running", "waiting"]);
    expect(levels(tasks)).toEqual([["t1", "t2"], ["t3"]]);
  });

  it("marks replanned and failed tasks, and tasks never run", () => {
    const { tasks } = buildTasks([
      ...rows,
      row(4, { name: "finished", task_id: "t1", status: "done" }),
      plan(5, "replan", [["t1", []]], "notice-v2"),
      row(6, { name: "finished", task_id: "t2", status: "failed" }),
      row(7, { kind: "request", name: "finished" }),
    ]);
    expect(tasks.map((t) => [t.id, t.status, t.replanned])).toEqual([
      ["t1", "not_run", "notice-v2"],
      ["t2", "failed", null],
      ["t3", "not_run", null],
    ]);
  });
});

describe("recorded runs", () => {
  it("gives a person of another matter nothing of this one", async () => {
    const farah = createRecordedSource("farah", "story", load);
    const seen = JSON.stringify([await farah.requests(), await farah.documents(), await farah.state()]);
    // Farah's own question names Aster; nothing from matter A's records may come with it.
    for (const hidden of ["matter-a-", "400,000", "Horizon", "hearing"]) expect(seen).not.toContain(hidden);
    await expect(farah.documentText("matter-a-petition")).rejects.toThrow("No such record");
    await expect(createRecordedSource("farah", "window", load).state()).rejects.toThrow("No such record");
  });

  it("is emptied and stopped when disposed", async () => {
    const source = createRecordedSource("nisha", "story", load);
    await source.requests();
    source.dispose();
    expect(source.signal.aborted).toBe(true);
  });

  it("cites the exact passage of each point", async () => {
    const source = createRecordedSource("nisha", "story", load);
    const request = await source.request("S01");
    const cited = cite(request, await source.state("E01"));
    const first = cited.sources[0]!;
    expect(cited.points[0]).toMatchObject({ standing: "claim", sources: [1] });
    expect(first).toMatchObject({ docId: "matter-a-petition", version: "v1" });
    const text = (await source.documentText(first.docId, first.version)).text;
    expect([...text].slice(first.start!, first.end!).join("").replace(/\s+/g, " ")).toBe(first.quote);
  });

  it("shows the earlier approval as stale and refuses it", async () => {
    const source = createRecordedSource("nisha", "story", load);
    const person = await source.approvals();
    const { states } = files["story.nisha"] as { states: Parameters<typeof carryForward>[0] };
    for (const moment of ["E07", "E08", "E09", "E16"]) {
      const derived = approvalsAt(carryForward(states, moment));
      expect(derived[0]!.state).toBe(moment === "E07" ? "approved" : "needs_approval");
    }
    // At the end of the run the worked-out states agree with the server's recorded ones.
    expect(approvalsAt(carryForward(states, "E16")).map((a) => a.state)).toEqual(person.approvals.map((a) => a.state));

    const before = carryForward(states, "E07");
    const old = before.proposals.find((p) => p.uid === "hearing-reminder-01")!;
    const after = carryForward(states, "E08");
    expect(approvability(old, before.documents, true).allowed).toBe(true);
    expect(approvability(old, before.documents, false).allowed).toBe(false);
    expect(approvability(old, after.documents, true).allowed).toBe(false);
  });
});

describe("small things", () => {
  it("shows dates as recorded", () => {
    expect(formatDate("2026-04-20T11:00:00+05:30")).toBe("20 Apr 2026, 11:00 IST");
    expect(formatDate("2026-04-10")).toBe("10 Apr 2026");
  });

  it("compares line by line", () => {
    expect(diffLines("a\nb\nc", "a\nB\nc").map((l) => l.kind)).toEqual(["same", "removed", "added", "same"]);
  });
});
