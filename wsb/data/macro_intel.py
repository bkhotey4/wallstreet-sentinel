"""總經情蒐補強的原始資料（2026-12-08，使用者：「1～10 都做」）。快取 data_cache/econ_macro_intel.json（CI 保留 econ_*）。

* fred（12 小時）：紐約聯準會每週經濟指數 WEI、汽油零售價 GASREGW、CPI 住房 CUSR0000SAH1、CPI 二手車 CUSR0000SETA02
  ——高頻景氣（第 6 項）與 CPI 公布前估算（第 8 項）用。
* vint（7 天，需要 FRED 金鑰）：ALFRED 每個月份的「第一次公布值」——非農新增、CPI／核心 CPI／核心 PCE 月增，
  給公布前估算用首次公布值重新量誤差（第 9 項）。
* tsa（12 小時）：美國運輸安全管理局每天的機場安檢人數（官方網頁表格）。
* kalshi／poly（1 小時）：Kalshi（美國 CFTC 監管的預測市場）與 Polymarket 對聯準會、CPI、衰退等事件的群眾機率（第 4 項）。
  兩者都是公開 API，不需要登入。
* beige／minutes（24 小時）：聯準會褐皮書與 FOMC 會議紀錄全文，只留下用詞次數（第 7 項）。

任何一項抓不到只影響那一張卡，頁面會說資料暫缺；不繞過任何網站的阻擋。"""
from __future__ import annotations

import html as _html
import json
import logging
import os
import re
import time
from datetime import date
from typing import Dict, List, Optional

from ..config import DATA_DIR
from ..health import HEALTH
from . import http

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_macro_intel.json"
HDR = {"User-Agent": "WallStreetSentinel research (public data reader)"}
FRED_SERIES = ("WEI", "GASREGW", "CUSR0000SAH1", "CUSR0000SETA02")
# ALFRED first prints: series → how the month's change is computed from two levels of the same vintage
VINT = {"PAYEMS": "diff", "CPIAUCSL": "pct", "CPILFESL": "pct", "PCEPILFE": "pct"}
TTL = {"fred": 12 * 3600, "vint": 7 * 86400, "tsa": 12 * 3600, "kalshi": 3600, "poly": 3600, "beige": 86400, "minutes": 86400}
KALSHI = "https://api.elections.kalshi.com/trade-api/v2/markets"
# Kalshi series worth showing (each fetched on its own; a series that does not exist simply returns nothing)
KALSHI_SERIES = {"KXFEDDECISION": "聯準會決議", "KXFED": "聯邦基金利率上限", "KXCPI": "CPI 月增", "KXCPIYOY": "CPI 年增",
                 "KXRECSSNBER": "美國衰退", "KXGDP": "GDP 成長", "KXPAYROLLS": "非農新增", "KXU3": "失業率"}
POLY = "https://gamma-api.polymarket.com/events"
POLY_KEY = re.compile(r"\b(fed|fomc|interest rate|rate cut|rate hike|recession|inflation|cpi|gdp|unemployment|tariff|powell|treasury)\b", re.I)
BEIGE_LIST = "https://www.federalreserve.gov/monetarypolicy/publications/beige-book-default.htm"
BEIGE_URL = "https://www.federalreserve.gov/monetarypolicy/beigebook{ym}.htm"
BEIGE_PART = "https://www.federalreserve.gov/monetarypolicy/beigebook{ym}-{part}.htm"
BEIGE_MIN_WORDS = 1000          # the summary alone is ~1,300–1,400 words; the contents page ~830 with no keywords
FOMC_CAL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
MINUTES_URL = "https://www.federalreserve.gov/monetarypolicy/fomcminutes{ymd}.htm"
TSA_URL = "https://www.tsa.gov/travel/passenger-volumes"

# word families counted per 10,000 words (English source text; labels are what the page shows)
BEIGE_WORDS = {
    "weak": ("放緩／轉弱", r"\b(?:slow(?:ed|ing|er|down)?|soft(?:en(?:ed|ing)?|er|ness)|weak(?:en(?:ed|ing)?|er|ness)?|declin(?:e|ed|es|ing)|contract(?:ed|ion|ing)|decreas(?:e|ed|es|ing))\b"),
    "strong": ("成長／轉強", r"\b(?:grow(?:th|ing)?|grew|increas(?:e|ed|es|ing)|expand(?:ed|ing)?|expansion|strengthen(?:ed|ing)?|robust|solid)\b"),
    "uncertain": ("不確定", r"\buncertain(?:ty|ties)?\b"),
    "tariff": ("關稅", r"\btariffs?\b"),
    "layoff": ("裁員", r"\b(?:layoffs?|job cuts|reduc(?:ed|ing) (?:head ?counts?|staff(?:ing)?))\b"),
    "prices": ("漲價壓力", r"\b(?:price (?:increases|pressures)|input costs?|raised (?:their )?prices|pass(?:ed|ing)? (?:through|on) (?:higher )?costs)\b"),
    "recession": ("衰退", r"\brecession(?:ary)?\b"),
}
MINUTES_WORDS = {
    "hawk": ("偏緊（升息、通膨上行風險）", r"\b(?:further (?:policy )?firming|additional (?:policy )?firming|(?:additional|further) (?:rate )?increases?|upside risks? to inflation|inflation (?:remained|remains|had remained) (?:elevated|high)|tighter policy|restrictive)\b"),
    "dove": ("偏鬆（降息、景氣下行風險）", r"\b(?:downside risks?|policy easing|lower(?:ing)? the target range|reduc(?:e|ed|ing|tion)(?: in)? the target range|rate cuts?|labor market (?:had )?(?:softened|weakened|cooled|loosened))\b"),
    "uncertain": ("不確定", r"\buncertain(?:ty|ties)?\b"),
    "tariff": ("關稅", r"\btariffs?\b"),
    "ai": ("AI", r"\b(?:artificial intelligence|AI)\b"),
}


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except Exception:  # noqa: BLE001
        return {}


def _save(d: Dict) -> None:
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE)


# ───────────────────────── parsers (pure, tested offline) ─────────────────────────
def text_of(page: str) -> str:
    page = re.sub(r"(?is)<(script|style|nav|header|footer)\b.*?</\1>", " ", page or "")
    t = _html.unescape(re.sub(r"<[^>]+>", " ", page))
    return re.sub(r"\s+", " ", t).strip()


def count_words(text: str, fam: Dict) -> Dict:
    words = len(re.findall(r"[A-Za-z]+", text))
    out = {"words": words}
    for k, (_zh, rx) in fam.items():
        n = len(re.findall(rx, text, 0 if k == "ai" else re.I))
        out[k] = n
        out[k + "_per10k"] = round(n / words * 10000, 1) if words else None
    return out


def beige_months(page: str) -> List[str]:
    return sorted(set(re.findall(r"beigebook(\d{6})\.htm", page or "")))


def beige_parts(page: str, ym: str) -> List[str]:
    """Section pages one Beige Book edition links to (summary first, then the districts), e.g. beigebook202611-boston.htm."""
    parts = list(dict.fromkeys(re.findall(rf"beigebook{ym}-([a-z][a-z-]*)\.htm", page or "")))
    return sorted(parts, key=lambda p: (p != "summary", p))


def minutes_days(page: str) -> List[str]:
    return sorted(set(re.findall(r"fomcminutes(\d{8})\.htm", page or "")))


def first_prints(rows: List[Dict], kind: str) -> Dict[str, float]:
    """ALFRED real-time rows ({date, realtime_start, realtime_end, value}) → {YYYY-MM: the month's change as first published}.
    The change uses the previous month's level as it stood on the day the month was first published (same vintage)."""
    by: Dict[str, List[Dict]] = {}
    for r in rows or []:
        try:
            v = float(r["value"])
        except (KeyError, TypeError, ValueError):
            continue
        by.setdefault(r["date"][:7], []).append({"s": r["realtime_start"], "e": r["realtime_end"], "v": v})
    out = {}
    for ym in sorted(by):
        first = min(by[ym], key=lambda x: x["s"])
        y, m = int(ym[:4]), int(ym[5:7])
        prev = f"{y - (m == 1):04d}-{12 if m == 1 else m - 1:02d}"
        pv = next((x["v"] for x in by.get(prev, []) if x["s"] <= first["s"] <= x["e"]), None)
        if pv is None or pv == 0:
            continue
        out[ym] = round(first["v"] - pv, 1) if kind == "diff" else round((first["v"] / pv - 1) * 100, 3)
    return out


_TSA_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_TD = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)


def parse_tsa(page: str) -> Dict[str, int]:
    """TSA checkpoint table: first cell a date (M/D/YYYY), second the travelers that day."""
    out = {}
    for row in _TSA_ROW.findall(page or ""):
        cells = [text_of(c) for c in _TD.findall(row)]
        if len(cells) < 2:
            continue
        m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})$", cells[0])
        n = re.sub(r"[^\d]", "", cells[1])
        if m and n:
            out[f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"] = int(n)
    return out


def _price(m: Dict) -> Optional[float]:
    """Kalshi market → yes probability (0–1): bid/ask midpoint when both quoted, else the last trade."""
    def g(k):
        v = m.get(k + "_dollars")
        if v not in (None, ""):
            try:
                return float(v)
            except (TypeError, ValueError):
                pass
        v = m.get(k)
        return None if v in (None, "") else float(v) / 100
    b, a, last = g("yes_bid"), g("yes_ask"), g("last_price")
    if b is not None and a is not None and a > 0 and a >= b and a - b <= 0.2:
        return round((a + b) / 2, 3)
    return None if last is None else round(last, 3)


def parse_kalshi(js: Dict, label: str) -> List[Dict]:
    out = []
    for m in (js or {}).get("markets") or []:
        p = _price(m)
        if p is None:
            continue
        out.append({"series": label, "ticker": m.get("ticker"), "event": m.get("event_ticker"),
                    "title": m.get("title"), "sub": m.get("yes_sub_title") or m.get("subtitle"), "p": p,
                    "close": str(m.get("close_time") or "")[:10], "vol": m.get("volume")})
    return out


def parse_poly(js) -> List[Dict]:
    out = []
    for ev in js if isinstance(js, list) else []:
        title = str(ev.get("title") or "")
        if not POLY_KEY.search(title):
            continue
        for m in ev.get("markets") or []:
            try:
                outs = json.loads(m.get("outcomes") or "[]")
                px = [float(x) for x in json.loads(m.get("outcomePrices") or "[]")]
            except (TypeError, ValueError):
                continue
            if len(outs) != len(px) or not px or m.get("closed"):
                continue
            yes = dict(zip(outs, px)).get("Yes")
            if yes is None or yes <= 0.01 or yes >= 0.99:      # 12-10: settled-in-all-but-name markets (0% / 100%) say nothing
                continue
            out.append({"event": title, "q": m.get("question") or title, "p": round(yes, 3),
                        "end": str(m.get("endDate") or ev.get("endDate") or "")[:10],
                        "vol": float(m.get("volumeNum") or m.get("volume") or 0)})
    return out


# ───────────────────────── fetchers ─────────────────────────
async def _fred_part(d: Dict) -> None:
    from .transmission import _fred
    for sid in FRED_SERIES:
        v = await _fred(sid, "2007-01-01")
        if v:
            d.setdefault("fred", {})[sid] = v


async def _vint_part(d: Dict) -> None:
    from ..config import FRED_API_KEY
    if not FRED_API_KEY:
        raise ValueError("no FRED key (ALFRED needs one)")
    out = {}
    for sid, kind in VINT.items():
        js = await http.get("https://api.stlouisfed.org/fred/series/observations", params={
            "series_id": sid, "api_key": FRED_API_KEY, "file_type": "json", "observation_start": "2011-01-01",
            "realtime_start": "2011-01-01", "realtime_end": "9999-12-31"}, timeout=60, retries=1)
        fp = first_prints(js.get("observations") or [], kind)
        if fp:
            out[sid] = fp
    if not out:
        raise ValueError("no vintages")
    d["vint"] = out


async def _tsa_part(d: Dict) -> None:
    got = dict(d.get("tsa") or {})
    pages = [TSA_URL]
    if not any(k.startswith(str(date.today().year - 1)) for k in got):
        pages.append(f"{TSA_URL}/{date.today().year - 1}")        # last year once, for the same-day comparison
    n = 0
    for u in pages:
        try:
            rows = parse_tsa(await http.get(u, kind="text", headers=HDR, timeout=30, retries=1))
        except Exception as e:  # noqa: BLE001
            if u == TSA_URL:
                raise
            log.info("TSA %s: %s", u, e)
            continue
        got.update(rows)
        n += len(rows)
    if not n:
        raise ValueError("no rows")
    keep = sorted(got)[-800:]
    d["tsa"] = {k: got[k] for k in keep}


async def _kalshi_part(d: Dict) -> None:
    out = []
    for sid, label in KALSHI_SERIES.items():
        try:
            js = await http.get(KALSHI, params={"series_ticker": sid, "status": "open", "limit": "200"}, headers=HDR, timeout=20, retries=0)
            out += parse_kalshi(js, label)
        except Exception as e:  # noqa: BLE001
            log.info("kalshi %s: %s", sid, e)
    if not out:
        raise ValueError("no open markets")
    d["kalshi"] = out


async def _poly_part(d: Dict) -> None:
    out = []
    for tag in ("economy", "fed", "fed-rates", "inflation"):
        try:
            js = await http.get(POLY, params={"closed": "false", "tag_slug": tag, "limit": "100", "order": "volume", "ascending": "false"},
                                headers=HDR, timeout=20, retries=0)
            out += parse_poly(js)
        except Exception as e:  # noqa: BLE001
            log.info("polymarket %s: %s", tag, e)
    seen, uniq = set(), []
    for m in sorted(out, key=lambda x: -x["vol"]):
        if m["q"] not in seen:
            seen.add(m["q"])
            uniq.append(m)
    if not uniq:
        raise ValueError("no markets")
    d["poly"] = uniq[:60]


def _beige_candidates(today: date) -> List[str]:
    out = []
    y, m = today.year, today.month
    for _ in range(16):
        out.append(f"{y:04d}{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


async def _beige_part(d: Dict) -> None:
    have = dict(d.get("beige") or {})
    try:
        months = beige_months(await http.get(BEIGE_LIST, kind="text", headers=HDR, timeout=25, retries=1))
    except Exception as e:  # noqa: BLE001
        log.info("beige list: %s", e)
        months = []
    months = months or _beige_candidates(date.today())          # list page unreadable → try the URL pattern month by month
    todo = [m for m in sorted(months)[-10:] if m not in have][-6:]
    for ym in todo:
        try:
            page = await http.get(BEIGE_URL.format(ym=ym), kind="text", headers=HDR, timeout=25, retries=0)
        except Exception:  # noqa: BLE001
            continue                                            # most candidate months have no edition (8 a year)
        # 12-08 (tested on the home PC): the edition page is now only a table of contents (~830 words, no text); the text
        # is on its national summary and 12 district pages, linked from it.  Count all of them together.
        texts = []
        for part in beige_parts(page, ym):
            try:
                texts.append(text_of(await http.get(BEIGE_PART.format(ym=ym, part=part), kind="text", headers=HDR, timeout=25, retries=0)))
            except Exception:  # noqa: BLE001
                continue
        body = " ".join(texts) if texts else text_of(page)
        c = count_words(body, BEIGE_WORDS)
        c["pages"] = len(texts)
        if c["words"] > BEIGE_MIN_WORDS:
            have[ym] = c
    if not have:
        raise ValueError("no editions")
    d["beige"] = {k: have[k] for k in sorted(have)[-10:]}


async def _minutes_part(d: Dict) -> None:
    have = dict(d.get("minutes") or {})
    days = minutes_days(await http.get(FOMC_CAL, kind="text", headers=HDR, timeout=25, retries=1))
    for ymd in [x for x in days[-10:] if x not in have][-6:]:
        try:
            page = await http.get(MINUTES_URL.format(ymd=ymd), kind="text", headers=HDR, timeout=25, retries=0)
        except Exception:  # noqa: BLE001
            continue
        c = count_words(text_of(page), MINUTES_WORDS)
        if c["words"] > 2000:
            have[ymd] = c
    if not have:
        raise ValueError("no minutes")
    d["minutes"] = {k: have[k] for k in sorted(have)[-10:]}


PARTS = {"fred": _fred_part, "vint": _vint_part, "tsa": _tsa_part, "kalshi": _kalshi_part, "poly": _poly_part,
         "beige": _beige_part, "minutes": _minutes_part}


async def refresh(force: bool = False) -> Dict:
    from .freshness import due
    d = load()
    now = time.time()
    bad = []
    for k, fn in PARTS.items():
        if not due(d, [k], TTL[k], now, force):
            continue
        d["try_each"][k] = now
        try:
            await fn(d)
            d["ts_each"][k] = now
        except Exception as e:  # noqa: BLE001
            bad.append(f"{k}: {e if str(e) else type(e).__name__}")
    d["ts"] = now
    _save(d)
    # 12-08: the home PC's network blocks Kalshi and Polymarket at DNS (an RPZ landing page). The site build in the cloud can
    # reach them; on the PC their failure is expected, so it is logged but never turns system health red.
    soft = [x for x in bad if x.split(":")[0] in ("kalshi", "poly")]
    if soft:
        log.info("macro intel (optional sources): %s", "; ".join(soft))
    bad = [x for x in bad if x not in soft]
    if bad:
        log.warning("macro intel data: %s", "; ".join(bad))
        HEALTH.fail("macro_intel", "; ".join(bad), every=6 * 3600)
    else:
        HEALTH.ok("macro_intel", len(d), every=6 * 3600)
    return d
