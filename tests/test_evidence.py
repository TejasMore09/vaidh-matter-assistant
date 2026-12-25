"""Exported evidence is complete, hashed, labelled and free of secrets."""

from __future__ import annotations

import json
import subprocess

import pytest
from conftest import ScriptedModel, answer, call, doc, plan, scenario, step, task

from vaidh.core.config import ROOT
from vaidh.evidence import SecretFound, export, find_secrets, verify


@pytest.fixture
def finished(run, tmp_path):
    model = ScriptedModel(
        planner=[plan(task("t1", call("read_document", doc_id="notice")))], task=[step()], final=[answer()]
    )
    return run(scenario(documents=[doc("notice", "Site visit on 20 August 2030.")]), model)


def bundle(finished, tmp_path, **changes):
    result, supervisor = finished
    checker = tmp_path / "checked.json"
    row = {"case_id": "own", "trial": 1, "passed": False, "failed_checks": ["outcome"], "wall_seconds": 1.0}
    checker.write_text(json.dumps([{**row, "result": result.model_dump()}]), encoding="utf-8")
    options = {"label": "development", "note": "n", "checkers": [checker], "runs": [], **changes}
    return export("set", **options, out=tmp_path / "results", runs_dir=supervisor.folder.parent)


def test_bundle_keeps_failures_and_its_manifest_matches(finished, tmp_path):
    target = bundle(finished, tmp_path)
    manifest = json.loads((target / "manifest.json").read_text("utf-8"))
    assert (manifest["label"], manifest["passed"], manifest["checked"]) == ("development", 0, 1)
    run = manifest["runs"][0]
    for name in ("trace.jsonl", "llm_calls.jsonl", "result.json", "state.json", "config.json"):
        assert (target / "runs" / run / name).exists()
    assert json.loads((target / "checks.json").read_text("utf-8"))[0]["failed_checks"] == ["outcome"]
    assert verify(target) == []
    (target / "runs" / run / "trace.jsonl").write_text("{}\n", encoding="utf-8")
    assert verify(target) == [f"runs/{run}/trace.jsonl"]


def test_export_stops_on_a_secret_and_writes_nothing(finished, tmp_path):
    from vaidh.supervisor.process import KEY_NAME

    result, _ = finished
    fake_key = "AI" + "za" + "x" * 35
    result.answer = f"The key is {fake_key}"
    (finished[1].folder / "result.json").write_text(result.model_dump_json(), encoding="utf-8")
    with pytest.raises(SecretFound) as refused:
        bundle(finished, tmp_path)
    assert fake_key not in str(refused.value) and "Google API key" in str(refused.value)
    assert not (tmp_path / "results").exists()
    assert find_secrets({"a": f'{KEY_NAME}="{"q" * 30}"'}) == ["a: key assignment"]
    assert find_secrets({"a": "text with the odd-looking-value"}, own_key="odd-looking-value")


def test_a_story_run_is_exported_with_its_report_check_options_and_settings(tmp_path, monkeypatch):
    from stories import matter, report, serve

    from vaidh.core import version

    commit = version.code_version()["commit"]
    clean = {"commit": commit, "clean": True, "changed_files": 0}
    monkeypatch.setattr("vaidh.supervisor.living.code_version", lambda: clean)
    first = plan(task("t1", call("read_document", doc_id="larch-notice")))
    living = matter(
        tmp_path / "runs" / "mine", ScriptedModel(planner=[first], task=[step()], report=[report()])
    )
    serve(living, "tomasz", "What is open?")
    living.close()
    folder = next(p.parent for p in tmp_path.rglob("state.sqlite"))
    (folder / "story.json").write_text('{"status": "completed"}', encoding="utf-8")
    (folder / "story_check.json").write_text('[{"ok": false}]', encoding="utf-8")
    scores = tmp_path / "scores.json"
    scores.write_text('{"attempts": []}', encoding="utf-8")
    options = {"label": "development", "note": "n", "checkers": [], "runs": [folder.name]}
    target = export("story", **options, out=tmp_path / "results", runs_dir=folder.parent, include=[scores])
    run = target / "runs" / folder.name
    assert json.loads((run / "story_check.json").read_text("utf-8")) == [{"ok": False}]
    assert (run / "story.json").exists() and (target / "scores.json").exists()
    config = json.loads((run / "config.json").read_text("utf-8"))
    assert config["options"]["strategy"] and config["code"] == [clean]
    assert config["rows"]["trace"] == len((run / "trace.jsonl").read_text("utf-8").splitlines()) > 0
    assert "[roles]" in (target / "settings" / f"{commit[:12]}.toml").read_text("utf-8")
    assert verify(target) == []


def test_settings_are_copied_only_for_a_run_from_committed_code():
    from vaidh.core.version import code_version
    from vaidh.evidence import settings_files

    commit = code_version()["commit"]
    kept = settings_files([{"commit": commit, "clean": True, "changed_files": 0}])
    assert "[roles]" in kept[f"settings/{commit[:12]}.toml"]
    assert (
        settings_files({"commit": commit, "clean": False, "changed_files": 2}) == settings_files(None) == {}
    )


def test_git_keeps_every_file_of_the_submitted_evidence():
    """Found in CI: a rule for the local runs folder also hid the raw runs inside results/."""
    files = [p.relative_to(ROOT).as_posix() for p in (ROOT / "results").rglob("*") if p.is_file()]
    assert any("/runs/" in name for name in files), "the raw runs are part of the evidence"
    asked = subprocess.run(
        ["git", "check-ignore", "--stdin"],  # noqa: S607
        cwd=ROOT,
        input="\n".join(files),
        capture_output=True,
        text=True,
    )
    if asked.returncode == 128:
        pytest.skip("this copy is no git repository")
    assert asked.stdout.split() == []


def test_every_submitted_bundle_is_complete():
    for manifest in sorted((ROOT / "results").glob("*/manifest.json")):
        assert verify(manifest.parent) == [], manifest.parent.name
