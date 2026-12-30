"""Decides whether a claim is supported by its passage, from two independent readings.

The local entailment model (NLI) and the language model each read the claim with its source text. This
file turns their readings into one decision. It holds no model and no database, so the same rule runs in
an investigation and on the labelled development set.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from vaidh.core.text import search_form
from vaidh.tools.citations import name_words

from .models import LocalModels, ModelProblem

LlmVerdict = Literal["supported", "partly", "unsupported", "uncertain"]
Opinion = Literal["supports", "contradicts", "none", "not_run"]
CONFIDENT = 0.5
ROLE_OF = {
    "earlier_judgment": "other_court_view",
    "court_below": "other_court_view",
    "party": "party_submission",
}
_COURT_SAYS = r"\bcourt (?:has |had |also )?(?:held|reasoned|ruled|found|concluded|observed|laid down)\b"
_EARLIER = (
    r"\bquot|\bearlier (?:judgment|decision|case|ruling)|\bprecedent|\breli(?:ed|es) on|\bsum(?:s|med) up"
    r"|\brefer|\brepeat"
)
_BELOW = (
    r"\bhigh court|\btribunal|\btrial|\bcourt below|\bappellate|\barbitrator|\bsessions|\bsingle judge"
    r"|\bdivision bench|\blabour court|\bdistrict|\bmagistrate|\bcommission|\bcourts below|\bcity civil"
)
_PARTY = (
    r"\bconten|\bargu|\bsubmi|\bassert|\bclaim|\bstat(?:e|ed|es|ing)\b|\baccording to|\bcounsel|\bplead"
    r"|\balleg|\bletter|\bwrote|\burged|\bcomplain"
)
_TEXT = (
    r"\bact\b|\bsection|\brule|\barticle|\bclause|\border|\bregulation|\bcontract|\bagreement|\bletter"
    r"|\bnotice|\bcertificate|\bcode\b|\bstatut|\bprovi|\bdeed|\bconstitution|\bcircular|\bdocument"
)

# A condition in the quoted words, and any wording in the claim that could carry one.
_IF = (
    r"(?<!even )(?<!as )\bif\b|\bunless\b|\bprovided that\b|\bsubject to\b|\bonly (?:when|where)\b"
    r"|\bso long as\b"
)
_ANY_CONDITION = (
    _IF + r"|\bwhere\b|\bwhen\b|\bwho\b|\bonce\b|\bwithout\b|\bexcept\b|\bprovided\b|\bin case\b|\bdepend"
    r"|\babsence of\b|\bestablish|\bprove[sdn]?\b|\bshow[sn]?\b"
)
_ABSOLUTE = (
    r"\b(?:never|always|every|all|any|must|cannot|only|whatever|whenever|regardless|automatically|absolutely"
    r"|necessarily|inherently|completely)\b"
)


@dataclass(frozen=True)
class Nli:
    opinion: Opinion
    entailment: float = 0.0
    contradiction: float = 0.0
    note: str = ""

    def body(self) -> dict[str, Any]:
        scores = {"entailment": round(self.entailment, 3), "contradiction": round(self.contradiction, 3)}
        return {"opinion": self.opinion, **scores, **({"note": self.note} if self.note else {})}


def nli(models: LocalModels | None, pairs: list[tuple[list[str], str]]) -> list[Nli]:
    """For each claim: its passages as premises, the claim as hypothesis. Long passages are read in
    parts. The best part counts for support; contradiction counts only if no part supports the claim."""
    if models is None:
        return [Nli("not_run", note="local models are not available") for _ in pairs]
    flat = [(premise, claim) for premises, claim in pairs for premise in premises]
    try:
        results = models.nli(flat)["results"] if flat else []
    except ModelProblem as error:
        return [Nli("not_run", note=str(error)) for _ in pairs]
    found, at = [], 0
    for premises, _ in pairs:
        parts = [part for result in results[at : at + len(premises)] for part in result]
        at += len(premises)
        yes = max((p["entailment"] for p in parts), default=0.0)
        no = max((p["contradiction"] for p in parts), default=0.0)
        opinion: Opinion = "supports" if yes >= CONFIDENT else "contradicts" if no >= CONFIDENT else "none"
        found.append(Nli(opinion, yes, no))
    return found


def speaker_problem(statement: str, speaker: str, source: str) -> str:
    """What is wrong with the voice that a claim gives to its words, or an empty string. `source` is the
    original source as the judgment names it, if it does."""
    said = search_form(statement)

    def has(pattern: str) -> bool:
        return re.search(pattern, said) is not None

    if speaker == "unclear":
        return "the text does not show whose words these are"
    if speaker == "earlier_judgment":
        if source:
            named = name_words(source) & name_words(statement)
            return "" if named else f"the words come from {source}, and the claim does not say so"
        return (
            "" if has(_EARLIER) else "the words come from an earlier judgment, and the claim does not say so"
        )
    if speaker == "party" and (has(_COURT_SAYS) or not has(_PARTY)):
        return "the words are a party's, and the claim does not present them as that party's"
    if speaker == "court_below" and not has(_BELOW):
        return "the words are those of the court or authority below, and the claim does not say so"
    if speaker == "statute_or_document" and (has(_COURT_SAYS) or not has(_TEXT)):
        return "the words are quoted from a statute or a document, and the claim does not say so"
    return ""


def overreach(statement: str, quote: str, near: str) -> str:
    """Why a claim may say more than its quote, or an empty string. Only a doubt: it is never enough to
    refuse a claim. The claim is read once more with this doubt named, and that reading decides."""
    said, words, around = search_form(statement), search_form(quote), search_form(near)
    condition = re.search(_IF, words)
    if condition and not re.search(_ANY_CONDITION, said):
        clause = words[condition.start() : condition.start() + 200]
        return f"The quoted words set a condition that the claim leaves out: {clause!r}. Does it matter here?"
    known = set(re.findall(r"\w+", around))
    added = sorted({w for w in re.findall(_ABSOLUTE, said) if w not in known})
    if added:
        return f"The claim says {', '.join(added)!r}. The text does not use this word. Does it go that far?"
    return ""


def name_the_source(statement: str, speaker: str, source: str) -> str:
    """The claim with its real speaker, where that takes no more than naming it. It is checked again."""
    form = r"(In .+?),? the (?:Supreme )?Court (?:\w+ )?(?:held|reasoned|observed|noted|ruled|stated) that "
    found = re.match(form, statement) if speaker == "earlier_judgment" and source else None
    return (
        f"{found[1]}, the Court repeats {source}, which says that {statement[found.end() :]}" if found else ""
    )


def disagree(llm: LlmVerdict, reading: Nli, silence_counts: bool) -> bool:
    """`silence_counts`: whether an NLI model that sees neither support nor contradiction disagrees with
    a language model that sees support."""
    if reading.opinion == "not_run":
        return False
    if llm == "supported":
        return reading.opinion == "contradicts" or (silence_counts and reading.opinion == "none")
    return llm == "unsupported" and reading.opinion == "supports"


def decide(llm: LlmVerdict, reading: Nli, last: bool, silence_counts: bool) -> str:
    """supported, narrow, rejected, uncertain, or `look_again` for one more reading with wider context."""
    if llm == "uncertain" or disagree(llm, reading, silence_counts):
        return "uncertain" if last else "look_again"
    if llm == "partly":
        return "rejected" if last else "narrow"
    return "supported" if llm == "supported" else "rejected"
