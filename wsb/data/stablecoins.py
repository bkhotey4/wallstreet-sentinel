"""美元穩定幣（2026-12-06）：DefiLlama 的流通量與價格（免費、不用金鑰）。

比特幣 12 月初跌到兩年低點時，穩定幣總量 30 天少了 4.5%（2017 年以來最急的 2%），但站上只有一行「30 日變化」，
沒說這代表什麼、會不會傳到美國短債。這裡抓三份：
- stablecoins?includePrices=true：每一種美元穩定幣現在的流通量、一個月前的流通量、市價
- stablecoincharts/all：全部穩定幣合計的每日歷史（2017 起）
- stablecoinprices：每日市價歷史（看泰達幣、USDC 偏離 1 美元有多罕見）
快取 data_cache/stablecoins.json，6 小時更新一次；抓失敗或資料太短就保留舊的。"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date, datetime, timezone
from typing import Dict, List, Optional

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "stablecoins.json"
TTL = 6 * 3600
BASE = "https://stablecoins.llama.fi"
HDR = {"User-Agent": "wallstreet-sentinel/1.0 (public research site)"}
PEG_IDS = {"tether": "USDT", "usd-coin": "USDC"}


def _d(ts) -> str:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat()


def parse_coins(js: Dict, n: int = 8) -> List[Dict]:
    out = []
    for x in (js or {}).get("peggedAssets") or []:
        if x.get("pegType") != "peggedUSD":
            continue
        now = ((x.get("circulating") or {}).get("peggedUSD") or 0) / 1e9
        prev = ((x.get("circulatingPrevMonth") or {}).get("peggedUSD") or 0) / 1e9
        try:
            px = float(x["price"]) if x.get("price") is not None else None
        except (TypeError, ValueError):
            px = None
        out.append({"sym": x.get("symbol") or "", "name": x.get("name") or "", "now": round(now, 3), "prev": round(prev, 3),
                    "price": px, "mech": x.get("pegMechanism") or ""})
    out.sort(key=lambda r: -r["now"])
    return out[:n]


def parse_hist(js) -> List[List]:
    """[[YYYY-MM-DD, total $bn]] oldest first."""
    out = []
    for x in js or []:
        v = ((x.get("totalCirculatingUSD") or {}).get("peggedUSD") or 0) / 1e9
        if v > 0:
            out.append([_d(x["date"]), round(v, 3)])
    return out


def parse_peg(js) -> List[List]:
    """[[YYYY-MM-DD, USDT price, USDC price]]."""
    out = []
    for x in js or []:
        p = x.get("prices") or {}
        if p.get("tether") is not None:
            out.append([_d(x["date"]), round(float(p["tether"]), 5),
                        round(float(p["usd-coin"]), 5) if p.get("usd-coin") is not None else None])
    return out


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def _get(path: str):
    import requests
    r = requests.get(BASE + path, headers=HDR, timeout=40)
    r.raise_for_status()
    return r.json()


def refresh(force: bool = False, get=None) -> Dict:
    d = load()
    if not force and time.time() - float(d.get("ts") or 0) < TTL and d.get("hist"):
        return d
    if get is None and os.environ.get("WSB_OFFLINE"):
        return d
    get = get or _get
    new = dict(d)
    for key, path, fn, need in (("coins", "/stablecoins?includePrices=true", parse_coins, 3),
                                ("hist", "/stablecoincharts/all", parse_hist, 500),
                                ("peg", "/stablecoinprices", parse_peg, 500)):
        try:
            v = fn(get(path))
            if len(v) >= need:
                new[key] = v
        except Exception as e:  # noqa: BLE001
            log.info("stablecoins %s: %s", key, e)
    if new.get("hist"):
        new["ts"] = time.time()
        try:
            FILE.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return new


def _rank(vals: List[float], v: float) -> float:
    lo = sum(1 for x in vals if x < v)
    eq = sum(1 for x in vals if x == v)
    return (lo + eq / 2) / len(vals) * 100


def view(d: Optional[Dict] = None) -> Optional[Dict]:
    d = d if d is not None else load()
    h = d.get("hist") or []
    if len(h) < 400:
        return None
    vals = [v for _, v in h]
    ch = [(h[i][0], vals[i] / vals[i - 30] - 1) for i in range(30, len(h)) if vals[i - 30] > 5]
    cur = ch[-1][1]
    yr = h[-365:]
    pk = max(yr, key=lambda r: r[1])
    worst = min(ch, key=lambda r: r[1])
    out = {"asof": h[-1][0], "total": vals[-1], "chg30": cur * 100, "chg30_bn": vals[-1] - vals[-31],
           "pct30": _rank([c for _, c in ch], cur), "peak": pk, "from_peak": vals[-1] - pk[1],
           "worst": [worst[0], worst[1] * 100], "since": h[0][0][:4], "coins": d.get("coins") or [], "ts": d.get("ts")}
    pg = d.get("peg") or []
    if len(pg) > 300:
        for j, sym in ((1, "USDT"), (2, "USDC")):
            ser = [abs(r[j] - 1) for r in pg if r[j] is not None]
            last = [r for r in pg if r[j] is not None][-1]
            dv = abs(last[j] - 1)
            out[sym] = {"price": last[j], "dev": dv * 100, "pct": _rank(ser, dv), "asof": last[0],
                        "max": max(ser) * 100}
    return out
