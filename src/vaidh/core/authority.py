"""Authority of a record, decided by its kind. Higher numbers win.

Unknown kinds get the lowest rank: they can inform, but never displace a ranked source.
"""

from __future__ import annotations

COURT = 4
SIGNED = 3
TRANSCRIPT = 2
CLIENT_MESSAGE = 1
UNKNOWN = 0

LABELS = {
    COURT: "court",
    SIGNED: "signed_or_filed",
    TRANSCRIPT: "transcript",
    CLIENT_MESSAGE: "message",
    UNKNOWN: "unranked",
}

_BY_KIND = {
    COURT: ("court_order", "court_notice", "order", "notice", "judgment", "hearing_notice"),
    SIGNED: (
        "affidavit",
        "agreement",
        "certificate",
        "contract",
        "filing",
        "filed_document",
        "invoice",
        "petition",
        "pleading",
        "reply",
        "signed_document",
    ),
    TRANSCRIPT: ("meeting", "meeting_transcript", "minutes", "session", "transcript"),
    CLIENT_MESSAGE: ("chat", "client_email", "client_message", "email", "letter", "message"),
}
_RANK = {kind: rank for rank, kinds in _BY_KIND.items() for kind in kinds}


def authority_of(kind: str) -> int:
    return _RANK.get(kind.strip().lower().replace(" ", "_").replace("-", "_"), UNKNOWN)
