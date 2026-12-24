"""The helper process for local models, played by a small script of our own, and what happens without it."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from test_library import data  # noqa: F401  (the fixture)

from vaidh.core.config import ROOT, load_config
from vaidh.research import verify
from vaidh.research.models import LocalModels, ModelProblem
from vaidh.research.search import Ranker
from vaidh.tools.library import Library

np = pytest.importorskip("numpy")

HOST = """
import base64, json, os, struct, sys, time
mode = sys.argv[1]
for line in sys.stdin:
    r = json.loads(line)
    if r["op"] == "settings":
        result = {"pid": os.getpid()}
    elif mode == "broken" or mode == "no_" + r["op"]:
        print(json.dumps({"id": r["id"], "ok": False, "error": "not in the cache"}), flush=True); continue
    elif mode == "slow":
        time.sleep(60)
    elif mode == "dies":
        sys.exit(3)
    elif r["op"] == "encode":
        result = [base64.b64encode(struct.pack("<2f", 1.0, 0.0)).decode() for _ in r["args"]["texts"]]
    elif r["op"] == "rerank":
        result = [float("hull" in p) for p in r["args"]["passages"]]
    else:
        yes = [{"span": [0, 1], "entailment": 0.9, "contradiction": 0.0, "neutral": 0.1}]
        keys = [k for k in os.environ if k in ("GEMINI_API_KEY", "GOOGLE_API_KEY")]
        result = {"labels": [], "results": [yes for _ in r["args"]["pairs"]], "keys": keys}
    print(json.dumps({"id": r["id"], "ok": True, "result": result}), flush=True)
"""


@pytest.fixture
def local(tmp_path):
    script, opened = tmp_path / "host.py", []
    script.write_text(HOST, encoding="utf-8")

    def make(mode: str = "ok", **limits: float) -> LocalModels:
        settings = load_config().local.model_copy(update={"load_seconds": 10, **limits})
        opened.append(LocalModels(settings, [sys.executable, str(script), mode]))
        return opened[-1]

    yield make
    for models in opened:
        models.close()


def ranked(data, tmp_path, models) -> Library:  # noqa: F811
    config = load_config()
    encoder = config.local.models["encoder"]
    about = {"model_id": encoder.model, "compatible_query_encoder_revision": encoder.revision}
    (data / "rag" / "encoder.json").write_text(json.dumps(about), encoding="utf-8")
    for profile in ("plain", "metadata"):
        np.save(data / "rag" / profile / "embeddings.npy", np.array([[1, 0], [0, 1]], dtype="<f4"))
    settings = config.search.model_copy(update={"stages": ["plain", "metadata", "bm25", "rerank", "merge"]})
    ranker = Ranker(data, tmp_path / "vectors.sqlite", settings, models)
    return Library(data, tmp_path / "index.sqlite", ranker)


def first(found) -> str:
    return found["passages"][0]["document_id"]


def test_all_stages_and_each_one_switched_off(data, tmp_path, local):  # noqa: F811
    library = ranked(data, tmp_path, local())
    found = library.find("the owner was warned")
    assert (
        found["stages"] == ["plain", "metadata", "bm25", "fusion", "rerank", "merge"] and not found["notes"]
    )
    assert first(found) == "j-boat"  # the reranker prefers it
    assert first(library.find("the owner was warned", stages=("plain",))) == "j-lamp"  # as the vectors say
    only = library.find("the owner was warned", stages=("bm25",))
    assert only["stages"] == ["bm25"] and first(only) == "j-boat"
    library.close()


@pytest.mark.parametrize(
    ("mode", "limits", "words"),
    [
        ("broken", {}, "not in the cache"),
        ("dies", {}, "process ended"),
        ("slow", {"encode_seconds": 0.2, "load_seconds": 1}, "did not answer"),
    ],
)
def test_a_missing_or_slow_model_is_named_and_search_goes_on(data, tmp_path, local, mode, limits, words):  # noqa: F811
    library = ranked(data, tmp_path, local(mode, **limits))
    found = library.find("the hull of the boat")
    assert first(found) == "j-boat"
    assert found["stages"] == ["bm25", "merge"]
    assert any("vectors skipped" in n for n in found["notes"]) and any(words in n for n in found["notes"])
    library.close()


def test_only_the_missing_stage_is_left_out(data, tmp_path, local):  # noqa: F811
    library = ranked(data, tmp_path, local("no_rerank"))
    found = library.find("the hull of the boat")
    assert found["stages"] == ["plain", "metadata", "bm25", "fusion", "merge"]
    assert found["notes"] == ["reranking skipped: the reranker failed: not in the cache"]
    library.close()


def test_vectors_of_another_encoder_are_not_used(data, tmp_path, local):  # noqa: F811
    library = ranked(data, tmp_path, local())
    (data / "rag" / "encoder.json").write_text(
        '{"model_id": "x", "compatible_query_encoder_revision": "y"}', encoding="utf-8"
    )
    assert any("another encoder" in n for n in library.find("the hull of the boat")["notes"])
    library.close()


def test_a_query_is_encoded_once(data, tmp_path, local):  # noqa: F811
    models = local()
    library = ranked(data, tmp_path, models)
    library.find("the hull", stages=("plain",))
    models.close()
    models._command = [sys.executable, "-c", "raise SystemExit"]
    assert library.find("the hull", stages=("plain",))["notes"] == []
    library.close()


def test_the_key_does_not_reach_the_helper(local, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    assert local().nli([("a", "b")])["keys"] == []


def test_the_entailment_model_may_be_missing(local):
    (reading,) = verify.nli(local("no_nli"), [(["premise"], "claim")])
    assert reading.opinion == "not_run" and "not in the cache" in reading.note
    assert verify.nli(None, [(["premise"], "claim")])[0].opinion == "not_run"
    assert verify.nli(local(), [(["one", "two"], "claim")])[0].opinion == "supports"


def test_a_process_lost_too_often_stays_off(local):
    models = local("dies")
    for _ in range(models.settings.max_restarts):
        with pytest.raises(ModelProblem, match="ended"):
            models.nli([("a", "b")])
    with pytest.raises(ModelProblem, match="too often"):
        models.nli([("a", "b")])


@pytest.mark.parametrize("entry", ["agent.py", "baseline.py"])
def test_the_common_benchmark_works_without_the_local_models(entry):
    """Neither entry point may load a package of the optional group, not even by accident."""
    code = (
        "import sys, runpy\n"
        "class Block:\n"
        "    def find_spec(self, name, *_):\n"
        "        if name.split('.')[0] in {'torch', 'transformers', 'numpy'}: raise ImportError(name)\n"
        "sys.meta_path.insert(0, Block())\n"
        f"runpy.run_path({entry!r}, run_name='loaded')\n"
        "assert not {'torch', 'transformers'} & set(sys.modules)\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, env=os.environ
    )
    assert done.returncode == 0, done.stderr
