"""What the model returns at each step of a legal investigation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Side = Literal["for", "against", "qualifies", "background"]
Role = Literal["court_reasoning", "party_submission", "other_court_view", "outcome", "facts_of_case"]


class Issue(BaseModel):
    id: str = Field(description="I1, I2, ...")
    question: str
    kind: Literal["legal", "factual"]
    side_for: str = Field(description="the position that supports the tested proposition, as one sentence")
    side_against: str = Field(description="the strongest competing position, as one sentence")


class ClientFact(BaseModel):
    statement: str = Field(description="who says or records what")
    source_id: str
    quote: str = Field(description="exact words of the client record")


class Enquiry(BaseModel):
    issue: str = Field(description="only the I number of the issue, such as I1")
    side: Literal["for", "against", "both"]
    action: Literal["search", "search_in_judgment", "follow_citation"]
    query: str = Field(description="search words in legal language; for follow_citation the case name")
    document_id: str = Field(description="search_in_judgment: the judgment ID; otherwise empty")
    citation: str = Field(description="follow_citation: the reporter citation, if one is given")
    year: str = Field(description="follow_citation: the year of the decision, if it is given")
    why: str = Field(description="what this step can show that is not known yet")


class InquiryPlan(BaseModel):
    issues: list[Issue]
    facts: list[ClientFact]
    enquiries: list[Enquiry]


class EvidenceItem(BaseModel):
    passage: str = Field(description="P number")
    quote: str = Field(description="one to three sentences, copied word for word from that passage")
    issue: str = Field(description="only the I number of the issue, such as I1")
    side: Side
    role: Role
    shows: str = Field(description="what these words show, in one sentence, no more than they say")


class Reading(BaseModel):
    evidence: list[EvidenceItem]
    enquiries: list[Enquiry]


class ClaimDraft(BaseModel):
    issue: str = Field(description="only the I number of the issue, such as I1")
    side: Side
    role: Role
    statement: str = Field(description="one sentence that names the case and says whose view it is")
    evidence: list[str] = Field(description="E numbers it rests on, one to three")


class Drafts(BaseModel):
    claims: list[ClaimDraft]


class Verdict(BaseModel):
    claim: str = Field(description="C number")
    reason: str
    verdict: Literal["supported", "partly", "unsupported", "uncertain"]
    role: Role = Field(description="whose words the quote are, judged from the surrounding text")
    narrower: str = Field(description="for partly: the claim cut down to what is fully supported; else empty")


class Verdicts(BaseModel):
    verdicts: list[Verdict]


class Challenge(BaseModel):
    target: str = Field(description="C or K number")
    opposing_reading: str
    why: str
    strength: Literal["strong", "moderate", "weak"]
    query: str = Field(description="search words that would find support for the opposing reading")


class Challenges(BaseModel):
    challenges: list[Challenge]


class Conclusion(BaseModel):
    id: str = Field(description="K number of the conclusion it replaces; empty when new")
    issue: str = Field(description="only the I number of the issue, such as I1")
    statement: str
    strength: Literal["settled_in_supplied_texts", "arguable", "open"]
    claims: list[str] = Field(description="C numbers it rests on")
    contrary: list[str] = Field(description="C numbers that point the other way or limit it")
    facts: list[str] = Field(description="F numbers of the client facts it depends on")
    would_change: str = Field(description="what new fact or passage would change it")


class Gap(BaseModel):
    issue: str = Field(description="only the I number of the issue, such as I1")
    missing: str = Field(description="the document, fact or authority that is missing")
    matters: str = Field(description="which conclusion it could change, and how")


class ChallengeAnswer(BaseModel):
    challenge: str = Field(description="H number")
    result: Literal["reopened", "upheld"]
    why: str


class Outcome(BaseModel):
    answer: str
    conclusions: list[Conclusion]
    gaps: list[Gap]
    next_enquiries: list[str]
    not_authorised: list[str] = Field(description="actions that somebody mentioned and nobody authorised")
    challenge_answers: list[ChallengeAnswer]


class Effect(BaseModel):
    conclusion: str = Field(description="K number")
    effect: Literal["substance", "wording"]
    why: str


class Revisit(BaseModel):
    effects: list[Effect]
    facts: list[ClientFact]
    enquiries: list[Enquiry]
