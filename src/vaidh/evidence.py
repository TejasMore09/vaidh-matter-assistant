"""Copies selected finished runs from the git-ignored `runs/` into `results/`, as plain text files.

Everything is scanned before anything is written. One hit stops the export.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vaidh.core.config import ROOT, RUNS_DIR
from vaidh.core.db import Store
from vaidh.core.version import file_at
from vaidh.supervisor.infrastructure import provenance
from vaidh.supervisor.process import load_api_key

RESULTS_DIR = ROOT / "results"
# `final-added-later`: final runs whose traces were left out at first, because a state that they started from
# holds reused answers. The manifest names them.
LABELS = ("development", "post-fix", "final", "final-added-later", "post-review", "dry-run")

SECRETS = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_-]{30,}|\bAQ\.[0-9A-Za-z_-]{30,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "GitHub token": re.compile(r"\bgh[pousr]_[0-9A-Za-z]{30,}|\bgithub_pat_[0-9A-Za-z_]{30,}"),
    "AWS key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "API secret key": re.compile(r"\bsk-[0-9A-Za-z_-]{20,}"),
    "bearer token": re.compile(r"\bBearer\s+[0-9A-Za-z._~+/-]{25,}"),
    "key assignment": re.compile(
        r"(?i)\b[a-z_]*(?:api_key|secret|password)\"?\s*[=:]\s*\"?[0-9A-Za-z_-]{20,}"
    ),
}


class SecretFound(Exception):
    """Says where, never what."""


def find_secrets(files: dict[str, str], own_key: str | None = None) -> list[str]:
    found = []
    for name, text in files.items():
        found += [f"{name}: {kind}" for kind, pattern in SECRETS.items() if pattern.search(text)]
        if own_key and own_key in text:
            found.append(f"{name}: this application's own key")
    return found


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def _lines(rows: Iterable[dict[str, Any]]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)


def run_files(folder: Path) -> tuple[dict[str, str], dict[str, str]]:
    """One run as text files, and the prompt texts it used by version."""
    store = Store(folder / "state.sqlite", folder.name, readonly=True)
    try:
        broken = store.verify_trace()
        trace = store.export_trace()
        calls = [dict(row) for row in store.all("SELECT * FROM llm_calls ORDER BY call_id")]
        answers_from = provenance(store)
        prompts = {f"{r['module']}: {r['version']}": r["text"] for r in store.all("SELECT * FROM prompts")}
        names = [r["name"] for r in store.all("SELECT name FROM sqlite_master WHERE type = 'table'")]
        state = {
            name: [dict(row) for row in store.all(f"SELECT * FROM {name}")]  # noqa: S608
            for name in sorted(names)
            if name not in {"trace", "llm_calls", "prompts", "sqlite_sequence"}
        }
    finally:
        store.close()
    settings = None
    for call in calls:
        call["request"] = json.loads(call["request"])
        # The system text is kept once per version in prompts.json.
        call["request"].pop("system", None)
        call["request"].pop("schema", None)
        settings = settings or call["request"].get("settings")
    files = {"trace.jsonl": _lines(trace), "llm_calls.jsonl": _lines(calls), "state.json": _json(state)}
    config: dict[str, Any] = {
        "run": folder.name,
        "trace_chain_intact": broken is None,
        "answers_from": answers_from,
        "models": sorted({c["model"] for c in calls}),
        "settings": settings,
        "prompts": sorted(prompts),
    }
    if (folder / "result.json").exists():
        result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        result.pop("trace", None)
        files["result.json"] = _json(result)
        config["metadata"] = result.get("metadata")
        config["code"] = (result.get("metadata") or {}).get("code")
    for name in ("story.json", "story_check.json"):
        if (folder / name).exists():
            files[name] = (folder / name).read_text(encoding="utf-8")
    saved = {name: json.loads(value) for name, value in map(dict.values, state.get("run_state", []))}
    if "options" in saved:
        config["options"] = saved["options"]
    if saved.get("code"):  # a living run notes each version of the code that worked on it
        config["code"] = [entry["version"] for entry in saved["code"]]
    config["rows"] = {"trace": len(trace), "llm_calls": len(calls)}
    for path in sorted((folder / "snapshots").glob("*.json")):
        files[f"snapshots/{path.name}"] = path.read_text(encoding="utf-8")
    files["config.json"] = _json(config)
    return files, prompts


def _not_live(files: dict[str, str]) -> list[str]:
    """Runs with an answer that was not fetched for that run."""
    found = {n: json.loads(t).get("answers_from") for n, t in files.items() if n.endswith("/config.json")}
    return [f"{name.split('/')[1]} ({how})" for name, how in found.items() if how != "live"]


def settings_files(code: Any) -> dict[str, str]:
    """The settings file of every commit that a run used. A run that started from uncommitted code has none,
    because the file at that commit may not be the one that was used."""
    versions = code if isinstance(code, list) else [code]
    found = {}
    for version in versions:
        if version and version["clean"] and (text := file_at(version["commit"], "config/default.toml")):
            found[f"settings/{version['commit'][:12]}.toml"] = text
    return found


def export(
    name: str,
    label: str,
    note: str,
    checkers: list[Path],
    runs: list[str],
    out: Path = RESULTS_DIR,
    runs_dir: Path = RUNS_DIR,
    own_key: str | None = None,
    include: list[Path] | None = None,
) -> Path:
    """Write one evidence bundle. `checkers` are saved checker outputs; their runs are included. `include`
    names further result files, such as saved answers and scores, which are copied as they are."""
    if label not in LABELS:
        raise ValueError(f"label must be one of {', '.join(LABELS)}")
    files: dict[str, str] = {}
    prompts: dict[str, str] = {}
    index: list[dict[str, Any]] = []
    folders = {run: {"source": "named"} for run in runs}
    for path in checkers:
        for item in json.loads(path.read_text(encoding="utf-8")):
            row = {k: item.get(k) for k in ("case_id", "trial", "passed", "failed_checks", "wall_seconds")}
            row["error"] = item.get("error")
            result = item.get("result") or {}
            run = (result.get("metadata") or {}).get("run_folder")
            usage = result.get("usage") or {}
            row |= {"checker_output": path.name, "run": run, "outcome": result.get("outcome")}
            row |= {k: usage.get(k) for k in ("model_calls", "tool_calls", "input_tokens", "output_tokens")}
            index.append(row)
            if run:
                folders[run] = {"source": path.name}
    for run in folders:
        texts, used = run_files(runs_dir / run)
        prompts |= used
        files |= {f"runs/{run}/{file}": text for file, text in texts.items()}
        files |= settings_files(json.loads(texts["config.json"]).get("code"))
    for path in include or []:
        files[path.name] = path.read_text(encoding="utf-8")
    if label == "final" and (mixed := _not_live(files)):
        raise ValueError(f"a final result may hold no reused answer: {', '.join(mixed)}")
    files["prompts.json"] = _json(dict(sorted(prompts.items())))
    if index:
        files["checks.json"] = _json(index)
    secrets = find_secrets(files, own_key)
    if secrets:
        raise SecretFound("nothing was exported. Possible secrets in: " + "; ".join(secrets))
    manifest = {
        "name": name,
        "label": label,
        "note": note,
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "runs": list(folders),
        "runs_with_reused_answers_in_their_history": _not_live(files),
        "passed": sum(1 for row in index if row["passed"]) if index else None,
        "checked": len(index) or None,
        "files": {n: hashlib.sha256(t.encode("utf-8")).hexdigest() for n, t in sorted(files.items())},
    }
    target = out / name
    for file, text in {**files, "manifest.json": _json(manifest)}.items():
        path = target / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return target


def verify(folder: Path) -> list[str]:
    """Files that are missing, changed or not listed in the bundle's manifest."""
    listed = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["files"]
    present = {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file() and p.name != "manifest.json"
    }
    changed = {n for n in listed.keys() | present.keys() if listed.get(n) != present.get(n)}
    return sorted(changed)


def main_export(args: Any) -> int:
    try:
        target = export(
            args.name,
            args.label,
            args.note,
            args.checker,
            args.run,
            own_key=load_api_key(),
            include=args.include,
        )
    except SecretFound as error:
        print(f"export refused: {error}")
        return 1
    print(f"{target.relative_to(ROOT).as_posix()}: {len(verify(target))} differences from its manifest")
    return 0
