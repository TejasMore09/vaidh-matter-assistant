"""`vaidh doctor`: is this computer ready, and what to do if it is not. Sends nothing anywhere."""

from __future__ import annotations

import importlib.util
import json
import os
import socket
import sqlite3
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from vaidh.core.config import DEFAULT_CONFIG, ROOT, RUNS_DIR, Config, load_config
from vaidh.research.models import NEEDED
from vaidh.session import DATA_DIR
from vaidh.supervisor.process import KEY_NAME, load_api_key
from vaidh.supervisor.quota import RESET_ZONE

API_PORT = 8765
LIMITS = RUNS_DIR / "llm_limits.sqlite"
OK, WARN, BAD = "ok", "limited", "problem"


@dataclass
class Finding:
    name: str
    state: str
    found: str
    fix: str = ""


def _python() -> Finding:
    found = ".".join(map(str, sys.version_info[:3]))
    lost = [n for n in ("google.genai", "pydantic", "fastapi", "psutil") if _absent(n)]
    if lost:
        return Finding("Python", BAD, f"{found}, without {', '.join(lost)}", "Run: uv sync --locked")
    return Finding("Python", OK, found)


def _absent(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is None
    except ModuleNotFoundError:
        return True


def _settings() -> Finding:
    try:
        load_config()
    except (OSError, ValueError) as error:
        fix = f"Correct {DEFAULT_CONFIG.relative_to(ROOT).as_posix()}, or restore it with git"
        return Finding("Settings", BAD, str(error).splitlines()[0], fix)
    return Finding("Settings", OK, DEFAULT_CONFIG.relative_to(ROOT).as_posix())


def _data(folder: Path) -> Finding:
    place = f"Unpack the supplied data so that {folder.name}/ stands in {ROOT}"
    if not (folder / "file_manifest.json").exists():
        return Finding("Supplied data", BAD, "not found", place)
    listed = json.loads((folder / "file_manifest.json").read_text(encoding="utf-8"))["files"]
    # Sizes only: some of these files are for scoring, and nothing here may open them.
    wrong = [
        f["path"]
        for f in listed
        if not (folder / f["path"]).exists() or (folder / f["path"]).stat().st_size != f["bytes"]
    ]
    if wrong:
        found = f"{len(wrong)} of {len(listed)} files missing or changed, first {wrong[0]}"
        return Finding("Supplied data", BAD, found, "Unpack the supplied data again")
    return Finding("Supplied data", OK, f"{len(listed)} files, all of the listed size")


def _key() -> Finding:
    if load_api_key():
        return Finding("API key", OK, f"{KEY_NAME} is set (its value is never shown)")
    fix = (
        f"Copy .env.example to .env and put your key after {KEY_NAME}=. "
        "Without a key you can still use: --dry-run, crash-matrix, fuzz, replay, state and the API"
    )
    return Finding("API key", WARN, f"{KEY_NAME} is not set", fix)


def _hub() -> Path:
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    home = os.environ.get("HF_HOME")
    return (Path(home) if home else Path.home() / ".cache" / "huggingface") / "hub"


def _models(config: Config, hub: Path) -> Finding:
    without = "The legal search then uses key words only, and says so"
    if lost := [n for n in NEEDED if _absent(n)]:
        return Finding("Local models", WARN, f"not installed ({', '.join(lost)})", f"{INSTALL}. {without}")
    absent = [
        m.model
        for m in config.local.models.values()
        if not (hub / f"models--{m.model.replace('/', '--')}" / "snapshots" / m.revision).is_dir()
    ]
    if absent:
        first = next(m for m in config.local.models.values() if m.model == absent[0])
        fix = f"Run for each: uv run hf download {first.model} --revision {first.revision}. {without}"
        return Finding("Local models", WARN, f"not downloaded: {', '.join(absent)}", fix)
    return Finding("Local models", OK, ", ".join(m.model for m in config.local.models.values()))


INSTALL = "Run: uv sync --locked --group research"


def _port(port: int) -> Finding:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        busy = probe.connect_ex(("127.0.0.1", port)) == 0
    if busy:
        fix = f"Stop the program that uses it, or start with: uv run vaidh api --port {port + 1}"
        return Finding("API port", WARN, f"{port} is in use, perhaps by our own API", fix)
    return Finding("API port", OK, f"{port} is free")


def _quota(config: Config, limits: Path, now: datetime) -> Finding:
    """What this computer has sent today. The provider does not tell, so other computers are not counted."""
    here = now.astimezone(RESET_ZONE)
    midnight = (here + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    again = midnight.astimezone(now.tzinfo).strftime("%H:%M")
    used: dict[str, int] = {}
    if limits.exists():
        db = sqlite3.connect(f"{limits.resolve().as_uri()}?mode=ro", uri=True)
        try:
            day = here.date().isoformat()
            query = "SELECT model, COUNT(*) FROM requests WHERE day = ? GROUP BY model"
            used = dict(db.execute(query, (day,)).fetchall())
        finally:
            db.close()
    models = sorted(set(config.roles.values()))
    left = {m: config.limits[m].per_day - used.get(m, 0) for m in models}
    found = ", ".join(f"{m} {left[m]} of {config.limits[m].per_day} left" for m in models)
    agent = config.model_for("fast")
    if left[agent] < 20:
        fix = f"A story needs about 50 calls and a case 3 to 8. The free quota starts again at {again}"
        return Finding("Free quota today", WARN, found, fix)
    return Finding("Free quota today", OK, f"{found}; starts again at {again}")


def _write(folder: Path) -> Finding:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".doctor-{os.getpid()}"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
    except OSError as error:
        return Finding(
            "Run folder", BAD, f"cannot write to {folder}: {error.strerror}", "Allow writing there"
        )
    return Finding("Run folder", OK, folder.name + "/ can be written")


def examine(
    data: Path = DATA_DIR,
    limits: Path = LIMITS,
    port: int = API_PORT,
    hub: Path | None = None,
    now: datetime | None = None,
) -> Iterator[Finding]:
    yield _python()
    settings = _settings()
    yield settings
    yield _data(data)
    yield _key()
    if settings.state == OK:
        config, at = load_config(), now or datetime.now().astimezone()
        checks: list[Callable[[], Finding]] = [
            lambda: _models(config, hub or _hub()),
            lambda: _quota(config, limits, at),
        ]
        for check in checks:
            yield check()
    yield _port(port)
    yield _write(RUNS_DIR)


def report(findings: list[Finding]) -> str:
    wide = max(len(f.name) for f in findings)
    lines = []
    for f in findings:
        lines.append(f"{f.state:<8} {f.name:<{wide}}  {f.found}")
        if f.fix:
            lines.append(f"{'':<8} {'':<{wide}}  -> {f.fix}")
    count = sum(f.state == BAD for f in findings)
    limited = sum(f.state == WARN for f in findings)
    lines.append(
        f"\n{count} problems to solve first."
        if count
        else f"\nReady{f', with {limited} limits named above' if limited else ''}."
    )
    return "\n".join(lines)
