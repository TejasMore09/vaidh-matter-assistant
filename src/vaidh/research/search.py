"""Ranked search over the supplied court library.

Rankings: vectors of the plain text, vectors of the text with its generated description, and keywords.
Several rankings are joined by rank. The best of them can then be read again by a second model, and
neighbouring pieces become one passage. Each stage can be left out in the configuration. A stage whose
model is missing or slow is skipped, and the result names it.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vaidh.core.config import SearchSettings
from vaidh.core.models import digest

from .models import LocalModels, ModelProblem

RANKINGS = ("plain", "metadata", "bm25")


class Vectors:
    """Query vectors kept on disk, so that a question is encoded once."""

    def __init__(self, path: Path, models: LocalModels, revision: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.models, self.revision = models, revision
        self.db = sqlite3.connect(path, timeout=60, isolation_level=None, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, vector BLOB NOT NULL)")

    def of(self, query: str) -> bytes:
        key = digest(f"{self.revision}\n{query}")
        row = self.db.execute("SELECT vector FROM vectors WHERE key = ?", (key,)).fetchone()
        if row:
            return row[0]
        vector = self.models.encode([query])[0]
        self.db.execute("INSERT OR REPLACE INTO vectors VALUES (?, ?)", (key, vector))
        return vector


class Ranker:
    def __init__(self, data: Path, cache: Path, settings: SearchSettings, models: LocalModels) -> None:
        self.data, self.settings, self.models = data, settings, models
        self.vectors = Vectors(cache, models, models.settings.models["encoder"].revision)
        self._matrices: dict[str, Any] = {}

    def rank(
        self,
        query: str,
        keywords: Callable[[int], list[int]],
        texts: Callable[[list[int]], list[str]],
        stages: tuple[str, ...] | None = None,
        within: list[int] | None = None,
    ) -> tuple[list[int], list[str], list[str]]:
        """Rows of the chunk files, best first, with the stages that were used and what was skipped.

        `keywords` gives the rows of the keyword ranking and `texts` the texts of rows. With `within` only
        these rows are ranked, for a search inside one judgment."""
        wanted = self.settings.stages if stages is None else stages
        used, notes, rankings = [], [], []
        for profile in ("plain", "metadata"):
            if profile in wanted:
                try:
                    rankings.append(self._nearest(profile, query, within))
                    used.append(profile)
                except ModelProblem as error:
                    notes.append(f"{profile} vectors skipped: {error}")
        if "bm25" in wanted or not rankings:
            if "bm25" not in wanted:
                notes.append("keyword ranking used instead")
            rankings.append(keywords(self.settings.candidates))
            used.append("bm25")
        rows = rankings[0] if len(rankings) == 1 else self._fuse(rankings)
        if len(rankings) > 1:
            used.append("fusion")
        if "rerank" in wanted and rows:
            top = rows[: self.settings.rerank_top]
            try:
                scores = self.models.rerank(query, texts(top))
                order = sorted(range(len(top)), key=lambda i: -scores[i])
                rows = [top[i] for i in order] + rows[len(top) :]
                used.append("rerank")
            except ModelProblem as error:
                notes.append(f"reranking skipped: {error}")
        return rows, used, notes

    def _fuse(self, rankings: list[list[int]]) -> list[int]:
        """Reciprocal rank fusion: a row counts by its places, never by scores that cannot be compared."""
        total: dict[int, float] = {}
        for rows in rankings:
            for place, row in enumerate(rows, start=1):
                total[row] = total.get(row, 0.0) + 1 / (self.settings.fusion_k + place)
        return sorted(total, key=lambda row: (-total[row], row))

    def _nearest(self, profile: str, query: str, within: list[int] | None) -> list[int]:
        vector = self.vectors.of(query)
        try:
            import numpy as np  # pyright: ignore[reportMissingImports]

            matrix = self._matrix(profile)
            scores = matrix @ np.frombuffer(vector, dtype="<f4")
        except (ImportError, OSError, ValueError) as error:
            raise ModelProblem(f"saved vectors cannot be used ({type(error).__name__})") from None
        order = [int(i) for i in np.argsort(-scores, kind="stable")]
        if within is not None:
            allowed = set(within)
            order = [i for i in order if i in allowed]
        return order[: self.settings.candidates]

    def _matrix(self, profile: str) -> Any:
        if profile not in self._matrices:
            import numpy as np  # pyright: ignore[reportMissingImports]

            about = json.loads((self.data / "rag" / "encoder.json").read_text(encoding="utf-8"))
            encoder = self.models.settings.models["encoder"]
            supplied = (about["model_id"], about["compatible_query_encoder_revision"])
            if supplied != (encoder.model, encoder.revision):
                raise ModelProblem("the supplied vectors were made by another encoder")
            matrix = np.load(self.data / "rag" / profile / "embeddings.npy").astype("<f4")
            self._matrices[profile] = matrix / np.linalg.norm(matrix, axis=1, keepdims=True)
        return self._matrices[profile]
