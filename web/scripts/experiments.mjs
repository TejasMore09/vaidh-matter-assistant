// Turns results/results.csv and results/SUMMARY.md (both read only) into what the Experiments screen
// reads, and copies the raw run each row names, so the screen can link to it without a backend.
import { copyFileSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = new URL("../../", import.meta.url);
const out = new URL("../public/results/", import.meta.url);
const at = (url) => fileURLToPath(url);

/** Comma separated values with quoted fields. */
function parseCsv(text) {
  const rows = [[""]];
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    const row = rows.at(-1);
    if (quoted) {
      if (c !== '"') row[row.length - 1] += c;
      else if (text[i + 1] === '"') row[row.length - 1] += text[++i];
      else quoted = false;
    } else if (c === '"') quoted = true;
    else if (c === ",") row.push("");
    else if (c === "\n") rows.push([""]);
    else if (c !== "\r") row[row.length - 1] += c;
  }
  const [head, ...body] = rows.filter((r) => r.length > 1);
  return body.map((r) => Object.fromEntries(head.map((name, i) => [name, r[i] ?? ""])));
}

const plain = (line) =>
  line
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, "results/$2")
    .replace(/\*\*|`/g, "")
    .replace(/^- /, "")
    .trim();

const keyOf = (task, component) => (component?.includes("repeats") ? `${task}, repeated` : task);

const cellsOf = (line) =>
  line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((cell) => plain(cell));

/** Adds a line to the notes. The lines of a table written by hand become one note with its head and rows. */
function addTo(notes, line, open) {
  if (!line.startsWith("|")) return notes.push(plain(line));
  const table = notes.at(-1);
  if (!open || typeof table !== "object") notes.push({ head: cellsOf(line), rows: [] });
  else if (!/^[|\s:-]+$/.test(line)) table.rows.push(cellsOf(line));
}

/** The sections of the summary: which comparisons there are, their titles, and the text beside them. */
function parseSummary(text) {
  const intro = [];
  const sections = new Map();
  let heading = null;
  let notes = [];
  let marked = false;
  let inTable = false;
  let before = "";
  const closeHeading = () => {
    // Text under a heading with no table of its own is a section of text alone.
    if (heading && !marked && notes.length) sections.set(heading, { key: heading, title: heading, metrics: [], notes: { all: notes }, clean: false, final: false });
    notes = [];
    marked = false;
  };
  for (const line of text.split("\n")) {
    const title = /^#{2,3} (.+)/.exec(line);
    const mark = /^<!-- table: (.+?) -->/.exec(line);
    if (title) {
      closeHeading();
      heading = title[1].trim();
    } else if (mark) {
      const wanted = Object.fromEntries(mark[1].split(";").map((part) => part.trim().split("=")));
      const key = keyOf(wanted.task, wanted.changed_component);
      const section = sections.get(key) ?? { key, title: heading, metrics: [], notes: {}, clean: false, final: false };
      if (!section.metrics.includes(wanted.metric)) section.metrics.push(wanted.metric);
      if (notes.length) section.notes[wanted.phase] = notes;
      section.clean ||= wanted.clean === "yes";
      section.final ||= wanted.phase === "final";
      sections.set(key, section);
      notes = [];
      marked = true;
      inTable = true;
    } else if (line.startsWith("<!-- end")) {
      inTable = false;
    } else if (!inTable && line.trim() && !line.startsWith("# ") && !line.startsWith("How to read")) {
      addTo(heading ? notes : intro, line, before.startsWith("|"));
    }
    before = line;
  }
  closeHeading();
  return { intro, sections: [...sections.values()] };
}

const number = (value) => (value === "" || value === undefined ? null : Number(value));

const { intro, sections } = parseSummary(readFileSync(at(new URL("results/SUMMARY.md", root)), "utf-8"));
const wanted = new Map(sections.map((s) => [s.key, new Set(s.metrics)]));
const rows = parseCsv(readFileSync(at(new URL("results/results.csv", root)), "utf-8"))
  .map((r) => ({ ...r, section: keyOf(r.task, r.changed_component) }))
  .filter((r) => wanted.get(r.section)?.has(r.metric));

rmSync(out, { recursive: true, force: true }); // only the folder this script makes
mkdirSync(out, { recursive: true });
const copied = new Map();
function raw(path) {
  // Only files under results/ are copied, as text so that a browser shows them.
  if (!path.startsWith("results/") || path.includes("..")) return null;
  if (!copied.has(path)) {
    const source = new URL(path, root);
    const name = `raw/${path.slice("results/".length)}.txt`;
    if (!existsSync(source)) copied.set(path, null);
    else {
      mkdirSync(dirname(at(new URL(name, out))), { recursive: true });
      copyFileSync(at(source), at(new URL(name, out)));
      copied.set(path, `/results/${name}`);
    }
  }
  return copied.get(path);
}

// Raw runs hold matter records, so the screen links them for the team of the matter only, and their
// addresses are in a file of their own that nobody else's screen asks for.
const story = JSON.parse(readFileSync(at(new URL("../public/fixtures/story.json", import.meta.url)), "utf-8"));
const matter = story.actors.find((a) => a.may_approve)?.matter;
const team = story.actors.filter((a) => a.matter === matter && !/client/i.test(a.role)).map((a) => a.actor_id);

const data = {
  intro,
  team,
  sections,
  rows: rows.map((r) => ({
    section: r.section,
    phase: r.phase,
    case: r.case_id,
    approach: r.approach,
    trial: number(r.trial) ?? 1,
    affected: r.infrastructure_affected === "True",
    metric: r.metric,
    value: number(r.value),
    count: number(r.count),
    of: number(r.of),
    calls: number(r.model_calls),
    inputTokens: number(r.input_tokens),
    outputTokens: number(r.output_tokens),
    seconds: number(r.elapsed_seconds),
    usd: number(r.estimated_paid_usd),
  })),
};
writeFileSync(at(new URL("data.json", out)), JSON.stringify(data));
writeFileSync(at(new URL("links.json", out)), JSON.stringify(rows.map((r) => raw(r.trace_path))));
console.log(`experiments: ${data.rows.length} rows, ${sections.length} sections, ${[...copied.values()].filter(Boolean).length} raw files`);
