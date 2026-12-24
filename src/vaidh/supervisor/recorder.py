"""Record and replay of model responses, one JSON file per distinct request."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from vaidh.core.models import digest


class Recorder:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    @staticmethod
    def key(model: str, request: dict[str, Any], occurrence: int) -> str:
        """Same model, settings and prompt give the same key. Repeats in one run are numbered."""
        return digest({"model": model, "request": request, "occurrence": occurrence})

    def load(self, key: str) -> dict[str, Any] | None:
        path = self.folder / f"{key}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def save(self, key: str, response: dict[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{key}.json"
        partial = path.with_suffix(".partial")
        partial.write_text(json.dumps(response, ensure_ascii=False, indent=1), encoding="utf-8")
        partial.replace(path)
