"""Worker process entry point. It holds no database handle and no case data of its own.

Assignments arrive on stdin and every action goes back out as a request on stdout.
"""

from __future__ import annotations

import sys

from vaidh.core.guard import block_database, block_scoring_files
from vaidh.strategies.orchestration import build

from .client import Client, GatewayError
from .llm import LanguageModel, ModelUnavailable, log


def main() -> None:
    block_scoring_files()
    block_database()
    # Only protocol messages may reach stdout. Anything a library prints goes to stderr.
    protocol, sys.stdout = sys.stdout, sys.stderr
    client = Client(sys.stdin, protocol)
    while (start := client.starts.get()) is not None:
        llm = LanguageModel(client, start["prompts"], start["settings"]["max_retries"])
        try:
            build(start["strategy"], client, llm, start).run()
        except (ModelUnavailable, GatewayError) as error:
            log(f"worker stopped: {error.code}: {error}")
            client.request("finish", result={"outcome": "failed", "failure": f"{error.code}: {error}"})


if __name__ == "__main__":
    main()
