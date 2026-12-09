"""USD/TWD official close: the Taipei interbank closing rate (台北外匯經紀 收盤, the number 中央社 reports), from the CBC
statistics API: primary = the daily open-data file FTDOpenData_Day (data.gov.tw 7232, updated each business day ~16:20 Taipei),
backfill = BP01D01 「我國與主要貿易對手通貨對美元之匯率」 (lags ~1 week); rows merged by date, the daily file wins.

Why (12-01 audit; 11/14, 11/21, 11/27, 11/28, 12/01): Yahoo's TWD=X daily bar is an offshore quote taken at another hour
and skips Taiwan dates, so the price strip and the AI write-ups said 台幣升 on days the official close was 貶.

* parse(j)            → [[YYYY-MM-DD, rate]] for the NT$ column (pure, tested)
* apply(qt, rows, …)  → the strip quote measured against official closes (pure, tested)
* overlay(s, rows)    → a TWD=X history with official closes on the dates they exist (pure, tested)
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from ..config import DATA_DIR
from ..health import HEALTH
from . import http

log = logging.getLogger(__name__)
FILE = DATA_DIR / "twd_official.json"
URL = "https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=BP01D01"   # backfill: lags ~1 week (12-09: ended 11-30)
# primary (12-09): data.gov.tw dataset 7232 「銀行間市場新臺幣對美元收盤匯率」, CBC open-data web API, the same 台北外匯經紀
# close, updated each business day (12-09 00:20 it already held 12-08 32.979). [{"日期": "YYYYMMDD", "NTD_USD": "32.979"}, …]
DAY_URL = "https://cpx.cbc.gov.tw/api/OpenData/FTDOpenData_Day"
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
TTL = 3600
KEEP = 800                                    # ~3 years of trading days
TPE = ZoneInfo("Asia/Taipei")
OPEN_H, CLOSE_H = 9, 16                       # Taipei interbank FX session 09:00–16:00
LABEL = "台北外匯收盤"


def _num(x) -> Optional[float]:
    try:
        v = float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return v if 10 < v < 100 else None        # a USD/TWD rate; anything else is a wrong column


def parse(j: Dict) -> List[List]:
    from .twmacro import cbc_columns, _period
    cols = cbc_columns(j)
    pick = [i for i, c in enumerate(cols) if any(k in c for k in ("新臺幣", "新台幣", "NTD", "NT$"))]
    i = (pick[0] if pick else 0) + 1           # dataSets rows: [date, col0, col1, …]
    out = {}
    for r in (j.get("data") or {}).get("dataSets") or []:
        if len(r) <= i:
            continue
        p, v = _period(r[0]), _num(r[i])
        if p and len(p) == 10 and v is not None:
            out[p] = v
    return [[k, out[k]] for k in sorted(out)][-KEEP:]


def parse_day(j) -> List[List]:
    """FTDOpenData_Day → [[YYYY-MM-DD, rate]] (pure, tested). Rows with a bad date or a non-rate value are dropped."""
    out = {}
    for r in j if isinstance(j, list) else []:
        if not isinstance(r, dict):
            continue
        d = str(r.get("日期") or "").strip().replace("/", "").replace("-", "")
        v = _num(r.get("NTD_USD"))
        if len(d) == 8 and d.isdigit() and v is not None:
            out[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = v
    return [[k, out[k]] for k in sorted(out)][-KEEP:]


def merge(day: List[List], backfill: List[List]) -> List[List]:
    """Union by date; the daily file wins where both have a date (pure, tested)."""
    out = {d: v for d, v in backfill or []}
    out.update({d: v for d, v in day or []})
    return [[k, out[k]] for k in sorted(out)][-KEEP:]


def load() -> List[List]:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except Exception:  # noqa: BLE001
        d = {}
    return d.get("rows") or []


async def refresh(force: bool = False) -> List[List]:
    d: Dict = {}
    try:
        d = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except Exception:  # noqa: BLE001
        pass
    if not force and time.time() - float(d.get("ts", 0)) < TTL and d.get("rows"):
        return d["rows"]
    day: List[List] = []
    try:
        day = parse_day(await http.get(DAY_URL, headers=UA, timeout=60, retries=1))
        if not day:
            raise ValueError("no rows in FTDOpenData_Day")
        HEALTH.ok("twd_official_day", len(day), every=TTL)
    except Exception as e:  # noqa: BLE001
        log.info("USD/TWD daily close (FTDOpenData_Day) failed: %s", e)
        HEALTH.fail("twd_official_day", e, every=TTL)
    try:
        try:
            back = parse(await http.get(URL, headers=UA, timeout=60, retries=1))
        except Exception as e:  # noqa: BLE001
            if not day:
                raise
            log.info("USD/TWD BP01D01 backfill failed (daily file used alone): %s", e)
            back = []
        rows = merge(day, back)
        if not rows:
            raise ValueError("no NT$ column in BP01D01 and no daily rows")
        d = {"ts": time.time(), "rows": rows}
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, FILE)
        HEALTH.ok("twd_official", len(rows), every=TTL)
    except Exception as e:  # noqa: BLE001
        log.info("USD/TWD official close failed: %s", e)
        HEALTH.fail("twd_official", e, every=TTL)
    return d.get("rows") or []


def mode(rows: List[List], now: Optional[datetime] = None, closed: Optional[Dict[str, str]] = None,
         ref: Optional[str] = None) -> Optional[str]:
    """"close" (show the latest official close), "live" (live price against it) or None (no usable official file).
    ref: the Yahoo data's own last date; more than a week apart from the official file → the two don't describe the same
    days (a test fixture, a frozen cache) and nothing is changed."""
    if len(rows) < 2:
        return None
    if ref and abs((datetime.fromisoformat(str(ref)[:10]) - datetime.fromisoformat(rows[-1][0])).days) > 7:
        return None
    loc = (now or datetime.now(timezone.utc)).astimezone(TPE)
    today = loc.date().isoformat()
    d1 = rows[-1][0]
    if (loc.date() - datetime.fromisoformat(d1).date()).days > 7:   # the file stopped updating: don't pin to an old close
        return None
    trading = loc.weekday() < 5 and today not in (closed or {})
    return "close" if d1 >= today or not trading or loc.hour < OPEN_H else "live"


def apply(qt: Optional[dict], rows: List[List], now: Optional[datetime] = None,
          closed: Optional[Dict[str, str]] = None) -> Optional[dict]:
    """The strip quote for TWD=X.
    * Today's official close is out, or the Taipei session has not started / is not trading today → the latest official
      close and its change from the one before (what 中央社 reports).
    * During the session or before today's close is published → the live price against the latest official close.
    Without official closes the Yahoo quote is returned unchanged."""
    if not qt or len(rows) < 2:
        return qt
    m = mode(rows, now, closed, ref=qt.get("asof"))
    if m is None:
        return qt
    (d1, v1), (_, v0) = rows[-1], rows[-2]
    if m == "close":
        return {**qt, "price": float(v1), "prev": float(v0), "chg_pct": (v1 / v0 - 1) * 100, "asof": d1,
                "src": "official", "src_label": LABEL}
    price = qt.get("price")
    if price is None:
        return qt
    return {**qt, "prev": float(v1), "chg_pct": (float(price) / v1 - 1) * 100, "prev_from": "official",
            "prev_date": d1, "src_label": f"即時，對 {d1[5:].replace('-', '/')} {LABEL}"}


def overlay(s: pd.Series, rows: List[List], now: Optional[datetime] = None,
            closed: Optional[Dict[str, str]] = None) -> pd.Series:
    """TWD=X history with each official close written on its date (dates Yahoo skipped are added), so the numbers
    dashboard's 1-day change is official close to official close.  A Yahoo bar after the last official date stays only
    while the strip shows the live price too (mode "live"), so both describe the same move."""
    m = mode(rows, now, closed, ref=s.index[-1].strftime("%Y-%m-%d") if len(s) else None)
    if m is None:
        return s
    off = pd.Series({pd.Timestamp(d): float(v) for d, v in rows}, dtype=float)
    first = off.index.min()
    keep = s[(s.index < first) | ((s.index > off.index.max()) & (m == "live"))] if len(s) else s
    # inside the official range only official dates remain: a Yahoo bar on a Taiwan holiday is not a Taiwan close
    out = pd.concat([keep, off]).sort_index()
    return out[~out.index.duplicated(keep="last")]
