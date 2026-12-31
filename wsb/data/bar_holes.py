"""Missing daily bars inside a bulk Yahoo download (12-24).

At 08:25 on 12-24 Yahoo's bulk download had 12-21 and 12-23 for 202 of 203 US stocks but no 12-22 (it was back an hour later).
Saved as it was, the last two closes were two sessions apart, so Cadence's −13.9 % of 12-22 read as −13.6 % "on 12-23" (that
day it rose 0.3 %).  `find` names such holes, `repair` fills them from the previous cache, then from one more small download.
A holiday or a halted stock is not filled: nothing has a price for that day."""
from __future__ import annotations

import logging
from typing import Callable, Dict, List, Optional, Tuple

import pandas as pd

from . import freshness as F

log = logging.getLogger(__name__)
LOOK_BACK = 10                          # calendar rows at the end of the frame that are checked
MARKETS = ("us", "tw", "hk", "jp")       # exchange-traded series only: FX, futures and crypto keep other days
SETTLE_S = 1800                         # a cached bar counts as a close when it was saved this long after the session ended


def find(cl: pd.DataFrame, look_back: int = LOOK_BACK) -> Dict[pd.Timestamp, List[str]]:
    """{session: [symbols with a close before and after that day but none on it]}, for days their market was open: the
    exchange calendar says so (US, Taiwan) and at least one other name of that market has a price that day, or, when a whole
    market is blank, the calendar alone decides."""
    out: Dict[pd.Timestamp, List[str]] = {}
    if cl is None or cl.empty:
        return out
    by: Dict[str, List[str]] = {}
    for c in cl.columns:
        mk = F.market_of(str(c))
        if mk in MARKETS:
            by.setdefault(mk, []).append(c)
    for i in range(max(1, len(cl) - look_back), len(cl) - 1):
        d = cl.index[i]
        if d.weekday() >= 5:
            continue
        for mk, cols in by.items():
            shut = F.closed_days(mk, d.year)
            if d.strftime("%Y-%m-%d") in shut:
                continue
            row = cl[cols].iloc[i]
            if not row.notna().any() and not shut:           # no calendar for this market and nobody traded: a holiday
                continue
            gone = [c for c in cols if pd.isna(row[c])]
            if not gone:
                continue
            before, after = cl[gone].iloc[:i].notna().any(), cl[gone].iloc[i + 1:].notna().any()
            hit = [c for c in gone if before[c] and after[c]]
            if hit:
                out.setdefault(d, []).extend(hit)
    return out


def _session_over(sym: str, d: pd.Timestamp, ts: float) -> bool:
    """Was a cache saved at `ts` written after sym's session of day d had closed (so its bar is a close, not a live price)?"""
    tz, _open, close, _wk = F.MARKETS[F.market_of(sym)]
    end = pd.Timestamp(year=d.year, month=d.month, day=d.day, hour=close.hour, minute=close.minute, tz=tz).timestamp()
    return ts >= end + SETTLE_S


def _copy(dst: pd.DataFrame, src: pd.DataFrame, d: pd.Timestamp, sym: str) -> bool:
    """dst[sym] on day d from src, on dst's price basis (a dividend or split between the two downloads moves the old bars)."""
    if src is None or src.empty or sym not in src.columns or d not in src.index:
        return False
    v = src.at[d, sym]
    a, b = dst[sym].loc[dst.index < d].dropna(), src[sym].loc[src.index < d].dropna()
    both = a.index.intersection(b.index)
    if pd.isna(v) or not len(both) or not float(b[both[-1]]):
        return False
    dst.at[d, sym] = float(v) * float(a[both[-1]]) / float(b[both[-1]])
    return True


def repair(cl: pd.DataFrame, old: Optional[pd.DataFrame], old_ts: float,
           fetch: Optional[Callable[[List[str]], pd.DataFrame]] = None) -> Tuple[pd.DataFrame, Dict[pd.Timestamp, List[str]], int]:
    """→ (frame with the holes filled, holes still open, cells filled).  `fetch(symbols)` returns closes for the last days and
    is called at most once, only for what the previous cache could not fill."""
    holes = find(cl)
    if not holes:
        return cl, {}, 0
    cl, n = cl.copy(), 0
    for d, syms in holes.items():
        for s in syms:
            n += bool(old is not None and _session_over(s, d, old_ts) and _copy(cl, old, d, s))
    left = find(cl)
    if left and fetch is not None:
        try:
            got = fetch(sorted({s for v in left.values() for s in v}))
            for d, syms in left.items():
                for s in syms:
                    n += _copy(cl, got, d, s)
        except Exception as e:  # noqa: BLE001
            log.warning("missing daily bars: second download failed: %s", e)
        left = find(cl)
    log.warning("daily bars missing from Yahoo's bulk download: %d filled, %d still open (%s)", n, sum(map(len, left.values())),
                ", ".join(f"{d:%m-%d}×{len(v)}" for d, v in holes.items()))
    return cl, left, n


def spans_hole(cl: pd.DataFrame, holes: Dict[pd.Timestamp, List[str]], sym: str) -> bool:
    """True when sym's last two closes have a missing session between them, so their change is not one day's move."""
    s = cl[sym].dropna()
    return len(s) >= 2 and any(sym in v and s.index[-2] < d < s.index[-1] for d, v in holes.items())


LATE_SHARE = 0.5


def late(cl: pd.DataFrame, now: float) -> List[str]:
    """Symbols of a market where at least half the names lack the newest finished session (12-24: the site's US closes still
    ended on 12-22 seven hours after the 12-23 close).  A few names behind their market are halted or delisted, not late."""
    from datetime import datetime, timezone
    when, out, by = datetime.fromtimestamp(now, timezone.utc), [], {}
    for c in cl.columns:
        mk = F.market_of(str(c))
        if mk in MARKETS:
            by.setdefault(mk, []).append(c)
    for cols in by.values():
        d = pd.Timestamp(F.expected_bar(str(cols[0]), when))
        if not F.closed_days(F.market_of(str(cols[0])), d.year):   # no holiday calendar (HK, Japan): a holiday would look late
            continue
        if not _session_over(str(cols[0]), d, now):              # today's session is still open: yesterday is the newest close
            continue
        behind = [c for c in cols if (cl[c].last_valid_index() or d) < d]
        if len(behind) >= LATE_SHARE * len(cols):
            out += behind
    return out


def _newest_from_cache(cl: pd.DataFrame, names: List[str], old: pd.DataFrame, old_ts: float) -> pd.DataFrame:
    days = [d for d in old.index[-LOOK_BACK:] if d > cl.index[0]]
    cl = cl.reindex(cl.index.union(pd.DatetimeIndex(days))).sort_index()
    for s in [x for x in names if x in old.columns]:
        last = cl[s].last_valid_index()
        for d in days:
            if last is not None and d > last and _session_over(s, d, old_ts):
                _copy(cl, old, d, s)
    return cl.dropna(how="all")


def catch_up(cl: pd.DataFrame, now: float, fetch: Callable[[List[str]], pd.DataFrame], old: Optional[pd.DataFrame] = None,
             old_ts: float = 0.0) -> Tuple[pd.DataFrame, List[str]]:
    """→ (frame with the newest finished session added where the previous cache or a second, smaller download has it, names
    still behind).  12-31: every night from about 00:45 to 05:00 Taipei Yahoo's bulk file drops the day's Taiwan bar again; the
    cache already held that close, but was thrown away, so 60 Taiwan names went back one day and every build downloaded all again."""
    names = late(cl, now)
    if not names:
        return cl, []
    if old is not None and not old.empty:
        cl = _newest_from_cache(cl, names, old, old_ts)
        n, names = len(names), late(cl, now)
        if not names:
            log.info("newest daily bar missing for %d names: kept from the previous download", n)
            return cl, []
    try:
        got = fetch(names)
    except Exception as e:  # noqa: BLE001
        log.warning("newest daily bar missing: second download failed: %s", e)
        return cl, names
    cl = cl.reindex(cl.index.union(got.index[got.index > cl.index[0]])).sort_index() if not got.empty else cl.copy()
    for s in [x for x in names if x in got.columns]:
        last = cl[s].last_valid_index()
        for d in got.index[got[s].notna()]:
            if last is None or d > last:
                _copy(cl, got, d, s)
    left = late(cl, now)
    log.warning("newest daily bar missing for %d names: %d still behind after a second download", len(names), len(left))
    return cl, left
