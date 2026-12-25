"""The public court library: search passages, open exact text, read precomputed units.

Behind `search_library` are several rankings (vaidh/research/search.py). Without the local models only the
keyword ranking (BM25) is left, and the result says so. The supplied files are never loaded whole: an
index in `runs/` holds the byte position of every record. Search uses normalised words; everything
returned for quoting is raw source text with its offsets.

The searched texts are a second edition of the judgments. A hit is cited in the first edition, `clean_v1`,
where the same passage is found by its words. If it is not there, the searched edition is cited.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from vaidh.core.models import digest
from vaidh.core.text import find_passage, search_form

from .base import Args, ToolContext, ToolError, ToolResult, ToolSpec, required

if TYPE_CHECKING:
    from vaidh.research.search import Ranker

PROFILES = ("plain", "metadata")
TEXTS = {
    "clean_v1": "documents/judgments.jsonl",
    "rag_plain": "rag/plain/documents.jsonl",
    "rag_metadata": "rag/metadata/documents.jsonl",
}
EXCERPT = 900
MAX_PASSAGE = 6000
MAX_HITS = 10
PER_CASE = 2  # passages from one case in one search
CANDIDATES = 50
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
  court TEXT, citations TEXT, family TEXT,
  PRIMARY KEY (path, document_id)
);
CREATE TABLE IF NOT EXISTS chunks (
  path TEXT, row INTEGER, document_id TEXT, source_version TEXT, number INTEGER, start INTEGER, stop INTEGER,
  PRIMARY KEY (path, row)
);
CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5 (
  words, path UNINDEXED, row UNINDEXED, tokenize = "unicode61 remove_diacritics 2"
);
"""


class LibraryError(Exception):
    """This one resource cannot be read. Others are not affected."""


class UnknownJudgment(LibraryError):
    """The library is fine, and has no such text."""


class Library:
    def __init__(self, data: Path, index: Path, ranker: Ranker | None = None) -> None:
        self.data, self.ranker = data, ranker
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
        for name in (table, "chunks") if chunks else (table,):
            self.db.execute(f"DELETE FROM {name} WHERE path = ?", (path,))  # noqa: S608
        for start, length, row in self._lines(path):
            if chunks:
                number, place = row["row_index"], (row["source_start"], row["source_end"])
                about = (row["document_id"], row["source_version"], row["chunk_number"], *place)
                self.db.execute("INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?)", (path, number, *about))
                # The generated prefix helps to find a passage. It is never returned as court text.
                words = search_form(row["embedding_text"])
                self.db.execute("INSERT INTO passages VALUES (?, ?, ?)", (words, path, number))
            else:
                sha = row.get("text_sha256") or row.get("source_text_sha256")
                values = (path, row["document_id"], start, length, row.get("title"))
                self.db.execute(
                    "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        *values,
                        row.get("decision_date"),
                        sha,
                        row.get("court"),
                        row.get("citations"),
                        row.get("case_family_id"),
                    ),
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
    def search(self, query: str, profile: str = "", k: int = 5) -> list[dict[str, Any]]:
        """The k best passages for a question, as raw text with exact offsets."""
        return self.find(query, profile, k)["passages"]

    def find(
        self,
        query: str,
        profile: str = "",
        k: int = 5,
        stages: tuple[str, ...] | None = None,
        inside: str = "",
    ) -> dict[str, Any]:
        """The passages, with the search stages that were used and a note for each that was left out.
        `inside` keeps the search in one judgment."""
        words = self.words(query)
        if not words:
            return {"passages": [], "stages": [], "notes": ["the query has no words to search for"]}
        settings = self.ranker.settings if self.ranker else None
        wanted = stages or (settings.stages if settings else ("bm25",))
        if profile:  # the other set of vectors is left out
            wanted = tuple(s for s in wanted if s == profile or s not in PROFILES)
        path = f"rag/{profile or (settings.keyword_profile if settings else 'plain')}/chunks.jsonl"
        self._ensure(path)
        within = self._rows_of(path, inside) if inside else None
        if self.ranker:
            rows, used, notes = self.ranker.rank(
                query,
                lambda n: self._keywords(words, path, n, within),
                lambda some: [self._chunk_text(path, row) for row in some],
                wanted,
                within,
            )
        else:
            rows, used, notes = self._keywords(words, path, CANDIDATES, within), ["bm25"], []
        merge = "merge" in wanted
        hits = self._passages(path, rows, set(words), k, merge, limit_cases=not inside)
        return {"passages": hits, "stages": [*used, *(["merge"] if merge else [])], "notes": notes}

    @staticmethod
    def words(query: str) -> list[str]:
        return [w for w in re.findall(r"\w+", search_form(query)) if w not in _STOP]

    def _keywords(
        self, words: list[str], path: str, limit: int, within: list[int] | None = None
    ) -> list[int]:
        found = self.db.execute(
            "SELECT row, bm25(passages) AS rank FROM passages WHERE passages MATCH ? AND path = ? "
            "ORDER BY rank LIMIT ?",
            (" OR ".join(f'"{w}"' for w in dict.fromkeys(words)), path, limit if within is None else -1),
        )
        rows = [int(row["row"]) for row in found]
        if within is not None:
            allowed = set(within)
            rows = [row for row in rows if row in allowed]
        return rows[:limit]

    def _rows_of(self, path: str, document_id: str) -> list[int]:
        rows = self.db.execute(
            "SELECT row FROM chunks WHERE path = ? AND document_id = ? ORDER BY row", (path, document_id)
        ).fetchall()
        if not rows:
            raise LibraryError(f"no judgment {document_id!r} in the library")
        return [int(row["row"]) for row in rows]

    def _chunk(self, path: str, row: int) -> sqlite3.Row:
        return self.db.execute("SELECT * FROM chunks WHERE path = ? AND row = ?", (path, row)).fetchone()

    def _chunk_text(self, path: str, row: int) -> str:
        chunk = self._chunk(path, row)
        return self.text(chunk["document_id"], chunk["source_version"])[chunk["start"] : chunk["stop"]]

    def _passages(
        self, path: str, rows: list[int], words: set[str], k: int, merge: bool, limit_cases: bool = True
    ) -> list[dict[str, Any]]:
        """Ranked rows as passages: neighbours joined, and no more than a few from one case."""
        size = self.ranker.settings.excerpt_chars if self.ranker else EXCERPT
        per_case = self.ranker.settings.per_case if self.ranker else PER_CASE
        chosen: list[dict[str, Any]] = []
        for place, row in enumerate(rows, start=1):
            chunk = self._chunk(path, row)
            near = next(
                (
                    c
                    for c in chosen
                    if merge
                    and c["document_id"] == chunk["document_id"]
                    and chunk["number"] in (c["first"] - 1, c["last"] + 1)
                    and c["last"] - c["first"] < 2
                ),
                None,
            )
            if near:
                near["first"], near["last"] = (
                    min(near["first"], chunk["number"]),
                    max(near["last"], chunk["number"]),
                )
                near["start"], near["stop"] = (
                    min(near["start"], chunk["start"]),
                    max(near["stop"], chunk["stop"]),
                )
                continue
            if len(chosen) == k:
                continue
            family = self._family(chunk["document_id"])
            if limit_cases and sum(1 for c in chosen if c["family"] == family) >= per_case:
                continue
            number = chunk["number"]
            chosen.append({**dict(chunk), "first": number, "last": number, "family": family, "place": place})
        hits = []
        for c in chosen:
            text = self.text(c["document_id"], c["source_version"])
            room = size + (size // 2) * (c["last"] - c["first"])
            start, end = _best_window(text, c["start"], c["stop"], words, room)
            hits.append({**self.cite(c["document_id"], c["source_version"], start, end), "rank": c["place"]})
        return hits

    def cite(self, document_id: str, source_version: str, start: int, end: int) -> dict[str, Any]:
        """The passage in `clean_v1` where its words are found there, otherwise as it was searched."""
        found = self.passage(document_id, source_version, start, end)
        if source_version == "clean_v1":
            return found
        try:
            place = find_passage(found["text"], self.text(document_id, "clean_v1"))
        except LibraryError:
            place = None
        if place is None:
            note = "these words were not found in clean_v1; the searched edition is cited"
            return {**found, "found_by": "not_in_clean_v1", "note": note}
        return {**self.passage(document_id, "clean_v1", place[0], place[1]), "found_by": place[2]}

    def _family(self, document_id: str) -> str:
        """Versions of one case count as one case."""
        try:
            self._ensure(TEXTS["clean_v1"])
        except LibraryError:
            return document_id
        row = self.db.execute(
            "SELECT family FROM records WHERE path = ? AND document_id = ?", (TEXTS["clean_v1"], document_id)
        ).fetchone()
        return (row["family"] if row else None) or document_id

    def text(self, document_id: str, source_version: str) -> str:
        if source_version not in TEXTS:
            raise LibraryError(f"source_version must be one of {', '.join(TEXTS)}")
        found = self._record(TEXTS[source_version], document_id)
        if found is None:
            raise UnknownJudgment(f"no judgment {document_id!r} in {source_version}")
        return found[1]["text"]

    def judgment(self, document_id: str, source_version: str) -> dict[str, Any]:
        """One whole text, for a person who opens a citation. No tool of the agent returns this much."""
        text = self.text(document_id, source_version)
        row = self.db.execute(
            "SELECT * FROM records WHERE path = ? AND document_id = ?", (TEXTS[source_version], document_id)
        ).fetchone()
        about = {k: row[k] for k in ("title", "decided", "court")}
        about |= {"length": len(text), "source_text_sha256": row["sha256"]}
        return {"document_id": document_id, "source_version": source_version, **about, "text": text}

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


def _best_window(text: str, start: int, stop: int, words: set[str], size: int = EXCERPT) -> tuple[int, int]:
    """The part of a long passage that holds most of the searched words."""
    if stop - start <= size:
        return start, stop
    marks = [m.start() for m in re.finditer(r"\w+", text[start:stop]) if search_form(m.group()) in words]
    if not marks:
        return start, start + size
    best = max(marks, key=lambda at: sum(1 for m in marks if at <= m < at + size - 100))
    begin = start + max(0, min(best - 100, stop - start - size))
    while begin > start and not text[begin - 1].isspace():
        begin -= 1
    return begin, min(begin + size, stop)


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
    query, profile = required(args, "query"), args.get("profile", "").strip()
    if profile and profile not in PROFILES:
        raise ToolError("invalid_value", f"profile must be one of {', '.join(PROFILES)}")
    k = min(MAX_HITS, max(1, int(args["k"]))) if args.get("k", "").strip().isdigit() else 5
    try:
        found = _library(ctx).find(query, profile, k, inside=args.get("document_id", "").strip())
    except LibraryError as error:
        raise ToolError("unavailable", str(error)) from None
    hits = found["passages"]
    _remember(ctx, hits)
    how = {"stages": found["stages"], "notes": found["notes"]}
    return ToolResult({"passages": hits, **how}, summary={**_summary(hits), **how})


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
            "profile": "optional: only the text (plain) or only the generated descriptions (metadata)",
            "k": "optional: number of passages, at most 10",
            "document_id": "optional: search only inside this judgment",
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
