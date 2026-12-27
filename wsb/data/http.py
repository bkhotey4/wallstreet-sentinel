"""Shared async HTTP client with retries + polite headers."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlsplit

import aiohttp

log = logging.getLogger(__name__)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

_session: Optional[aiohttp.ClientSession] = None
_loop: Optional[asyncio.AbstractEventLoop] = None


async def session() -> aiohttp.ClientSession:
    """One session per event loop.  2026-12-02: tools/relay_push calls asyncio.run() once per source; the session made in the
    first loop was reused after that loop closed → 'Event loop is closed' for every later source (記憶體現貨價 stale 11-26→12-01)."""
    global _session, _loop
    cur = asyncio.get_running_loop()
    if _session is None or _session.closed or _loop is not cur:
        _loop = cur
        _session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=25),
            headers={"User-Agent": UA, "Accept": "*/*"},
        )
    return _session


async def close() -> None:
    """Close this loop's session before the loop ends.  12-08: relay_push runs asyncio.run() once per source; sessions left
    open were collected after their loop closed and filled relay_push.log with 'Event loop is closed' tracebacks."""
    global _session
    if _session is not None and not _session.closed:
        await _session.close()
    _session = None


def run(coro):
    """asyncio.run() that closes this loop's shared session before the loop ends (scripts that run one loop per source:
    tools/relay_push, tools/relay_seeds)."""
    async def go():
        try:
            return await coro
        finally:
            await close()
    return asyncio.run(go())


# Generic hosts open after four transport errors. Nasdaq is shared by several
# simultaneous feeds, so start with one short request and let alternate feeds
# take over on a timeout. Recovery after a pause also uses just one request.
NASDAQ = "api.nasdaq.com"
NQ_TIMEOUT = 4.5
_nq_lock: Optional[asyncio.Lock] = None
_nq_loop: Optional[asyncio.AbstractEventLoop] = None
_nq_good_until = 0.0
BREAK_N, BREAK_S = 4, 20 * 60
_dead: Dict[str, Tuple[int, float]] = {}            # host → (consecutive dead tries, time the breaker opened)
DEAD = (asyncio.TimeoutError, aiohttp.ServerDisconnectedError, aiohttp.ClientConnectorError, aiohttp.ClientOSError)


def _host(url: str) -> str:
    return urlsplit(url).netloc.lower()


def host_down(url: str, now: Optional[float] = None) -> bool:
    n, since = _dead.get(_host(url), (0, 0.0))
    return n >= BREAK_N and (time.time() if now is None else now) - since < BREAK_S


def nasdaq_paused() -> bool:
    return host_down("https://" + NASDAQ)


def _note(url: str, dead: bool, now: Optional[float] = None) -> None:
    h = _host(url)
    if not dead:
        _dead.pop(h, None)
        return
    n, since = _dead.get(h, (0, 0.0))
    n += 1
    if n >= BREAK_N:
        if n == BREAK_N:
            log.warning("%s: %d requests in a row timed out or dropped; skipping it for %d min", h, n, BREAK_S // 60)
        since = now or time.time()              # also re-arms after the half-open try fails
    _dead[h] = (n, since)


async def get(url: str, *, kind: str = "json", headers: dict | None = None,
              params: dict | None = None, retries: int = 2, timeout: float = 25) -> Any:
    """kind: json | text | bytes"""
    global _nq_loop, _nq_lock, _nq_good_until
    if _host(url) != NASDAQ:
        return await _request(url, kind, headers, params, retries, timeout)
    loop = asyncio.get_running_loop()
    if _nq_loop is not loop:
        _nq_loop, _nq_lock, _nq_good_until = loop, asyncio.Lock(), 0.0
    if _nq_good_until <= loop.time() or NASDAQ in _dead:
        async with _nq_lock:
            # A waiting caller must re-check the result before starting its own request.
            if _nq_good_until <= loop.time() or NASDAQ in _dead:
                result = await _request(url, kind, headers, params, 0, min(timeout, NQ_TIMEOUT))
                _nq_good_until = loop.time() + BREAK_S
                return result
    # Healthy bulk downloads keep their normal time budget and concurrency.
    return await _request(url, kind, headers, params, 0, timeout)


async def _request(url, kind, headers, params, retries, timeout) -> Any:
    if os.environ.get("WSB_OFFLINE"):                 # tests: fail fast instead of waiting on the real network (11-17)
        raise ConnectionError(f"offline (WSB_OFFLINE): {url}")
    if host_down(url):
        raise ConnectionError(f"host not answering, skipped for now: {_host(url)}")
    nq = _host(url) == NASDAQ
    limit = aiohttp.ClientTimeout(total=timeout, sock_read=NQ_TIMEOUT if nq else None,
                                  connect=NQ_TIMEOUT if nq else None)
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            s = await session()
            async with s.get(url, headers=headers, params=params, timeout=limit) as r:
                if r.status == 429:
                    raise aiohttp.ClientResponseError(r.request_info, (), status=429, message="rate limited")
                if not nq:
                    _note(url, False)
                r.raise_for_status()
                if kind == "json":
                    result = await r.json(content_type=None)
                elif kind == "bytes":
                    result = await r.read()
                else:
                    result = await r.text()
                if nq and not nasdaq_paused():
                    _note(url, False)
                return result
        except Exception as e:  # noqa: BLE001
            last = e
            if nq and (isinstance(e, (asyncio.TimeoutError, aiohttp.ClientConnectionError, aiohttp.ClientPayloadError,
                                      json.JSONDecodeError)) or getattr(e, "status", 0) in (403, 408, 429, 502, 503, 504)):
                if not nasdaq_paused():
                    _dead[NASDAQ] = (BREAK_N, time.time())
                    log.warning("Nasdaq %s: pausing requests for %d min, using fallback sources and cache",
                                getattr(e, "status", None) or type(e).__name__, BREAK_S // 60)
                break
            if isinstance(e, DEAD):
                _note(url, True)
                if host_down(url):
                    break
            if attempt < retries:
                await asyncio.sleep(1.5 * (attempt + 1))
    if isinstance(last, asyncio.TimeoutError):
        raise TimeoutError(f"timeout after {timeout}s: {url.split('?')[0]}")
    raise last  # type: ignore[misc]


async def post(url: str, *, data: dict | None = None, kind: str = "text", headers: dict | None = None,
               retries: int = 1, timeout: float = 25) -> Any:
    """A form POST (a site's own 'open this article' form); kind: json | text."""
    if os.environ.get("WSB_OFFLINE"):
        raise ConnectionError(f"offline (WSB_OFFLINE): {url}")
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            s = await session()
            async with s.post(url, data=data, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                r.raise_for_status()
                return await (r.json(content_type=None) if kind == "json" else r.text())
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries:
                await asyncio.sleep(1.5 * (attempt + 1))
    if isinstance(last, asyncio.TimeoutError):
        raise TimeoutError(f"timeout after {timeout}s: {url.split('?')[0]}")
    raise last  # type: ignore[misc]
