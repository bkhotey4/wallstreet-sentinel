"""三大法人台指選擇權買賣權分計（2026-11-30）：誰在買、誰在賣買權與賣權。

為什麼要有：11 月 Put/Call 未平倉比掉到 2018 年以來最低（約 30～50%），單看比值會以為「大家都在押漲」。拆開看，
是投信（旗下基金與 ETF）賣出的買權從 5 月約 400 口增到 11-27 的 28,198 口，外資則淨買進買權——同一段時間外資台指期淨空單創
2018 年以來新高。來源：臺灣期貨交易所「三大法人-選擇權買賣權分計-依日期」下載
https://www.taifex.com.tw/cht/3/callsAndPutsDateDown（POST queryStartDate／queryEndDate／commodityId=TXO，CSV、MS950 編碼）。
2025-01 起逐月補一次（data_cache/econ_tw_opt_inst.json），之後每天補最近一個月；雲端連不到期交所網頁，所以電腦端接力寫
research_feed/tw_opt_inst_seed.json。未平倉＝還沒了結的口數；買方＝持有（付權利金），賣方＝賣出（收權利金、承擔義務）。"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR

from .exchange_cal import tpe_today as _tpe_today  # noqa: E402  Taipei date on UTC runners (12-02)
log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_tw_opt_inst.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_opt_inst_seed.json"
URL = "https://www.taifex.com.tw/cht/3/callsAndPutsDateDown"
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
FIRST = date(2025, 1, 1)
TTL = 6 * 3600
WHO = {"自營商": "dealer", "投信": "trust", "外資及陸資": "foreign"}
OPT_MULT, FUT_MULT = 50, 200          # 臺指選擇權每點 50 元；臺指期貨每點 200 元（期交所契約規格）


def parse(text: str) -> Dict[str, Dict]:
    """{'YYYY-MM-DD': {'trust': {'call': {'l': 買方未平倉, 's': 賣方未平倉}, 'put': {...}}, 'foreign': ..., 'dealer': ...}}"""
    out: Dict[str, Dict] = {}
    for r in csv.reader(io.StringIO(text or "")):
        if len(r) < 13 or not re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}", r[0].strip()) or r[3].strip() not in WHO:
            continue
        y, m, d = (int(x) for x in r[0].strip().split("/"))
        cp = r[2].strip().lower()
        if cp not in ("call", "put"):
            continue
        try:
            l, s = float(r[10].replace(",", "")), float(r[12].replace(",", ""))
        except ValueError:
            continue
        out.setdefault(f"{y}-{m:02d}-{d:02d}", {}).setdefault(WHO[r[3].strip()], {})[cp] = {"l": l, "s": s}
    return out


def _post(a: date, b: date) -> str:
    import requests
    r = requests.post(URL, data={"queryStartDate": a.strftime("%Y/%m/%d"), "queryEndDate": b.strftime("%Y/%m/%d"), "commodityId": "TXO"},
                      headers=UA, timeout=30)
    r.raise_for_status()
    return r.content.decode("cp950", errors="replace")


def _load(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def windows(have: Dict, today: date) -> List[tuple]:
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
    today = today or _tpe_today()
    for a, b in windows(days, today):
        rows = {}
        for back in range(4):                     # an end date with no data yet (today, a weekend) gets an error page
            end = b - timedelta(days=back)
            if end < a:
                break
            try:
                rows = parse(post(a, end))
            except Exception as e:  # noqa: BLE001
                log.info("TAIFEX options by investor %s~%s: %s", a, end, e)
                rows = {}
            if rows or b < today - timedelta(days=3):
                break
        if rows:
            days.update(rows)
            got += 1
        if pause:
            time.sleep(pause)
    d = {"days": dict(sorted(days.items())), "ts": time.time(), "fetched": time.time() if got else d.get("fetched")}
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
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


def view(d: Optional[Dict] = None, back: int = 21) -> Optional[Dict]:
    """Latest day and about a month earlier: 投信 calls written, 外資 net calls / puts, and the same day's 外資 futures net."""
    days = (d or load()).get("days") or {}
    ks = sorted(k for k, v in days.items() if (v.get("trust") or {}).get("call") and (v.get("foreign") or {}).get("call"))
    if len(ks) <= back:
        return None
    a, b = days[ks[-1 - back]], days[ks[-1]]
    g = lambda x, who, cp, k: ((x.get(who) or {}).get(cp) or {}).get(k)   # noqa: E731
    first = next((k for k in ks if (g(days[k], "trust", "call", "s") or 0) > 0), ks[0])
    return {"day": ks[-1], "from": ks[-1 - back], "since": first,
            "trust_cs": g(b, "trust", "call", "s"), "trust_cs0": g(a, "trust", "call", "s"), "trust_cs_first": g(days[first], "trust", "call", "s"),
            "for_cn": (g(b, "foreign", "call", "l") or 0) - (g(b, "foreign", "call", "s") or 0),
            "for_cn0": (g(a, "foreign", "call", "l") or 0) - (g(a, "foreign", "call", "s") or 0),
            "for_pn": (g(b, "foreign", "put", "l") or 0) - (g(b, "foreign", "put", "s") or 0)}


def line(v: Optional[Dict], call_total: Optional[float] = None, fut_net: Optional[float] = None) -> str:
    """One plain paragraph for the 台灣籌碼頁 (facts first; the synthetic-put reading is labelled as a reading)."""
    if not v or v.get("trust_cs") is None:
        return ""
    share = f"，約占全市場買權未平倉的 {v['trust_cs'] / call_total * 100:.0f}%" if call_total else ""
    out = (f"誰在賣買權？投信（旗下基金與 ETF）的台指買權賣方未平倉有 {v['trust_cs']:,.0f} 口{share}；{v['from'][5:]} 是 {v['trust_cs0']:,.0f} 口"
           f"（{v['since'][:7]} 時 {v['trust_cs_first']:,.0f} 口）。外資買權淨{'多' if v['for_cn'] >= 0 else '空'} {abs(v['for_cn']):,.0f} 口"
           f"（{v['from'][5:]} 淨{'多' if v['for_cn0'] >= 0 else '空'} {abs(v['for_cn0']):,.0f} 口）、賣權淨{'多' if v['for_pn'] >= 0 else '空'} {abs(v['for_pn']):,.0f} 口。")
    if call_total and v["trust_cs"] / call_total >= 0.25:
        out += "Put/Call 比創新低，很大一塊是投信在賣買權（收權利金的基金或 ETF 常這樣做），不是市場一面倒看漲。"
    if fut_net is not None and fut_net < 0 and v["for_cn"] > 0:
        eq = v["for_cn"] * OPT_MULT / FUT_MULT
        out += (f"外資也淨買進買權，但規模小：{v['for_cn']:,.0f} 口買權（每口 {OPT_MULT} 元×指數）只相當於約 {eq:,.0f} 口台指期"
                f"（每口 {FUT_MULT} 元×指數），是 {abs(fut_net):,.0f} 口期貨淨空單的 {eq / abs(fut_net) * 100:.0f}%；"
                "所以外資的期貨空單大部分不是被買權抵掉的「保險組合」，仍是空方部位或其他現貨部位的避險。")
    return out
