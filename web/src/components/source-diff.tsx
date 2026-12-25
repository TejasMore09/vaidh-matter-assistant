"use client";

import type { DataSource } from "@/lib/data/source";
import { diffLines } from "@/lib/diff";
import { documentName } from "@/lib/format";
import { useLoad } from "@/lib/hooks";
import { cn } from "@/lib/utils";
import { Loading, Problem } from "./common";

/** What changed between two versions of one record, line by line. */
export function SourceDiff({ data, docId, from, to }: { data: DataSource; docId: string; from: string; to: string }) {
  const found = useLoad(data, `diff:${docId}:${from}:${to}`, (s) =>
    Promise.all([s.documentText(docId, from), s.documentText(docId, to)]),
  );
  if (found.error) return <Problem error={found.error} />;
  if (!found.data) return <Loading what="Comparing versions" />;
  const [before, after] = found.data;
  return (
    <figure className="border">
      <figcaption className="border-b bg-muted px-3 py-1 text-xs font-medium">
        {documentName(docId)}: {from} to {to}. Removed lines are marked −, added lines +.
      </figcaption>
      <div className="max-h-72 overflow-auto font-serif text-[13px]" tabIndex={0} aria-label={`Changes from ${from} to ${to}`}>
        {diffLines(before.text, after.text).map((line, index) => (
          <div
            key={index}
            className={cn(
              "grid grid-cols-[1.5rem_1fr] px-2",
              line.kind === "removed" && "bg-bad-soft",
              line.kind === "added" && "bg-ok-soft",
            )}
          >
            <span aria-hidden className="font-mono select-none">
              {line.kind === "removed" ? "−" : line.kind === "added" ? "+" : ""}
            </span>
            <span className={cn("whitespace-pre-wrap", line.kind === "removed" && "line-through decoration-bad")}>
              {line.kind !== "same" && <span className="sr-only">{line.kind}: </span>}
              {line.text}
            </span>
          </div>
        ))}
      </div>
    </figure>
  );
}
