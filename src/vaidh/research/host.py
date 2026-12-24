"""The helper process that holds the local models. Only this file imports torch.

It reads one JSON request per line and answers with one JSON line. It has no key, no network and no case
data except the texts in a request. A model is loaded when it is first needed. If memory is short, the
model that was not used for the longest time is dropped first.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from typing import Any

import psutil

BATCH = 8
RESERVE = 0.3e9  # bytes of memory that stay free for everything else
USES = frozenset({"encode", "rerank", "nli"})
OVERLAP = 64  # tokens that two parts of a split passage share


class Models:
    def __init__(self, settings: dict[str, dict[str, Any]], threads: int) -> None:
        import torch  # pyright: ignore[reportMissingImports]

        torch.set_num_threads(threads)
        self.torch = torch
        self.settings = settings
        self.loaded: dict[str, tuple[Any, Any]] = {}

    def get(self, name: str) -> tuple[Any, Any]:
        if name in self.loaded:
            self.loaded[name] = self.loaded.pop(name)  # the last one is the one used most recently
            return self.loaded[name]
        import transformers  # pyright: ignore[reportMissingImports]

        about = self.settings[name]
        while self.loaded and psutil.virtual_memory().available < about["bytes"] + RESERVE:
            self.loaded.pop(next(iter(self.loaded)))
        names = ("AutoModel", "AutoModelForSequenceClassification")
        kind = getattr(transformers, names[name != "encoder"])
        place = {"revision": about["revision"], "local_files_only": True}
        tokenizer = transformers.AutoTokenizer.from_pretrained(about["model"], **place)
        dtype = getattr(self.torch, about["dtype"])
        model = kind.from_pretrained(about["model"], dtype=dtype, low_cpu_mem_usage=True, **place)
        self.loaded[name] = (tokenizer, model.eval())
        return self.loaded[name]

    # --- the three uses ----------------------------------------------------------------------
    def encode(self, texts: list[str]) -> list[str]:
        """Dense vectors: the first token, normalised, with no prefix."""
        tokenizer, model = self.get("encoder")
        found = []
        with self.torch.inference_mode():
            for text in texts:
                inputs = tokenizer(text, truncation=True, max_length=8192, return_tensors="pt")
                vector = model(**inputs).last_hidden_state[0, 0].float()
                vector = vector / vector.norm()
                found.append(base64.b64encode(vector.numpy().astype("<f4").tobytes()).decode())
        return found

    def rerank(self, query: str, passages: list[str], max_length: int) -> list[float]:
        tokenizer, model = self.get("reranker")
        order = sorted(range(len(passages)), key=lambda i: len(passages[i]))  # alike lengths together
        scores = [0.0] * len(passages)
        with self.torch.inference_mode():
            for at in range(0, len(order), BATCH):
                part = order[at : at + BATCH]
                pairs = [[query, passages[i]] for i in part]
                inputs = tokenizer(
                    pairs, truncation="only_second", max_length=max_length, padding=True, return_tensors="pt"
                )
                logits = model(**inputs).logits.view(-1).float()
                for i, score in zip(part, self.torch.sigmoid(logits).tolist(), strict=True):
                    scores[i] = score
        return scores

    def nli(self, pairs: list[list[str]]) -> dict[str, Any]:
        """For each (premise, hypothesis) the probabilities of every part of the premise. The names of the
        classes come from the model's own configuration."""
        tokenizer, model = self.get("nli")
        names = [model.config.id2label[i].lower() for i in range(model.config.num_labels)]
        limit, results = min(512, tokenizer.model_max_length), []
        with self.torch.inference_mode():
            for premise, hypothesis in pairs:
                inputs = tokenizer(
                    premise,
                    hypothesis,
                    truncation="only_first",
                    max_length=limit,
                    stride=OVERLAP,
                    return_overflowing_tokens=True,
                    return_offsets_mapping=True,
                    padding=True,
                    return_tensors="pt",
                )
                offsets = inputs.pop("offset_mapping").tolist()
                inputs.pop("overflow_to_sample_mapping", None)
                # Part 0 of each pair is the premise. Where it starts and ends in the text is kept.
                owners = [inputs.sequence_ids(i) for i in range(len(offsets))]
                spans = []
                for places, owner in zip(offsets, owners, strict=True):
                    own = [place for place, which in zip(places, owner, strict=True) if which == 0]
                    spans.append([own[0][0], own[-1][1]] if own else [0, 0])
                parts = []
                for at in range(0, len(offsets), BATCH):
                    batch = {k: v[at : at + BATCH] for k, v in inputs.items()}
                    parts += self.torch.softmax(model(**batch).logits.float(), dim=-1).tolist()
                results.append(
                    [
                        {"span": s, **dict(zip(names, p, strict=True))}
                        for s, p in zip(spans, parts, strict=True)
                    ]
                )
        return {"labels": names, "results": results}


def main() -> None:
    os.environ["HF_HUB_OFFLINE"] = os.environ["TRANSFORMERS_OFFLINE"] = "1"
    protocol, sys.stdout = sys.stdout, sys.stderr
    models: Models | None = None
    for line in sys.stdin:
        request = json.loads(line)
        started = time.perf_counter()
        reply: dict[str, Any] = {"id": request["id"]}
        try:
            if request["op"] == "settings":
                models = Models(request["models"], request["threads"])
                result: Any = {"pid": os.getpid()}
            elif models is None:
                raise RuntimeError("no settings were sent")
            else:
                before = set(models.loaded)
                result = getattr(
                    models, {"encode": "encode", "rerank": "rerank", "nli": "nli"}[request["op"]]
                )(**request["args"])
                reply["loaded_now"] = sorted(set(models.loaded) - before)
            reply |= {"ok": True, "result": result}
        except Exception as error:
            reply |= {"ok": False, "error": f"{type(error).__name__}: {error}"[:300]}
        reply["ms"] = round((time.perf_counter() - started) * 1000, 1)
        protocol.write(json.dumps(reply) + "\n")
        protocol.flush()


if __name__ == "__main__":
    main()
