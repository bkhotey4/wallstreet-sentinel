"""Shared async HTTP client with retries + polite headers."""
from __future__ import annotations

import asyncio
import os
import logging
from typing import Any, Optional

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


async def get(url: str, *, kind: str = "json", headers: dict | None = None,
              params: dict | None = None, retries: int = 2, timeout: float = 25) -> Any:
    """kind: json | text | bytes"""
    if os.environ.get("WSB_OFFLINE"):                 # tests: fail fast instead of waiting on the real network (11-17)
        raise ConnectionError(f"offline (WSB_OFFLINE): {url}")
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            s = await session()
            async with s.get(url, headers=headers, params=params,
                             timeout=aiohttp.ClientTimeout(total=timeout)) as r:
                if r.status == 429:
                    raise aiohttp.ClientResponseError(r.request_info, (), status=429, message="rate limited")
                r.raise_for_status()
                if kind == "json":
                    return await r.json(content_type=None)
                if kind == "bytes":
                    return await r.read()
                return await r.text()
        except Exception as e:  # noqa: BLE001
            last = e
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
