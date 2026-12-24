"""The public court library: search passages, open exact text, read precomputed units.

The interfaces are final. Behind `search` there is keyword ranking (BM25) for now. The supplied files
are never loaded whole: an index in `runs/` holds the byte position of every record. Search uses
normalised words; everything returned for quoting is raw source text with its offsets.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from vaidh.core.models import digest
from vaidh.core.text import search_form

from .base import Args, ToolContext, ToolError, ToolResult, ToolSpec, required

PROFILES = ("plain", "metadata")
TEXTS = {
    "clean_v1": "documents/judgments.jsonl",
    "rag_plain": "rag/plain/documents.jsonl",
    "rag_metadata": "rag/metadata/documents.jsonl",
}
EXCERPT = 900
MAX_PASSAGE = 6000
MAX_HITS = 10
PER_DOCUMENT = 2  # passages from one judgment in one search
UNIT_CHARS = 4800
_STOP_WORDS = (
    "a an and any are as at be been but by can did do does for from had has have how if in into is it its "
    "may must no not of on or shall should so such than that the their then there these they this to was "
    "were what when where which who will with would"
)
_STOP = frozenset(_STOP_WORDS.split(" "))

_SCHEMA = """
CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, size INTEGER, changed INTEGER);
CREATE TABLE IF NOT EXISTS records (
  path TEXT, document_id TEXT, start INTEGER, length INTEGER, title TEXT, decided TEXT, sha256 TEXT,
  PRIMARY KEY (path, document_id)
);
CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5 (
  words, path UNINDEXED, document_id UNINDEXED, source_version UNINDEXED,
  start UNINDEXED, stop UNINDEXED, tokenize = "unicode61 remove_diacritics 2"
);
"""


class LibraryError(Exception):
    """This one resource cannot be read. Others are not affected."""


class Library:
    def __init__(self, data: Path, index: Path) -> None:
        self.data = data
        index.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(index, timeout=120, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(_SCHEMA)
        self._ready: set[str] = set()

    def close(self) -> None:
        self.db.close()

    # --- index -------------------------------------------------------------------------------
    def _ensure(self, path: str) -> None:
        """Index one supplied file unless it is indexed already and unchanged."""
        if path in self._ready:
            return
        try:
            info = (self.data / path).stat()
        except OSError:
            raise LibraryError(f"{path} cannot be read") from None
        stamp = (path, info.st_size, info.st_mtime_ns)
        known = self.db.execute("SELECT * FROM files WHERE path = ?", (path,)).fetchone()
        if known is None or tuple(known) != stamp:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                known = self.db.execute("SELECT * FROM files WHERE path = ?", (path,)).fetchone()
                if known is None or tuple(known) != stamp:
                    self._index(path)
                    self.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", stamp)
            except (OSError, ValueError, KeyError) as error:
                self.db.execute("ROLLBACK")
                raise LibraryError(f"{path} is damaged: {type(error).__name__}") from None
            self.db.execute("COMMIT")
        self._ready.add(path)

    def _index(self, path: str) -> None:
        chunks = path.endswith("chunks.jsonl")
        table = "passages" if chunks else "records"
        self.db.execute(f"DELETE FROM {table} WHERE path = ?", (path,))  # noqa: S608
        for start, length, row in self._lines(path):
            if chunks:
                version, span = row["source_version"], (row["source_start"], row["source_end"])
                # The generated prefix helps to find a passage. It is never returned as court text.
                words = search_form(row["embedding_text"])
                values = (words, path, row["document_id"], version, *span)
                self.db.execute("INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?)", values)
            else:
                sha = row.get("text_sha256") or row.get("source_text_sha256")
                values = (path, row["document_id"], start, length, row.get("title"))
                self.db.execute(
                    "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (*values, row.get("decision_date"), sha),
                )

    def _lines(self, path: str) -> Iterator[tuple[int, int, dict[str, Any]]]:
        with (self.data / path).open("rb") as file:
            start = 0
            for line in file:
                if line.strip():
                    yield start, len(line), json.loads(line)
                start += len(line)

    def _record(self, path: str, document_id: str) -> tuple[sqlite3.Row, dict[str, Any]] | None:
        """One record, read by its position without loading the file."""
        self._ensure(path)
        row = self.db.execute(
            "SELECT * FROM records WHERE path = ? AND document_id = ?", (path, document_id)
        ).fetchone()
        if row is None:
            return None
        try:
            with (self.data / path).open("rb") as file:
                file.seek(row["start"])
                return row, json.loads(file.read(row["length"]))
        except (OSError, ValueError):
            raise LibraryError(f"{path} cannot be read") from None

    # --- the final interfaces ----------------------------------------------------------------
    def search(self, query: str, profile: str = "plain", k: int = 5) -> list[dict[str, Any]]:
        """The k best passages for a question, as raw text with exact offsets."""
        words = [w for w in re.findall(r"\w+", search_form(query)) if w not in _STOP]
        if not words:
            return []
        path = f"rag/{profile}/chunks.jsonl"
        self._ensure(path)
        rows = self.db.execute(
            "SELECT *, bm25(passages) AS rank FROM passages WHERE passages MATCH ? AND path = ? "
            "ORDER BY rank LIMIT ?",
            (" OR ".join(f'"{w}"' for w in dict.fromkeys(words)), path, k * 6),
        ).fetchall()
        hits: list[dict[str, Any]] = []
        for row in rows:
            if sum(1 for h in hits if h["document_id"] == row["document_id"]) >= PER_DOCUMENT:
                continue
            text = self.text(row["document_id"], row["source_version"])
            start, end = _best_window(text, row["start"], row["stop"], set(words))
            hits.append(
                {
                    **self.passage(row["document_id"], row["source_version"], start, end),
                    "score": round(-row["rank"], 3),
                }
            )
            if len(hits) == k:
                break
        return hits

    def text(self, document_id: str, source_version: str) -> str:
        if source_version not in TEXTS:
            raise LibraryError(f"source_version must be one of {', '.join(TEXTS)}")
        found = self._record(TEXTS[source_version], document_id)
        if found is None:
            raise LibraryError(f"no judgment {document_id!r} in {source_version}")
        return found[1]["text"]

    def passage(self, document_id: str, source_version: str, start: int, end: int) -> dict[str, Any]:
        """Raw text between two offsets, with the version and the fingerprint of the whole text."""
        text = self.text(document_id, source_version)
        if not 0 <= start < end <= len(text):
            raise LibraryError(f"offsets must lie between 0 and {len(text)}")
        row = self.db.execute(
            "SELECT * FROM records WHERE path = ? AND document_id = ?", (TEXTS[source_version], document_id)
        ).fetchone()
        return {
            "document_id": document_id,
            "source_version": source_version,
            "title": row["title"],
            "decided": row["decided"],
            "start": start,
            "end": end,
            "text": text[start:end],
            "source_text_sha256": row["sha256"],
            "source_length": len(text),
        }

    def unit(self, source_file: str, document_id: str) -> dict[str, Any] | None:
        found = self._record(source_file, document_id)
        return found[1] if found else None


def _best_window(text: str, start: int, stop: int, words: set[str]) -> tuple[int, int]:
    """The part of a long passage that holds most of the searched words."""
    if stop - start <= EXCERPT:
        return start, stop
    marks = [m.start() for m in re.finditer(r"\w+", text[start:stop]) if search_form(m.group()) in words]
    if not marks:
        return start, start + EXCERPT
    best = max(marks, key=lambda at: sum(1 for m in marks if at <= m < at + EXCERPT - 100))
    begin = start + max(0, min(best - 100, stop - start - EXCERPT))
    while begin > start and not text[begin - 1].isspace():
        begin -= 1
    return begin, min(begin + EXCERPT, stop)


# --- tools -------------------------------------------------------------------------------------
def _library(ctx: ToolContext) -> Library:
    if ctx.library is None:
        raise ToolError("unavailable", "the court library is not available in this workspace")
    return ctx.library


def _whole(args: Args, name: str) -> int:
    value = required(args, name)
    if not value.isdigit():
        raise ToolError("invalid_value", f"{name} must be a whole number")
    return int(value)


def _summary(passages: list[dict[str, Any]]) -> dict[str, Any]:
    names = ("document_id", "source_version", "start", "end")
    return {"passages": [{**{n: p[n] for n in names}, "sha256": digest(p["text"])} for p in passages]}


def _remember(ctx: ToolContext, passages: list[dict[str, Any]]) -> None:
    for p in passages:
        ctx.store.db.execute(
            "INSERT OR IGNORE INTO passages_shown VALUES (?, ?, ?, ?, ?)",
            (ctx.store.turn, p["document_id"], p["source_version"], p["start"], p["end"]),
        )


def search_library(ctx: ToolContext, args: Args) -> ToolResult:
    query, profile = required(args, "query"), args.get("profile", "").strip() or "plain"
    if profile not in PROFILES:
        raise ToolError("invalid_value", f"profile must be one of {', '.join(PROFILES)}")
    k = min(MAX_HITS, max(1, int(args["k"]))) if args.get("k", "").strip().isdigit() else 5
    try:
        hits = _library(ctx).search(query, profile, k)
    except LibraryError as error:
        raise ToolError("unavailable", str(error)) from None
    _remember(ctx, hits)
    return ToolResult({"passages": hits, "profile": profile}, summary=_summary(hits))


def open_passage(ctx: ToolContext, args: Args) -> ToolResult:
    start, end = _whole(args, "start"), _whole(args, "end")
    if end - start > MAX_PASSAGE:
        raise ToolError("too_long", f"open at most {MAX_PASSAGE} characters at a time")
    version = args.get("source_version", "").strip() or "clean_v1"
    try:
        found = _library(ctx).passage(required(args, "document_id"), version, start, end)
    except LibraryError as error:
        raise ToolError("not_found", str(error)) from None
    _remember(ctx, [found])
    return ToolResult(found, summary=_summary([found]))


def load_units(data: Path) -> list[dict[str, Any]]:
    path = data / "units" / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))["units"] if path.exists() else []


def unit_tools(units: list[dict[str, Any]]) -> dict[str, ToolSpec]:
    """One tool per unit in the supplied manifest. None needs another one's result."""
    return {
        f"unit_{unit['unit_id']}": ToolSpec(
            f"Court library unit. {unit['description']} Generated labels, which can be wrong.",
            {
                "document_id": "judgment ID",
                "contains": "optional: keep only items with this word",
                "offset": "optional: first item to return, for a long result",
            },
            _unit_handler(unit),
        )
        for unit in units
    }


def _unit_handler(unit: dict[str, Any]) -> Any:
    def read(ctx: ToolContext, args: Args) -> ToolResult:
        document_id = required(args, "document_id")
        try:
            record = _library(ctx).unit(unit["source_file"], document_id)
        except LibraryError as error:
            raise ToolError("unavailable", f"unit {unit['unit_id']}: {error}") from None
        if record is None:
            raise ToolError("not_found", f"unit {unit['unit_id']} has no record {document_id!r}")
        offset = int(args["offset"]) if args.get("offset", "").strip().isdigit() else 0
        shown, more = _fit(record["data"], args.get("contains", "").strip(), offset)
        result = {
            "unit_id": unit["unit_id"],
            **{name: record[name] for name in unit["required_result_context"] if name != "unit_id"},
            "annotation_status": record.get("annotation_status"),
            "data": shown,
            **more,
        }
        summary = {"unit_id": unit["unit_id"], "document_id": document_id, "sha256": digest(shown)}
        return ToolResult(result, summary=summary)

    return read


def _fit(data: Any, contains: str, offset: int) -> tuple[Any, dict[str, Any]]:
    """The data, with its longest list filtered and cut to a readable size. Nothing is cut silently."""
    if isinstance(data, list):
        items, wrap = data, lambda kept: kept
    elif isinstance(data, dict) and any(isinstance(v, list) for v in data.values()):
        name = max((k for k, v in data.items() if isinstance(v, list)), key=lambda k: len(str(data[k])))
        items, wrap = data[name], lambda kept: {**data, name: kept}
    else:
        return data, {}
    if contains:
        word = search_form(contains)
        items = [item for item in items if word in search_form(json.dumps(item, ensure_ascii=False))]
    kept, room = [], UNIT_CHARS
    for item in items[offset:]:
        room -= len(json.dumps(item, ensure_ascii=False))
        if kept and room < 0:
            break
        kept.append(item)
    more: dict[str, Any] = {"items_total": len(items), "items_shown": len(kept)}
    if offset + len(kept) < len(items):
        more["next_offset"] = offset + len(kept)
    return wrap(kept), more


SPECS = {
    "search_library": ToolSpec(
        "Search the public court library. Returns passages of judgments as exact text with offsets.",
        {
            "query": "the legal question in a few words",
            "profile": "optional: plain, or metadata to use the generated case descriptions as well",
            "k": "optional: number of passages, at most 10",
        },
        search_library,
    ),
    "open_passage": ToolSpec(
        "Open exact text of a judgment between two offsets, for example around a passage that was found.",
        {
            "document_id": "judgment ID",
            "source_version": "text version the offsets belong to; clean_v1 when left out",
            "start": "first character",
            "end": "end, not included; at most 6000 characters after start",
        },
        open_passage,
    ),
}
