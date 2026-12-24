"""The court library: raw text for quoting, normalised words for searching, units that fail alone."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import DATA, needs_data

from vaidh.core.db import Store
from vaidh.core.models import digest
from vaidh.core.scope import Scope
from vaidh.core.text import find_passage, search_form
from vaidh.supervisor.faults import Faults
from vaidh.supervisor.workspace import find_evidence
from vaidh.tools.base import ToolContext, ToolError
from vaidh.tools.library import SPECS, Library, LibraryError, load_units, unit_tools

# The first text holds a real ligature character, as text taken from a PDF often does.
TEXTS = {
    "j-lamp": "The \ufb01nal lamp was o\ufb03cially returned.\n"
    "The court \ufb01nds no fault in the keeper of the lamp.",
    "j-boat": "The boat sank in the harbour. The owner had been warned about the hull twice before.",
}
NAMES = ["unit_id", "document_id", "source_version", "source_text_sha256"]


def rows(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", "utf-8", newline="\n"
    )


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "data"
    whole = [
        {"document_id": n, "text": t, "text_sha256": digest(t), "title": n, "decision_date": "2030-01-01"}
        for n, t in TEXTS.items()
    ]
    rows(folder / "documents/judgments.jsonl", whole)
    for profile in ("plain", "metadata"):
        rows(folder / f"rag/{profile}/documents.jsonl", whole)
        prefix = "" if profile == "plain" else "Generated: maritime. "
        chunks = [
            {
                "document_id": n,
                "source_version": f"rag_{profile}",
                "source_start": 0,
                "source_end": len(t),
                "embedding_text": prefix + t,
                "row_index": number,
                "chunk_number": 0,
            }
            for number, (n, t) in enumerate(TEXTS.items())
        ]
        rows(folder / f"rag/{profile}/chunks.jsonl", chunks)
    units = []
    for name in ("mood", "parties"):
        shape = {"source_version": "clean_v1", "source_text_sha256": "x"}
        rows(
            folder / f"annotations/{name}.jsonl",
            [{"document_id": n, **shape, "data": [name, n]} for n in TEXTS],
        )
        source = f"annotations/{name}.jsonl"
        units.append(
            {"unit_id": name, "description": name, "source_file": source, "required_result_context": NAMES}
        )
    (folder / "units").mkdir()
    (folder / "units/manifest.json").write_text(json.dumps({"units": units}))
    return folder


@pytest.fixture
def ctx(data, tmp_path):
    store = Store(tmp_path / "state.sqlite", "library")
    store.turn = 1
    library = Library(data, tmp_path / "index.sqlite")
    scope = Scope(actor_id="a", org="o", matter="m", matters=frozenset({"m"}), visibilities=frozenset())
    yield ToolContext(store, scope, Faults(), frozenset(), library=library)
    library.close()
    store.close()


def test_a_plain_query_finds_ligature_text_and_the_quote_is_raw(ctx):
    found = SPECS["search_library"].handler(ctx, {"query": "final officially", "k": "1"}).data["passages"][0]
    assert found["document_id"] == "j-lamp"
    assert "\ufb01nal" in found["text"] and found["text"] == TEXTS["j-lamp"][found["start"] : found["end"]]
    evidence = find_evidence(ctx, "j-lamp", "The court finds no fault")
    assert evidence and evidence.quote == "The court \ufb01nds no fault"
    text = ctx.library.text("j-lamp", evidence.version)
    assert text[evidence.start : evidence.end] == evidence.quote


def test_a_quote_counts_only_if_the_passage_was_shown(ctx):
    assert find_evidence(ctx, "j-boat", "The boat sank in the harbour") is None
    SPECS["open_passage"].handler(ctx, {"document_id": "j-boat", "start": "0", "end": "29"})
    assert find_evidence(ctx, "j-boat", "The boat sank in the harbour")
    assert find_evidence(ctx, "j-boat", "warned about the hull") is None


def test_open_passage_returns_version_and_hash_and_checks_offsets(ctx):
    found = SPECS["open_passage"].handler(ctx, {"document_id": "j-boat", "start": "4", "end": "8"}).data
    assert found["text"] == "boat" and found["source_version"] == "clean_v1"
    assert found["source_text_sha256"] == digest(TEXTS["j-boat"])
    for start, end in (("5", "5"), ("0", "9999"), ("x", "2")):
        with pytest.raises(ToolError):
            SPECS["open_passage"].handler(ctx, {"document_id": "j-boat", "start": start, "end": end})


def test_generated_words_help_to_search_but_are_never_returned(ctx):
    search = SPECS["search_library"].handler
    assert not search(ctx, {"query": "maritime"}).data["passages"]
    hits = search(ctx, {"query": "maritime", "profile": "metadata"}).data["passages"]
    assert hits and all("Generated" not in hit["text"] for hit in hits)


@pytest.mark.parametrize("damage", ["missing", "broken"])
def test_each_unit_fails_alone(ctx, data, damage):
    file = data / "annotations/mood.jsonl"
    file.unlink() if damage == "missing" else file.write_text("{not json")
    tools = unit_tools(load_units(data))
    with pytest.raises(ToolError) as error:
        tools["unit_mood"].handler(ctx, {"document_id": "j-boat"})
    assert error.value.code == "unavailable"
    result = tools["unit_parties"].handler(ctx, {"document_id": "j-boat"}).data
    assert result["data"] == ["parties", "j-boat"] and set(NAMES) <= set(result)
    assert SPECS["search_library"].handler(ctx, {"query": "boat"}).data["passages"]


def test_one_record_is_read_by_position_and_a_changed_file_is_indexed_again(ctx, data, monkeypatch):
    library = ctx.library
    library.unit("annotations/mood.jsonl", "j-lamp")
    monkeypatch.setattr(library, "_lines", lambda path: pytest.fail("the whole file was read"))
    assert library.unit("annotations/mood.jsonl", "j-boat")["data"] == ["mood", "j-boat"]
    monkeypatch.undo()
    rows(data / "annotations/mood.jsonl", [{"document_id": "j-new", "data": ["changed file"]}])
    fresh = Library(
        data, ctx.library.db.execute("PRAGMA database_list").fetchone()[2] and _index_path(library)
    )
    assert fresh.unit("annotations/mood.jsonl", "j-new") and not fresh.unit(
        "annotations/mood.jsonl", "j-boat"
    )
    fresh.close()


def _index_path(library: Library) -> Path:
    return Path(library.db.execute("PRAGMA database_list").fetchone()[2])


def test_unknown_judgment_is_an_error_not_an_empty_answer(ctx):
    with pytest.raises(LibraryError):
        ctx.library.passage("j-none", "clean_v1", 0, 1)


# --- the supplied library ---------------------------------------------------------------------------
@needs_data
def test_supplied_units_and_passages_agree_with_the_raw_text(tmp_path):
    from vaidh.session import INDEX

    units = load_units(DATA)
    assert len(units) == 8
    library = Library(DATA, INDEX)
    hits = library.search("delay in filing an appeal must be explained", k=5)
    assert len(hits) == 5
    for hit in hits:
        text = library.text(hit["document_id"], hit["source_version"])
        assert text[hit["start"] : hit["end"]] == hit["text"]
        assert digest(text) == hit["source_text_sha256"]
    for unit in units:
        assert library.unit(unit["source_file"], hits[0]["document_id"]), unit["unit_id"]
    library.close()


# --- the same passage in another edition of the text ---------------------------------------------------
LONG = "The keeper lit the lamp at dusk. " * 8 + "The ship saw it and turned away from the rocks in time."


@pytest.mark.parametrize(
    ("passage", "raw", "how"),
    [
        ("turned away from the rocks", LONG, "exact"),
        ("turned  away\nfrom the rocks", LONG, "normalised"),
        ("turnedaway from the r ocks", LONG, "spacing"),
        ("[Page 4]\n" + LONG, "Heading. " + LONG, "part"),
    ],
)
def test_a_passage_is_found_by_its_words(passage, raw, how):
    place = find_passage(passage, raw)
    assert place
    start, end, found_by = place
    assert found_by == how
    assert search_form(raw[start:end]).replace(" ", "") in search_form(passage).replace(" ", "")


@pytest.mark.parametrize("passage", ["turned towards the rocks", "", "The keeper lit the lamp at dawn."])
def test_a_passage_with_other_words_is_not_found(passage):
    assert find_passage(passage, LONG) is None


def test_a_hit_that_is_not_in_the_clean_text_keeps_its_own_version(data, tmp_path):
    clean = [json.loads(x) for x in (data / "documents/judgments.jsonl").read_text("utf-8").splitlines()]
    clean[1]["text"] = "This edition has a wholly different text of the judgment."
    clean[1]["text_sha256"] = digest(clean[1]["text"])
    rows(data / "documents/judgments.jsonl", clean)
    library = Library(data, tmp_path / "other.sqlite")
    (hit,) = library.find("boat sank in the harbour")["passages"]
    assert hit["source_version"] == "rag_plain" and hit["found_by"] == "not_in_clean_v1"
    library.close()


def test_search_inside_one_judgment(data, tmp_path):
    library = Library(data, tmp_path / "other.sqlite")
    assert {p["document_id"] for p in library.find("lamp hull", inside="j-boat")["passages"]} == {"j-boat"}
    with pytest.raises(LibraryError):
        library.find("lamp hull", inside="j-nothing")
    library.close()
