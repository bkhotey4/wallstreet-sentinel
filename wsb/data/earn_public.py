"""Source boundary for the public earnings calendar; the private cache is unchanged."""
from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

_PUBLIC = ContextVar("public_earnings_calendar", default=False)


def is_public() -> bool:
    return _PUBLIC.get()


@contextmanager
def public_calendar():
    token = _PUBLIC.set(True)
    try:
        yield
    finally:
        _PUBLIC.reset(token)


def public_rows(days: dict) -> dict:
    """Copy only Nasdaq / SEC rows and drop timestamps from mixed/provider days.

    Older Nasdaq rows have no src. An untagged row on a provider-owned day cannot
    be safely attributed to Nasdaq. An empty Nasdaq refresh can also carry
    forward provider rows while losing the day-level src, so check both levels.
    """
    if not isinstance(days, dict):
        return {}
    result = {}
    for day, record in days.items():
        if not isinstance(record, dict):
            continue
        rows = [row for row in (record.get("rows") or []) if isinstance(row, dict)]
        src = str(record.get("src") or "").strip().lower()
        unverified_day = src not in ("", "nasdaq", "sec")
        mixed = unverified_day or any(str(row.get("src") or "").strip().lower()
                                      not in ("", "nasdaq", "sec") for row in rows)
        kept = []
        for row in rows:
            source = str(row.get("src") or "").strip().lower()
            if source in ("nasdaq", "sec") or (not source and not unverified_day):
                # Canonicalize labels for consumers and keep input rows immutable.
                kept.append({**row, "src": source})
        if kept:
            result[day] = {"rows": kept}
            if not mixed:
                result[day].update({key: record[key] for key in ("ts", "final", "empty") if key in record})
        elif not mixed:
            # Independently confirmed empty days still suppress needless refetches.
            result[day] = {key: record[key] for key in ("ts", "final", "empty") if key in record}
            result[day]["rows"] = []
    return result


def cache_path(path: Path, *, public: bool = False) -> Path:
    return path.with_name("earn_days_public.json") if public or is_public() else path


def load_days(path: Path, *, public: bool = False) -> dict:
    public = public or is_public()
    current = cache_path(path, public=public)
    if public and not current.exists():
        current = path  # One-time migration: project old data without rewriting the private cache.
    try:
        data = json.loads(current.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return public_rows(data) if public else data
