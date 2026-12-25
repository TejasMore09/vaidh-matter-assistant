"""Serves COPIES of saved runs with the stand-in model, to check the web app against real data.

    .venv\\Scripts\\python.exe -B web\\scripts\\serve_runs.py live-story-2 [more runs] [--port 8765]

Run it from the repository root. The runs named (folders under runs/, or paths) are copied to a
temporary folder first, so asking, approving and breaking change only the copies. No model is called and
no key is read. It serves web/out too, so the built app is at http://127.0.0.1:8765. Ctrl+C stops it.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ["VAIDH_LLM_MODE"] = "fake"  # before anything of vaidh is imported
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
os.environ["PYTHONPATH"] = str(ROOT / "src")
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "src"))


def copy_run(named: str, into: Path) -> Path:
    source = Path(named) if (Path(named) / "state.sqlite").exists() else ROOT / "runs" / named
    if not (source / "state.sqlite").exists():
        raise SystemExit(f"{named}: no saved run there (no state.sqlite)")
    target = into / source.name
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("*.lock"))
    return target


def main() -> None:
    import uvicorn

    from vaidh.api import create_app

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("runs", nargs="+")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="vaidh-web-", ignore_cleanup_errors=True) as temporary:
        folder = Path(temporary)
        # Copied last first, so the first run named is the newest and the app opens it.
        for named in reversed(args.runs):
            os.utime(copy_run(named, folder) / "state.sqlite")
        (folder / "logs").mkdir()

        def launch(arguments: list[str], run: str) -> None:
            command = [sys.executable, "-B", "-m", "vaidh.cli", arguments[0], str(folder / arguments[1])]
            with (folder / "logs" / f"{run}.log").open("ab") as log:
                subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log)

        app = create_app(runs=folder, web=ROOT / "web" / "out", launch=launch)
        address = f"http://127.0.0.1:{args.port}"
        print(f"Copies of {', '.join(args.runs)} at {address} (stand-in model)", flush=True)
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
