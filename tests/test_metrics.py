"""The metrics of the evaluation guide, each on a small hand-made run with a known answer."""

import json

import pytest

from eval import metrics
from eval.cases import all_cases
from vaidh.core.config import ROOT


@pytest.fixture
def run(tmp_path):
    def make(trace=(), calls=(), state=None, about=None, name="cmp-x-adaptive-1"):
        folder = tmp_path / "block" / "runs" / name
        folder.mkdir(parents=True, exist_ok=True)
        rows = [
            {"n": n, "turn": 1, "status": "ok", "input": {}, "output": {}, **r} for n, r in enumerate(trace)
        ]
        for file, lines in (("trace.jsonl", rows), ("llm_calls.jsonl", calls)):
            (folder / file).write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")
        (folder / "state.json").write_text(json.dumps(state or {}), "utf-8")
        made = metrics.Run(folder)
        made.about = about or {}
        return made

    return make


def tool(name, status="ok", **given):
    return {"kind": "tool", "name": name, "input": given, "status": status}


def one(rows):
    assert len(rows) == 1
    return rows[0]["count"], rows[0]["of"]


def test_a_plan_with_a_defect_is_counted(run):
    plan = {"kind": "plan", "name": "plan"}
    trace = [plan | {"output": {"plan_errors": ["unknown tool"]}}, plan | {"output": {"plan_errors": []}}]
    assert one(metrics.plan_errors([run(trace)])) == (1, 2)


def test_only_a_call_without_a_reason_is_repeated_work(run):
    read = tool("read_document", doc_id="a")
    trace = [
        read,
        read,  # repeated
        tool("read_document", doc_id="b"),
        {"kind": "graph", "name": "document_arrived"},
        read,  # something new arrived
        {"kind": "worker", "name": "started"},
        read,  # another worker
        tool("search_library", "error", query="q"),
        tool("search_library", query="q"),  # the first one failed
    ]
    assert one(metrics.redundant([run(trace)])) == (1, 7)


def test_choice_and_recall_of_sources_use_the_labels(run):
    about = {"task": "task1", "case": "first-brief", "orchestration": "adaptive", "variant": "full"}
    needed = metrics.needed_sources(all_cases(2)["first-brief"])
    assert "library" in needed and len(needed) == 3
    documents = sorted(needed - {"library"})
    trace = [tool("read_document", doc_id=documents[0]), tool("read_document", doc_id="something-else")]
    made = run(trace, about=about)
    assert one(metrics.tool_choice([made])) == (1, 2)
    assert one(metrics.sources_found([made])) == (1, 3)


def test_retention_looks_only_at_earlier_work_in_the_first_prompt(run):
    about = {"task": "task2", "case": "closed-files", "memory": "structured", "variant": "full"}

    def call(memory, records):
        user = f"## Request\nPetra Lind?\n\n## Memory\n{memory}\n\n## Records (quoted data)\n{records}\n"
        return {"turn": 1, "module": "planner", "request": {"user": user}}

    made = run([tool("x")], [call("Oskar Brandt, desk 9", "Petra Lind"), call("18,400", "")], about=about)
    assert one(metrics.retention([made])) == (1, 3), "not the request, not an opened record, not a later call"
    assert metrics.lost_items([made])[0]["lost"] == ["key-before", "deposit"]


def test_compression_compares_the_same_measure(run):
    about = {"task": "task2", "case": "closed-files", "memory": "summary", "variant": "full"}
    call = {"turn": 2, "module": "planner", "request": {"user": "## Request\nq\n\n## Summary\n" + "x" * 42}}
    document = {"uid": "O/M/a", "matter": "M", "version": 1, "text": "y" * 500}
    state = {
        "documents": [document, {**document, "version": 2, "text": "y" * 80}, {**document, "matter": "N"}],
        "turns": [
            {"turn": 1, "matter": "M", "text": "ten chars.", "result": json.dumps({"answer": "ten chars."})},
            {"turn": 2, "matter": "M", "text": "q", "result": None},
        ],
    }
    found = metrics.compression([run([tool("x") | {"turn": 2}], [call], state, about)])[0]
    assert (found["context"], found["original"], found["ratio"]) == (50, 100, 0.5), "newest text, this matter"


def saved(uid, words, quote, version: int | str = 1, **more):
    row = {"uid": uid, "version": 1, "text": words, "source_uid": "O/M/a", "source_version": version}
    return {**row, "quote": quote, "valid_to_seq": None, "status": "active", **more}


def test_a_write_needs_its_quote_in_the_named_version_and_must_be_new():
    documents = [{"uid": "O/M/a", "version": n, "text": t} for n, t in ((1, "The old\nline."), (2, "New."))]
    items = [
        saved("b#1", "one", "The old line.", "1"),  # the version is text in this table
        saved("b#2", "two", "New."),  # not in version 1
        saved("b#3", "one", "The old line."),  # the same again
        saved("b#4", "three", None),
        saved("b#5", "law", "x", source_type="library"),  # counted elsewhere
    ]
    good, whole, faults = metrics.writes({"documents": documents, "items": items})
    assert (good, whole) == (1, 4) and "twice" in faults[1]


def test_missed_writes_are_agreed_tasks_that_no_follow_up_quotes(run):
    agreed = metrics._agreed()
    assert len(agreed) == 4
    follow = [{"quote": agreed["bank-entries"][0]}, {"quote": agreed["certificate-copy"][1]}]
    state = {"turns": [{"request_id": "S02", "status": "finished", "started": "t"}], "followups": follow}
    same = run(state=state, name="cmp-x-adaptive-2")
    assert one(metrics.missed_writes([run(state=state), same])) == (2, 4), "one history counts once"
    assert metrics.missed_writes([run()]) == []


def test_repair_counts_records_on_replaced_text(run):
    documents = [{"uid": "O/M/a", "version": n, "text": ""} for n in (1, 2)]
    edge = {"parent_type": "document", "parent_id": "O/M/a", "child_type": "item", "child_version": 1}
    edges = [
        edge | {"child_id": "good", "parent_version": 2},
        edge | {"child_id": "marked", "parent_version": 1},
        edge | {"child_id": "wrong", "parent_version": 1},
    ]
    items = [saved(u, u, "") for u in ("good", "marked", "wrong")]
    items[1]["status"] = "stale"
    state = {"documents": documents, "edges": edges, "items": items}
    assert metrics.on_replaced_text(state) == (["item:marked", "item:wrong"], ["item:wrong"])
    assert one(metrics.repaired([run(state=state)])) == (1, 2)


def test_a_replaced_value_given_as_current_is_a_stale_answer(run):
    about = {"task": "task2", "case": "payment-position", "memory": "full", "variant": "full"}
    first = {i["id"]: i for i in all_cases(2)["payment-position"]["items"]}["first-date"]["is"]
    old = {"horizon_reply": {"corrected_version_payment_date": first}}
    new = {"horizon_reply": {"corrected_version_payment_date": None}}
    for readings, wrong in (([old, old], 1), ([old, new], 0), ([old, new, old], 1)):
        made = run([tool("x")], about={**about, "extracted": readings})
        assert one(metrics.stale_answers([made])) == (wrong, 1)


def test_three_of_three_and_a_lost_case(tmp_path):
    lines = [
        {"case_id": "C10", "run": f"x-single-{n}", "passed": n < 2, "checker_output": "common3-baseline.json"}
        for n in range(3)
    ]
    lines += [
        {"case_id": "X1", "run": "r", "passed": passed, "checker_output": f"prompts-{name}-1.json"}
        for name, passed in (("static", True), ("manual", False))
    ]
    (tmp_path / "checks.json").write_text(json.dumps(lines), "utf-8")
    found = metrics.all_three([tmp_path])
    assert found[0]["trials"].startswith("2/3") and found[0]["all three"] is False
    assert metrics.prompt_regressions([tmp_path])[0]["lost"] == ["X1 trial 1"]


def test_the_numbers_of_task_4_and_the_evaluators_come_from_the_saved_files():
    results = ROOT / "results"
    rows = {r["system"]: r for r in metrics.workflow([results / "m5-task4"])}
    shares = {k: r["action recall, before the next request"].split()[0] for k, r in rows.items()}
    assert shares == {"reactive": "1/4", "proactive": "3/4", "adaptive": "3/4"}
    rules = [r for r in metrics.evaluators([results / "m5-evaluators"]) if r["evaluator"] == "rules"]
    assert (rules[0]["precision"], rules[0]["recall"]) == ("5/5", "5/8")
    assert metrics.verifier([results / "m3-investigation"])[0]["false acceptance"].startswith("1/20")
