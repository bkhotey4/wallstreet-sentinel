"""A host that only times out is skipped for a while (12-19 audit: api.nasdaq.com hung every request from 12-17 and a site
build spent ~10 of its 21 minutes waiting on it).  Run: PYTHONPATH=. python tests/test_http_breaker.py"""
from __future__ import annotations

import asyncio
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wsb.data import http as H  # noqa: E402

U = "https://api.example-dead.test/api/x?a=1"


def test_breaker_opens_and_recovers():
    H._dead.clear()
    for i in range(H.BREAK_N - 1):
        H._note(U, True, now=1000.0 + i)
        assert not H.host_down(U, now=1000.0 + i)
    H._note(U, True, now=1010.0)
    assert H.host_down(U, now=1011.0) and H.host_down("https://api.example-dead.test/other", now=1011.0)
    assert not H.host_down("https://api.other.test/x", now=1011.0)                  # per host
    assert not H.host_down(U, now=1010.0 + H.BREAK_S + 1)                          # half-open after the cool-down
    H._note(U, True, now=1010.0 + H.BREAK_S + 2)                                   # still dead: open again from now
    assert H.host_down(U, now=1010.0 + H.BREAK_S + 3)
    H._note(U, False)                                                              # any answer closes it
    assert not H.host_down(U, now=1010.0 + H.BREAK_S + 4)


def test_get_fails_fast_when_open():
    import time
    H._dead.clear()
    H._dead[H._host(U)] = (H.BREAK_N, time.time())
    t = time.time()
    try:
        asyncio.run(H.get(U, timeout=20))
        raise AssertionError("should have raised")
    except ConnectionError as e:
        assert "skipped" in str(e)
    assert time.time() - t < 1
    H._dead.clear()


if __name__ == "__main__":
    test_breaker_opens_and_recovers()
    test_get_fails_fast_when_open()
    print("http breaker tests passed")
