"use client";

import { Gavel, MessageSquareQuote, Scale, ScrollText, X } from "lucide-react";
import { useEffect, useRef } from "react";
import type { Source } from "@/lib/citations";
import type { DataSource } from "@/lib/data/source";
import { documentName, formatDate, VISIBILITY, words } from "@/lib/format";
import { useLoad } from "@/lib/hooks";
import { splitPassage } from "@/lib/offsets";
import { Heading, Loading, Note, Problem, Tag } from "./common";
import { Button } from "./ui/button";

const PARTY = new Set(["petition", "filed_document", "client_message"]);

export function KindTag({ kind }: { kind: string }) {
  if (kind === "court_notice") {
    return (
      <Tag tone="ok" icon={Gavel}>
        Court record
      </Tag>
    );
  }
  if (PARTY.has(kind)) {
    return (
      <Tag tone="warn" icon={MessageSquareQuote}>
        A party&apos;s account
      </Tag>
    );
  }
  return (
    <Tag tone="muted" icon={ScrollText}>
      {kind === "meeting" ? "Meeting record" : words(kind)}
    </Tag>
  );
}

/** The exact source version of a citation, with the cited passage marked. */
export function SourceViewer({
  data,
  source,
  onClose,
}: {
  data: DataSource;
  source: Source;
  onClose?: () => void;
}) {
  return (
    <section aria-label="Source" className="flex min-h-0 flex-1 flex-col">
      <Heading
        aside={
          onClose && (
            <Button variant="ghost" size="icon-xs" onClick={onClose} aria-label="Close source">
              <X />
            </Button>
          )
        }
      >
        Source {source.n > 0 ? `[${source.n}]` : ""}
      </Heading>
      {source.type === "library" ? (
        <Judgment key={`${source.docId}|${source.version}|${source.start}`} data={data} source={source} />
      ) : (
        <Document key={`${source.docId}@${source.version}`} data={data} source={source} />
      )}
    </section>
  );
}

function Judgment({ data, source }: { data: DataSource; source: Source }) {
  const found = useLoad(data, `judgment:${source.docId}|${source.version}`, (s) =>
    s.judgment(source.docId, source.version || undefined),
  );
  const marked = useRef<HTMLElement>(null);
  const judgment = found.data;
  const split = judgment ? splitPassage(judgment.text, source.start, source.end, source.quote) : null;

  useEffect(() => {
    marked.current?.scrollIntoView({ block: "center" });
  }, [judgment, source.start, source.end, source.quote]);

  if (found.loading) return <Loading what="Opening the judgment" />;
  const title = judgment?.title ?? source.title;
  const about = [judgment?.court, judgment?.decided && formatDate(judgment.decided)].filter(Boolean).join(" · ");

  return (
    <>
      <div className="space-y-1.5 border-b px-4 py-3">
        <h3 className="font-semibold">{title}</h3>
        <div
          className="flex flex-wrap items-center gap-1.5"
          title={`${source.docId}${source.start != null ? `, characters ${source.start} to ${source.end}` : ""}`}
        >
          <Tag tone="info" icon={Scale}>
            Court judgment
          </Tag>
          {about && <span className="text-muted-foreground">{about}</span>}
        </div>
      </div>
      {split?.by === "none" && source.quote && (
        <div className="border-b px-4 py-2">
          <Note tone="warn">The quoted words could not be located in this judgment: “{source.quote}”</Note>
        </div>
      )}
      {judgment && split ? (
        <div
          className="min-h-0 flex-1 overflow-auto px-4 py-3 font-serif text-[15px] leading-relaxed whitespace-pre-wrap"
          tabIndex={0}
          aria-label={`Text of ${title}`}
        >
          {split.before}
          {split.passage && (
            <mark ref={marked} data-testid="passage">
              {split.passage}
            </mark>
          )}
          {split.after}
        </div>
      ) : (
        <div className="min-h-0 flex-1 space-y-3 overflow-auto px-4 py-3">
          {source.quote ? (
            <blockquote className="font-serif text-[15px] leading-relaxed">
              <mark>{source.quote}</mark>
            </blockquote>
          ) : (
            <p className="text-muted-foreground">No passage was recorded for this citation.</p>
          )}
          <Note tone="muted">
            {found.error
              ? `The judgment could not be opened: ${found.error.message}`
              : "A recorded run keeps only the cited passage. Live mode shows the whole judgment."}
          </Note>
        </div>
      )}
    </>
  );
}

function Document({ data, source }: { data: DataSource; source: Source }) {
  const found = useLoad(data, `text:${source.docId}@${source.version}`, (s) =>
    s.documentText(source.docId, source.version || undefined),
  );
  const marked = useRef<HTMLElement>(null);
  const doc = found.data;
  const split = doc ? splitPassage(doc.text, source.start, source.end, source.quote) : null;

  useEffect(() => {
    marked.current?.scrollIntoView({ block: "center" });
  }, [doc, source.start, source.end, source.quote]);

  if (found.error) return <Problem error={found.error} />;
  if (!doc || !split) return <Loading what="Opening the source" />;

  return (
    <>
      <div className="space-y-1.5 border-b px-4 py-3">
        <h3 className="font-semibold">
          {documentName(doc.doc_id)} <span className="font-normal text-muted-foreground">{doc.label}</span>
        </h3>
        <div className="flex flex-wrap items-center gap-1.5">
          <KindTag kind={doc.kind} />
          {doc.current ? <Tag tone="ok">Current version</Tag> : <Tag tone="warn">Replaced since</Tag>}
          <Tag tone="muted">{VISIBILITY[doc.visibility] ?? doc.visibility}</Tag>
        </div>
        {split.by === "quote" && (
          <p className="text-xs text-muted-foreground">Passage found by its quoted words.</p>
        )}
        {split.by === "none" && (
          <p className="text-xs text-muted-foreground">
            {source.quote || source.start != null
              ? "The cited words could not be located in this version."
              : "This record cites the whole document."}
          </p>
        )}
      </div>
      <div
        className="min-h-0 flex-1 overflow-auto px-4 py-3 font-serif text-[15px] leading-relaxed whitespace-pre-wrap"
        tabIndex={0}
        aria-label={`Text of ${documentName(doc.doc_id)} ${doc.label}`}
      >
        {split.before}
        {split.passage && (
          <mark ref={marked} data-testid="passage">
            {split.passage}
          </mark>
        )}
        {split.after}
      </div>
    </>
  );
}
