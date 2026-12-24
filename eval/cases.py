"""Loads the labels. Version 1 is frozen and scored round 1. Version 2 is for the final runs only: it
holds nothing but its differences from version 1, so that a reader sees exactly what changed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LABELS = Path(__file__).parent / "labels"
FILES = {"task1": "task1_orchestration.json", "task2": "task2_memory.json"}


def labels(task: str, version: int = 1) -> dict[str, Any]:
    first = json.loads((LABELS / FILES[task]).read_text("utf-8"))
    if version == 1:
        return first
    newer = json.loads((LABELS / f"v{version}" / FILES[task]).read_text("utf-8"))
    cases = {c["id"]: {**c, "items": list(c["items"])} for c in first["cases"]}
    for name, items in newer.get("add_items", {}).items():
        cases[name]["items"] += items
    for name, changes in newer.get("change_items", {}).items():
        cases[name]["items"] = [{**i, **changes.get(i["id"], {})} for i in cases[name]["items"]]
    for name, changes in newer.get("change_cases", {}).items():
        cases[name] |= changes
    cases |= {c["id"]: c for c in newer.get("cases", [])}
    return {**first, **newer, "cases": list(cases.values())}


def all_cases(version: int = 1) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for task in ("task2", "task1") for c in labels(task, version)["cases"]}
