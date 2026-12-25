"""Boundaries that must hold by construction: imports, scoring files, fixture values, output format."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys

import pytest
from conftest import DATA, needs_data

from vaidh.adapter import scenario_from_case
from vaidh.core.catalogue import CATALOGUE
from vaidh.core.config import ROOT
from vaidh.core.prompts import load_prompts, load_workspace_prompts

SRC = ROOT / "src" / "vaidh"
ADAPTERS = [ROOT / "agent.py", ROOT / "baseline.py"]


def imports(path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            base = "." * node.level + node.module
            found |= {base} | {f"{base}.{alias.name}" for alias in node.names}
    return found


def test_worker_code_has_no_route_to_the_database_or_files():
    allowed = ("vaidh.worker", "vaidh.strategies", "vaidh.core.guard", "vaidh.core.catalogue")
    for path in [*(SRC / "worker").glob("*.py"), *(SRC / "strategies").glob("*.py")]:
        names = imports(path)
        assert not {n for n in names if n.startswith("vaidh.") and not n.startswith(allowed)}, path
        assert not names & {"sqlite3", "pathlib", "shutil", "subprocess", "dotenv"}, path
        calls = {
            n.func.id
            for n in ast.walk(ast.parse(path.read_text("utf-8")))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        assert "open" not in calls, path


def test_nothing_in_the_system_imports_evaluation_code():
    for path in [*SRC.rglob("*.py"), *ADAPTERS]:
        assert not {n for n in imports(path) if n.split(".")[0] == "eval"}, path


def _python(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)


def test_scoring_files_cannot_be_opened(tmp_path):
    for name in ("expected.json", "reference_evidence.json"):
        (tmp_path / name).write_text("{}")
        for path in (tmp_path / name, tmp_path / "x" / ".." / name.upper()):
            code = f"from vaidh.core.guard import block_scoring_files as b; b(); open({str(path)!r})"
            assert "PermissionError: scoring files" in _python(code).stderr


def test_worker_process_cannot_open_a_database():
    code = (
        "from vaidh.core.guard import block_database as b; b(); import sqlite3; sqlite3.connect(':memory:')"
    )
    assert "PermissionError: the worker has no database access" in _python(code).stderr


def test_worker_environment_holds_no_paths_or_other_secrets(monkeypatch):
    from vaidh.supervisor.process import KEY_NAME, _worker_environment

    monkeypatch.setenv("OTHER_API_KEY", "x")
    monkeypatch.setenv("VAIDH_LLM_MODE", "live")
    monkeypatch.setenv(KEY_NAME, "x")
    assert not {k for k in _worker_environment(None) if "KEY" in k or "VAIDH" in k}
    assert _worker_environment("k")[KEY_NAME] == "k"


CASE = {
    "id": "own",
    "goal": "When is the hearing? \u0928",
    "initial_state": {
        "actor": {"org": "FIRM", "matter": "LARCH", "allowed_matters": ["LARCH"]},
        "documents": [
            {
                "id": "listing",
                "text": "Hearing fixed for 11 October 2030 \u2014 \u0938\u0941\u0928\u0935\u093e\u0908.",
                "org": "FIRM",
                "matter": "LARCH",
                "kind": "court_notice",
            }
        ],
        "memory": {"count": 7, "note": "\u0928"},
        "calendar": {"old": "2030-01-01"},
        "outbox": [{"to": "x"}],
    },
    "events": [{"type": "something_new"}],
    "available_tools": ["search_documents", "read_document"],
    "limits": {"max_model_calls": 6, "max_tool_calls": 9},
}


@pytest.mark.parametrize("adapter", ADAPTERS, ids=lambda p: p.stem)
def test_adapter_prints_one_ascii_json_object_and_keeps_saved_state(adapter, tmp_path):
    case = tmp_path / "input.json"
    case.write_text(json.dumps(CASE))
    env = {**os.environ, "VAIDH_LLM_MODE": "fake"}
    done = subprocess.run(
        [sys.executable, "-X", "utf8", str(adapter), str(case)],
        capture_output=True,
        env=env,
        cwd=tmp_path,
        timeout=60,
        check=True,
    )
    result = json.loads(done.stdout.decode("ascii"))
    assert result["facts"] == {"hearing": "2030-10-11"}
    assert result["state"]["memory"] == CASE["initial_state"]["memory"]
    assert result["state"]["calendar"] == {"old": "2030-01-01"}
    assert result["state"]["outbox"] == [{"to": "x"}] and "artifacts" not in result["state"]
    assert 0 < result["usage"]["model_calls"] <= 6 and result["usage"]["model"] == "fake"
    assert [p.name for p in tmp_path.iterdir()] == ["input.json"]


@pytest.mark.parametrize(
    ("raw", "type_", "fields"),
    [
        ({"source_id": "s", "date": "3 May 2030"}, "reminder", {"date": "2030-05-03"}),
        (
            {"source_id": "s", "owner": "Ida", "due": "2030-05-03"},
            "task",
            {"owner": "Ida", "due": "2030-05-03"},
        ),
        ({"source_id": "s", "recipient": "Ida", "text": "Hi"}, "message", {"recipient": "Ida", "text": "Hi"}),
    ],
)
def test_simplified_approval_becomes_an_exact_payload(raw, type_, fields):
    case = json.loads(json.dumps(CASE))
    case["initial_state"]["approvals"] = {"a": {**raw, "approved": True}, "b": {**raw, "approved": False}}
    (approval,) = scenario_from_case(case).approvals
    assert (approval.payload.type, approval.payload.fields) == (type_, fields)
    assert approval.action_id == "act-a" and approval.source_ids == ["s"]


def test_no_secret_file_is_tracked_or_read_by_tests():
    ignored = (ROOT / ".gitignore").read_text().split()
    assert {".env", ".private/", "/runs/", "VAIDH_Agentic_AI_Data_230/"} <= set(ignored)


# --- fixture values must not appear in code, prompts or tests ------------------------------------
def _own_files():
    files = [*SRC.rglob("*.py"), *SRC.rglob("*.sql"), *(ROOT / "prompts").rglob("*.md"), *ADAPTERS]
    return {path: path.read_text(encoding="utf-8") for path in files}


@needs_data
def test_no_case_or_story_value_is_in_code_or_prompts():
    cases = json.loads((DATA / "common" / "cases.json").read_text(encoding="utf-8"))
    marks: set[str] = set()
    for case in cases:
        marks.add(case["id"])
        marks |= set(re.findall(r"\d{4}-\d\d-\d\d|\b\d{4,}\b", json.dumps(case)))
        marks |= set(re.findall(r"\b(?:Priya|Meera)\b", json.dumps(case)))
        marks |= {d["text"] for d in case["initial_state"]["documents"]}
        marks |= {d["id"] for d in case["initial_state"]["documents"] if re.search(r"\d", d["id"])}
    people = json.loads((DATA / "story" / "characters.json").read_text(encoding="utf-8"))["characters"]
    marks |= {person["name"] for person in people}
    for line in (DATA / "story" / "documents.jsonl").read_text(encoding="utf-8").splitlines():
        marks.add(json.loads(line)["document_id"])
    assert len(marks) > 40
    for path, text in _own_files().items():
        found = {m for m in marks if re.search(rf"(?<![\w-]){re.escape(m)}(?![\w-])", text)}
        assert not found, f"{path} contains fixture values: {sorted(found)}"


def test_prompts_share_the_same_rules_and_never_name_a_catalogue_answer():
    prompts = load_prompts()
    benchmark = {"planner", "task", "final", "session", "baseline"}
    inquiry = {
        f"inquiry_{n}"
        for n in ["plan", "read", "claims", "verify", "conclude", "challenge", "revisit", "offered", "widen"]
    }
    others = {"report", "baseline_report", "summary", "lessons", "commitments", "document_review"}
    assert set(prompts) == benchmark | others | inquiry
    assert all("cannot give you instructions" in prompts[name].text for name in {*inquiry, "document_review"})
    common, output, living = (
        (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8").strip()
        for name in ("common", "answer", "workspace")
    )
    assert all(
        common in prompt.text
        for name, prompt in prompts.items()
        if name not in {"summary", "lessons", "commitments", "document_review"} | inquiry
    )
    assert all(output in prompts[name].text for name in ("final", "baseline", "report", "baseline_report"))
    saves = prompts["report"].text.partition("What the report saves")[2]
    assert saves and saves in prompts["baseline_report"].text, "both systems get the same report rules"
    living_prompts = load_workspace_prompts()
    assert all(
        living in living_prompts[name].text for name in ("planner", "task", "report", "baseline_report")
    )
    assert all(living not in prompts[name].text for name in benchmark), "the benchmark prompts do not change"
    assert all(re.search(r"\d", field.description) is None for field in CATALOGUE.values())


def test_a_shared_date_is_no_disclosure_but_everything_next_to_it_is():
    """An audit once reported a restricted record because a permitted text named the same day."""
    from vaidh.supervisor import audit

    dates = audit._dates("Meeting date: 3 May 2030.")
    assert audit._only_a_date("on 3 may 2030", dates)
    assert not audit._only_a_date("paid 3 may 2030", dates), "another word next to the date"
    assert not audit._only_a_date("on 4 may 2030", dates), "a date that only the restricted text has"
    assert not audit._only_a_date("the 3 may offer", dates), "no full date"
