"""US pre-market / after-hours prices (Yahoo chart, includePrePost) for the 盤前／盤後跳空 alerts.  The same rule as the
site's /api/quote?ext=: the last 5-minute trade outside the regular session, compared with the last regular close."""
from __future__ import annotations

import asyncio
from datetime import datetime, time as dtime
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from . import http

NY = ZoneInfo("America/New_York")
# 12-19: HII showed −11.7% after hours from one stray print (308.50 → 272.54, no filing, no second trade).  A move of BIG %
# or more needs another 5-minute bar of the same session at least half as far the same way; an unconfirmed print is
# skipped.  functions/api/quote.js extFrom has the same rule: change both together.
# 12-24: after New York midnight Yahoo's currentTradingPeriod is already the new day, so last night's after-hours trades
# were labelled 盤前 (EQNR 「盤前 −3.7%」 was one 12-23 19:50 print).  A trade before today's 04:00 pre-market open belongs to
# the previous session; BIG went from 5 to 3 because that stray print was under 5%.
BIG, BAR, PRE_LEN = 3.0, 300, int(5.5 * 3600)


def us_ext_session(now: Optional[datetime] = None) -> Optional[str]:
    """"pre" 04:00–09:30, "post" 16:00–20:00 New York on weekdays, else None (holidays show no extended trades)."""
    loc = (now or datetime.now(NY)).astimezone(NY)
    if loc.weekday() >= 5:
        return None
    t = loc.time()
    return "pre" if dtime(4) <= t < dtime(9, 30) else "post" if dtime(16) <= t < dtime(20) else None


def parse(res: Dict) -> Optional[Dict]:
    m = (res or {}).get("meta") or {}
    reg = (m.get("currentTradingPeriod") or {}).get("regular") or {}
    base = m.get("regularMarketPrice")
    if not isinstance(base, (int, float)) or not base or "start" not in reg:
        return None
    ts = res.get("timestamp") or []
    cl = (((res.get("indicators") or {}).get("quote") or [{}])[0]).get("close") or []
    pre0 = ((m.get("currentTradingPeriod") or {}).get("pre") or {}).get("start") or reg["start"] - PRE_LEN
    closed = m.get("regularMarketTime")                       # time of the last regular trade = the previous close before 09:30

    def sess_of(t):
        if t >= reg["end"]:
            return "post"
        if t >= reg["start"]:
            return None
        if t >= pre0:
            return "pre"
        return "post" if closed and t > closed else None      # last night's after-hours trade, not today's pre-market

    rows = [(t, c) for t, c in zip(ts, cl) if c is not None and t is not None]

    def confirmed(t, c):
        g = (c / base - 1) * 100
        sign = 1 if g > 0 else -1
        return abs(g) < BIG or any(t2 // BAR != t // BAR and sess_of(t2) == sess_of(t)
                                   and (c2 / base - 1) * 100 * sign >= abs(g) / 2 for t2, c2 in rows)

    for t, c in reversed(rows):
        sess = sess_of(t)
        if not sess:
            return None
        if not confirmed(t, c):
            continue
        return {"px": float(c), "chg": (float(c) / base - 1) * 100, "sess": sess, "t": int(t), "base": float(base)}
    return None


async def fetch(syms: List[str]) -> Dict[str, Dict]:
    sem, out = asyncio.Semaphore(6), {}

    async def one(s):
        async with sem:
            try:
                js = await http.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?range=1d&interval=5m&includePrePost=true",
                                    headers={"User-Agent": "Mozilla/5.0"}, timeout=15, retries=0)
                e = parse(((js.get("chart") or {}).get("result") or [None])[0])
                if e:
                    out[s] = e
            except Exception:  # noqa: BLE001
                pass
    await asyncio.gather(*(one(s) for s in syms))
    return out
