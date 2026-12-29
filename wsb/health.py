"""Data-source health registry: every provider reports success/failure here.

Used by /status and stamped into every AI prompt so the model knows what is
stale or missing (never fabricates a number that failed to load)."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Dict, Optional


_SECRET_Q = re.compile(r"((?:api_?key|apikey|token|access_token|key|secret|password)=)[^&\s'\"]+", re.I)


def redact(msg: str) -> str:
    """aiohttp/requests errors carry the full URL, query key included (12-03: a FRED
    429 printed api_key into sec_push.log and HEALTH). Mask any key-like query value."""
    return _SECRET_Q.sub(r"\g<1>***", msg or "")


class _Masked(logging.Formatter):
    def __init__(self, inner: logging.Formatter) -> None:
        super().__init__()
        self.inner = inner

    def format(self, record: logging.LogRecord) -> str:
        return redact(self.inner.format(record))


def mask_logs() -> None:
    """Mask key-like query values in everything the root handlers write, tracebacks included (12-29: a GovInfo 429 got past
    the per-call redact() that 12-03 added; one missed call is enough to print a key)."""
    for h in logging.getLogger().handlers:
        if not isinstance(h.formatter, _Masked):
            h.setFormatter(_Masked(h.formatter or logging.Formatter()))


@dataclass
class SourceHealth:
    name: str
    last_ok: float = 0.0
    last_err: float = 0.0
    error: str = ""
    items: int = 0
    expected_every: int = 600

    @property
    def age(self) -> Optional[float]:
        return time.time() - self.last_ok if self.last_ok else None

    @property
    def state(self) -> str:
        if not self.last_ok:
            return "down" if self.last_err else "pending"
        if self.age > self.expected_every * 3:
            return "stale"
        if self.last_err > self.last_ok:
            return "degraded"
        return "ok"


class Health:
    def __init__(self) -> None:
        self.sources: Dict[str, SourceHealth] = {}

    def _get(self, name: str, every: int) -> SourceHealth:
        if name not in self.sources:
            self.sources[name] = SourceHealth(name, expected_every=every)
        self.sources[name].expected_every = every
        return self.sources[name]

    def ok(self, name: str, items: int = 0, every: int = 600) -> None:
        s = self._get(name, every)
        s.last_ok, s.items = time.time(), items

    def fail(self, name: str, err: Exception | str, every: int = 600) -> None:
        s = self._get(name, every)
        s.last_err, s.error = time.time(), redact(str(err))[:200]

    def summary(self) -> str:
        parts = []
        for s in sorted(self.sources.values(), key=lambda x: x.name):
            age = f"{s.age/60:.0f}m" if s.age is not None else "—"
            parts.append(f"{s.name}:{s.state}({age})")
        return ", ".join(parts)


HEALTH = Health()
