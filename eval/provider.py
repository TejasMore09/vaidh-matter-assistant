"""Waits until the model provider answers again, before a run is started.

When Gemini is overloaded, a run spends its calls on errors and has to be made again. So the post-review runs
look at how the last request ended. If it was an error, they wait, longer each time, and send one very short
test request. The run starts when that one is answered. Only the runner of the post-review blocks turns this
on, with VAIDH_WAIT_FOR_MODEL=1. A test request is a counted request like any other.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

from vaidh.core.config import RUNS_DIR, load_config
from vaidh.supervisor.quota import Quota

SWITCH = "VAIDH_WAIT_FOR_MODEL"
MODEL = "gemini-3.5-flash-lite"
WAITS = (60, 120, 300, 600)  # seconds; the last one is repeated
TESTS = 15  # about two hours
RECENT = 1800.0  # an error older than this says nothing about now


class StillOverloaded(SystemExit):
    pass


def _quota() -> Quota:
    config = load_config()
    return Quota(RUNS_DIR / "llm_limits.sqlite", config.limits, pause=config.pause)


def ask(quota: Quota) -> bool:  # pragma: no cover - needs the real provider
    """One counted request with a one-word answer."""
    from vaidh.supervisor.process import KEY_NAME, load_api_key
    from vaidh.worker.llm import Gemini, RequestFailed

    os.environ[KEY_NAME] = load_api_key() or ""
    settings = {"max_output_tokens": 64, "thinking_level": "minimal", "timeout_seconds": 45}
    schema = {"type": "object", "properties": {"ready": {"type": "boolean"}}, "required": ["ready"]}
    while (wait := quota.take(MODEL)) > 0:
        time.sleep(wait)
    try:
        Gemini().send(MODEL, "Answer in JSON.", "Are you ready? Answer true.", schema, settings)
        ok = True
    except RequestFailed:
        ok = False
    finally:
        os.environ.pop(KEY_NAME, None)
    quota.record(MODEL, ok)
    return ok


def wait(
    test: Callable[[Quota], bool] = ask,
    sleep: Callable[[float], Any] = time.sleep,
    quota: Quota | None = None,
) -> int:
    """Returns how many test requests it took. 0 when there was no reason to wait, or it is not wanted."""
    if os.environ.get(SWITCH) != "1" or os.environ.get("VAIDH_LLM_MODE", "measure") != "measure":
        return 0
    quota = quota or _quota()
    if quota.last_ended_well(MODEL, RECENT):
        return 0
    for number in range(TESTS):
        pause = WAITS[min(number, len(WAITS) - 1)]
        print(f"the last request ended with an error of the provider; waiting {pause} s", flush=True)
        sleep(pause)
        if test(quota):
            return number + 1
    raise StillOverloaded("the provider is still overloaded. Start the same command again later.")
