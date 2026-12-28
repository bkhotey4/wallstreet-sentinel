"""Private CI cache of public raw full-market bars. Never add accounts or API responses."""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import math
import os
import re


def store(directory, market, tickers, frames, started):
    rules = {
        "tw": ("Asia/Taipei", 840, r"\d{4,6}[A-Z]?\.TWO?"),
        "us": ("America/New_York", 1020, r"[A-Z]{1,6}(?:-[A-Z])?"),
        "hk": ("Asia/Hong_Kong", 990, r"\d{4,5}\.HK"),
        "jp": ("Asia/Tokyo", 960, r"\d[A-Z0-9]\d[A-Z0-9]\.T"),
    }
    if market not in rules:
        raise ValueError("market")
    zone, cutoff, pattern = rules[market]
    local = datetime.fromtimestamp(started, ZoneInfo(zone))
    target = Path(directory)
    target.mkdir(exist_ok=True, parents=True)
    for symbol in tickers:
        if not re.fullmatch(pattern, symbol):
            continue
        if not all(symbol in frame.columns for frame in frames):
            continue
        bars = []
        for date, *values in zip(frames[3].index[-86:], *(frame[symbol].values[-86:] for frame in frames)):
            if date.date() > local.date() or (date.date() == local.date() and local.hour * 60 + local.minute < cutoff):
                continue
            if not all(math.isfinite(n) for n in values) or (values[4] == 0 and values[1] == values[2]):
                continue
            bars.append([date.date().isoformat(), *map(float, values[:4])])
        if not bars:
            continue
        stem = "_" + symbol if symbol in {"CON", "AUX", "PRN", "NUL"} else symbol
        p = target / (stem + ".json")
        payload = dict(symbol=symbol, market=market, at=int(started * 1000), rows=bars)
        tmp = p.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(payload, allow_nan=False, separators=(",", ":")), encoding="ascii")
        os.replace(tmp, p)
