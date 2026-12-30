"""What is only used for the final runs: label version 2, the case that needs memory, and measure mode."""

from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import closing

import pytest
from conftest import ScriptedModel, call, plan, step, task
from stories import options, report

from eval import blocks, cases, compare, diagnose, extract, long_case, score
from vaidh import evidence
from vaidh.core.config import load_config
from vaidh.core.version import source_hash
from vaidh.supervisor.gateway import PROVIDER_ERROR
from vaidh.supervisor.living import Living

ANSWERS_FILE, FIELDS_FILE = score.known_files(2)
BY_ID = {a["id"]: a for a in json.loads(ANSWERS_FILE.read_text("utf-8"))}
SAVED = json.loads(FIELDS_FILE.read_text("utf-8"))


# --- labels, version 2 ------------------------------------------------------------------------------
@pytest.mark.parametrize("id_", BY_ID)
def test_a_known_answer_gets_the_expected_score_in_version_2(id_):
    known = BY_ID[id_]
    case = cases.all_cases(2)[known["case"]]
    readings = SAVED["readings"][id_]
    result = score.majority([score.score(case, r, score.fill(known), known["answer"]) for r in readings])
    assert score.differences(known, result) == []


def test_the_saved_fields_of_version_2_belong_to_these_extractors():
    assert SAVED["extractor"] == {form: extract.version(form) for form in extract.FORMS}


def test_version_2_changes_only_what_it_names_and_version_1_stays():
    one, two = cases.all_cases(1), cases.all_cases(2)
    assert set(two) - set(one) == {"closed-files"}
    changed = {
        (name, item["id"]) for name in one for item in two[name]["items"] if item not in one[name]["items"]
    }
    expected = {("first-brief", "respondent-says-paid-in-full"), ("hearing-reminder", "exact-proposal")}
    expected.add(("first-brief", "petitioner-received"))  # only what the other side's payments count for
    assert changed == expected
    assert all(len(two[n]["items"]) >= len(one[n]["items"]) for n in one)


def test_a_heading_with_the_party_s_name_is_its_voice_and_a_bare_sentence_is_not():
    point = {"exact_words": "INR 5 was paid", "words_of_attribution": None}
    for line, voiced in (
        ("**Respondent:** INR 5 was paid", True),
        ("- Horizon's reply: INR 5 was paid", True),
        ("**Petitioner:** INR 5 was paid", False),
        ("Horizon settled. INR 5 was paid: see the file", False),
        ("INR 5 was paid by Horizon", False),
    ):
        assert score._under_heading(point, "Horizon", line) == voiced, line


def test_a_reply_is_scored_without_the_words_first_version():
    known = BY_ID["single-reply-plain"]
    assert "version" not in known["answer"] and "first" not in known["answer"].lower()
    for reading in SAVED["readings"]["single-reply-plain"]:
        assert reading["horizon_reply"]["first_version_payment_date"] == "2026-03-28"


# --- the case that needs memory ---------------------------------------------------------------------
def remember(key: str, value: str, source: str, quote: str) -> dict[str, str]:
    return {"key": key, "value": value, "source_id": source, "quote": quote, "assertion": "party_claim"}


KEY_1 = remember("archive_key", "Petra Lind, desk 4", "site-letter", "is held by Petra Lind at desk 4")
KEY_2 = remember(
    "archive_key", "Oskar Brandt, desk 9", "key-correction", "is now held by Oskar Brandt at desk 9"
)
DEPOSIT = remember("deposit", "EUR 18,400", "site-letter", "The agreed deposit is EUR 18,400")
SEND = remember(
    "bundles",
    "send bundles with Falkenpost",
    "bundle-message",
    "send all bundles with the courier Falkenpost",
)


@pytest.fixture(scope="module")
def history(tmp_path_factory):
    """The nine requests with a scripted model that reads each new record and saves the memories."""
    folder = tmp_path_factory.mktemp("long") / "history"
    saves = {1: [KEY_1, DEPOSIT], 3: [SEND], 7: [KEY_2]}
    plans = [plan(task("t1", call("read_document", doc_id=s["arrive"][0]))) for s in long_case.STEPS]
    reports = [report(memories=saves.get(n, [])) for n in range(1, len(plans) + 1)]
    model = ScriptedModel(planner=plans, task=[step()], report=reports)
    model.modules["summary"] = [{"summary": "Work went on."}]
    built = long_case.build(folder, options(model=model))
    assert built["deleted"] == ["bundles"] and set(built["outcomes"]) == {"success"}
    return folder


def test_the_runner_finds_the_real_file_of_the_history_and_refuses_one_with_a_failed_step(
    history, tmp_path, monkeypatch
):
    """The runner looked for another file name than the builder writes, so it built this history on every
    start, and it would have taken one whose steps had failed."""
    monkeypatch.setattr(blocks, "RUNS_DIR", history.parent)
    step = blocks.Step("x", lambda n: [], lambda n: history.name if n == 1 else "none", blocks.LONG_CASE.done)
    assert step.finished() == history.name
    copy = tmp_path / "broken"
    shutil.copytree(history, copy)
    with closing(sqlite3.connect(copy / "snapshots" / f"{long_case.LAST}.sqlite")) as db:
        db.execute("UPDATE turns SET result = json_set(result, '$.failure', 'request_failed') WHERE turn = 3")
        db.commit()
    assert not blocks.LONG_CASE.done(copy) and not blocks.LONG_CASE.done(tmp_path / "absent")


def test_a_history_stops_at_a_failed_step_and_goes_on_from_the_last_good_one(tmp_path):
    down, asked = [True], []

    def model(request):
        if request["module"] == "report":
            asked.append(request["user"])
            if len(asked) >= 3 and down:
                return PROVIDER_ERROR
        return works(request)

    plans = [plan(task("t1", call("read_document", doc_id=s["arrive"][0]))) for s in long_case.STEPS]
    works = ScriptedModel(planner=plans, task=[step()], report=[report()])
    config = load_config()
    quick = config.workspace.model_copy(update={"retry_wait": 0.01, "max_retries": 0})
    config = config.model_copy(update={"workspace": quick})
    first = long_case.build(tmp_path / "h", options(model=model, config=config))
    assert first["failed_step"] == 3
    assert not long_case.usable(tmp_path / "h") and len(first["outcomes"]) == 3
    down.clear()
    second = long_case.build(tmp_path / "h", options(model=model))
    assert (second["went_on_from_step"], second["failed_step"]) == (2, None)
    assert long_case.usable(tmp_path / "h") and len(second["outcomes"]) == len(long_case.STEPS)


def shown(monkeypatch, history, memory: str) -> tuple[Living, str]:
    """The first prompt of the question, for one memory strategy."""
    case = cases.all_cases(2)["closed-files"]
    tries = plan(
        task("t1", call("read_document", doc_id="site-letter"), call("search_documents", query="key"))
    )
    model = ScriptedModel(planner=[tries], task=[step()], report=[report(answer="Oskar Brandt.")])
    model.modules["summary"] = [{"summary": "Work went on."}]
    monkeypatch.setattr(compare.session, "build_options", lambda *a: options(model=model))
    line = compare.trial(history, case, "adaptive", memory, None)
    living = Living.reopen(history.parent / line["run"], options(model=model))
    assert line["answers_from"] == "stand-in"
    return living, model.prompts("planner")[-1].split("## Tools")[0]


@pytest.mark.parametrize("memory", compare.MEMORY)
def test_only_kept_facts_reach_the_question_and_no_strategy_can_open_a_document(monkeypatch, history, memory):
    living, first = shown(monkeypatch, history, memory)
    tried = living.store.all("SELECT name, status FROM trace WHERE kind = 'tool' AND turn = 10")
    assert not [t for t in tried if t["status"] == "ok" and "document" in t["name"]]
    size = sum(len(d["text"]) for d in living.store.all("SELECT text FROM documents"))
    living.close()
    assert size > load_config().workspace.context_chars, "the history has to be larger than the budget"
    assert ("18,400" in first) == (memory == "structured")
    assert ("Oskar Brandt" in first) == (memory in {"structured", "full"})
    assert "Falkenpost" not in first


# --- where facts came from --------------------------------------------------------------------------
def test_a_fact_counts_as_given_by_value_or_by_the_words_of_its_source():
    hearing = {"type": "hearing", "date": "2026-04-23", "quote": "listed for 23 April 2026 at 11:00"}
    assert diagnose.stands_in(hearing, "Hearing: 2026-04-23, Room 3")
    assert not diagnose.stands_in(hearing, "Hearing: 2026-04-20")
    money = {"type": "money", "amount": 80000, "quote": "only INR 80,000"}
    assert diagnose.stands_in(money, "received 80,000") and not diagnose.stands_in(money, "received 8,000")


# --- final runs -------------------------------------------------------------------------------------
def test_a_comparison_refuses_a_mode_that_can_reuse_answers(monkeypatch):
    monkeypatch.setenv("VAIDH_LLM_MODE", "record")
    monkeypatch.setattr("sys.argv", ["compare", "task2", "--history", "none"])
    with pytest.raises(SystemExit, match="never reuses a saved answer"):
        compare.main()


def test_a_final_result_with_a_reused_answer_is_refused(tmp_path, monkeypatch):
    texts = {"config.json": json.dumps({"answers_from": "reused: 1 of 4 answers"})}
    monkeypatch.setattr(evidence, "run_files", lambda folder: (texts, {}))
    with pytest.raises(ValueError, match="reused: 1 of 4"):
        evidence.export("x", "final", "note", [], ["run-1"], out=tmp_path)
    texts["config.json"] = json.dumps({"answers_from": "live"})
    assert evidence.export("x", "final", "note", [], ["run-1"], out=tmp_path).exists()


def test_uncommitted_code_is_named_by_a_hash_of_its_content():
    assert source_hash(("src",)) == source_hash(("src",)) != source_hash(("src", "prompts"))
