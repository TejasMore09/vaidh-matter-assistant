"""Versioned instruction files. The version includes a hash, so an edited file is never mistaken for
the one a saved run used."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import ROOT
from .models import digest

PROMPTS_DIR = ROOT / "prompts"


@dataclass(frozen=True)
class Prompt:
    version: str
    text: str


def load_prompts(folder: Path = PROMPTS_DIR) -> dict[str, Prompt]:
    common = (folder / "common.md").read_text(encoding="utf-8").strip()
    prompts = {}
    for path in sorted(folder.glob("*.md")):
        if path.stem == "common":
            continue
        head, _, body = path.read_text(encoding="utf-8").partition("\n---\n")
        name = head.removeprefix("version:").strip()
        text = body.strip().replace("{{common}}", common)
        prompts[path.stem] = Prompt(version=f"{name}+{digest(text)[:8]}", text=text)
    return prompts
