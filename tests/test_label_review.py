"""The review form asks. It never answers, and it never loses an answer."""

from __future__ import annotations

import pytest
from conftest import needs_data

from eval import label_review


@needs_data
def test_a_new_form_holds_no_answer_and_every_line_has_its_quote():
    text = label_review.build()
    rows = [x for x in text.splitlines() if x.startswith("| ") and x.split("|")[1].strip().isdigit()]
    assert len(rows) > 100 and not label_review.filled(text)
    assert all(row.count(" | ") >= 3 and row.split(" | ")[2].strip() for row in rows)
    assert text.index("Memory questions") < text.index("Smaller sets"), "the most important part comes first"


@pytest.mark.parametrize("answer", ["| 3 | a label | a quote | yes | |", "| 3 | a label | a quote | | odd |"])
def test_a_form_with_an_answer_is_not_written_again(tmp_path, monkeypatch, answer):
    form = tmp_path / "LABEL_REVIEW.md"
    form.write_text(f"Reviewed by: \n\n{answer}\n", "utf-8")
    monkeypatch.setattr(label_review, "FORM", form)
    with pytest.raises(SystemExit, match="holds answers already"):
        label_review.main()
    assert answer in form.read_text("utf-8")
