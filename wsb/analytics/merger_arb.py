"""併購套利監測：宣布被收購的美股，市價離收購價還差多少、市場算出來談成的機率多高（2026-12-21，SK 選「19 項分批做」的第 5 項）。

找案子（免費、全自動）：SEC 最新申報清單裡的併購委託書（DEFM14A、PREM14A）與公開收購（SC TO-T、SC 14D9，取「被收購方」那一筆），
只留有股票代號的美股。每個新案子讀一次主文件的前 25 萬字，抓條件：
  現金「$X.XX in cash」／「$X.XX per Share, net to the seller in cash」，換股「0.XXXX of a share of」＋收購方代號「(NYSE: XXX)」，
  預計完成時間「expected to close in the first quarter of 2027」。抓不到條件的（SPAC 合併、資產出售、條件太複雜）不列，寫在備註。
每檔目標公司（和換股時的收購方）一年日線，6 小時更新一次：
  價差＝收購價值 ÷ 現價 − 1；年化＝照預計完成日換算；
  市場隱含談成機率（只算全現金案；換股案的價值跟著收購方股價動，只看價差）＝（現價 − 宣布前價格）÷（收購價值 − 宣布前價格）。宣布前價格＝第一次看到申報前 120 天內單日漲最多那天的前一天收盤。
  這是華爾街套利交易員的標準算法：談不成時股價大概回到宣布前，所以現價落在兩者之間的位置就是市場給的機率（沒算資金成本）。
案子結束：目標股票 10 個交易日沒有新價格（多半是已經下市完成）或價格回到宣布前附近（談破），記下結果，之後拿來對隱含機率打分數。
快取 data_cache/earn_deals.json。統計描述，不是買賣建議。
"""
from __future__ import annotations

import asyncio
import html as _html
import json
import logging
import os
import re
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "earn_deals.json"
FEEDS = {"PREM14A": 1, "SC TO-T": 1, "SC 14D9": 1}
FORMS = {"DEFM14A", "PREM14A", "SC TO-T", "SC TO-T/A", "SC 14D9", "SC 14D9/A"}
NEW_PER_BUILD = 3
PX_EVERY_H = 6
PX_PER_BUILD = 30
MAX_CHARS = 250_000
KEEP_DAYS = 400

_CASH = [re.compile(r"\$\s?(\d{1,4}(?:\.\d{1,4})?)\s+(?:per share\s+)?in cash", re.I),
         re.compile(r"\$\s?(\d{1,4}(?:\.\d{1,4})?)\s+per\s+share,?\s+net to the (?:seller|holder)s?\s+in cash", re.I),
         re.compile(r"\$\s?(\d{1,4}(?:\.\d{1,4})?)\s+per\s+share\s+in cash", re.I)]
_RATIO = re.compile(r"(\d{0,2}\.\d{2,5})\s+(?:of\s+a\s+share\s+of\s+|shares?\s+(?:\([^)]{0,90}\)\s+)?of\s+)?"
                    r"(?:[A-Z][\w&.'\- ]{1,40}?\s)?(?:class [a-z] )?common (?:stock|shares)", re.I)
_TICK = re.compile(r"\((?:NYSE(?: American)?|NASDAQ|Nasdaq)(?:\s+Global Select Market|\s+Global Market|\s+Capital Market)?\s*:\s*“?\"?([A-Z]{1,5}(?:\.[A-Z])?)\"?”?\)")
_SYM = re.compile(r"(?:under the|trading|ticker) (?:trading |ticker )?symbols? [“\"]([A-Z]{1,5}(?:\.[A-Z])?)[.,]?[”\"]")
_CLOSE = re.compile(r"(?:expected|anticipated) to (?:close|be completed|be consummated|occur)[^.]{0,120}?"
                    r"((?:first|second|third|fourth) (?:calendar )?(?:quarter|half) of (?:calendar (?:year )?)?20\d\d|(?:early|mid|late)[- ]20\d\d|end of 20\d\d)", re.I)
_SPAC = re.compile(r"trust account|business combination", re.I)
Q_END = {"first quarter": (3, 31), "second quarter": (6, 30), "third quarter": (9, 30), "fourth quarter": (12, 31),
         "first half": (6, 30), "second half": (12, 31), "early": (3, 31), "mid": (6, 30), "late": (12, 31), "end of": (12, 31)}


def _text(h: str) -> str:
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h[:MAX_CHARS * 4])
    t = _html.unescape(re.sub(r"<[^>]+>", " ", h))
    return re.sub(r"\s+", " ", t)[:MAX_CHARS]


def close_date(phrase: str) -> Optional[str]:
    p = phrase.lower()
    y = re.search(r"20\d\d", p)
    if not y:
        return None
    for k, (m, d) in Q_END.items():
        if k in p:
            return date(int(y.group(0)), m, d).isoformat()
    return None


def parse_terms(raw_html: str, target_sym: str = "") -> Optional[Dict]:
    """Deal terms from a merger proxy / tender offer document; None when there is nothing reliable to price."""
    t = _text(raw_html)
    spac_hits = len(_SPAC.findall(t[:60000]))
    cash = Counter()
    for rx in _CASH:
        for v in rx.findall(t):
            x = float(v)
            if 0.05 <= x <= 5000:
                cash[x] += 1
    ratio = Counter(float(v) for v in _RATIO.findall(t) if 0.001 <= float(v) <= 20)
    ticks = Counter(x for x in _TICK.findall(t) + _SYM.findall(t) if x != target_sym)
    cl = Counter(c.lower() for c in _CLOSE.findall(t))
    out: Dict = {"cash": None, "ratio": None, "acq": None, "close": None, "close_txt": None, "spac": spac_hits >= 8}
    if out["spac"]:
        return None
    if cash:
        out["cash"] = cash.most_common(1)[0][0]
    if ratio and ratio.most_common(1)[0][1] >= 2 and ticks:
        out["ratio"] = ratio.most_common(1)[0][0]
        out["acq"] = ticks.most_common(1)[0][0]
    if out["cash"] is None and out["ratio"] is None:
        return None
    if cl:
        out["close_txt"] = cl.most_common(1)[0][0]
        out["close"] = close_date(out["close_txt"])
    i = max(t.find("in cash"), 0)
    out["snip"] = t[max(0, i - 220):i + 80].strip() if i else ""
    out["kind"] = "cash" if out["ratio"] is None else ("stock" if out["cash"] is None else "mixed")
    return out


def pre_price(ts: List[int], px: List[Optional[float]], first_seen: int) -> Optional[Tuple[float, str]]:
    """Close before the biggest one-day jump in the 120 days before the first filing we saw (the announcement)."""
    rows = [(t, p) for t, p in zip(ts, px) if p]
    lo = first_seen - 120 * 86400
    best = None
    for (t0, p0), (t1, p1) in zip(rows, rows[1:]):
        if lo <= t1 <= first_seen + 86400:
            j = p1 / p0 - 1
            if best is None or j > best[0]:
                best = (j, p0, t0)
    if not best or best[0] < 0.03:
        return None
    return best[1], datetime.fromtimestamp(best[2], timezone.utc).date().isoformat()


def metrics(d: Dict, today: date) -> Optional[Dict]:
    px = d.get("px")
    if not px:
        return None
    value = (d["terms"].get("cash") or 0.0)
    if d["terms"].get("ratio"):
        ap = d.get("acq_px")
        if not ap:
            return None
        value += d["terms"]["ratio"] * ap
    if value <= 0:
        return None
    spread = value / px - 1
    cd = d["terms"].get("close")
    days = None
    if cd:
        days = max(14, (date.fromisoformat(cd) - today).days)
    ann = (1 + spread) ** (365 / days) - 1 if days and spread > -0.9 else None
    pre = d.get("pre")
    prob = None
    if pre and value > pre * 1.02 and d["terms"].get("kind") == "cash":      # stock deals move with the buyer: spread only
        prob = min(1.0, max(0.0, (px - pre) / (value - pre)))
    return {"value": value, "spread": spread, "days": days, "ann": ann, "prob": prob}


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def _save(st: Dict) -> None:
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE)


async def _chart(sym: str) -> Optional[Tuple[List[int], List[Optional[float]]]]:
    from ..data import http
    js = await http.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1y&interval=1d", timeout=15, retries=1)
    r = ((js or {}).get("chart") or {}).get("result") or []
    if not r:
        return None
    return r[0].get("timestamp") or [], (r[0].get("indicators") or {}).get("quote", [{}])[0].get("close") or []


async def _doc(url: str) -> str:
    from ..data import http
    from ..data.tenq import SEC_HDR
    idx = await http.get(url, kind="text", headers=SEC_HDR, timeout=20, retries=1)
    links = re.findall(r'href="(/Archives/edgar/data/[^"]+\.htm)"', idx)
    if not links:
        return ""
    return await http.get("https://www.sec.gov" + links[0], kind="text", headers=SEC_HDR, timeout=40, retries=0)


def _outcome(d: Dict, ts: List[int], px: List[Optional[float]], now: float) -> Optional[str]:
    rows = [(t, p) for t, p in zip(ts, px) if p]
    if not rows:
        return None
    if now - rows[-1][0] > 15 * 86400:
        return "done"                                   # stopped trading: usually the deal closed and the stock delisted
    pre = d.get("pre")
    m = d.get("m") or {}
    if pre and m.get("value") and rows[-1][1] <= pre * 1.03 and now - d.get("first", now) > 20 * 86400:
        return "broken"
    return None


async def refresh(radar: Optional[Dict] = None, budget_s: float = 40) -> Dict:
    from ..data.edgar_holdings import ticker_map
    from ..data.tenq import by_cik, page_current
    t0, now = time.time(), time.time()
    st = load()
    deals, last = st.setdefault("deals", {}), st.setdefault("last", {})
    try:
        ck = by_cik(await ticker_map())
    except Exception as e:  # noqa: BLE001
        log.warning("deals: SEC ticker map: %s", e)
        return st
    rows: List[Dict] = []
    for t, pages in FEEDS.items():
        if time.time() - t0 > budget_s * 0.3:
            break
        try:
            got, newest, ok = await page_current(t, int(last.get(t) or 0), pages, t0 + budget_s * 0.3)
            rows += got
            if ok or not last.get(t):
                last[t] = newest
        except Exception as e:  # noqa: BLE001
            log.info("deals feed %s: %s", t, e)
    for v in ((radar or {}).get("prx") or {}).values():
        if v.get("form") == "DEFM14A":
            rows.append({**v, "role": "Filer"})
    for r in rows:
        if r.get("form") not in FORMS or r.get("role") == "Filed by":
            continue
        c = int(r.get("cik") or 0)
        if c not in ck:
            continue
        key = str(c)
        d = deals.setdefault(key, {"cik": c, "sym": ck[c][0], "name": ck[c][1], "first": r.get("ts") or now, "filings": []})
        if r["acc"] not in [f["acc"] for f in d["filings"]]:
            d["filings"].append({"acc": r["acc"], "form": r["form"], "date": r.get("date"), "url": r["url"]})
        d["first"] = min(d["first"], r.get("ts") or now)
    # terms for new deals (one document each, newest first)
    todo = sorted([d for d in deals.values() if "terms" not in d and d.get("tries", 0) < 3], key=lambda d: -d["first"])
    for d in todo[:NEW_PER_BUILD]:
        if time.time() - t0 > budget_s * 0.6:
            break
        f = sorted(d["filings"], key=lambda f: (f["form"].startswith(("DEFM", "SC TO-T")), f.get("date") or ""), reverse=True)[0]
        try:
            d["terms"] = parse_terms(await _doc(f["url"]), d["sym"]) or None
            d["terms_from"] = f
        except Exception as e:  # noqa: BLE001
            d["tries"] = d.get("tries", 0) + 1
            log.info("deals doc %s: %s", d["sym"], e if str(e) else type(e).__name__)
        await asyncio.sleep(0.2)
    # prices
    active = [d for d in deals.values() if d.get("terms") and not d.get("outcome")]
    active.sort(key=lambda d: float(d.get("px_ts", 0)))
    for d in active[:PX_PER_BUILD]:
        if time.time() - t0 > budget_s * 0.95:
            break
        if now - float(d.get("px_ts", 0)) < PX_EVERY_H * 3600:
            continue
        try:
            ch = await _chart(d["sym"])
            if ch:
                ts, px = ch
                last_px = next((p for p in reversed(px) if p), None)
                d["px"], d["px_day"] = last_px, datetime.fromtimestamp(ts[-1], timezone.utc).date().isoformat() if ts else None
                if "pre" not in d:
                    pp = pre_price(ts, px, int(d["first"]))
                    d["pre"], d["pre_day"] = (pp[0], pp[1]) if pp else (None, None)
                if d["terms"].get("acq"):
                    ca = await _chart(d["terms"]["acq"])
                    d["acq_px"] = next((p for p in reversed(ca[1]) if p), None) if ca else None
                d["m"] = metrics(d, datetime.now(timezone.utc).date())
                oc = _outcome(d, ts, px, now)
                if oc:
                    d["outcome"], d["outcome_day"] = oc, datetime.now(timezone.utc).date().isoformat()
            d["px_ts"] = now
        except Exception as e:  # noqa: BLE001
            d["px_ts"] = now - (PX_EVERY_H - 1) * 3600
            log.info("deals price %s: %s", d["sym"], e if str(e) else type(e).__name__)
        await asyncio.sleep(0.15)
    st["deals"] = {k: d for k, d in deals.items() if now - d["first"] < KEEP_DAYS * 86400}
    st.update({"last": last, "ts": now})
    _save(st)
    return st


def view(st: Optional[Dict] = None) -> Optional[Dict]:
    st = st if st is not None else load()
    deals = list((st.get("deals") or {}).values())
    if not deals:
        return None
    live = [d for d in deals if d.get("terms") and not d.get("outcome") and d.get("m")]
    live.sort(key=lambda d: -(d["m"].get("ann") if d["m"].get("ann") is not None else d["m"]["spread"]))
    skipped = [d for d in deals if "terms" in d and not d.get("terms")]
    ended = [d for d in deals if d.get("outcome")]
    scored = [d for d in ended if (d.get("m") or {}).get("prob") is not None]
    brier = (sum(((d["m"]["prob"]) - (1.0 if d["outcome"] == "done" else 0.0)) ** 2 for d in scored) / len(scored)) if scored else None
    return {"live": live, "skipped": skipped, "ended": ended, "brier": brier, "n_scored": len(scored), "ts": st.get("ts")}
