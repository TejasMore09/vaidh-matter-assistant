"""Checks the golden set: `vaidh golden check`, or `python -m eval.golden_check`.

Quotes must stand in the named version of their source, label files must be the ones the manifest was
written for, no item may appear twice, and nothing from one judgment family or one event of the matter
may be in both splits. Without the data folder everything except the quotes and families is checked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterator
from datetime import date
from functools import cached_property
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "VAIDH_Agentic_AI_Data_230"
MANIFEST = ROOT / "eval" / "golden" / "manifest.json"
DIFFICULTIES = {
    "normal",
    "missing information",
    "misleading source",
    "restricted",
    "changed source",
    "adverse evidence",
}
SPLITS = {"development", "frozen"}
NEEDED = ("id", "task", "input", "expected", "sources", "difficulty", "split", "status", "version")
JUDGMENT = re.compile(r"sc-[0-9a-f]{16}")


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _plain(text: str) -> str:
    return " ".join(text.replace("ﬁ", "fi").replace("ﬂ", "fl").split())


def _lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Sources:
    """The supplied records, read when they are first needed."""

    @cached_property
    def judgments(self) -> dict[str, dict[str, Any]]:
        return {j["document_id"]: j for j in _lines(DATA / "documents" / "judgments.jsonl")}

    @cached_property
    def story(self) -> dict[tuple[str, str], str]:
        rows = _lines(DATA / "story" / "documents.jsonl")
        return {(d["document_id"], d["version"]): d["text"] for d in rows}

    @cached_property
    def requests(self) -> dict[str, str]:
        return {r["request_id"]: r["text"] for r in _lines(DATA / "story" / "requests.jsonl")}

    @cached_property
    def events(self) -> dict[str, str]:
        """The event in which a document version or a request first arrives."""
        found: dict[str, str] = {}
        for event in _lines(DATA / "story" / "events.jsonl"):
            names = [f"{d['document_id']} {d['version']}" for d in event.get("documents", [])]
            names += [event["request_id"]] if event.get("request_id") else []
            names += [r for r in [event.get("accompanying_request_id")] if r]
            for name in names:
                found.setdefault(name, event["event_id"])
        return found

    @cached_property
    def references(self) -> dict[str, set[str]]:
        text = json.loads((DATA / "research" / "reference_evidence.json").read_text(encoding="utf-8"))
        found: dict[str, set[str]] = {}
        for node in _nodes(text):
            for key in ("id", "evidence_id", "reference_id"):
                if isinstance(node.get(key), str):
                    found.setdefault(node[key], set()).update(JUDGMENT.findall(json.dumps(node)))
        return found


def _nodes(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
    for child in value.values() if isinstance(value, dict) else value if isinstance(value, list) else []:
        yield from _nodes(child)


def label(ref: dict[str, str]) -> Any | None:
    """The part of a label file that an item names. `*` is the whole file."""
    whole = json.loads((ROOT / ref["file"]).read_text(encoding="utf-8"))
    if ref["item"] == "*":
        return whole
    for node in _nodes(whole):
        if node.get("id") == ref["item"]:
            return {**node, "source": node.get("source", whole.get("source"))}
        if ref["item"] in node:
            return node[ref["item"]]
    return None


def evidence(item: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Every quote an item rests on: its own, and those inside the labels it names."""
    yield from item["sources"]
    for ref in item["expected"].get("labels", []):
        for node in _nodes(label(ref)):
            source, quote = node.get("source"), node.get("quote")
            if isinstance(node.get("place"), dict) and quote:
                place = node["place"]
                yield {**place, "judgment": place["document_id"], "quote": quote}
            elif node.get("sentences") and node.get("document_id"):
                yield {"judgment": node["document_id"]}
            elif not quote:
                continue
            elif isinstance(source, dict):
                yield _story(f"{source['document_id']} {source['version']}", quote)
            elif isinstance(source, str) and source.startswith("requests.jsonl "):
                yield {"request": source.split()[1], "quote": quote}
            elif isinstance(source, str) and re.search(r" v\d+$", source):
                yield _story(source, quote)
            elif isinstance(source, str):
                yield {"described": f"{source}: {quote}"}
        for node in _nodes(label(ref)):
            if isinstance(node.get("source"), dict) and node["source"].get("quote"):
                yield _story(
                    f"{node['source']['document_id']} {node['source']['version']}", node["source"]["quote"]
                )


def _story(name: str, quote: str) -> dict[str, Any]:
    document, _, version = name.rpartition(", ")[2].rpartition(" ")
    return {"story": document, "version": version, "quote": quote}


def check_source(source: dict[str, Any], sources: Sources) -> tuple[str | None, set[str]]:
    """What is wrong with one source, and the families it belongs to."""
    quote = source.get("quote", "")
    if "judgment" in source:
        record = sources.judgments.get(source["judgment"])
        if record is None:
            return f"unknown judgment {source['judgment']}", set()
        family = {record["case_family_id"]}
        version = source.get("version", source.get("source_version"))
        if quote and version != record["source_version"]:
            return f"{source['judgment']} has no version {version}", family
        if quote and _plain(record["text"][source["start"] : source["end"]]) != _plain(quote):
            return f"the quote is not at {source['start']} of {source['judgment']}", family
        return None, family
    if "reference" in source:
        cited = sources.references.get(source["reference"])
        if cited is None:
            return f"unknown reference {source['reference']}", set()
        return None, {sources.judgments[c]["case_family_id"] for c in cited if c in sources.judgments}
    if "request" in source:
        name, text, family = source["request"], sources.requests.get(source["request"]), ""
        family = sources.events.get(name, "start")
    elif "case" in source:
        case = json.loads((ROOT / source["case"]).read_text(encoding="utf-8"))
        name, family = source["document"], source["case"]
        text = next((n["text"] for n in _nodes(case) if n.get("id") == name and "text" in n), None)
    elif "file" in source:
        name, family = source["file"], source["file"]
        text = (ROOT / name).read_text(encoding="utf-8") if (ROOT / name).exists() else None
    else:
        name = f"{source['story']} {source['version']}"
        text = sources.story.get((source["story"], source["version"]))
        family = sources.events.get(name, "start")
        if text is None:  # an own matter that a script builds
            name = family = "eval/long_case.py"
            text = (ROOT / name).read_text(encoding="utf-8")
    if text is None:
        return f"unknown source {name}", set()
    missing = [part for part in quote.split(" / ") if _plain(part) not in _plain(text)]
    return (f"the quote is not in {name}: {missing[0][:60]!r}" if missing else None), {f"{family}"}


def _form(item: dict[str, Any], today: date) -> Iterator[str]:
    absent = [name for name in NEEDED if name not in item]
    if absent:
        yield f"has no {', '.join(absent)}"
        return
    if item["difficulty"] not in DIFFICULTIES:
        yield f"unknown difficulty {item['difficulty']!r}"
    if item["split"] not in SPLITS:
        yield f"unknown split {item['split']!r}"
    if item["status"] not in {"unreviewed", "reviewed"}:
        yield f"unknown status {item['status']!r}"
    signed = bool(item.get("reviewer")) and bool(item.get("reviewed_on"))
    if (item["status"] == "reviewed") != signed or (not signed and item.get("reviewer")):
        yield "a reviewed item needs a reviewer and a date, and an unreviewed one has neither"
    if signed and date.fromisoformat(item["reviewed_on"]) > today:
        yield "the review date is in the future"
    for name in item.get("tests", []):
        path, _, test = name.partition("::")
        file = ROOT / path
        if not file.exists() or f"def {test}(" not in file.read_text(encoding="utf-8"):
            yield f"the test {name} does not exist"


def _twins(items: list[dict[str, Any]]) -> Iterator[str]:
    for name, count in Counter(i["id"] for i in items).items():
        if count > 1:
            yield f"{name}: the id is used {count} times"
    seen: dict[str, str] = {}
    for item in items:
        asked = item["input"].get("check_claims")
        parts = [c["statement"] for c in asked] if isinstance(asked, list) else [json.dumps(item["input"])]
        for part in {_plain(p).lower().rstrip(".") for p in parts}:
            if part in seen:
                yield f"{item['id']}: the same input as {seen[part]}"
            seen[part] = item["id"]


def check(manifest: Path = MANIFEST, today: date | None = None) -> dict[str, Any]:
    whole = json.loads(manifest.read_text(encoding="utf-8"))
    items, sources, with_data = whole["items"], Sources(), DATA.exists()
    problems: list[str] = []
    for name, expected in whole["files"].items():
        path = ROOT / name
        if not path.exists() or file_hash(path) != expected:
            problems.append(f"{name}: not the version this manifest was written for")
    sound = []
    for item in items:
        wrong = list(_form(item, today or date.today()))
        problems += [f"{item.get('id', '?')}: {w}" for w in wrong]
        named = {r["file"] for r in item.get("expected", {}).get("labels", [])}
        lost = [r for r in item.get("expected", {}).get("labels", []) if label(r) is None]
        problems += [f"{item['id']}: {n} is not listed under files" for n in named - set(whole["files"])]
        problems += [f"{item['id']}: no {r['item']} in {r['file']}" for r in lost]
        if all(name in item for name in NEEDED) and not lost:
            sound.append(item)
    problems += _twins(sound)
    described: list[str] = []
    quotes, families = 0, {split: {} for split in SPLITS}
    if with_data:
        for item in sound:
            found = list(evidence(item))
            if not found:
                problems.append(f"{item['id']}: names no source")
            for source in found:
                if "described" in source:
                    described.append(f"{item['id']}: {source['described']}")
                    continue
                wrong, belongs = check_source(source, sources)
                quotes += bool(source.get("quote"))
                if wrong:
                    problems.append(f"{item['id']}: {wrong}")
                for family in belongs:
                    families[item["split"]].setdefault(family, item["id"])
        shared = families["development"].keys() & families["frozen"].keys()
        for family in sorted(shared):
            ids = f"{families['development'][family]} and {families['frozen'][family]}"
            problems.append(f"{ids}: both splits use {family}")
        for family, where in _used(whole.get("development_evidence", []), sources).items():
            if family in families["frozen"]:
                problems.append(f"{families['frozen'][family]}: frozen, but {where} already used its source")
    return {
        "items": len(items),
        "by_task": dict(Counter(i.get("task") for i in items)),
        "by_split": dict(Counter(i.get("split") for i in items)),
        "by_difficulty": dict(Counter(i.get("difficulty") for i in items)),
        "quotes_checked": quotes if with_data else "none, the data folder is not here",
        "described_not_quoted": described,
        "unreviewed": [i["id"] for i in items if i.get("status") != "reviewed"],
        "problems": problems,
    }


def _used(patterns: list[str], sources: Sources) -> dict[str, str]:
    """Judgment families that development runs, questions or labels have already met."""
    found: dict[str, str] = {}
    for pattern in patterns:
        for path in ROOT.glob(pattern):
            if path.is_file() and path.suffix in {".json", ".jsonl", ".md"}:
                for name in set(JUDGMENT.findall(path.read_text(encoding="utf-8", errors="replace"))):
                    if name in sources.judgments:
                        family = sources.judgments[name]["case_family_id"]
                        found.setdefault(family, path.relative_to(ROOT).as_posix())
    return found


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    found = check()
    print(json.dumps({k: v for k, v in found.items() if k not in {"problems", "unreviewed"}}, indent=1))
    print(f"unreviewed ({len(found['unreviewed'])}): {', '.join(found['unreviewed'])}")
    for problem in found["problems"]:
        print(f"PROBLEM {problem}")
    print("golden set: " + (f"{len(found['problems'])} problems" if found["problems"] else "no problems"))
    return 1 if found["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
