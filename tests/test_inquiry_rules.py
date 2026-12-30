"""Rules added after the first scored investigations: offered passages, the real speaker of a quote, sides
that count as covered, repeated claims, and questions that no judgment can answer."""

from __future__ import annotations

import re
from typing import Any

import pytest
import test_inquiry as base
from test_inquiry import QUESTION, TEXTS, ask, model, open_matter, step

from vaidh.research import verify
from vaidh.research.quotation import quotation, reported
from vaidh.storyformat import Request
from vaidh.supervisor.engine import Options
from vaidh.supervisor.living import INVESTIGATION

library = base.library


def place(quote: str, case: str = "j-mill") -> dict[str, Any]:
    at = TEXTS[case][2].index(quote)
    return {"document_id": case, "source_version": "clean_v1", "start": at, "end": at + len(quote)}


def check(verdict: str, quote: str) -> Any:
    shape = {"proposition": "every receipt ends the claim", "about": "The case is about a mill"}
    shape |= {"speaker": "party", "original_source": "counsel for the mill", "why": "It is an argument"}
    return lambda request: {**shape, "verdict": verdict, "quote": quote}


# --- 1. a passage that comes as support ------------------------------
@pytest.mark.parametrize("strategy", ["one_shot", "iterative", "adversarial"])
def test_an_offered_passage_is_always_checked_and_reported(tmp_path, library, strategy):
    scripted = model(offered=check("does_not_support", base.COUNSEL))
    living = open_matter(tmp_path / "run", library, scripted, strategy)
    try:
        result = ask(living, offered_passage=place(base.COUNSEL))
    finally:
        living.close()
    assert (
        "The passage offered as support (Aster Mill vs Bracken Stores, 2001-05-04) does not support the "
        in (result["answer"])
    )
    assert "The words are those of counsel for the mill." in result["answer"]
    assert result["investigation"]["offered"][0]["quote"] == base.COUNSEL
    assert len(scripted.prompts("inquiry_offered")) == 1


def test_support_without_the_words_that_show_it_is_not_reported_as_support(tmp_path, library):
    scripted = model(offered=check("supports", "every receipt always ends every claim of the signer"))
    living = open_matter(tmp_path / "run", library, scripted, "one_shot")
    try:
        result = ask(living, offered_passage=place(base.COUNSEL))
    finally:
        living.close()
    assert result["investigation"]["offered"][0]["status"] == "not_shown"
    assert "was not shown to support the proposition" in result["answer"]


INVENTED = "a receipt is final in every court of the land"


def test_words_quoted_in_the_request_are_checked_or_named_as_not_found(tmp_path, library):
    scripted = model(offered=check("does_not_support", base.COUNSEL))
    living = open_matter(tmp_path / "run", library, scripted, "one_shot")
    more = f'A draft relies on "{base.COUNSEL}" and on "{INVENTED}".'
    try:
        living.deliver(
            Request(request_id="q1", actor_id="tomasz", text=f"{QUESTION} {more}", kind=INVESTIGATION)
        )
        result = living.serve(living.pending())
    finally:
        living.close()
    assert "(Aster Mill vs Bracken Stores, 2001-05-04) does not support the proposition" in result["answer"]
    assert '"a receipt is final in every court of ..."' in result["answer"]
    assert "were not found in the library" in result["answer"]


# --- 2. whose words a quote is ------------------------------
NESTED = (
    'The appeal is old. In Fern Bank v. Gale Mills, (1980) 1 SCC 9, this Court observed: "12. A guarantor '
    'who signs in haste is bound all the same. 13. The "Haste Rule" is no defence in such a case." We agree '
    "with that view. A guarantor who was misled is not bound by the paper."
)


def test_a_quotation_is_seen_and_ends_where_it_ends():
    inside = NESTED.index("is no defence")
    found = quotation(NESTED, inside, inside + 20)
    assert found and found["firm"] and "Fern Bank v. Gale Mills" in found["case_named"]
    after = NESTED.index("A guarantor who was misled")
    assert quotation(NESTED, after, after + 40) is None


REPORT = (
    "\n\n12. The appeal is old. In Fern Bank v. Gale Mills (1980) 1 SCC 9 this Court held that haste is no "
    "defence. A guarantor who signs in haste is bound. In our view the present case differs. A guarantor who "
    "was misled is not bound.\n\n13. Costs follow the event."
)


@pytest.mark.parametrize(
    ("words", "source"),
    [
        ("A guarantor who signs in haste", "Fern Bank v. Gale Mills"),
        ("A guarantor who was misled", None),  # the court has turned to its own view
        ("Costs follow the event", None),  # another paragraph
    ],
)
def test_a_ruling_that_is_reported_without_quotation_marks(words, source):
    found = reported(REPORT, REPORT.index(words))
    assert (found or {}).get("case_named", "").endswith(source or "")
    assert bool(found) == bool(source)


def test_a_reported_ruling_is_read_twice_before_it_counts_as_this_courts_own(tmp_path, monkeypatch, library):
    """The paragraph only raises a doubt. A second reading with that doubt named can still settle it."""
    from vaidh.supervisor import inquiry

    told = {"case_named": "Quarrel Works v. Yarrow Traders", "said_as": "In Quarrel Works it was held"}
    monkeypatch.setattr(inquiry, "reported", lambda text, start: told if start < 200 else None)
    scripted = model()
    living = open_matter(tmp_path / "run", library, scripted, "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    seen = scripted.prompts("inquiry_verify")
    assert len(seen) == 2 and "reports an earlier ruling just before them" in seen[1]
    assert len(result["investigation"]["findings"]) == 2


@pytest.mark.parametrize(
    ("statement", "speaker", "source", "wrong"),
    [
        (
            "In A v B the Court held that haste is no defence.",
            "earlier_judgment",
            "Fern Bank v. Gale Mills",
            True,
        ),
        (
            "In A v B the Court repeats Fern Bank v. Gale Mills on haste.",
            "earlier_judgment",
            "Fern Bank",
            False,
        ),
        ("In A v B the Court held that haste is no defence.", "earlier_judgment", "", True),
        ("In A v B the Court quoted an earlier judgment on haste.", "earlier_judgment", "", False),
        ("In A v B the Court held that every receipt is final.", "party", "counsel", True),
        ("Counsel for A argued that every receipt is final.", "party", "counsel", False),
        ("In A v B the Court held that the plea fails.", "court_below", "the High Court", True),
        ("The High Court had held in A v B that the plea fails.", "court_below", "the High Court", False),
        ("In A v B the Court held that notice is needed.", "statute_or_document", "Section 5", True),
        ("Section 5, quoted in A v B, requires notice.", "statute_or_document", "Section 5", False),
        ("In A v B the Court held that haste is no defence.", "this_court", "", False),
        ("In A v B the Court held that haste is no defence.", "unclear", "", True),
    ],
)
def test_the_voice_of_a_claim(statement, speaker, source, wrong):
    assert bool(verify.speaker_problem(statement, speaker, source)) is wrong


def spoken(speaker: str, source: str = "", narrower: str = ""):
    """A verifier that finds the words of the mill's judgment to be somebody else's."""

    def judge(request):
        reply = base.verdicts(request)
        for verdict in reply["verdicts"]:
            if verdict["claim"] == "C1":
                verdict |= {"speaker": speaker, "original_source": source, "narrower": narrower}
        return reply

    return judge


def test_words_of_an_earlier_judgment_are_relabelled_with_its_name(tmp_path, library):
    scripted = model(verify=spoken("earlier_judgment", "Quarrel Works v. Yarrow Traders"))
    living = open_matter(tmp_path / "run", library, scripted, "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    first = next(f for f in result["investigation"]["findings"] if f["claim"] == "C1")
    assert first["statement"].startswith(
        "In Aster Mill, the Court repeats Quarrel Works v. Yarrow Traders, which"
    )
    assert (first["speaker"], first["role"]) == ("earlier_judgment", "other_court_view")
    assert first["original_source"] == "Quarrel Works v. Yarrow Traders"
    assert len(scripted.prompts("inquiry_verify")) == 2  # the new wording was read again


@pytest.mark.parametrize("speaker", ["party", "statute_or_document", "unclear"])
def test_a_claim_with_the_wrong_speaker_is_not_accepted(tmp_path, library, speaker):
    scripted = model(verify=spoken(speaker, "counsel for the mill"))
    living = open_matter(tmp_path / "run", library, scripted, "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    found = result["investigation"]
    assert [f["claim"] for f in found["findings"]] == ["C2"]
    assert [f["claim"] for f in found["rejected"]] == ["C1"]
    assert "Whose words are these?" in scripted.prompts("inquiry_verify")[1]


def test_a_source_that_the_judgment_does_not_name_is_not_recorded(tmp_path, library):
    scripted = model(verify=spoken("earlier_judgment", "Imaginary Ltd v. Invented Corp"))
    living = open_matter(tmp_path / "run", library, scripted, "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    assert "Imaginary" not in str(result["investigation"])
    assert [f["claim"] for f in result["investigation"]["findings"]] == ["C2"]


# --- 3. when a side is covered ------------------------------
def rejecting(request):
    reply = base.verdicts(request)
    for verdict in reply["verdicts"]:
        verdict["verdict"] = "unsupported" if verdict["claim"] == "C1" else "supported"
    return reply


def test_evidence_without_an_accepted_claim_does_not_cover_a_side(tmp_path, library):
    """A run stopped as covered although the only claim of one side had been rejected."""
    tried = []

    def widen(request):
        tried.append(request["user"])
        return {"enquiries": [step(f"another way number {len(tried)}")]}

    living = open_matter(tmp_path / "run", library, model(verify=rejecting, widen=widen))
    try:
        result = ask(living)
    finally:
        living.close()
    (stop,) = result["investigation"]["stops"]
    assert stop["reason"] == "budget_reserve" and stop["uncovered"] == {"I1": ["for"]}
    assert len(tried) >= 3 and '"I1": ["for"]' in tried[0]
    assert result["outcome"] == "success" and result["investigation"]["conclusions"]  # the reserve was kept


ACQUITTANCE = "An acquittance got by menace leaves every demand of the grantor alive."


@pytest.fixture
def third_case(monkeypatch):
    case = ("Elder Ferry vs Hazel Dock", "1999-03-02", f"Notes only. {ACQUITTANCE} Costs follow.")
    monkeypatch.setitem(TEXTS, "j-ferry", case)


def test_the_search_ends_when_the_missing_side_gets_its_claim(tmp_path, third_case, library):
    def widen(request):
        return {"enquiries": [step("acquittance menace demand grantor")]}

    def read(request):
        reply = base.read(request)
        if "j-ferry" in (at := base.shown(request)):
            piece = {"passage": at["j-ferry"], "quote": ACQUITTANCE, "issue": "I1", "side": "for"}
            reply["evidence"].append({**piece, "role": "court_reasoning", "shows": ACQUITTANCE})
        return reply

    held = "In Elder Ferry the Court held that an acquittance got by menace leaves the demand alive."

    def claims(request):
        if "Elder Ferry" not in request["user"]:
            return base.claims(request)
        item = re.findall(r'"id": "(E\d+)"[^\n]*?"title": "Elder', request["user"])[0]
        about = {"issue": "I1", "side": "for", "role": "court_reasoning", "evidence": [item]}
        return {"claims": [{**about, "statement": held}]}

    scripted = model(verify=rejecting, widen=widen, read=read, claims=claims)
    living = open_matter(tmp_path / "run", library, scripted)
    try:
        result = ask(living)
    finally:
        living.close()
    (stop,) = result["investigation"]["stops"]
    assert stop["reason"] == "covered" and stop["uncovered"] == {"I1": []}
    assert held in [f["statement"] for f in result["investigation"]["findings"]]
    assert len(scripted.prompts("inquiry_widen")) == 1


def test_evidence_that_the_first_draft_passed_over_is_put_forward_again(tmp_path, library):
    asked = []

    def claims(request):
        asked.append(request["user"])
        reply = base.claims(request)
        if len(asked) == 1:
            reply["claims"] = [c for c in reply["claims"] if c["side"] == "against"]
        return reply

    living = open_matter(tmp_path / "run", library, model(claims=claims))
    try:
        result = ask(living)
    finally:
        living.close()
    (stop,) = result["investigation"]["stops"]
    assert stop["reason"] == "covered" and len(asked) == 2
    assert '{"I1": ["for"]}' in asked[1]


# --- 4. repeated claims ------------------------------
def test_a_claim_that_makes_an_earlier_point_is_merged(tmp_path, library):
    from vaidh.supervisor import inquiry

    living = open_matter(tmp_path / "run", library, model(), "one_shot")
    try:
        ask(living)
        ctx = living.gateway.context()
        again = {"issue": "I1", "side": "for", "role": "court_reasoning", "evidence": ["E1"]}
        again["statement"] = (
            "In Aster Mill the Court ruled that signing a receipt under threat leaves the claim alive."
        )
        reply = inquiry.receive(ctx, {"act": "claims", "inquiry": 1, "claims": [again]})
        other = {**again, "side": "against"}
        kept = inquiry.receive(ctx, {"act": "claims", "inquiry": 1, "claims": [other]})
    finally:
        living.close()
    assert reply["to_check"] == [] and reply["merged"] == [{"statement": again["statement"], "into": "C1"}]
    assert len(kept["to_check"]) == 1, "a claim for the other side is another point"
    first = next(f for f in reply["findings"] if f["claim"] == "C1")
    assert first["status"] == "supported" and first["merged"] == [again["statement"]]


# --- 5. disputed facts of the client ------------------------------
def test_a_disputed_client_fact_is_missing_evidence_and_not_a_search(tmp_path, library):
    def plan(request):
        reply = base.plan(request)
        about = {"id": "I2", "kind": "factual", "question": "Was there a threat?", "side_for": "yes"}
        about |= {"side_against": "no", "needed": "the letter that Olga says she got"}
        reply["issues"].append(about)
        reply["enquiries"].append(step("threat to stop supplies to Olga", issue="I2"))
        return reply

    def conclude(request):
        reply = base.conclude(request)
        blank = {**reply["conclusions"][0], "issue": "I2", "claims": [], "strength": "open"}
        reply["conclusions"].append(blank)
        return reply

    scripted = model(plan=plan, conclude=conclude)
    living = open_matter(tmp_path / "run", library, scripted)
    try:
        result = ask(living)
    finally:
        living.close()
    found = result["investigation"]
    assert {e["issue"] for e in found["enquiries"]} == {"I1"}
    gap = next(g for g in found["gaps"] if g["issue"] == "I2")
    assert gap["missing"] == "the letter that Olga says she got"
    assert "the letter that Olga says she got" in scripted.prompts("inquiry_conclude")[0]


# --- 7. the default ------------------------------
def test_iterative_is_the_default():
    assert Options.__dataclass_fields__["investigation"].default == "iterative"


@pytest.fixture
def both_repeat(monkeypatch):
    title, day, text = TEXTS["j-barn"]
    monkeypatch.setitem(
        TEXTS, "j-barn", (title, day, f"In Quarrel Works v. Yarrow Traders it was said: {text}")
    )


def test_one_authority_repeated_by_two_judgments_does_not_settle_a_point(tmp_path, both_repeat, library):
    source = "Quarrel Works v. Yarrow Traders"

    def judge(request):
        reply = base.verdicts(request)
        for verdict in reply["verdicts"]:
            verdict |= {"speaker": "earlier_judgment", "original_source": source}
        return reply

    def drafts(request):
        reply = base.claims(request)
        for claim in reply["claims"]:
            claim["statement"] = claim["statement"].replace("Court held", "Court repeats Quarrel Works")
        return reply

    def bold(request):
        reply = base.conclude(request)
        reply["conclusions"][0]["strength"] = "settled_in_supplied_texts"
        return reply

    scripted = model(verify=judge, claims=drafts, conclude=bold)
    living = open_matter(tmp_path / "run", library, scripted, "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    (conclusion,) = result["investigation"]["conclusions"]
    assert len(conclusion["claims"]) == 2 and conclusion["strength"] == "arguable"


def test_a_conclusion_that_rests_on_both_sides_is_not_settled(tmp_path, library):
    """A live run called a point settled on one claim for it and one against it."""

    def bold(request):
        reply = base.conclude(request)
        reply["conclusions"][0]["strength"] = "settled_in_supplied_texts"
        return reply

    living = open_matter(tmp_path / "run", library, model(conclude=bold), "one_shot")
    try:
        result = ask(living)
    finally:
        living.close()
    (conclusion,) = result["investigation"]["conclusions"]
    assert conclusion["claims"] == ["C1", "C2"] and conclusion["strength"] == "arguable"


# --- post-review: claims that say more than their quote, and what a challenge changes --------------------
@pytest.mark.parametrize(
    ("statement", "quote", "doubt"),
    [
        ("In A v B the Court held that a forced release is void.",
         "If the signer alleges a threat and is able to establish it, the release is void.", "leaves out"),
        ("In A v B the Court held that a release is void if a threat is proved.",
         "If the signer alleges a threat and is able to establish it, the release is void.", ""),
        ("In A v B the Court held that a late reply can never help the tenant.",
         "A late reply is by itself no ground for dismissal.", "'never'"),
        ("In A v B the Court held that a late reply is no ground by itself.",
         "A late reply is by itself no ground for dismissal, even if it was avoidable.", ""),
    ],
)  # fmt: skip
def test_a_claim_that_may_say_more_than_its_quote_raises_a_doubt(statement, quote, doubt):
    found = verify.overreach(statement, quote, quote)
    assert (doubt in found) if doubt else not found


def test_the_doubt_only_asks_for_a_second_reading_which_decides(tmp_path, library):
    def bold(request):
        reply = base.claims(request)
        for draft in reply["claims"]:
            draft["statement"] = draft["statement"].replace("does not end", "can never end")
        return reply

    for second, status in (("supported", "supported"), ("unsupported", "rejected")):

        def read_twice(request, second=second):
            seen = "does not use this word" in request["user"]
            return base.verdicts(request, second if seen else "supported")

        scripted = model(claims=bold, verify=read_twice)
        living = open_matter(tmp_path / second, library, scripted, "one_shot")
        try:
            ask(living)
            rows = living.store.all(
                "SELECT status FROM research WHERE type = 'finding' AND valid_to_seq IS NULL "
                "AND body LIKE '%can never end%'"
            )
        finally:
            living.close()
        assert [r["status"] for r in rows] == [status]
        assert "'never'" in scripted.prompts("inquiry_verify")[1], "the second reading is told the doubt"


def test_a_verified_claim_against_the_conclusion_reopens_it_even_if_the_model_says_upheld(tmp_path, library):
    """The case of our final run: the challenger led to a verified claim that points the other way,
    the conclusion did not name it, and the challenge was called upheld."""

    def one_side_first(request):
        reply = base.claims(request)
        if "ordinary pressure" not in request["user"]:
            reply["claims"] = [c for c in reply["claims"] if c["side"] == "for"]
        return reply

    def stubborn(request):
        reply = base.conclude(request)
        reply["conclusions"][0]["claims"] = ["C1"]
        return reply

    def pointed(request):
        reply = base.challenge(request)
        reply["challenges"][0]["query"] = "a signer cannot reopen a receipt with full knowledge"
        return reply

    scripted = model(claims=one_side_first, conclude=stubborn, read=read_in_two_steps, challenge=pointed)
    living = open_matter(tmp_path / "run", library, scripted, "adversarial")
    try:
        result = ask(living)
        challenge = living.store.one(
            "SELECT * FROM research WHERE type = 'challenge' AND valid_to_seq IS NULL"
        )
    finally:
        living.close()
    (conclusion,) = result["investigation"]["conclusions"]
    told = scripted.prompts("inquiry_conclude")
    assert any("does not mention C2, verified and pointing the other way" in t for t in told), (
        "sent back once"
    )
    assert conclusion["contrary"] == ["C2"], "and then added by code"
    assert challenge["status"] == "reopened" and '"said":"upheld"' in challenge["body"]


def test_a_challenge_that_finds_nothing_stays_upheld(tmp_path, library):
    scripted = model()
    living = open_matter(tmp_path / "run", library, scripted, "adversarial")
    try:
        ask(living)
        found = living.store.all("SELECT * FROM research WHERE type = 'challenge' AND valid_to_seq IS NULL")
    finally:
        living.close()
    assert [r["status"] for r in found] == ["upheld"]


def read_in_two_steps(request):
    """Both judgments are shown in the first round. The one for the other side is quoted only when the
    challenger's search gives it again."""
    reply = base.read(request)
    if "ordinary pressure" not in request["user"]:
        reply["evidence"] = [e for e in reply["evidence"] if e["side"] == "for"]
    return reply
