"""Versioned instruction files. The version includes a hash, so an edited file is never mistaken for
the one a saved run used.

The files in prompts/ are the set `manual`. A folder under prompts/sets/ is another set: it holds only the
files that differ. prompts/active.json is the one pointer to the set in use, for standalone cases
(`benchmark`) and for living matters (`living`), so that an instruction is active only where it was tested.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .config import ROOT
from .models import digest

PROMPTS_DIR = ROOT / "prompts"
# Text that several prompts include word for word, so that all strategies get the same rules.
SHARED = ("common", "answer", "workspace")
# In a living matter these modules also get the workspace rules. The benchmark does not see them.
WORKSPACE_MODULES = ("planner", "task")
MANUAL = "manual"
SET_VARIABLE = "VAIDH_PROMPT_SET"


@dataclass(frozen=True)
class Prompt:
    version: str
    text: str


def active_set(use: str, folder: Path = PROMPTS_DIR) -> str:
    """The set in use for `benchmark` or `living`."""
    pointer = folder / "active.json"
    return json.loads(pointer.read_text(encoding="utf-8"))[use] if pointer.exists() else MANUAL


def benchmark_set(folder: Path = PROMPTS_DIR) -> str:
    """The set for standalone cases. A comparison of sets names another one in the environment."""
    return os.environ.get(SET_VARIABLE) or active_set("benchmark", folder)


def load_workspace_prompts(folder: Path = PROMPTS_DIR) -> dict[str, Prompt]:
    """The prompts for a living matter: the same files, with the workspace rules added where needed."""
    prompts = load_prompts(folder, active_set("living", folder))
    rules = (folder / "workspace.md").read_text(encoding="utf-8").strip()
    for module in WORKSPACE_MODULES:
        text = f"{prompts[module].text}\n\n{rules}"
        name = prompts[module].version.split("+")[0]
        prompts[module] = Prompt(version=f"{name}w+{digest(text)[:8]}", text=text)
    return prompts


def load_prompts(folder: Path = PROMPTS_DIR, set_name: str | None = None) -> dict[str, Prompt]:
    files = {path.stem: path for path in sorted(folder.glob("*.md"))}
    chosen = set_name or benchmark_set(folder)
    if chosen != MANUAL:
        # A path names a candidate that is not a set yet.
        place = Path(chosen) if len(Path(chosen).parts) > 1 else folder / "sets" / chosen
        changed = {path.stem: path for path in place.glob("*.md")}
        if not changed or changed.keys() - files.keys():
            raise ValueError(f"prompt set {chosen!r} is missing, empty or names an unknown module")
        files |= changed
    shared = {n: files.pop(n).read_text(encoding="utf-8").strip() for n in SHARED if n in files}
    prompts = {}
    for module, path in files.items():
        head, _, body = path.read_text(encoding="utf-8").partition("\n---\n")
        name = head.removeprefix("version:").strip()
        text = body.strip()
        for part, words in shared.items():
            text = text.replace("{{" + part + "}}", words)
        prompts[module] = Prompt(version=f"{name}+{digest(text)[:8]}", text=text)
    return prompts
