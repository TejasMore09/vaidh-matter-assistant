"""Is the model provider within reach? Answered without a model call, so it costs no quota.

A bare connection is not enough: the sign-in page of a hotel network accepts any. So the check completes a
TLS handshake, which only the real host can. With a proxy set, only the proxy can be reached directly.
"""

from __future__ import annotations

import socket
import ssl
import time
from urllib.parse import urlsplit
from urllib.request import getproxies

HOST, PORT = "generativelanguage.googleapis.com", 443
FRESH = 5.0  # seconds for which an answer is used again
_last: tuple[float, bool] | None = None


def online(timeout: float = 5.0) -> bool:
    global _last
    if _last and 0 <= time.monotonic() - _last[0] < FRESH:
        return _last[1]
    found = _reach(timeout)
    _last = time.monotonic(), found
    return found


def _reach(timeout: float) -> bool:
    proxy = urlsplit(getproxies().get("https", ""))
    try:
        if proxy.hostname:
            socket.create_connection((proxy.hostname, proxy.port or 80), timeout).close()
            return True
        with (
            socket.create_connection((HOST, PORT), timeout) as plain,
            ssl.create_default_context().wrap_socket(plain, server_hostname=HOST),
        ):
            return True
    except (OSError, ValueError):  # no name, no route, no answer in time, or not the host it claims to be
        return False
