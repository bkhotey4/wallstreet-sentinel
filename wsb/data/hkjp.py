"""港股、日股的資金流向與日銀會議（2026-12-16，使用者選的第 1 項：四個市場都在當沖，但資訊卡幾乎只有美股和台股）。

三個官方、免登入的來源（12-16 在家裡電腦實測過，樣本在 tests/fixtures/samples_1216/）：
  * 南向資金：港交所「滬深港通每日統計」https://www.hkex.com.hk/eng/csm/DailyStat/data_tab_daily_{YYYYMMDD}e.js
    內容是 `tabData = [...]`，四塊：滬股通、滬港通（南向）、深股通、深港通（南向）。南向有買入、賣出成交額（百萬港元）與前十大成交股。
    南向淨買入＝買入－賣出，滬、深兩邊相加。沒有多日歷史檔，所以逐日往回抓，存檔只增不減（假日、週末回 404）。
  * 日股投資部門別：日本交易所集團 JPX 每週「投資部門別株式売買状況」xlsx（週四公布上一週）。檔名
    stock_1_w_YYYYMMDD_YYYYMMDD.xlsx，路徑有一段亂碼，所以先讀索引頁找連結；索引頁只列最近 5 週，存檔只增不減。
    金額單位是千日圓；海外投資家＝「海外投資家」底下的法人＋個人兩欄相加，個人＝現金＋信用。
  * 日銀金融政策決定會合（MPM）日程：日銀官方頁的 2026、2027 年表格。
雲端建置可能連不到這些網站，所以和台股資料一樣由家裡電腦接力寫 research_feed/hkjp_seed.json。
只寫官方數字與「平常大家怎麼解讀」，不做預測、不給買賣建議。"""
from __future__ import annotations

import io
import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_hkjp.json"                       # econ_* is kept by the site workflow's cache
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "hkjp_seed.json"
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
HK_URL = "https://www.hkex.com.hk/eng/csm/DailyStat/data_tab_daily_{d}e.js"
JPX_BASE = "https://www.jpx.co.jp"
JPX_INDEX = JPX_BASE + "/english/markets/statistics-equities/investor-type/index.html"
BOJ_URL = "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm"
TTL = 3 * 3600
HK_KEEP_D = 400                                          # days kept in the southbound archive
HK_BACKFILL_D = 75                                       # first fill: calendar days looked back
HK_PER_RUN = 40                                          # at most this many dated files per run
JP_KEEP_W = 160
HKT = timezone(timedelta(hours=8))
JST = timezone(timedelta(hours=9))


def _num(x) -> Optional[float]:
    try:
        return float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _load(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def _get(url: str, timeout: int = 30):
    import requests
    return requests.get(url, headers=UA, timeout=timeout)


# ------------------------------------------------------------------ 南向資金（港交所）
def parse_hk(js: str) -> Optional[Dict]:
    """One day's HKEX file → {'day', 'sse': [buy, sell, total], 'szse': [...], 'etf', 'top': [[code, name, buy, sell], ...]}
    (turnover in HKD million; top-10 in HKD).  None when it is not a trading day or has no southbound block."""
    m = re.search(r"tabData\s*=\s*(\[.*\])\s*;?\s*$", js or "", re.S)
    if not m:
        return None
    try:
        blocks = json.loads(m.group(1))
    except ValueError:
        return None
    out: Dict = {"top": []}
    etf = 0.0
    top: Dict[str, List] = {}
    for b in blocks:
        mk = str(b.get("market") or "")
        if "Southbound" not in mk or not b.get("tradingDay"):
            continue
        side = "sse" if mk.startswith("SSE") else "szse" if mk.startswith("SZSE") else None
        if not side:
            continue
        out["day"] = str(b.get("date") or "")
        for c in b.get("content") or []:
            t = c.get("table") or {}
            head = (t.get("schema") or [[]])[0]
            rows = [(r.get("td") or [[]])[0] for r in t.get("tr") or []]
            if t.get("classname") == "tradingTable":
                vals = {h: _num(r[0] if r else None) for h, r in zip(head, rows)}
                buy, sell = vals.get("Buy Turnover"), vals.get("Sell Turnover")
                if buy is None or sell is None:
                    continue
                out[side] = [buy, sell, vals.get("Total Turnover") or buy + sell]
                etf += vals.get("ETF Turnover") or 0.0
            elif t.get("classname") == "top10Table":
                ix = {h: i for i, h in enumerate(head)}
                for r in rows:
                    try:
                        code, name = r[ix["Stock Code"]], r[ix["Stock Name"]]
                        b_, s_ = _num(r[ix["Buy Turnover"]]) or 0.0, _num(r[ix["Sell Turnover"]]) or 0.0
                    except (KeyError, IndexError):
                        continue
                    have = top.setdefault(code, [code, name, 0.0, 0.0])
                    have[2] += b_
                    have[3] += s_
    if "sse" not in out and "szse" not in out:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", out.get("day", "")):
        return None
    out["etf"] = round(etf, 2)
    out["top"] = sorted(top.values(), key=lambda x: -(x[2] + x[3]))
    return out


def hk_net(day: Dict) -> Optional[float]:
    """Southbound net buying of one day, HKD million (SSE + SZSE)."""
    parts = [day[k][0] - day[k][1] for k in ("sse", "szse") if day.get(k)]
    return round(sum(parts), 2) if parts else None


def refresh_hk(d: Dict, today: date, fetch=None, per_run: int = HK_PER_RUN) -> int:
    """Fill d['hk'] = {day: parsed} backwards from today; returns how many new days were added."""
    hk = d.setdefault("hk", {})
    tried = d.setdefault("hk_miss", {})                  # non-trading days already tried (404), with when
    newest = max(hk) if hk else None
    start = today
    stop = (date.fromisoformat(newest) if newest else today - timedelta(days=HK_BACKFILL_D))
    added, calls = 0, 0
    x = start
    while x > stop and calls < per_run:
        k = x.isoformat()
        if k in hk or (k in tried and x < today - timedelta(days=3)):
            x -= timedelta(days=1)
            continue
        if x.weekday() >= 5:
            x -= timedelta(days=1)
            continue
        calls += 1
        try:
            if fetch:
                txt = fetch(x)
            else:
                r = _get(HK_URL.format(d=x.strftime("%Y%m%d")), 20)
                txt = r.text if r.status_code == 200 else ""
            p = parse_hk(txt)
        except Exception as e:  # noqa: BLE001
            log.info("HKEX %s: %s", k, e)
            p = None
        if p and p["day"] == k:
            hk[k] = p
            added += 1
        else:
            tried[k] = int(time.time())
        x -= timedelta(days=1)
    cut = (today - timedelta(days=HK_KEEP_D)).isoformat()
    d["hk"] = {k: v for k, v in sorted(hk.items()) if k >= cut}
    d["hk_miss"] = {k: v for k, v in tried.items() if k >= cut}
    return added


def hk_view(d: Dict) -> Optional[Dict]:
    hk = d.get("hk") or {}
    days = sorted(hk)
    if not days:
        return None
    nets = [(k, hk_net(hk[k])) for k in days]
    nets = [(k, v) for k, v in nets if v is not None]
    if not nets:
        return None
    last_k, last_v = nets[-1]
    s5 = sum(v for _k, v in nets[-5:])
    s20 = sum(v for _k, v in nets[-20:])
    hist = [v for _k, v in nets[:-1]]
    pct = round(sum(x < last_v for x in hist) / len(hist) * 100) if len(hist) >= 20 else None
    streak = 0
    for _k, v in reversed(nets):
        if (v > 0) == (last_v > 0) and v != 0:
            streak += 1
        else:
            break
    day = hk[last_k]
    top = [{"code": c, "name": n, "net": round((b - s) / 1e6, 1), "turn": round((b + s) / 1e6, 1)} for c, n, b, s in day.get("top") or []]
    return {"day": last_k, "net": last_v, "sse": hk_net({"sse": day.get("sse")}), "szse": hk_net({"szse": day.get("szse")}),
            "turn": round(sum(day[k][2] for k in ("sse", "szse") if day.get(k)), 1), "etf": day.get("etf"),
            "s5": round(s5, 1), "s20": round(s20, 1), "n5": len(nets[-5:]), "n20": len(nets[-20:]), "pct": pct, "n_hist": len(hist),
            "streak": streak, "series": nets[-60:], "top": top, "first": nets[0][0]}


# ------------------------------------------------------------------ 日股投資部門別（JPX 週報）
JP_LINK = re.compile(r'href="([^"]*?/(stock_1_w_(\d{8})_(\d{8}))\.xlsx)"')


def jpx_links(index_html: str) -> List[Dict]:
    """Weekly xlsx links on the JPX index page, newest first: [{'url', 'start', 'end'}]."""
    out, seen = [], set()
    for href, _name, a, b in JP_LINK.findall(index_html or ""):
        if a in seen:
            continue
        seen.add(a)
        out.append({"url": href if href.startswith("http") else JPX_BASE + href,
                    "start": f"{a[:4]}-{a[4:6]}-{a[6:]}", "end": f"{b[:4]}-{b[4:6]}-{b[6:]}"})
    return sorted(out, key=lambda x: x["start"], reverse=True)


# column offsets in the weekly sheet (12-16 sample); each block is Sales, Purchases, Balance, Total
JP_COLS = {"prop_cash": 3, "prop_margin": 7, "ind_cash": 11, "ind_margin": 15, "for_inst": 19, "for_ind": 23, "sec_cos": 27,
           "inv_trust": 31, "biz_cos": 35, "other_cos": 39, "insurers": 43, "banks": 47, "trust_banks": 51, "other_fin": 55}
JP_CHECK = {"for_inst": "Foreigners", "ind_cash": "Individuals", "inv_trust": "Investment Trusts", "biz_cos": "Business Cos",
            "trust_banks": "Trust BK"}
JP_MARKETS = {"Prime": "TSE Prime", "All": "Tokyo & Nagoya"}


def parse_jpx(raw: bytes) -> Optional[Dict]:
    """Weekly xlsx → {'markets': {'Prime'|'All': {group: [sell, buy, balance]}}} in thousand yen (value rows only).
    Checks that the header labels sit where expected; a changed layout returns None instead of wrong numbers."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    head = " ".join(str(c) for r in rows[:6] for c in r if c)
    labels = {i: " ".join(str(r[i]) for r in rows[:6] if i < len(r) and r[i]) for i in set(JP_COLS.values())}
    for k, word in JP_CHECK.items():
        if word not in labels.get(JP_COLS[k], "") and not (k == "for_inst" and "Foreigners" in head):
            log.warning("JPX layout changed: column %s has %r", k, labels.get(JP_COLS[k]))
            return None
    out: Dict[str, Dict] = {}
    week = None
    cur_market = None
    for r in rows:
        if r and r[0] and re.fullmatch(r"\d{6,7}", str(r[0]).strip()):
            week = str(r[0]).strip()
        if len(r) > 1 and r[1]:
            cur_market = str(r[1])
        if len(r) < 59 or not r[2] or "Value" not in str(r[2]) or not cur_market:
            continue
        key = next((k for k, w in JP_MARKETS.items() if w in cur_market), None)
        if not key:
            continue
        out[key] = {g: [_num(r[c]), _num(r[c + 1]), _num(r[c + 2])] for g, c in JP_COLS.items()}
    return {"markets": out, "week_code": week} if out else None


def jp_groups(m: Dict) -> Dict[str, Optional[float]]:
    """Net balance (purchases − sales) per reader-facing group, in 億円 (thousand yen ÷ 1e5)."""
    def bal(*ks):
        v = [m[k][2] for k in ks if m.get(k) and m[k][2] is not None]
        return round(sum(v) / 1e5, 1) if v else None
    return {"foreign": bal("for_inst", "for_ind"), "individual": bal("ind_cash", "ind_margin"), "margin": bal("ind_margin"),
            "trust": bal("inv_trust"), "trust_bank": bal("trust_banks"), "biz": bal("biz_cos"), "prop": bal("prop_cash", "prop_margin")}


def refresh_jp(d: Dict, fetch_index=None, fetch_file=None) -> int:
    jp = d.setdefault("jp", {})
    html = fetch_index() if fetch_index else _get(JPX_INDEX).text
    added = 0
    for ln in jpx_links(html):
        if ln["start"] in jp:
            continue
        try:
            raw = fetch_file(ln["url"]) if fetch_file else _get(ln["url"], 60).content
            p = parse_jpx(raw)
        except Exception as e:  # noqa: BLE001
            log.info("JPX %s: %s", ln["start"], e)
            p = None
        if p:
            jp[ln["start"]] = {"end": ln["end"], "url": ln["url"], "markets": p["markets"]}
            added += 1
    d["jp"] = dict(sorted(jp.items())[-JP_KEEP_W:])
    return added


def jp_view(d: Dict, market: str = "Prime") -> Optional[Dict]:
    jp = d.get("jp") or {}
    weeks = [(k, v) for k, v in sorted(jp.items()) if (v.get("markets") or {}).get(market)]
    if not weeks:
        return None
    rows = [{"start": k, "end": v.get("end"), "url": v.get("url"), **jp_groups(v["markets"][market])} for k, v in weeks]
    last = rows[-1]
    f4 = [r["foreign"] for r in rows[-4:] if r["foreign"] is not None]
    fs = [r["foreign"] for r in rows if r["foreign"] is not None]
    streak = 0
    for v in reversed(fs):
        if v and (v > 0) == ((last["foreign"] or 0) > 0):
            streak += 1
        else:
            break
    return {"market": market, "last": last, "rows": rows[-12:], "f4": round(sum(f4), 1) if f4 else None, "n4": len(f4),
            "f_all": round(sum(fs), 1) if fs else None, "n_all": len(fs), "first": rows[0]["start"], "streak": streak}


# ------------------------------------------------------------------ 日銀會議日程
MON = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "aug": 8, "sept": 9, "sep": 9,
       "oct": 10, "nov": 11, "dec": 12}


def _clean(h: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", h or ""))).strip()


def parse_boj(page: str) -> List[Dict]:
    """[{'start': 'YYYY-MM-DD', 'end': 'YYYY-MM-DD', 'outlook': bool}] from the 'Date of MPM' column of every year table."""
    out = []
    for y, body in re.findall(r'<h2 id="p(\d{4})">.*?<tbody>(.*?)</tbody>', page or "", re.S):
        for tr in re.findall(r"<tr>(.*?)</tr>", body, re.S):
            tds = [_clean(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            if not tds:
                continue
            m = re.match(r"([A-Za-z]+)\.?\s*(\d{1,2})\s*\([^)]*\)\s*,\s*(?:([A-Za-z]+)\.?\s*)?(\d{1,2})\s*\(", tds[0])
            if not m:
                continue
            m1 = MON.get(m.group(1).lower().rstrip("."))
            m2 = MON.get((m.group(3) or m.group(1)).lower().rstrip("."))
            if not m1 or not m2:
                continue
            try:
                a, b = date(int(y), m1, int(m.group(2))), date(int(y), m2, int(m.group(4)))
            except ValueError:
                continue
            out.append({"start": a.isoformat(), "end": b.isoformat(), "outlook": len(tds) > 1 and tds[1] not in ("-", "")})
    return sorted(out, key=lambda x: x["start"])


def next_boj(d: Dict, today: date) -> Optional[Dict]:
    """The meeting whose decision day (the second day) is today or later."""
    return next((m for m in d.get("boj") or [] if m["end"] >= today.isoformat()), None)


# ------------------------------------------------------------------ refresh / seed
def refresh(force: bool = False, today: Optional[date] = None) -> Dict:
    d = _load(FILE)
    now = time.time()
    if not force and now - float(d.get("ts_try") or 0) < TTL:
        return with_seed(d)
    d["ts_try"] = now
    today = today or datetime.now(HKT).date()
    bad = []
    try:
        if refresh_hk(d, today) or d.get("hk"):
            d["hk_ts"] = now
    except Exception as e:  # noqa: BLE001
        bad.append(f"hkex: {e}")
    try:
        refresh_jp(d)
        if d.get("jp"):
            d["jp_ts"] = now
    except Exception as e:  # noqa: BLE001
        bad.append(f"jpx: {e}")
    try:
        r = _get(BOJ_URL)
        b = parse_boj(r.text) if r.status_code == 200 else []
        if b:
            old = {m["start"]: m for m in d.get("boj") or []}
            old.update({m["start"]: m for m in b})
            d["boj"] = sorted(old.values(), key=lambda x: x["start"])
            d["boj_ts"] = now
    except Exception as e:  # noqa: BLE001
        bad.append(f"boj: {e}")
    if bad:
        log.info("hkjp: %s", "; ".join(bad))
    d["fetched"] = time.strftime("%Y-%m-%d %H:%M")
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(FILE)
    except OSError:
        pass
    return with_seed(d)


def merge(a: Dict, b: Dict) -> Dict:
    """Union of two stores (cloud cache + PC seed): every day / week either side has, the newest fetch time per part."""
    out = dict(a)
    for k in ("hk", "jp"):
        x = dict(a.get(k) or {})
        x.update({kk: vv for kk, vv in (b.get(k) or {}).items() if kk not in x})
        out[k] = dict(sorted(x.items()))
    bo = {m["start"]: m for m in a.get("boj") or []}
    bo.update({m["start"]: m for m in b.get("boj") or [] if m["start"] not in bo})
    out["boj"] = sorted(bo.values(), key=lambda x: x["start"])
    for k in ("hk_ts", "jp_ts", "boj_ts"):
        out[k] = max(float(a.get(k) or 0), float(b.get(k) or 0))
    return out


def with_seed(d: Dict) -> Dict:
    s = _load(SEED)
    return merge(d, s) if s else d


def load() -> Dict:
    return with_seed(_load(FILE))


def write_seed(path=SEED) -> Dict:
    d = refresh(force=True)
    keep = {k: d[k] for k in ("hk", "jp", "boj", "hk_ts", "jp_ts", "boj_ts", "fetched") if k in d}
    if keep.get("hk") or keep.get("jp") or keep.get("boj"):
        Path(path).write_text(json.dumps(keep, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return keep
