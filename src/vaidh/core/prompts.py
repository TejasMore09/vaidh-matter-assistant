"""Versioned instruction files. The version includes a hash, so an edited file is never mistaken for
the one a saved run used."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import ROOT
from .models import digest

PROMPTS_DIR = ROOT / "prompts"
# Text that several prompts include word for word, so that all strategies get the same rules.
SHARED = ("common", "answer", "workspace")
# In a living matter these modules also get the workspace rules. The benchmark does not see them.
WORKSPACE_MODULES = ("planner", "task")


@dataclass(frozen=True)
class Prompt:
    version: str
    text: str


def load_workspace_prompts(folder: Path = PROMPTS_DIR) -> dict[str, Prompt]:
    """The prompts for a living matter: the same files, with the workspace rules added where needed."""
    prompts = load_prompts(folder)
    rules = (folder / "workspace.md").read_text(encoding="utf-8").strip()
    for module in WORKSPACE_MODULES:
        text = f"{prompts[module].text}\n\n{rules}"
        name = prompts[module].version.split("+")[0]
        prompts[module] = Prompt(version=f"{name}w+{digest(text)[:8]}", text=text)
    return prompts


def load_prompts(folder: Path = PROMPTS_DIR) -> dict[str, Prompt]:
    shared = {
        name: (folder / f"{name}.md").read_text(encoding="utf-8").strip()
        for name in SHARED
        if (folder / f"{name}.md").exists()
    }
    prompts = {}
    for path in sorted(folder.glob("*.md")):
        if path.stem in SHARED:
            continue
        head, _, body = path.read_text(encoding="utf-8").partition("\n---\n")
        name = head.removeprefix("version:").strip()
        text = body.strip()
        for part, words in shared.items():
            text = text.replace("{{" + part + "}}", words)
        prompts[path.stem] = Prompt(version=f"{name}+{digest(text)[:8]}", text=text)
    return prompts
