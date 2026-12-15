"""5 分 K：Yahoo chart（非官方、免費，可能延遲或缺 K）→ 依市場的交易時段排進格子（午休與收盤競價不算）。"""
from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from . import markets as M

CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{s}?range={r}&interval={i}&includePrePost=false"
MAX_GAP = 0.15          # a session missing more than this share of its bars is not "full" (thin stocks skip quiet 5 minutes)


def parse(js: Dict) -> Dict:
    """Yahoo chart JSON → {'bars': [{t,o,h,l,c,v}], 'prev': previous close, 'tz': exchange zone}."""
    res = (((js or {}).get("chart") or {}).get("result") or [None])[0] or {}
    meta = res.get("meta") or {}
    ts = res.get("timestamp") or []
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
    out = []
    for i, t in enumerate(ts):
        try:
            o, h, lo, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        except (KeyError, IndexError):
            continue
        if None in (t, o, h, lo, c):
            continue
        out.append({"t": int(t), "o": float(o), "h": float(h), "l": float(lo), "c": float(c), "v": float((q.get("volume") or [0] * len(ts))[i] or 0)})
    return {"bars": out, "prev": meta.get("chartPreviousClose") or meta.get("previousClose"), "tz": meta.get("exchangeTimezoneName"),
            "price": meta.get("regularMarketPrice"), "sym": meta.get("symbol")}


async def _get(sym: str, rng: str, iv: str) -> Dict:
    from ..data import http
    return parse(await http.get(CHART.format(s=sym, r=rng, i=iv), timeout=25))


def fetch(sym: str, rng: str = "60d", iv: str = "5m") -> Dict:
    from ..data import http
    return http.run(_get(sym, rng, iv))


def fetch_many(syms: List[str], rng: str = "5d", iv: str = "5m", conc: int = 8) -> Dict[str, Dict]:
    from ..data import http

    async def go():
        sem = asyncio.Semaphore(conc)

        async def one(s):
            async with sem:
                try:
                    return s, await _get(s, rng, iv)
                except Exception:  # noqa: BLE001
                    return s, None
        return dict(await asyncio.gather(*(one(s) for s in syms)))
    return http.run(go())


def sessions(mk: str, bars: List[Dict], bar: int = 5) -> Dict[date, List[Optional[Dict]]]:
    """{local date: [bar or None for every slot]}.  Bars outside continuous trading (auctions, lunch) are dropped."""
    tz = ZoneInfo(M.get(mk).tz)
    idx = {m: i for i, m in enumerate(M.slots(mk, bar))}
    out: Dict[date, List[Optional[Dict]]] = {}
    for b in bars:
        lt = datetime.fromtimestamp(b["t"], tz)
        j = idx.get(lt.hour * 60 + lt.minute)
        if j is None:
            continue
        day = out.setdefault(lt.date(), [None] * len(idx))
        day[j] = {**b, "m": lt.hour * 60 + lt.minute}
    return out


def filled(day: List[Optional[Dict]], upto: Optional[int] = None) -> Optional[List[Dict]]:
    """A session with its quiet (missing) bars filled flat from the last close; None if too many are missing or it never opened."""
    seg = day[:upto] if upto is not None else day
    if not seg or sum(x is None for x in seg) > MAX_GAP * len(seg):
        return None
    first = next((x for x in seg if x), None)
    if first is None or seg.index(first) > 2:                 # a missing opening bar or two (Tokyo feed): flat at the first open
        return None
    out, last = [], first["o"]
    for x in seg:
        if x is None:
            x = {"t": None, "o": last, "h": last, "l": last, "c": last, "v": 0.0, "m": None}
        out.append(x)
        last = x["c"]
    return out


def full_sessions(mk: str, bars: List[Dict], before: Optional[date] = None) -> Dict[date, List[Dict]]:
    """Complete sessions (gaps filled) strictly before `before`, oldest first."""
    out = {}
    for d, day in sorted(sessions(mk, bars).items()):
        if before and d >= before:
            continue
        if day[-1] is None:                                    # a half day (or the feed stopped): not a full session
            continue
        f = filled(day)
        if f:
            out[d] = f
    return out
