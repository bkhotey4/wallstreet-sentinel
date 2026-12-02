"""台指選擇權 Put/Call 未平倉比的每日歷史（2026-11-30，待辦「put/call 燈號用寫死的 80／100／120%」）。

來源：臺灣期貨交易所「臺指選擇權 Put/Call 比」 https://www.taifex.com.tw/cht/3/pcRatio（POST queryStartDate／queryEndDate，
一次最多約一個月）。欄位：日期、賣權成交量、買權成交量、成交量比、賣權未平倉、買權未平倉、未平倉比（%）。
2018-01 起逐月補一次存起來（data_cache/econ_tw_pcr.json，只增不減），之後每天只補最近一個月。雲端（GitHub）連不到期交所網頁，
所以電腦端接力把歷史寫成 research_feed/tw_pcr_seed.json。台股頁的燈號改成「這個比值在自己歷史裡的百分位」。

讀法：Put/Call 未平倉比＝賣權（看跌保險）未平倉 ÷ 買權（看漲）未平倉。比值低＝買權相對多；但台灣的賣權常是法人避險或賣方收租，
不能直接讀成「市場看空」或「看多」，所以只說它在歷史的哪裡，不替它下多空結論。"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date, timedelta
from html import unescape
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR

from .exchange_cal import tpe_today as _tpe_today  # noqa: E402  Taipei date on UTC runners (12-02)
log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_tw_pcr.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_pcr_seed.json"
URL = "https://www.taifex.com.tw/cht/3/pcRatio"
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
FIRST = date(2018, 1, 1)
TTL = 6 * 3600


def parse(page: str) -> Dict[str, Dict]:
    """{'YYYY-MM-DD': {'oi': 未平倉比 %, 'vol': 成交量比 %, 'p': 賣權未平倉, 'c': 買權未平倉}} from one query page."""
    out = {}
    for r in re.findall(r"<tr.*?</tr>", page or "", re.S):
        c = [re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", x))).strip() for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
        m = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", c[0]) if len(c) >= 7 else None
        if not m:                                              # the page writes 2026/3/31 (no zero padding)
            continue
        try:
            out[f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"] = {
                "oi": float(c[6].replace(",", "")), "vol": float(c[3].replace(",", "")),
                "p": float(c[4].replace(",", "")), "c": float(c[5].replace(",", ""))}       # put / call open interest (口)
        except ValueError:
            continue
    return out


def _post(a: date, b: date) -> str:
    import requests
    r = requests.post(URL, data={"queryStartDate": a.strftime("%Y/%m/%d"), "queryEndDate": b.strftime("%Y/%m/%d")},
                      headers=UA, timeout=30)
    r.raise_for_status()
    return r.text


def _load(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def windows(have: Dict[str, Dict], today: date) -> List[tuple]:
    """Month-long query windows still missing (from 2018-01), newest last; the latest month is always re-read."""
    out, a = [], FIRST
    months = {k[:7] for k in have}
    while a <= today:
        b = min((a.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1), today)
        if a.strftime("%Y-%m") not in months or b >= today - timedelta(days=31):
            out.append((a, b))
        a = b + timedelta(days=1)
    return out


def refresh(force: bool = False, today: Optional[date] = None, post=None, pause: float = 1.0) -> Dict:
    d = _load(FILE)
    if not force and time.time() - float(d.get("ts") or 0) < TTL and d.get("days"):
        return with_seed(d)
    post = post or _post
    days = dict(d.get("days") or {})
    got = 0
    for a, b in windows(days, today or _tpe_today()):
        try:
            rows = parse(post(a, b))
        except Exception as e:  # noqa: BLE001
            log.info("TAIFEX put/call %s~%s: %s", a, b, e)
            continue
        if rows:
            days.update(rows)
            got += 1
        if pause:
            time.sleep(pause)                                  # one month per request, politely
    d = {"days": dict(sorted(days.items())), "ts": time.time(), **({"fetched": time.time()} if got else {"fetched": d.get("fetched")})}
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass
    return with_seed(d)


def with_seed(d: Dict) -> Dict:
    s = _load(SEED)
    if s.get("days") and max(s["days"]) > max(d.get("days") or {"": 0}):
        d = {**d, "days": {**(d.get("days") or {}), **s["days"]}, "fetched": s.get("fetched")}
    return d


def load() -> Dict:
    return with_seed(_load(FILE))


def write_seed(path=SEED) -> Dict:
    d = refresh()
    if d.get("days"):
        Path(path).write_text(json.dumps({"days": d["days"], "fetched": d.get("fetched")}, ensure_ascii=False, separators=(",", ":")),
                              encoding="utf-8")
    return d


def pctile(value: float, day: str, d: Optional[Dict] = None) -> Optional[Dict]:
    """Where `value` sits among the daily OI ratios before `day` (≥250 days of history), plus the median and the start year."""
    hist = [v["oi"] for k, v in ((d or load()).get("days") or {}).items() if k < day and v.get("oi") is not None]
    if len(hist) < 250:
        return None
    hist.sort()
    return {"p": sum(1 for v in hist if v < value) / len(hist) * 100, "med": hist[len(hist) // 2], "n": len(hist),
            "since": min(k for k in (d or load())["days"])[:4]}


def driver(day: str, d: Optional[Dict] = None, back: int = 21) -> Optional[Dict]:
    """11-30: which side moved the ratio — put and call open interest now vs about a month (`back` trading days) earlier.
    Open interest counts both the buyer and the writer, so this says which side grew, not who is betting which way."""
    days = (d or load()).get("days") or {}
    ks = [k for k in sorted(days) if k <= day and days[k].get("p") is not None]
    if len(ks) <= back or ks[-1] != day:
        return None
    a, b = days[ks[-1 - back]], days[ks[-1]]
    if not a.get("p") or not a.get("c"):
        return None
    return {"from": ks[-1 - back], "p0": a["p"], "c0": a["c"], "p1": b["p"], "c1": b["c"],
            "dp": (b["p"] / a["p"] - 1) * 100, "dc": (b["c"] / a["c"] - 1) * 100}
