"use client";

import { CircleSlash } from "lucide-react";
import { useEffect, useState } from "react";
import { useApp } from "@/lib/app";
import {
  compare,
  dollars,
  percent,
  show,
  type Comparison,
  type Line,
  type Note,
  type Phase,
  type Results,
  type Row,
  type Section,
} from "@/lib/experiments";
import { capital, words } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Heading, Loading, Problem, Tag } from "../common";
import { QualityCost } from "../quality-cost";

const PHASES: { id: Phase; name: string; what: string; border: string }[] = [
  { id: "final", name: "Final", what: "on the version frozen before the final runs", border: "border-l-4 border-l-primary" },
  { id: "post-review", name: "Post-review", what: "a later version, changed after a review; its cases had been seen before", border: "border-l-4 border-double border-l-input" },
  { id: "post-fix", name: "Post-fix", what: "before the freeze, repeated after a known fault was fixed", border: "border-l-4 border-dashed border-l-input" },
  { id: "development", name: "Round 1", what: "development, before the freeze", border: "border-l-4 border-dotted border-l-input" },
];

export function ExperimentsScreen() {
  const [data, setData] = useState<Results>();
  const [error, setError] = useState<Error>();
  useEffect(() => {
    let on = true;
    fetch("/results/data.json")
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error("The results are not built in."))))
      .then((found: Results) => on && setData(found))
      .catch((problem: Error) => on && setError(problem));
    return () => {
      on = false;
    };
  }, []);
  if (error) return <Problem error={error} />;
  if (!data) return <Loading what="Opening the results" />;
  return <Experiments data={data} />;
}

function Experiments({ data }: { data: Results }) {
  const { actor } = useApp();
  const team = data.team.includes(actor);
  // The addresses of the raw runs, one for each row. Only the team's screen asks for them.
  const [links, setLinks] = useState<(string | null)[]>();
  useEffect(() => {
    if (!team || links) return;
    let on = true;
    fetch("/results/links.json")
      .then((response) => (response.ok ? response.json() : []))
      .then((found: (string | null)[]) => on && setLinks(found))
      .catch(() => on && setLinks([]));
    return () => {
      on = false;
    };
  }, [team, links]);
  const rows = team && links ? data.rows.map((row, i) => ({ ...row, raw: links[i] })) : data.rows;
  return (
    <div className="h-full overflow-auto" tabIndex={0} aria-label="Experiments">
      <header className="border-b bg-surface px-4 py-3">
        <h1 className="text-base font-semibold">Experiments</h1>
        <ul className="mt-1 max-w-4xl list-disc pl-4 text-muted-foreground">
          {data.intro.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        {!team && <p className="mt-2">Raw runs hold matter records, so they are linked for the team only.</p>}
        <nav aria-label="Comparisons" className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
          {data.sections.map((s, i) => (
            <a key={s.key} href={`#section-${i}`} className="text-primary underline">
              {s.title}
            </a>
          ))}
        </nav>
      </header>
      {data.sections.map((section, i) => (
        <SectionView key={section.key} id={`section-${i}`} section={section} rows={rows} team={team} />
      ))}
    </div>
  );
}

function SectionView({ id, section, rows, team }: { id: string; section: Section; rows: Row[]; team: boolean }) {
  const phases = PHASES.map((phase) => ({
    ...phase,
    found: section.metrics.flatMap((metric) => compare(section, rows, phase.id, metric) ?? []),
    // A final result that is expected and missing is said to be missing.
    due: phase.id === "final" && section.final,
    notes: section.notes[phase.id] ?? [],
  })).filter((p) => p.found.length || p.due || p.notes.length);

  return (
    <section id={id} aria-label={section.title} className="border-b-4">
      <h2 className="border-b bg-surface px-4 py-2 text-[15px] font-semibold">{section.title}</h2>
      <Notes notes={section.notes.all ?? []} />
      {section.metrics.length > 0 && phases.length === 0 && <p className="px-4 py-3 text-muted-foreground">No runs yet.</p>}
      {phases.map((phase) => (
        <div key={phase.id} data-testid={`phase-${phase.id}`} className={cn("border-b", phase.border)}>
          <Heading as="h3">
            {phase.name} · {phase.what}
          </Heading>
          <Notes notes={phase.notes} />
          {phase.found.length === 0 ? (
            <p className="px-4 py-3">
              {phase.due ? (
                <Tag tone="muted" icon={CircleSlash}>
                  Not run after the freeze
                </Tag>
              ) : (
                <span className="text-muted-foreground">No runs yet.</span>
              )}
            </p>
          ) : (
            phase.found.map((comparison) => <Metric key={comparison.metric} comparison={comparison} team={team} />)
          )}
        </div>
      ))}
    </section>
  );
}

function Notes({ notes }: { notes: Note[] }) {
  return notes.map((note, i) =>
    typeof note === "string" ? (
      <p key={i} className="max-w-4xl px-4 py-2">
        {note}
      </p>
    ) : (
      <div key={i} className="overflow-x-auto py-1">
        <table className="w-full text-left tabular-nums">
          <thead className="border-y bg-surface text-xs text-muted-foreground">
            <tr>
              {note.head.map((head) => (
                <th key={head} className="px-4 py-1.5 font-medium">
                  {head}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {note.rows.map((cells, r) => (
              <tr key={r} className="border-b align-top">
                {cells.map((cell, c) => (
                  <td key={c} className="px-4 py-1.5">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    ),
  );
}

function Metric({ comparison, team }: { comparison: Comparison; team: boolean }) {
  const name = capital(words(comparison.metric));
  const single = comparison.compared.length === 1 && comparison.leftOut.length === 0;
  return (
    <div className="pb-2">
      <p className="px-4 pt-2 font-medium">{name}</p>
      {comparison.lines.length > 0 && (
        <>
          <Table lines={comparison.lines} metric={name} team={team} raw={single} caption={`${name} by approach`} />
          <p className="px-4 py-1.5" data-testid="verdict">
            {comparison.verdict}
          </p>
          {!single && (
            <p className="px-4 text-xs text-muted-foreground">
              Each trial is added up over {comparison.compared.join(", ")}.
              {comparison.leftOut.length > 0 &&
                ` Not every approach ran ${comparison.leftOut.join(", ")}, so it is left out here.`}
            </p>
          )}
          <QualityCost lines={comparison.lines} metric={name} />
        </>
      )}
      {!single && (
        <details className="px-4 py-1">
          <summary className="cursor-pointer text-primary">
            Case by case, with the raw runs ({comparison.cases.length} lines)
          </summary>
          <div className="-mx-4">
            <Table lines={comparison.cases} metric={name} team={team} raw byCase caption={`${name} by case`} />
          </div>
        </details>
      )}
    </div>
  );
}

function Table({
  lines,
  metric,
  team,
  raw,
  byCase,
  caption,
}: {
  lines: Line[];
  metric: string;
  team: boolean;
  raw: boolean;
  byCase?: boolean;
  caption: string;
}) {
  const links = raw && team;
  const heads = [
    ...(byCase ? ["Case"] : []),
    "Approach",
    "Trials",
    metric,
    "Counts",
    "Model calls",
    "Tokens in / out",
    "Seconds",
    "Paid estimate",
    ...(links ? ["Raw run"] : []),
  ];
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left tabular-nums">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-y bg-surface text-xs text-muted-foreground">
          <tr>
            {heads.map((head) => (
              <th key={head} className="px-4 py-1.5 font-medium">
                {head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {lines.map((l) => (
            <tr key={`${l.case}|${l.approach}`} className="border-b align-top">
              {byCase && <td className="px-4 py-1.5 whitespace-nowrap">{l.case}</td>}
              <td className="px-4 py-1.5">{l.approach}</td>
              <td className="px-4 py-1.5">{l.trials}</td>
              <td className="px-4 py-1.5 whitespace-nowrap">{show(l.quality, l.share ? percent : undefined)}</td>
              <td className="px-4 py-1.5">{l.counts.join(", ")}</td>
              <td className="px-4 py-1.5 whitespace-nowrap">{show(l.calls)}</td>
              <td className="px-4 py-1.5 whitespace-nowrap">
                {show(l.inputTokens)} / {show(l.outputTokens)}
              </td>
              <td className="px-4 py-1.5 whitespace-nowrap">{show(l.seconds)}</td>
              <td className="px-4 py-1.5 whitespace-nowrap">{show(l.usd, dollars)}</td>
              {links && (
                <td className="px-4 py-1.5 whitespace-nowrap">
                  {l.raw.length === 0
                    ? "-"
                    : l.raw.map((r, i) => (
                        <a key={`${r.href}-${i}`} href={r.href} target="_blank" rel="noopener" className="mr-2 text-primary underline">
                          Trial {r.trial}
                        </a>
                      ))}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
