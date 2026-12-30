// Adds up the measured rows the way results/SUMMARY.md says: a mean with the lowest and highest trial,
// and no approach called better where trials overlap.

export type Phase = "final" | "post-review" | "post-fix" | "development";

export interface Row {
  section: string;
  phase: string;
  case: string;
  approach: string;
  trial: number;
  affected: boolean;
  metric: string;
  value: number | null;
  count: number | null;
  of: number | null;
  calls: number | null;
  inputTokens: number | null;
  outputTokens: number | null;
  seconds: number | null;
  usd: number | null;
  /** Added from links.json for those who may open raw runs. */
  raw?: string | null;
}

/** A paragraph, or a table that was written by hand in the summary. */
export type Note = string | { head: string[]; rows: string[][] };

export interface Section {
  key: string;
  title: string;
  metrics: string[];
  notes: Partial<Record<Phase | "all", Note[]>>;
  /** Runs shaped by provider errors are left out of the tables. */
  clean: boolean;
  /** A final result is expected. */
  final: boolean;
}

export interface Results {
  intro: string[];
  team: string[];
  sections: Section[];
  rows: Row[];
}

export interface Spread {
  mean: number;
  low: number;
  high: number;
}

export interface Line {
  approach: string;
  case: string | null;
  trials: number;
  /** A share of 0 to 1 where the metric has a count, else the value itself. */
  quality: Spread | null;
  share: boolean;
  counts: string[];
  calls: Spread | null;
  inputTokens: Spread | null;
  outputTokens: Spread | null;
  seconds: Spread | null;
  usd: Spread | null;
  raw: { trial: number; href: string }[];
}

export interface Comparison {
  metric: string;
  /** One line for each approach, over the cases every approach ran. */
  lines: Line[];
  /** One line for each case and approach. */
  cases: Line[];
  compared: string[];
  leftOut: string[];
  verdict: string;
}

export function spread(values: (number | null)[]): Spread | null {
  const some = values.filter((v): v is number => v !== null);
  if (!some.length) return null;
  return { mean: some.reduce((a, b) => a + b, 0) / some.length, low: Math.min(...some), high: Math.max(...some) };
}

const sum = (values: (number | null)[]) =>
  values.every((v) => v === null) ? null : values.reduce<number>((a, v) => a + (v ?? 0), 0);

const unique = <T>(values: T[]) => [...new Set(values)];

/** The trials of one approach, each added up over the given rows. */
function line(rows: Row[], approach: string, caseId: string | null): Line {
  const share = rows.every((r) => r.of !== null);
  const trials = unique(rows.map((r) => r.trial)).sort((a, b) => a - b);
  const each = trials.map((trial) => {
    const some = rows.filter((r) => r.trial === trial);
    const of = sum(some.map((r) => r.of));
    const count = sum(some.map((r) => r.count));
    return {
      quality: share ? (of ? (count ?? 0) / of : null) : (spread(some.map((r) => r.value))?.mean ?? null),
      counted: share ? `${count}/${of}` : some.map((r) => r.value).join(", "),
      calls: sum(some.map((r) => r.calls)),
      inputTokens: sum(some.map((r) => r.inputTokens)),
      outputTokens: sum(some.map((r) => r.outputTokens)),
      seconds: sum(some.map((r) => r.seconds)),
      // A reading without a model call costs nothing, whatever price is missing.
      usd: sum(some.map((r) => (r.calls === 0 ? 0 : r.usd))),
    };
  });
  return {
    approach,
    case: caseId,
    trials: trials.length,
    quality: spread(each.map((t) => t.quality)),
    share,
    counts: each.map((t) => t.counted),
    calls: spread(each.map((t) => t.calls)),
    inputTokens: spread(each.map((t) => t.inputTokens)),
    outputTokens: spread(each.map((t) => t.outputTokens)),
    seconds: spread(each.map((t) => t.seconds)),
    usd: spread(each.map((t) => t.usd)),
    raw: rows.flatMap((r) => (r.raw ? [{ trial: r.trial, href: r.raw }] : [])),
  };
}

/** What may be said about which approach did better. One trial shows no spread. */
export function verdict(lines: Line[]): string {
  if (lines.length < 2) return "Only one approach was run, so there is nothing to compare.";
  const repeated = lines.filter((l) => l.trials > 1 && l.quality);
  if (repeated.length < 2) return "One trial each: there is no spread, so neither is called better.";
  const apart: string[] = [];
  for (const [i, a] of repeated.entries()) {
    for (const b of repeated.slice(i + 1)) {
      if (a.quality!.low > b.quality!.high) apart.push(`${a.approach} is above ${b.approach}`);
      else if (b.quality!.low > a.quality!.high) apart.push(`${b.approach} is above ${a.approach}`);
    }
  }
  return apart.length
    ? `In every trial ${apart.join(", and ")}. Where trials overlap, neither is called better.`
    : "The trials overlap: neither is called better.";
}

/** One metric of one section in one phase, or nothing when it has no runs. */
export function compare(section: Section, rows: Row[], phase: Phase, metric: string): Comparison | null {
  const some = rows.filter(
    (r) => r.section === section.key && r.phase === phase && r.metric === metric && !(section.clean && r.affected),
  );
  if (!some.length) return null;
  const approaches = unique(some.map((r) => r.approach));
  const cases = unique(some.map((r) => r.case));
  const compared = cases.filter((c) => approaches.every((a) => some.some((r) => r.approach === a && r.case === c)));
  const lines = compared.length
    ? approaches.map((a) => line(some.filter((r) => r.approach === a && compared.includes(r.case)), a, null))
    : [];
  return {
    metric,
    lines,
    cases: cases.flatMap((c) =>
      approaches.flatMap((a) => {
        const found = some.filter((r) => r.case === c && r.approach === a);
        return found.length ? [line(found, a, c)] : [];
      }),
    ),
    compared,
    leftOut: cases.filter((c) => !compared.includes(c)),
    verdict: verdict(lines),
  };
}

/** Halves go to the even number, as in the tables of results/SUMMARY.md, so both show the same figure. */
function whole(value: number) {
  const up = Math.round(value);
  return Math.abs(value - Math.floor(value) - 0.5) < 1e-9 && up % 2 ? up - 1 : up;
}

const figure = (value: number) =>
  Math.abs(value) >= 10 ? whole(value).toLocaleString("en-US") : Number(value.toPrecision(2)).toString();

export const percent = (value: number) => `${whole(value * 100)}%`;
export const dollars = (value: number) => `$${value.toFixed(value && value < 0.1 ? 4 : 2)}`;

/** "7 (6 to 8)": the mean, with the range when trials differ. */
export function show(found: Spread | null, format: (value: number) => string = figure): string {
  if (!found) return "-";
  const range = found.high > found.low ? ` (${format(found.low)} to ${format(found.high)})` : "";
  return format(found.mean) + range;
}

/** Where the scale of a chart of shares starts: the quarter below the lowest one, so that no empty part of
 * the scale is drawn. */
export const axisFloor = (shares: number[]) => Math.min(0.75, Math.max(0, Math.ceil(Math.min(...shares) * 4 - 1e-9) - 1) / 4);
