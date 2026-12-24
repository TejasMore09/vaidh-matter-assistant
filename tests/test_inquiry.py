"""Legal investigations on a small library of our own, with a scripted model."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from conftest import ScriptedModel
from stories import document, matter
from test_library import rows

from vaidh.core.models import digest
from vaidh.research import verify
from vaidh.storyformat import Request
from vaidh.supervisor.living import INVESTIGATION
from vaidh.tools import citations
from vaidh.tools.library import SPECS, Library, unit_tools

RECEIPT = "A receipt signed under a threat to stop all supplies does not end the claim of the signer."
FREE = "A receipt signed freely and with full knowledge ends the claim, and the signer cannot reopen it."
COUNSEL = "Counsel for the mill submitted that every receipt ends the claim of the signer."
TEXTS = {
    "j-mill": ("Aster Mill vs Bracken Stores", "2001-05-04", f"The facts are short. {COUNSEL} {RECEIPT} "
               "We follow Quarrel Works v. Yarrow Traders, (1990) 2 SCC 44, on this point."),
    "j-barn": ("Cedar Barn vs Dill Farms", "2011-02-01", f"The parties settled. {FREE} The appeal fails."),
}  # fmt: skip
PLEA = "Olga states that she signed the receipt because all supplies were about to stop."
QUESTION = "Is Olga bound by the receipt she signed?"


@pytest.fixture
def library(tmp_path):
    folder = tmp_path / "data"
    whole = [
        {"document_id": n, "text": t, "text_sha256": digest(t), "title": title, "decision_date": day}
        for n, (title, day, t) in TEXTS.items()
    ]
    rows(folder / "documents/judgments.jsonl", whole)
    for profile in ("plain", "metadata"):
        rows(folder / f"rag/{profile}/documents.jsonl", whole)
        chunks = [
            {
                "document_id": w["document_id"],
                "source_version": f"rag_{profile}",
                "source_start": 0,
                "source_end": len(w["text"]),
                "embedding_text": w["text"],
                "row_index": number,
                "chunk_number": 0,
            }
            for number, w in enumerate(whole)
        ]
        rows(folder / f"rag/{profile}/chunks.jsonl", chunks)
    found = Library(folder, tmp_path / "index.sqlite")
    yield found
    found.close()


def step(query: str, **changes: Any) -> dict[str, Any]:
    blank = {"document_id": "", "citation": "", "year": ""}
    return {
        "issue": "I1",
        "side": "both",
        "action": "search",
        "query": query,
        "why": "not known",
        **blank,
        **changes,
    }


def plan(request: dict[str, Any]) -> dict[str, Any]:
    issue = {"id": "I1", "question": "When does a receipt end a claim?", "kind": "legal", "needed": ""}
    issue |= {
        "side_for": "a receipt signed under a threat does not",
        "side_against": "a receipt signed freely does",
    }
    fact = {"statement": "Olga says supplies were about to stop", "source_id": "olga-plea", "quote": PLEA}
    steps = [step("receipt signed under threat supplies"), step("receipt signed freely full knowledge")]
    return {"issues": [issue], "facts": [fact], "enquiries": steps}


def shown(request: dict[str, Any]) -> dict[str, str]:
    """Passage numbers by judgment."""
    lines = [json.loads(x) for x in request["user"].splitlines() if x.startswith('{"passage"')]
    return {x["document_id"]: x["passage"] for x in lines}


def read(request: dict[str, Any], more: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    at, found = shown(request), []
    for case, quote, side, role in (
        ("j-mill", RECEIPT, "for", "court_reasoning"),
        ("j-barn", FREE, "against", "court_reasoning"),
    ):
        if case in at:
            found.append(
                {
                    "passage": at[case],
                    "quote": quote,
                    "issue": "I1",
                    "side": side,
                    "role": role,
                    "shows": quote,
                }
            )
    return {"evidence": found, "enquiries": more or []}


HELD = {
    "Aster": "In Aster Mill the Court held that a receipt signed under a threat does not end the claim.",
    "Cedar": "In Cedar Barn the Court held that a receipt signed freely ends the claim.",
}


def claims(request: dict[str, Any]) -> dict[str, Any]:
    items = dict(re.findall(r'"id": "(E\d+)"[^\n]*?"title": "(\w+)', request["user"]))
    drafts = []
    for item, title in sorted(items.items()):
        side = "for" if title == "Aster" else "against"
        text = HELD[title]
        drafts.append(
            {"issue": "I1", "side": side, "role": "court_reasoning", "statement": text, "evidence": [item]}
        )
    return {"claims": drafts}


def verdicts(request: dict[str, Any], verdict: str = "supported", narrower: str = "") -> dict[str, Any]:
    asked = re.findall(r'"claim": "(C\d+)"', request["user"])
    shape = {"reason": "read", "verdict": verdict, "role": "court_reasoning", "narrower": narrower}
    shape |= {"speaker": "this_court", "original_source": ""}
    return {"verdicts": [{"claim": c, **shape} for c in asked]}


def conclude(request: dict[str, Any]) -> dict[str, Any]:
    good = list(dict.fromkeys(re.findall(r'"claim": "(C\d+)", "status": "supported"', request["user"])))
    facts = list(dict.fromkeys(re.findall(r'"id": "(F\d+)"', request["user"])))
    held = list(dict.fromkeys(re.findall(r'"id": "(H\d+)"', request["user"])))
    conclusion = {
        "id": "",
        "issue": "I1",
        "statement": "Olga may be able to reopen the claim.",
        "strength": "arguable",
    }
    conclusion |= {"claims": good, "contrary": [], "facts": facts, "would_change": "proof of the threat"}
    return {
        "answer": f"Olga says she signed under a threat. If proven, it may not bind her ({', '.join(good)}).",
        "conclusions": [conclusion],
        "gaps": [
            {
                "issue": "I1",
                "missing": "proof of the threat",
                "matters": "the whole conclusion",
                "tests": facts,
                "could": "reverse",
            }
        ],
        "next_enquiries": [],
        "not_authorised": [],
        "challenge_answers": [{"challenge": h, "result": "upheld", "why": "it is answered"} for h in held],
    }


def challenge(request: dict[str, Any]) -> dict[str, Any]:
    one = {
        "target": "K1",
        "opposing_reading": "the threat was ordinary pressure",
        "why": "no proof is quoted",
    }
    return {"challenges": [{**one, "strength": "strong", "query": "ordinary commercial pressure settlement"}]}


def widen(request: dict[str, Any]) -> dict[str, Any]:
    return {"enquiries": []}


def model(**changes: Any) -> ScriptedModel:
    parts = {"plan": plan, "read": read, "claims": claims, "verify": verdicts, "conclude": conclude}
    parts |= {"challenge": challenge, "widen": widen, **changes}
    return ScriptedModel(**{f"inquiry_{name}": part for name, part in parts.items()})


def open_matter(folder, library, scripted, strategy="iterative", plea=PLEA):
    living = matter(folder, scripted, [document("olga-plea", "v1", plea, kind="petition")])
    living.close()
    living.options.library = library
    living.options.extra_tools = {**SPECS, **citations.SPECS}
    living.options.investigation = strategy
    return type(living).reopen(folder, living.options)


def ask(living, number: int = 1, **leads: Any) -> dict[str, Any]:
    request = Request(
        request_id=f"q{number}", actor_id="tomasz", text=QUESTION, kind=INVESTIGATION, attachments=leads
    )
    living.deliver(request)
    return living.serve(living.pending())


@pytest.mark.parametrize("strategy", ["one_shot", "iterative", "adversarial"])
def test_every_strategy_publishes_verified_findings(tmp_path, library, strategy):
    scripted = model()
    living = open_matter(tmp_path / "run", library, scripted, strategy)
    try:
        result = ask(living)
    finally:
        living.close()
    found = result["investigation"]
    assert result["outcome"] == "success", result
    assert [f["status"] for f in found["findings"]] == ["supported", "supported"]
    assert {f["sources"][0]["quote"] for f in found["findings"]} == {RECEIPT, FREE}
    for finding in found["findings"]:
        source = finding["sources"][0]
        text = TEXTS[source["document_id"]][2]
        assert text[source["start"] : source["end"]] == source["quote"]
    assert found["conclusions"][0]["facts"] == ["F1"]
    assert found["facts"][0]["standing"].endswith("not proven") and found["facts"][0]["proven"] is False
    assert all(e["why"] for e in found["enquiries"])
    assert found["stops"][0]["reason"] == ("one_shot" if strategy == "one_shot" else "covered")
    assert bool(found["challenges"]) == (strategy == "adversarial")


def test_the_challenger_sees_claims_and_quotes_but_not_how_they_came_up(tmp_path, library):
    scripted = model()
    living = open_matter(tmp_path / "run", library, scripted, "adversarial")
    try:
        ask(living)
    finally:
        living.close()
    seen = scripted.prompts("inquiry_challenge")[0]
    assert RECEIPT in seen and "Aster Mill the Court held" in seen
    assert "Enquiries made" not in seen and "receipt signed under threat supplies" not in seen


@pytest.mark.parametrize(
    "quote", [RECEIPT.replace("does not end", "does not finish"), RECEIPT.replace("threat ", ""), "A receipt"]
)
def test_a_near_quote_is_refused(tmp_path, library, quote):
    def wrong(request):
        reply = read(request)
        for piece in reply["evidence"]:
            piece["quote"] = quote
        return reply

    living = open_matter(tmp_path / "run", library, model(read=wrong), "one_shot")
    try:
        result = ask(living)
        refused = living.store.all("SELECT output FROM trace WHERE kind = 'inquiry' AND name = 'evidence'")
    finally:
        living.close()
    assert result["outcome"] == "abstained" and not result["investigation"]["evidence"]
    assert "not in the passage" in refused[0]["output"]


def test_rejected_and_narrowed_claims(tmp_path, library):
    narrow = "In Cedar Barn the Court held that a free receipt with full knowledge ends the claim."

    def judge(request):
        reply = verdicts(request)
        for verdict in reply["verdicts"]:
            if narrow in request["user"]:
                continue
            verdict |= (
                {"verdict": "unsupported"}
                if verdict["claim"] == "C1"
                else {"verdict": "partly", "narrower": narrow}
            )
        return reply

    living = open_matter(tmp_path / "run", library, model(verify=judge), "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    found = result["investigation"]
    assert [f["statement"] for f in found["findings"]] == [narrow]
    assert [(f["claim"], f["status"], f["reason"]) for f in found["rejected"]] == [("C1", "rejected", "read")]


def test_an_unverified_claim_cannot_carry_a_conclusion_or_a_sentence(tmp_path, library):
    def judge(request):
        reply = verdicts(request)
        reply["verdicts"][0]["verdict"] = "unsupported"
        return reply

    def bold(request):
        reply = conclude(request)
        reply["conclusions"][0]["claims"] = ["C1", "C2"]
        reply["answer"] = "The threat ends it (C1). A free receipt binds (C2). See Zebra Ltd v. Yak Ltd."
        return reply

    scripted = model(verify=judge, conclude=bold)
    living = open_matter(tmp_path / "run", library, scripted, "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    assert len(scripted.prompts("inquiry_conclude")) == 2  # it was told once what is wrong
    assert result["investigation"]["conclusions"][0]["claims"] == ["C2"]
    assert result["answer"] == "A free receipt binds (C2)."
    assert len(result["withheld"]) == 2


def test_a_claim_that_names_the_wrong_case_is_refused(tmp_path, library):
    def swapped(request):
        reply = claims(request)
        reply["claims"][0]["evidence"], reply["claims"][1]["evidence"] = ["E2"], ["E1"]
        return reply

    living = open_matter(tmp_path / "run", library, model(claims=swapped), "one_shot")
    try:
        result = ask(living)
        (row,) = living.store.all("SELECT output FROM trace WHERE kind = 'inquiry' AND name = 'claims'")
    finally:
        living.close()
    assert result["outcome"] == "abstained" and row["output"].count("names another case") == 2


def test_a_factual_issue_does_not_keep_the_search_going(tmp_path, library):
    def two(request):
        reply = plan(request)
        about = {"id": "I2", "kind": "factual", "question": "Was there a threat?", "side_for": "yes"}
        about["needed"] = "the letter that Olga says she got"
        reply["issues"].append({**about, "side_against": "no"})
        return reply

    def both(request):
        reply = conclude(request)
        blank = {**reply["conclusions"][0], "issue": "I2", "claims": [], "strength": "open"}
        reply["conclusions"].append(blank)
        return reply

    living = open_matter(tmp_path / "run", library, model(plan=two, conclude=both))
    try:
        result = ask(living)
    finally:
        living.close()
    (stop,) = result["investigation"]["stops"]
    assert stop["reason"] == "covered" and stop["uncovered"] == {"I1": []}


def test_a_citation_outside_the_library_is_named_as_unavailable(tmp_path, library):
    more = step(
        "Quarrel Works v. Yarrow Traders",
        action="follow_citation",
        citation="(1990) 2 SCC 44",
        document_id="j-mill",
    )

    def reading(request):
        return read(request, [more])

    def drafts(request):
        reply = claims(request)
        for claim in reply["claims"]:
            if claim["side"] == "against":
                claim["statement"] = (
                    "Quarrel Works v. Yarrow Traders held that a free receipt ends the claim."
                )
        return reply

    living = open_matter(tmp_path / "run", library, model(read=reading, claims=drafts))
    try:
        result = ask(living)
    finally:
        living.close()
    (absent,) = result["investigation"]["unavailable_authorities"]
    assert absent["name"].startswith("Quarrel") and "We follow Quarrel Works" in absent["said"]
    # What it held may be told from the judgment that cites it, and from no other one.
    assert all("Quarrel" not in f["statement"] for f in result["investigation"]["findings"])


def test_a_changed_client_record_reopens_the_conclusion(tmp_path, library):
    changed = "Olga states that she signed the receipt after her own accountant had checked it."

    def revisit(request):
        fact = {
            "statement": "Olga says her accountant checked it",
            "source_id": "olga-plea",
            "quote": changed,
        }
        effect = {"conclusion": "K1", "effect": "substance", "why": "the threat is no longer asserted"}
        return {"effects": [effect], "facts": [fact], "enquiries": []}

    scripted = model(revisit=revisit)
    living = open_matter(tmp_path / "run", library, scripted)
    try:
        first = ask(living)
        from vaidh.core.graph import NewDocument

        old = living.store.one("SELECT * FROM documents")
        living._add_document(
            NewDocument(
                doc_id="olga-plea",
                text=changed,
                kind="petition",
                org=old["org"],
                matter=old["matter"],
                visibility=old["visibility"],
                label="v2",
            )
        )
        status = living.store.one("SELECT status FROM research WHERE item = 'K1' AND valid_to_seq IS NULL")[
            "status"
        ]
        again = ask(living, 2, inquiry=1)
    finally:
        living.close()
    assert first["investigation"]["conclusions"][0]["status"] == "active" and status == "stale"
    (conclusion,) = again["investigation"]["conclusions"]
    assert conclusion["status"] == "active" and conclusion["effect"]["effect"] == "substance"
    assert conclusion["facts"] == ["F2"]
    assert again["investigation"]["stops"][-1]["reason"] == "nothing_to_look_up"
    assert len(scripted.prompts("inquiry_plan")) == 1  # nothing is done twice


def test_the_api_shows_an_investigation_only_to_those_who_may_read_it(tmp_path, library):
    from fastapi.testclient import TestClient

    from vaidh.api import create_app

    living = open_matter(tmp_path / "runs" / "one", library, model(), "adversarial")
    try:
        ask(living)
    finally:
        living.close()
    client = TestClient(create_app(runs=tmp_path / "runs"), base_url="http://localhost")
    where = "/api/runs/one/investigations"

    def get(path: str, actor: str) -> Any:
        return client.get(path, headers={"X-Actor-Id": actor})

    (line,) = get(where, "tomasz").json()
    assert (line["issues"], line["findings"], line["reopened"]) == (1, 2, 0)
    found = get(f"{where}/1", "tomasz").json()
    assert found["findings"][0]["sources"][0]["quote"] == RECEIPT and found["issues"][0]["side_against"]
    assert get(where, "pavel").json() == [] and get(f"{where}/1", "pavel").status_code == 404
    assert get(where, "olga").json() == [], "work of the team is not shown to the client"


def test_an_unavailable_library_ends_in_an_honest_answer(tmp_path, library):
    living = open_matter(tmp_path / "run", library, model())
    living.gateway.faults.fail_tool("search_library", "the source is down", always=True)
    try:
        result = ask(living)
    finally:
        living.close()
    assert result["outcome"] == "abstained" and not result["investigation"]["findings"]
    assert result["answer"].startswith("No finding could be verified")
    assert {e["status"] for e in result["investigation"]["enquiries"]} == {"failed"}


# --- the decision rule -----------------------------------------------------------------------------------
YES, NO, SILENT = verify.Nli("supports", 0.9), verify.Nli("contradicts", 0.0, 0.9), verify.Nli("none")


@pytest.mark.parametrize(
    ("llm", "reading", "last", "silence", "expected"),
    [
        ("supported", YES, False, True, "supported"),
        ("supported", NO, False, False, "look_again"),
        ("supported", NO, True, False, "uncertain"),
        ("supported", SILENT, False, False, "supported"),
        ("supported", SILENT, False, True, "look_again"),
        ("unsupported", YES, True, False, "uncertain"),
        ("unsupported", NO, False, False, "rejected"),
        ("partly", YES, False, False, "narrow"),
        ("partly", YES, True, False, "rejected"),
        ("uncertain", YES, True, False, "uncertain"),
        ("supported", verify.Nli("not_run"), False, True, "supported"),
    ],
)
def test_decision(llm, reading, last, silence, expected):
    assert verify.decide(llm, reading, last, silence) == expected


# --- citations --------------------------------------------------------------------------------------------
def test_resolving_names_and_citations(library):
    assert (
        citations.resolve(library, "Aster Mills v. Bracken Stores")["matches"][0]["document_id"] == "j-mill"
    )
    assert (
        citations.resolve(library, "Aster Mill vs Bracken Stores", year="1960")["status"] == citations.ABSENT
    )
    assert citations.resolve(library, "Aster Mill vs Dill Farms")["status"] != "resolved"
    assert citations.resolve(library, "Quarrel Works v. Yarrow Traders")["status"] == citations.ABSENT
    same = citations.reporter_key("(2001) 3 SCC 5"), citations.reporter_key("2001 (3) S.C.C. 5")
    assert same[0] == same[1] != citations.reporter_key("(2001) 3 SCC 6")


# --- faults that the first live development question showed ------------------------------------------------
def test_a_rejected_claim_does_not_come_back_in_a_shorter_form(tmp_path, library):
    """The challenger's round drafted a rejected claim again, and the second verdict accepted it."""
    asked = []

    def drafts(request):
        asked.append(request)
        reply = claims(request)
        if len(asked) > 1:
            for claim in reply["claims"]:
                claim["statement"] = claim["statement"].replace(" the Court held that", " the Court held:")
        return reply

    def judge(request):
        reply = verdicts(request)
        for verdict in reply["verdicts"]:
            verdict["verdict"] = "unsupported" if verdict["claim"] == "C1" else "supported"
        return reply

    def look(request):
        if "ordinary commercial" not in request["user"]:
            return read(request)
        return {"evidence": [], "enquiries": []}

    scripted = model(claims=drafts, verify=judge, read=look)
    living = open_matter(tmp_path / "run", library, scripted, "adversarial")
    try:
        ask(living)
        ctx = living.gateway.context()
        from vaidh.supervisor import inquiry

        again = {"issue": "I1", "side": "for", "role": "court_reasoning", "evidence": ["E1"]}
        again["statement"] = "In Aster Mill the Court held: a receipt signed under a threat does not end it."
        reply = inquiry.receive(ctx, {"act": "claims", "inquiry": 1, "claims": [again]})
    finally:
        living.close()
    assert reply["to_check"] == [] and "checked as C1, rejected" in reply["refused"][0]["reason"]


def test_both_sides_are_looked_for_even_if_the_plan_forgets_one(tmp_path, library):
    def lazy(request):
        reply = plan(request)
        reply["enquiries"] = [step("receipt signed under threat supplies", side="for")]
        return reply

    living = open_matter(tmp_path / "run", library, model(plan=lazy), "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    sides = [(e["side"], e["round"]) for e in result["investigation"]["enquiries"]]
    assert sides == [("for", 1), ("against", 1)]


def test_one_judgment_or_a_contrary_claim_is_not_settled(tmp_path, library):
    def bold(request):
        reply = conclude(request)
        reply["conclusions"][0] |= {"strength": "settled_in_supplied_texts", "claims": ["C1"]}
        return reply

    scripted = model(conclude=bold)
    living = open_matter(tmp_path / "run", library, scripted, "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    assert "is called settled" in scripted.prompts("inquiry_conclude")[1]
    assert result["investigation"]["conclusions"][0]["strength"] == "arguable"


def test_cases_cited_next_to_a_quote_are_followed_without_being_asked_for(tmp_path, library):
    text = TEXTS["j-mill"][2]
    at = text.index("(1990) 2 SCC 44")
    cited: dict[str, Any] = {"text": "(1990) 2 SCC 44", "case_name": "Quarrel Works v. Yarrow Traders"}
    cited["spans"] = [{"start": at, "end": at + 15}]
    record = {"document_id": "j-mill", "source_version": "clean_v1", "data": [cited]}
    rows(library.data / "annotations/citations.jsonl", [record])
    about: dict[str, Any] = {
        "unit_id": "citations",
        "description": "cited cases",
        "source_file": "annotations/citations.jsonl",
    }
    about["required_result_context"] = ["unit_id", "document_id", "source_version"]
    found = {}
    for strategy in ("one_shot", "iterative"):
        living = open_matter(tmp_path / strategy, library, model(), strategy)
        living.options.extra_tools |= unit_tools([about])
        living = type(living).reopen(tmp_path / strategy, living.options)
        try:
            found[strategy] = ask(living)["investigation"]["unavailable_authorities"]
        finally:
            living.close()
    assert found["one_shot"] == []
    assert [a["name"] for a in found["iterative"]] == ["Quarrel Works v. Yarrow Traders"]


def test_an_issue_named_by_its_question_is_understood(tmp_path, library):
    """A live run lost all its evidence because the model wrote the question instead of the number."""

    def by_question(request):
        reply = read(request)
        for piece in reply["evidence"]:
            piece["issue"] = "When does a receipt end a claim?"
        return reply

    living = open_matter(tmp_path / "run", library, model(read=by_question), "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    assert {e["issue"] for e in result["investigation"]["evidence"]} == {"I1"}
    assert result["outcome"] == "success"
