"""上市市值集中度與外資持股（2026-12-04，待辦 #207／#208）：台積電占上市總市值多少、外資持有的市值占多少。

證交所沒有免費的「每日總市值」或「外資持股市值比重」API，這裡用兩張官方日表自己算：
  * 外資及陸資投資持股統計 MI_QFIIS（selectType=ALLBUT0999）：每檔的發行股數、全體外資及陸資持有股數；
  * 每日收盤行情 MI_INDEX（type=ALLBUT0999）：每檔收盤價。
只算 4 碼、1–9 開頭的普通股（不含 ETF、特別股、權證）。市值＝發行股數 × 收盤價；外資市值＝外資持股數 × 收盤價。
這是本站自算，和證交所月報的官方數字可能差一點（發行股數口徑、特別股），趨勢可比。

一天要兩次請求，所以歷史只取每月最後一個交易日（2018 年起），加上最近一天。快取 data_cache/econ_tw_mktcap.json；
雲端可能被證交所擋，電腦端接力把結果寫成 research_feed/tw_mktcap_seed.json。"""
from __future__ import annotations

import calendar
import json
import logging
import os
import re
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR
from .exchange_cal import tpe_today as _tpe_today
from .tw_preopen import HDR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_tw_mktcap.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_mktcap_seed.json"
U_Q = "https://www.twse.com.tw/rwd/zh/fund/MI_QFIIS"
U_PX = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
PAGE = "https://www.twse.com.tw/zh/trading/foreign/mi-qfiis.html"
FIRST = date(2018, 1, 1)
TTL = 6 * 3600
COMMON = re.compile(r"[1-9]\d{3}")


def _f(s) -> Optional[float]:
    s = str(s).replace(",", "").strip()
    try:
        return float(s) if s and s not in ("--", "-") else None
    except ValueError:
        return None


def compute(qfiis: Dict, mi: Dict) -> Optional[Dict]:
    """The two official tables of one day → {cap_bn (億元), tsmc_pct, foreign_pct, n}; None when either table is empty."""
    rows = (qfiis or {}).get("data") or []
    px_tab = next((t for t in (mi or {}).get("tables") or [] if "每日收盤行情" in str(t.get("title") or "")), None)
    if not rows or not px_tab:
        return None
    flds = px_tab.get("fields") or []
    ci = flds.index("收盤價") if "收盤價" in flds else 8
    px = {r[0]: _f(r[ci]) for r in px_tab.get("data") or [] if len(r) > ci}
    qf = (qfiis.get("fields") or [])
    si = qf.index("發行股數") if "發行股數" in qf else 3
    fi = qf.index("全體外資及陸資持有股數") if "全體外資及陸資持有股數" in qf else 5
    cap = fcap = 0.0
    tsmc, n = None, 0
    for r in rows:
        c = str(r[0]).strip()
        if not COMMON.fullmatch(c) or len(r) <= max(si, fi):
            continue
        p, sh, fs = px.get(c), _f(r[si]), _f(r[fi])
        if not p or not sh:
            continue
        cap += sh * p
        fcap += (fs or 0.0) * p
        n += 1
        if c == "2330":
            tsmc = sh * p
    if n < 500 or not cap or tsmc is None:
        return None
    return {"cap_bn": round(cap / 1e8), "tsmc_pct": round(tsmc / cap * 100, 2), "foreign_pct": round(fcap / cap * 100, 2), "n": n}


def _get(day: date) -> Optional[Dict]:
    import requests
    d = day.strftime("%Y%m%d")
    q = requests.get(U_Q, params={"response": "json", "date": d, "selectType": "ALLBUT0999"}, headers=HDR, timeout=40)
    q.raise_for_status()
    qj = q.json()
    if qj.get("stat") != "OK":
        return None
    time.sleep(2.5)
    m = requests.get(U_PX, params={"response": "json", "date": d, "type": "ALLBUT0999"}, headers=HDR, timeout=40)
    m.raise_for_status()
    return compute(qj, m.json())


def _load(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    d, s = _load(FILE), _load(SEED)
    days = {**(s.get("days") or {}), **(d.get("days") or {})}
    return {**d, "days": dict(sorted(days.items()))}


def todo(have: Dict, tried: Dict, today: date, start: date = FIRST) -> List[date]:
    """Newest first: the latest weekdays (up to 5 back) until one has data, then for every month without a value its last
    weekdays from the month end backwards (holidays are tried once and skipped)."""
    out: List[date] = []
    a = today
    for _ in range(7):
        if a.weekday() < 5:
            if a.isoformat() in have:
                break
            if a.isoformat() not in tried or a >= today - timedelta(days=1):
                out.append(a)
        a -= timedelta(days=1)
    months = {k[:7] for k in have}
    y, m = today.year, today.month
    while (y, m) >= (start.year, start.month):
        ym = f"{y}-{m:02d}"
        if ym not in months and (y, m) != (today.year, today.month):
            last = date(y, m, calendar.monthrange(y, m)[1])
            k = 0
            while k < 14 and last.month == m:              # 2025-01: LNY closed 01-23…01-31
                if last.weekday() < 5 and last.isoformat() not in tried:
                    out.append(last)
                    break
                last -= timedelta(days=1)
                k += 1
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def refresh(force: bool = False, max_n: int = 4, pause: float = 3.0, today: Optional[date] = None, get=None) -> Dict:
    d = _load(FILE)
    now = time.time()
    if not force and now - float(d.get("ts") or 0) < TTL and d.get("days"):
        return load()
    if get is None and os.environ.get("WSB_OFFLINE"):
        return load()
    get = get or _get
    today = today or _tpe_today()
    days, tried = dict(d.get("days") or {}), dict(d.get("tried") or {})
    have = {**(_load(SEED).get("days") or {}), **days}
    got = 0
    for i, day in enumerate(todo(have, tried, today)[:max_n]):
        if i and pause:
            time.sleep(pause)
        k = day.isoformat()
        try:
            v = get(day)
        except Exception as e:  # noqa: BLE001
            log.info("TWSE market cap %s: %s", k, e)
            continue
        tried[k] = now
        if v:
            days[k] = v
            have[k] = v
            got += 1
            if got % 10 == 0:
                _save(days, tried, now, now)
    _save(days, tried, now, now if got else d.get("fetched"))
    return load()


def _save(days: Dict, tried: Dict, now: float, fetched) -> None:
    tried = {k: t for k, t in tried.items() if k not in days}
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"days": dict(sorted(days.items())), "tried": tried, "ts": now, "fetched": fetched},
                                  ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass


def write_seed(path=SEED) -> int:
    d = load()
    if len(d["days"]) < 60:                       # a wiped PC cache must not overwrite the 2018+ seed with a stub
        return len(d["days"])
    Path(path).write_text(json.dumps({"days": d["days"], "fetched": d.get("fetched")}, ensure_ascii=False, separators=(",", ":")),
                          encoding="utf-8")
    return len(d["days"])


def view(d: Optional[Dict] = None) -> Dict:
    """Latest value, a month-end series and where today sits in its own history since 2018 (percentile of month ends)."""
    days = (d or load()).get("days") or {}
    if not days:
        return {}
    last_k = max(days)
    last = days[last_k]
    by_m: Dict[str, tuple] = {}
    for k, v in days.items():
        by_m[k[:7]] = (k, v)                      # the latest day of each month
    ms = [by_m[m] for m in sorted(by_m)]
    out = {"date": last_k, **last, "since": min(days)[:4], "n_m": len(ms),
           "tsmc": [(k, v["tsmc_pct"]) for k, v in ms], "foreign": [(k, v["foreign_pct"]) for k, v in ms]}
    for key in ("tsmc", "foreign"):
        xs = [y for k, y in out[key] if k < last_k]
        if len(xs) >= 24:
            out[key + "_p"] = sum(x < last[key + "_pct"] for x in xs) / len(xs) * 100
            out[key + "_min"], out[key + "_max"] = min(out[key], key=lambda t: t[1]), max(out[key], key=lambda t: t[1])
        y1 = [y for k, y in out[key] if k[:7] == f"{int(last_k[:4]) - 1}{last_k[4:7]}"]
        out[key + "_1y"] = y1[0] if y1 else None
    return out


if __name__ == "__main__":                       # one-off backfill on the PC: python -m wsb.data.tw_mktcap
    logging.basicConfig(level=logging.INFO)
    r = refresh(force=True, max_n=200, pause=3.0)
    print(len(r["days"]), min(r["days"] or {"-": 0}), max(r["days"] or {"-": 0}))
