"""每日稽核（2026-11-16）：每日排程第一步跑這支，把「機械式」的事實一次查完，排程再根據事實判斷、修正、擴充。

查五件事，全部看線上網站或公開檔案（看到的才算數）：
  1 stale    線上每張卡片的「⚠ 資料偏舊」標記，列出卡片名稱、哪個來源、檢查時間、資料日，並粗分原因：
             fetch＝來源抓取太久沒成功；date＝資料日超過該來源容許的落後天數（可能是官方還沒發布、假日延後，或容許天數設錯）
  2 hardcode 最近 26 小時改過的網站程式裡，中文字串中直接寫死的數字＋單位（億、兆、%、美元、倍、天…），列為待人工確認的候選
  3 routines 排程健康表（tools/site_routines，讀線上檔案）的紅燈與黃燈
  4 selfcheck tools/sys_health 每小時的自我檢查結果（大公司財報有沒有顯示、即時推送超時）
  5 ahead    接下來 3 天的大事（upcoming.json）
輸出：印出摘要，並寫 data_cache/daily_audit.json。不改任何東西。
Run: python -m tools.daily_audit"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wsb.config import DATA_DIR  # noqa: E402

SITE = "https://wallstreet-sentinel.pages.dev/"
UA = {"User-Agent": "Mozilla/5.0 (WallStreetSentinel daily audit)"}
OUT = DATA_DIR / "daily_audit.json"


def _get(url: str, timeout: int = 60) -> str:
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read().decode("utf-8", "ignore")


# ------------------------------------------------------------------ 1. stale cards (pure, tested)
SECTION = re.compile(r'<section\b[^>]*\bclass="card[^"]*"[^>]*>', re.S)


def stale_cards(html: str) -> List[Dict]:
    """[{card, tips: [{src, checked, data}], why}] for every card whose stamp carries the 'old' class."""
    starts = [m.start() for m in SECTION.finditer(html)] + [len(html)]
    out = []
    for a, b in zip(starts, starts[1:]):
        seg = html[a:b]
        m = re.search(r'<p class="upd old" title="([^"]*)"', seg)
        if not m:
            continue
        h2 = re.search(r"<h2>(.*?)</h2>", seg, re.S)
        title = re.sub(r"<[^>]+>", "", h2.group(1)).strip() if h2 else "（無標題卡片）"
        title = re.sub(r"\s+", " ", title)
        tips = []
        for t in m.group(1).split("；"):
            mm = re.match(r"\s*(.*?) 檢查 (\d\d-\d\d \d\d:\d\d|—)(?:・資料[日月] (\S+))?", t)
            if mm:
                tips.append({"src": mm.group(1), "checked": mm.group(2), "data": mm.group(3)})
        out.append({"card": title[:60], "tips": tips})
    return out


def classify(tips: List[Dict], now: float) -> List[Dict]:
    """Add why='fetch' (the source has not been fetched within its allowed hours) or why='date' (the data date is older
    than the source's allowed lag days) and the limits, using tools/site_stamp.SOURCES / MAX_AGE_H."""
    from datetime import date, datetime
    from tools import site_stamp as ST
    by_zh = {v[0]: k for k, v in ST.SOURCES.items()}
    out = []
    for t in tips:
        k = by_zh.get(t["src"])
        x = dict(t, key=k)
        if k:
            lag, max_h = ST.SOURCES[k][3], ST.MAX_AGE_H.get(k, 36)
            x["lag_days"], x["max_hours"] = lag, max_h
            if t["checked"] == "—":                 # 12-28: 「—」 = this build never stamped the source (a code path that skips the stamp, or
                x["why"] = "never"                  # every fetch failed); it printed no cause and looked like a rounding case
            try:
                yr = datetime.fromtimestamp(now).year
                chk = datetime.strptime(f"{yr}-{t['checked']}", "%Y-%m-%d %H:%M").timestamp()
                x["fetch_age_h"] = round((now - chk) / 3600, 1)
                if x["fetch_age_h"] > max_h:
                    x["why"] = "fetch"
            except (ValueError, TypeError):
                pass
            if t.get("data") and lag:
                try:
                    age_d = (date.fromtimestamp(now) - date.fromisoformat(ST._as_day(t["data"][:10]))).days     # 'YYYY-MM' = month end
                    x["data_age_d"] = age_d
                    if age_d > lag and "why" not in x:
                        x["why"] = "date"
                except ValueError:
                    pass
        out.append(x)
    return out


# ------------------------------------------------------------------ 2. hard-coded numbers in recently changed code (pure, tested)
# market data typed in: money amounts, or "約／達／現在／目前 + a number + %／倍" (rule descriptions such as 每 10 天 or 跌 3% 才通知
# are not data and are left out)
# an exchange-rate quote unit ("1 美元兌 {x} 元", 11-26 site_china false positive) is a convention, not data
NUM_UNIT = re.compile(r"(?<![{\w.])(\d[\d,]*(?:\.\d+)?)\s*(億美元|兆美元|億元|兆元|萬元|美元|億|兆)(?!\s*(?:兌|換))"
                      r"|(?:約|達|現在|目前|高達|只剩)\s*(\d[\d,]*(?:\.\d+)?)\s*(%|倍)")
SKIP_LINE = re.compile(r"^\s*#|logging|log\.|assert |def |\bthreshold|\bTTL\b|range\(|sleep\(|timeout|[<>]=?\s*\d")
# a stablecoin's peg ("守在 1 美元附近", 12-06 site_stablecoins false positive) is the definition, not market data
PEG = re.compile(r"(?:守在|掛鉤|釘住|盯住|偏離|脫鉤|回到|跌破)\s*1\s*美元|1\s*美元\s*(?:附近|掛鉤|的錨)")


def hardcode_candidates(path: Path, changed_lines: List[int]) -> List[Dict]:
    """Numbers + units typed inside Chinese string literals on the changed lines (a review list, not a verdict)."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for n in changed_lines:
        if not (0 < n <= len(lines)):
            continue
        ln = lines[n - 1]
        if SKIP_LINE.search(ln) or not re.search(r"[一-鿿]", ln):
            continue
        for lit in re.findall(r'"([^"\n]*[一-鿿][^"\n]*)"', ln):
            lit_wo = PEG.sub("", re.sub(r"\{[^}]*\}", "", lit))     # f-string placeholders are computed, not typed
            for m in NUM_UNIT.finditer(lit_wo):
                out.append({"file": str(path.relative_to(ROOT)).replace("\\", "/"), "line": n, "text": m.group(0), "context": lit_wo[:80]})
    return out


def changed_since(hours: int = 26) -> Dict[Path, List[int]]:
    """{file: [changed line numbers]} for tools/ and wsb/ .py files changed in the last `hours` (git, private repo)."""
    try:
        base = subprocess.run(["git", "-C", str(ROOT), "rev-list", "-1", f"--before={hours} hours ago", "HEAD"],
                              capture_output=True, text=True, timeout=30).stdout.strip()
        if not base:
            return {}
        diff = subprocess.run(["git", "-C", str(ROOT), "diff", "-U0", base, "--", "tools", "wsb"],
                              capture_output=True, text=True, timeout=60, encoding="utf-8", errors="ignore").stdout
    except Exception:  # noqa: BLE001
        return {}
    out: Dict[Path, List[int]] = {}
    cur = None
    for ln in diff.splitlines():
        if ln.startswith("+++ b/"):
            p = ROOT.parent / ln[6:] if not (ROOT / ln[6:]).exists() else ROOT / ln[6:]
            if not p.exists():
                p = ROOT / ln[6:].split("wallstreet_bot/", 1)[-1]
            cur = p if p.suffix == ".py" else None
        elif ln.startswith("@@") and cur:
            m = re.search(r"\+(\d+)(?:,(\d+))?", ln)
            if m:
                a, k = int(m.group(1)), int(m.group(2) or 1)
                out.setdefault(cur, []).extend(range(a, a + k))
    return out


# ------------------------------------------------------------------ 6. tracked stocks that stopped trading (11-17 full check: CCO, RAMP)
def stopped_trading(close, days: int = 14) -> List[Dict]:
    """Tracked tickers whose last price is more than `days` calendar days older than the newest one (delisted, acquired or
    renamed): they keep sitting in lists and alerts with a frozen price."""
    import pandas as pd
    if close is None or close.empty:
        return []
    top = close.index.max()
    last = close.apply(lambda s: s.last_valid_index())
    old = last[last < top - pd.Timedelta(days=days)].sort_values()
    return [{"sym": k, "last": str(v.date())} for k, v in old.items() if v is not None]


STOP_WHY = (("1.03", "聲請破產"), ("3.01", "下市或不符上市標準"), ("2.01", "完成併購"), ("5.01", "控制權變更（被收購）"),
            ("15-12", "撤銷 SEC 登記（不再是上市公司）"), ("25-NSE", "交易所申請下市"))


def stop_reason(sub: Dict) -> List[str]:
    """Why a stock stopped trading, from its SEC submissions (recent 8-K items and forms 15 / 25)."""
    f = (sub or {}).get("filings", {}).get("recent", {})
    forms, items = f.get("form") or [], f.get("items") or []
    out = []
    for i, form in enumerate(forms[:40]):
        it = str(items[i] if i < len(items) else "")
        for code, zh in STOP_WHY:
            hit = (code in it and form.startswith("8-K")) if "." in code else form.startswith(code)
            if hit and zh not in out:
                out.append(zh)
    return out


def explain_stopped(rows: List[Dict], until: Optional[float] = None, rep: Optional[Dict] = None) -> List[Dict]:
    """Add 'why' from SEC for each stopped ticker (company map first; efts entity search when the ticker left the map)."""
    try:
        from wsb.data.edgar_holdings import _MAP_FILE
        cmap = json.loads(_MAP_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cmap = {}
    hdr = {"User-Agent": "WallStreetSentinel daily audit admin@example.invalid"}
    try:
        from wsb.data.stocks import universe
        names = {k: v[1] for k, v in ((universe().get("us") or {}).get("symbols") or {}).items()}
    except Exception:  # noqa: BLE001
        names = {}
    try:
        dcache = json.loads((DATA_DIR / "earn_distress.json").read_text(encoding="utf-8"))
        auto = json.loads((DATA_DIR / "earn_distress_auto.json").read_text(encoding="utf-8"))
        names.update({k: v.get("zh") for k, v in auto.items() if isinstance(v, dict) and v.get("zh") and k not in names})
    except Exception:  # noqa: BLE001
        dcache = {}
    for i, r in enumerate(rows):
        if over(until):
            cut(rep, "stopped", i, len(rows), "檔停止交易的股票查了原因")
            break
        cik = (cmap.get(r["sym"]) or {}).get("cik") or (dcache.get(r["sym"]) or {}).get("cik")   # distress radar keeps its own CIKs
        try:
            if not cik:
                js = json.loads(urllib.request.urlopen(urllib.request.Request(
                    f"https://efts.sec.gov/LATEST/search-index?keysTyped={r['sym']}", headers=hdr), timeout=20).read())
                hit = next((h for h in js.get("hits", {}).get("hits", []) if r["sym"] in str(h["_source"].get("tickers") or "").split(", ")), None)
                cik = hit["_id"] if hit else None
            if not cik and names.get(r["sym"]):                 # a delisted ticker leaves SEC's list: search by company name
                from urllib.parse import quote
                q = names[r["sym"]].split(",")[0].replace(" Inc", "").replace(" Corp", "").strip()
                js = json.loads(urllib.request.urlopen(urllib.request.Request(
                    f"https://efts.sec.gov/LATEST/search-index?keysTyped={quote(q)}", headers=hdr), timeout=20).read())
                hit = next((h for h in js.get("hits", {}).get("hits", []) if "Holdings" in h["_source"].get("entity", "")
                            or q.lower() in h["_source"].get("entity", "").lower()), None)
                hits = js.get("hits", {}).get("hits", [])
                hit = next((h for h in hits if "holdings" in h["_source"].get("entity", "").lower()), None) or hit
                cik = hit["_id"] if hit else None
            if cik:
                sub = json.loads(urllib.request.urlopen(urllib.request.Request(
                    f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=hdr), timeout=20).read())
                r["name"], r["why"] = sub.get("name"), stop_reason(sub)
        except Exception as e:  # noqa: BLE001
            r["why_error"] = str(e)[:80]
    return rows


IPO_BLANK_DAYS = 14          # a listing this recent with no offer price on the page is a parser miss, not old history


def ipo_blank_price(html: str, today) -> List[str]:
    """已掛牌 rows (tools.site_ipo._us_done) whose 發行價 cell is 「—」 and whose pricing date is within IPO_BLANK_DAYS.
    11-20: Anthropic, the largest IPO ever, sat there with no offer price / day-1 close and nothing flagged it."""
    from datetime import date as _date
    out = []
    for m in re.finditer(r'<tr><td><b>([^<]{2,80})</b>(?:(?!</tr>).)*?</td><td class="nw">(\d\d)-(\d\d)</td><td class="r">—</td>', html, re.S):
        try:
            d = _date(today.year, int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if d > today:                                        # a December row read in January
            d = _date(today.year - 1, d.month, d.day)
        if (today - d).days <= IPO_BLANK_DAYS:
            out.append(f"{m.group(1)}（{m.group(2)}-{m.group(3)} 定價）")
    return out


def missing_rule_releases(ahead: List[Dict], today, days: int = 7, minutes: Optional[Dict[str, str]] = None) -> List[str]:
    """Releases whose day follows a published fixed rule (ISM: 1st / 3rd business day) or stands in the Fed's own calendar
    (`minutes`) that fall in the next `days` days but are not in upcoming.json.  11-29: the cloud list had ISM services 12/3
    but not ISM manufacturing 12/1."""
    from datetime import date, timedelta
    from wsb.data import econ_official as EO
    have = {(x.get("key"), str(x.get("et") or "")[:10]) for x in ahead if x.get("kind") == "macro"}
    gap = lambda a, b: abs((date.fromisoformat(a) - date.fromisoformat(b)).days)  # noqa: E731
    out = []
    for day, names in sorted(EO.ism_days(today + timedelta(days=1), today + timedelta(days=days)).items()):
        key = "ism_mfg" if "ISM Manufacturing PMI" in names else "ism_svc"
        if not any(k == key and d and gap(d, day) <= EO.ISM_NEAR_DAYS for k, d in have):    # a source's own date may differ by a day
            out.append(f"{'ISM 製造業' if key == 'ism_mfg' else 'ISM 服務業'} {day}")
    for day in sorted(minutes or {}):                          # 12-26: the 12/30 FOMC minutes were in no list
        if (today + timedelta(days=1)).isoformat() <= day <= (today + timedelta(days=days)).isoformat() and ("minutes", day) not in have:
            out.append(f"聯準會會議紀錄 {day}")
    return out


def twin_releases(ahead: List[Dict], within: int = 5) -> List[str]:
    """Pure: the same monthly release listed on two days close together — one of the dates is wrong.  12-26: ISM manufacturing
    stood on 1/4 (our rule) and 1/5 (the source) and nothing noticed."""
    from datetime import date
    by: Dict[str, List[str]] = {}
    for x in ahead:
        if x.get("kind") == "macro" and x.get("key") and x.get("et"):
            by.setdefault(x["key"], []).append(str(x["et"])[:10])
    out = []
    for k, ds in by.items():
        ds = sorted(set(ds))
        out += [f"{k} {a}／{b}" for a, b in zip(ds, ds[1:]) if (date.fromisoformat(b) - date.fromisoformat(a)).days <= within]
    return out


US_ROWS = {"^GSPC", "^SOX", "^VIX", "HYG", "DX-Y.NYB", "BZ=F", "GC=F", "HG=F", "^MOVE"}      # shut on NYSE holidays (futures: no settlement)


def lagging_rows(dash: Dict, today) -> List[str]:
    """Price rows of macro_dash.json whose data day is older than the newest row's, once that newest day is over
    everywhere (it is before today, Taipei).  11-21: the card as a whole was fresh, so nothing flagged that the Nikkei,
    Hang Seng and HYG rows still showed 11-19 after a −5% Friday.  12-27: weekend stamps never count as the newest day, and a
    row is not late when its own market was shut on every day since (US / Taiwan calendars).  Hong Kong, Japan and other
    closures still land here: check before fixing."""
    from datetime import date as _date, timedelta as _td
    from wsb.data import exchange_cal as X
    shut = {"us": X.us_holidays(today.year - 1, today.year + 1)}
    try:
        shut["tw"] = X.tw_closed()
    except Exception:  # noqa: BLE001
        shut["tw"] = {}

    def missed(r, d) -> bool:
        hol = shut["tw"] if r.get("sym") == "^TWII" else shut["us"] if r.get("sym") in US_ROWS else {}
        return any((d + _td(days=i)).weekday() < 5 and (d + _td(days=i)).isoformat() not in hol for i in range(1, (newest - d).days + 1))

    def day(md: str):
        try:
            d = _date(today.year, int(md[:2]), int(md[3:5]))
        except (ValueError, TypeError):
            return None
        return _date(today.year - 1, d.month, d.day) if d > today else d
    rs = [(r, day(str(r.get("date") or ""))) for r in dash.get("rows") or [] if r.get("kind") == "pct"]
    rs = [(r, d) for r, d in rs if d]
    if not rs:
        return []
    days = [d for _, d in rs if d.weekday() < 5]
    newest = max(days) if days else None
    if newest is None or newest >= today:
        return []
    return [f"{r.get('zh')}（{r.get('date')}，其他列 {newest.strftime('%m-%d')}）" for r, d in rs if d < newest and missed(r, d)]


def gemini_unknown_groups(reply: str) -> List[str]:
    """Section codes in gemini_reply.md (### XYZ-n) that tools.site_gemini.GROUP / HIDE does not know.  11-22: the new TWC
    section fell back to the per-company layout because GROUP lacked it; Gemini found it, nothing automatic did."""
    from tools import site_gemini as G
    known = set(G.GROUP) | {h.rstrip("-") for h in G.HIDE}
    codes = set(re.findall(r"^### ([A-Z]{1,6})-", reply, re.M))
    return sorted(c for c in codes if c not in known)


def gemini_parse_fault(reply: str) -> str:
    """11-19 evening: runs 16:40–20:37 parsed to 3 items while the file held 57–69k chars, and the card said 「查了 0 家公司」.
    A long reply with few parsed company blocks is a parser fault, not a short answer: say so ('' when fine)."""
    from wsb.data import gemini_reply as GR
    body = reply.split(GR.SEP, 1)[1] if GR.SEP in reply else reply
    n = len((GR.parse(reply) or {}).get("items") or [])
    # 12-25: every link is now a 250-character redirect, and the hourly sheet asks for only a few blocks: 33,857 characters held
    # exactly 7 blocks and all 7 were read.  Links do not count, and a reply whose every 「### 」 block was read is not a fault.
    body = GR.URL_RX.sub("", body)
    heads = len(re.findall(r"(?m)^#{2,4} *[A-Z][A-Z0-9.\-]{0,11} *[｜|]", body))
    if len(body) > 30000 and n < 10 and not (heads and n >= heads):
        return f"Gemini 回答 {len(body):,} 字只解析出 {n} 家公司：多半是 wsb/data/gemini_reply.parse 停在半路（日期行或標題格式變了），不是回答太短"
    return ""


LAG = re.compile(r"資料期：本站\s*(\d{4}-\d{2}(?:-\d{2})?|\d{4}Q\d)\s*｜\s*官方\s*(\d{4}-\d{2}(?:-\d{2})?|\d{4}Q\d)\s*｜\s*(https?://\S+)")
OFFICIAL = ("stat.gov.tw", "mof.gov.tw", "moea.gov.tw", "cbc.gov.tw", "ndc.gov.tw", "fsc.gov.tw", "twse.com.tw", "tpex.org.tw", "taifex.com.tw",
            "stlouisfed.org", "bea.gov", "bls.gov", "census.gov", "federalreserve.gov", "treasury.gov", "sec.gov", "dgbas.gov.tw")


def read_items(reply: str) -> Dict:
    """Gemini's READ section (11-26, user: 「不希望下次還有甚麼數據還沒修」): the cards it covered this round, the 「然後呢」 wording
    problems, and the 「比官方慢」 lines — only those whose URL is on an issuing agency's own domain (news re-tellings are dropped)."""
    out: Dict = {"scope": "", "lag": [], "wording": []}
    for blk in re.split(r"(?m)^### ", reply or "")[1:]:
        head, _, body = blk.partition("\n")
        if not head.startswith("READ-"):
            continue
        if head.startswith("READ-範圍"):
            out["scope"] = head.split("｜", 1)[-1].strip()
            continue
        card = (re.search(r"#\d\d-\d\d", head) or re.search(r"#\d\d", head))
        lags = [m for m in LAG.finditer(blk) if any(d in m.group(3) for d in OFFICIAL)]
        for m in lags:
            out["lag"].append({"card": card.group(0) if card else "", "site": m.group(1), "official": m.group(2), "url": m.group(3).rstrip("）)。,，")})
        if not lags:
            out["wording"].append({"card": card.group(0) if card else "", "text": head.split("｜", 1)[-1].strip()[:120]})
    return out


# ------------------------------------------------------------------ run
def blind_movers(closes: Dict[str, List[float]], meta: Dict[str, Dict], z_min: float = 4.0, days: int = 5) -> List[Dict]:
    """Pure: untracked large companies whose biggest daily move in the last `days` sessions is ≥ z_min × their own normal
    day (σ of the 65 sessions before the last 15).  11-26: Sandisk fell 14% on 11-20 and SK hynix 32% in a month while
    neither was tracked, so no alert fired and the TrendForce report behind it never reached the site."""
    import numpy as np
    out = []
    for sym, cl in closes.items():
        c = np.array([x for x in cl if x is not None], float)
        if len(c) < 60:
            continue
        r = c[1:] / c[:-1] - 1
        sd = r[-80:-15].std()
        last = r[-days:]
        if not sd or not len(last):
            continue
        i = int(np.abs(last).argmax())
        z = last[i] / sd
        if abs(z) >= z_min:
            m = meta.get(sym) or {}
            out.append({"sym": sym, "name": m.get("name", "")[:40], "ind": m.get("ind"), "mcap_b": round((m.get("mcap") or 0) / 1e9),
                        "pct": round(last[i] * 100, 1), "z": round(float(z), 1), "m20": round((c[-1] / c[-21] - 1) * 100, 1)})
    return sorted(out, key=lambda x: -abs(x["z"]))


BLIND_MCAP = 4e10      # untracked-mover scan: US companies at least this large (USD)
BLIND_Z = 4.0          # … whose biggest day in the last 5 sessions is ≥ this × their normal day
TW_Z = 3.0             # Taiwan theme scan: move beyond the TAIEX ≥ this × normal gap
TW_GROUP = 3           # … with at least this many names in one industry on one day
TW_SOLO_Z = 5.0        # … or a single name this extreme
# US ADRs of Taiwan companies: the home listing is what the site tracks (11-27: ASX +21% on 11-23 was flagged as
# "untracked" although 3711.TW is on the watch list; it was the ADR catching up with two TW sessions, +5.5% and limit-up).
ADR_HOME = {"TSM": "2330.TW", "ASX": "3711.TW", "UMC": "2303.TW", "CHT": "2412.TW", "IMOS": "8150.TW"}


def untracked_us(rows: List[Dict], tracked: set, min_mcap: float = BLIND_MCAP) -> Dict[str, Dict]:
    """Pure: large US names not tracked, also skipping ADRs whose home listing is tracked."""
    return {r["sym"]: r for r in rows if (r.get("mcap") or 0) >= min_mcap and r.get("sym") not in tracked
            and ADR_HOME.get(r.get("sym")) not in tracked and "%" not in str(r.get("name"))}


# 12-16: the audit ran ~50 min on 12-15 (each Yahoo call may wait 20 s × a few hundred names). Each market scan now stops at
# this budget (and at the audit step's own deadline) and says how far it got; a cut scan is visible, not silent.
SCAN_BUDGET_S = 480
SCAN_TIMEOUT_S = 8


def budget_left(start: float, budget: float, now: Optional[float] = None) -> bool:
    """Pure: True while a scan that began at `start` is still inside `budget` seconds."""
    return ((time.time() if now is None else now) - start) < budget


SCAN_WORKERS = 4      # polite: at most 4 Yahoo requests at a time


def fetch_many(syms: List[str], one, stop, pause: float, workers: int = SCAN_WORKERS):
    """({sym: result}, how many were tried).  Runs `one(sym)` on a few threads; no new batch starts once `stop()` is true.
    A symbol that fails is left out."""
    from concurrent.futures import ThreadPoolExecutor
    out, done = {}, 0

    def safe(sym):
        try:
            return sym, one(sym)
        except Exception:  # noqa: BLE001
            return sym, None
        finally:
            time.sleep(pause)
    with ThreadPoolExecutor(workers) as ex:
        for i in range(0, len(syms), workers):
            if stop():
                break
            batch = syms[i:i + workers]
            out.update({s: v for s, v in ex.map(safe, batch) if v is not None})
            done += len(batch)
    return out, done


def scan_untracked(min_mcap: float = BLIND_MCAP, pause: float = 0.15, budget: float = SCAN_BUDGET_S, info: Optional[Dict] = None,
                   until: Optional[float] = None, rep: Optional[Dict] = None) -> List[Dict]:
    """US companies ≥ min_mcap in the full-market list that the site does not track → blind_movers (Yahoo chart API, ~2 min).
    Stops after `budget` seconds or at `until`; `info` gets {"done", "total", "cut"}."""
    from wsb.data.stocks import universe
    rows = (json.loads((DATA_DIR / "fullmarket_lists.json").read_text(encoding="utf-8")).get("markets") or {}).get("us") or []
    tracked = set()
    for m in universe().values():
        tracked |= set(m["symbols"])
    big = untracked_us(rows, tracked, min_mcap)
    start = time.time()

    def one(sym: str):
        j = json.loads(_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=6mo&interval=1d", SCAN_TIMEOUT_S))
        return j["chart"]["result"][0]["indicators"]["quote"][0]["close"]
    closes, done = fetch_many(list(big), one, lambda: over(until) or not budget_left(start, budget), pause)
    if done < len(big):
        cut(rep, "blind", done, len(big), "檔沒追蹤的美股掃過")
    if info is not None:
        info.update(done=done, total=len(big), cut=done < len(big))
    return blind_movers(closes, big, z_min=BLIND_Z)


def tw_clusters(series: Dict[str, Dict[str, float]], bench: Dict[str, float], meta: Dict[str, Dict], z_min: float = TW_Z,
                days: int = 7, group_min: int = TW_GROUP, solo_z: float = TW_SOLO_Z) -> List[Dict]:
    """Pure: untracked Taiwan stocks whose move, minus the TAIEX that day, is ≥ z_min × their own normal gap, in the last
    `days` sessions; returned per day when ≥ group_min names moved together (a theme), plus any single name ≥ 5×.
    11-26: eight IT-security names (資拓宏宇、資通、中華資安…) beat the market by ~16% on 11/20 while the TAIEX fell 6%,
    after the 永豐銀 hack and the 11/13 Microsoft outage — none were tracked and the site never wrote about it."""
    import numpy as np
    bd = sorted(bench)
    hits: Dict[str, List[Dict]] = {}
    for sym, s in series.items():
        ds = [d for d in bd if d in s]
        if len(ds) < 60:
            continue
        c, b = np.array([s[d] for d in ds]), np.array([bench[d] for d in ds])
        ex = (c[1:] / c[:-1] - 1) - (b[1:] / b[:-1] - 1)
        sd = ex[-80:-15].std()
        if not sd:
            continue
        for k in range(1, days + 1):
            z = ex[-k] / sd
            if abs(z) >= z_min:
                m = meta.get(sym) or {}
                hits.setdefault(ds[-k], []).append({"sym": sym, "name": m.get("name", ""), "ind": m.get("ind", ""),
                                                    "ex": round(float(ex[-k]) * 100, 1), "z": round(float(z), 1)})
    out = []
    for day, xs in sorted(hits.items(), reverse=True):
        groups: Dict[tuple, List[Dict]] = {}
        for x in xs:                                   # a theme = the same industry moving the same way on the same day
            groups.setdefault((x["ind"] or "—", x["z"] > 0), []).append(x)
        for (ind_, _up), g in groups.items():
            if len(g) >= group_min or any(abs(x["z"]) >= solo_z for x in g):
                out.append({"day": day, "ind": ind_, "n": len(g), "names": sorted(g, key=lambda x: -abs(x["z"]))[:10]})
    return out


def scan_untracked_tw(top: int = 200, otc_top: int = 60, pause: float = 0.12, budget: float = SCAN_BUDGET_S,
                      info: Optional[Dict] = None, until: Optional[float] = None, rep: Optional[Dict] = None) -> List[Dict]:
    """The day's most traded TWSE / TPEx stocks the site does not track → tw_clusters (official day tables + Yahoo, ~4 min)."""
    from datetime import datetime, timedelta, timezone
    from wsb.data.stocks import universe
    tracked = set((universe().get("tw") or {}).get("symbols") or {})
    lists = (json.loads((DATA_DIR / "fullmarket_lists.json").read_text(encoding="utf-8")).get("markets") or {}).get("tw") or []
    ind = {r.get("code"): r.get("ind") for r in lists}
    day = json.loads(_get("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL", 30))
    rows = sorted((r for r in day if str(r.get("Code", "")).isdigit() and len(r["Code"]) == 4), key=lambda r: -float(r.get("TradeValue") or 0))
    cand = {r["Code"] + ".TW": {"name": r.get("Name"), "ind": ind.get(r["Code"], "")} for r in rows[:top] if not r["Code"].startswith("00")}
    try:
        otc = json.loads(_get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes", 30))
        otc = [r for r in otc if str(r.get("SecuritiesCompanyCode", "")).isdigit() and len(r["SecuritiesCompanyCode"]) == 4]
        otc.sort(key=lambda r: -float(str(r.get("TransactionAmount") or 0).replace(",", "") or 0))
        cand.update({r["SecuritiesCompanyCode"] + ".TWO": {"name": r.get("CompanyName"), "ind": ind.get(r["SecuritiesCompanyCode"], "")} for r in otc[:otc_top]})
    except Exception:  # noqa: BLE001
        pass
    tz = timezone(timedelta(hours=8))

    def series(sym: str) -> Dict[str, float]:
        j = json.loads(_get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=6mo&interval=1d", SCAN_TIMEOUT_S))["chart"]["result"][0]
        return {datetime.fromtimestamp(t, tz).date().isoformat(): c for t, c in zip(j["timestamp"], j["indicators"]["quote"][0]["close"]) if c is not None}

    bench = series("^TWII")
    start = time.time()
    todo = [x for x in cand if x not in tracked]
    out, done = fetch_many(todo, series, lambda: over(until) or not budget_left(start, budget), pause)
    if done < len(todo):
        cut(rep, "tw_clusters", done, len(todo), "檔沒追蹤的台股掃過")
    if info is not None:
        info.update(done=done, total=len(todo), cut=done < len(todo))
    return tw_clusters(out, bench, cand)


# 12-16: the 12-15 run took ~50 minutes and ate the whole daily-task budget.  Every step is now timed (rep["timing"], seconds),
# each long loop stops at its own limit and says how far it got (rep["unfinished"]), and the whole audit stops starting new
# steps after TOTAL_S.  The report file is rewritten after every step, so a killed run still leaves what it found.
TOTAL_S = 20 * 60
STEP_S = {"site": 120, "selfcheck": 240, "stopped": 180, "blind": 300, "tw_clusters": 360, "officers": 180}
DEFAULT_STEP_S = 90


def over(until: Optional[float]) -> bool:
    return until is not None and time.time() > until


def cut(rep: Optional[Dict], step: str, done: int, total: int, what: str) -> None:
    """A loop hit its time limit: say how far it got (shown in the summary as 未完成)."""
    if rep is not None:
        rep.setdefault("unfinished", []).append(f"{STEP_ZH.get(step, step)}：時間到，只有 {done}／{total} {what}")


def _s_site(rep, until):
    try:
        html = _get(SITE + f"?v={int(time.time())}", int(max(10, min(60, until - time.time()))))
        rep["stale"] = [dict(c, tips=classify(c["tips"], time.time())) for c in stale_cards(html)]
    except Exception as e:  # noqa: BLE001
        html, rep["stale"] = "", []
        rep["site_error"] = str(e)
    rep["_html"] = html


def _s_hardcode(rep, until):
    rep["hardcode"] = [c for p, ls in changed_since().items() for c in hardcode_candidates(p, ls)][:60]


def _s_ipo(rep, until):
    from wsb.data.econcal import us_today
    rep["ipo_blank"] = ipo_blank_price(rep["_html"], us_today()) if rep.get("_html") else []


def _s_selfcheck(rep, until):
    try:
        import asyncio
        from tools import sys_health as H
        sc = DATA_DIR / "selfcheck_site.json"
        if sc.exists():
            sc.unlink()                                       # force a fresh hourly check now
        rep["selfcheck"] = asyncio.run(asyncio.wait_for(H.site_shown(time.time()), timeout=max(5.0, until - time.time())))
        sp = H.read_tail(DATA_DIR / "sec_push.log")
        rep["offline"] = H.offline_issues(sp, time.time())
        rep["overrun"] = [] if rep["offline"] else H.overrun_issues(sp, time.time()) + H.slow_source_issues(sp, time.time())
        import re as _re                                      # 12-03: a FRED 429 printed the raw api_key into the log
        if _re.search(r"(?:api_?key|token)=(?!\*\*\*|DEMO_KEY)[^&\s'\"]{6,}", str(sp), _re.I):
            rep["selfcheck"].append({"key": "key_leak", "urgent": True,   # 12-04: was a bare str → summary() crashed
                                     "text": "**金鑰外洩**：sec_push.log 有沒遮住的 api_key/token（錯誤訊息帶了完整網址）；找出那個來源，錯誤字串改用 wsb.health.redact。"})
    except Exception as e:  # noqa: BLE001
        rep["selfcheck"], rep["overrun"] = [], []
        rep["selfcheck_error"] = str(e) or type(e).__name__


def _s_routines(rep, until):
    try:                                                      # 3 routines: documented above but never run until 11-21
        from tools import site_routines as SR
        feed = Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed"
        rep["routines"] = [{"file": r["file"], "zh": r["zh"], "st": r["st"],
                            "age_h": None if r["age"] is None else round(r["age"], 1), "every_h": r["every"]}
                           for r in SR.rows(feed_dir=feed if feed.is_dir() else SR.FEED_DIR) if r["st"] not in ("ok", "wait", "done", "paused")]
    except Exception as e:  # noqa: BLE001
        rep["routines"], rep["routines_error"] = [], str(e)


def _s_holdings(rep, until):
    try:                                                      # private: holdings files that disagree (symbols only)
        from tools import holdings_guard as HG
        g = HG.compare(HG.read_all())
        rep["holdings_mismatch"] = [d["sym"] for d in g["diff"]] + (["（機器人主檔不見）"] if g["missing_primary"] else [])
    except ImportError:                                       # the public copy has no holdings_guard
        rep["holdings_mismatch"] = []
    except Exception as e:  # noqa: BLE001
        rep["holdings_mismatch"], rep["holdings_error"] = [], str(e)


def _s_ahead(rep, until):
    from wsb.data.econcal import us_today
    try:
        rep["ahead"] = json.loads(_get(SITE + f"upcoming.json?v={int(time.time())}", 30)).get("items") or []
    except Exception:  # noqa: BLE001
        rep["ahead"] = []
    try:                                                      # 11-29: ISM mfg 12/1 was missing (cloud: Nasdaq blocked, ISM not in FRED)
        import asyncio
        from wsb.data import econ_official as EO
        rep["ahead_missing"] = missing_rule_releases(rep["ahead"], us_today(), minutes=asyncio.run(EO.minutes_days())) if rep["ahead"] else []
        rep["ahead_twins"] = twin_releases(rep["ahead"])
        from datetime import datetime, timedelta, timezone    # 12-27: China's official PMI was in no list
        from wsb.data import cn_relcal as CN
        rep["ahead_missing"] += CN.missing(rep["ahead"], datetime.now(timezone(timedelta(hours=8)))) if rep["ahead"] else []
        from wsb.data import cn_pmi as CP                     # 12-31: released, but the number never reached the site
        m = CP.missing(time.time())
        rep["ahead_missing"] += [f"中國官方 PMI {m} 已公布超過 3 小時，本站還沒有數字"] if m else []
    except Exception as e:  # noqa: BLE001
        rep["ahead_missing"], rep["ahead_missing_error"] = [], str(e)


def _s_lagging(rep, until):
    try:
        from datetime import datetime, timedelta, timezone
        rep["lagging_rows"] = lagging_rows(json.loads(_get(SITE + f"macro_dash.json?v={int(time.time())}", 30)),
                                           datetime.now(timezone(timedelta(hours=8))).date())
    except Exception as e:  # noqa: BLE001
        rep["lagging_rows"], rep["lagging_rows_error"] = [], str(e)


def _s_stopped(rep, until):
    try:
        import pandas as pd
        rep["stopped"] = explain_stopped(stopped_trading((pd.read_pickle(DATA_DIR / "stock_prices.pkl") or {}).get("close")), until, rep)
    except Exception:  # noqa: BLE001
        rep["stopped"] = []


def _s_blind(rep, until):
    try:                                                      # 11-26: big untracked movers (the Sandisk / SK hynix blind spot)
        rep["blind"] = scan_untracked(info=rep.setdefault("scan", {}).setdefault("us", {}), until=until, rep=rep)
    except Exception as e:  # noqa: BLE001
        rep["blind"], rep["blind_error"] = [], str(e)


def _s_tw_clusters(rep, until):
    try:                                                      # 11-26: Taiwan theme moves among untracked names (資安族群)
        rep["tw_clusters"] = scan_untracked_tw(info=rep.setdefault("scan", {}).setdefault("tw", {}), until=until, rep=rep)
    except Exception as e:  # noqa: BLE001
        rep["tw_clusters"], rep["tw_clusters_error"] = [], str(e)


def _s_relay(rep, until):
    try:                                                      # PC-only official rows: tools.relay_push uploads them itself (11-26)
        from tools import relay_push as RP
        rep["relay"] = RP.summary(RP.load(), time.time())
    except Exception as e:  # noqa: BLE001
        rep["relay"] = f"電腦端接力狀態讀不到：{e}"


def _s_reads(rep, until):
    try:                                                      # hand-written reads older than the news they explain (11-25)
        feed = Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed"
        tj = json.loads(_get(SITE + f"threads.json?v={int(time.time())}", 30))
        rd = {n: json.loads((feed / n).read_text(encoding="utf-8")).get("updated") for n in ("threads_read.json", "dots_read.json", "tw_forecast.json")}
        rep["old_reads"] = old_reads(tj.get("threads") or [], rd, time.time())
        rep["empty_threads"] = empty_threads(tj.get("threads") or [])
    except Exception as e:  # noqa: BLE001
        rep["old_reads"], rep["old_reads_error"] = [], str(e)


def _s_officers(rep, until):
    try:                                                      # 12-09: Gemini-only seeds that nobody refreshed
        import requests
        rep["officers"] = officer_titles(requests.get("https://wallstreet-sentinel.pages.dev/sec_alerts.json", timeout=20).json().get("items") or [],
                                         until=until, rep=rep)
    except Exception as e:  # noqa: BLE001
        rep["officers"], rep["officers_error"] = [], str(e)


def missed_8k(hits: List[Dict], alerts: List[Dict], watch: Dict[str, list]) -> List[str]:
    """12-30: Alphabet's 8-K 1.05 (material cybersecurity incident) sent no alert because the SEC feed prints no line for that item.
    Independent check: SEC full-text search lists every filing with its items; each one worth an alert must be in sec_officers' alerts."""
    from wsb.data import sec_officers as S
    have, out = {str(a.get("acc")) for a in alerts}, {}
    for h in hits:
        s = h.get("_source") or {}
        acc, item = str(s.get("adsh") or str(h.get("_id") or "").partition(":")[0]), S.pick_item(s.get("items") or [])
        who = next((watch[str(int(c))] for c in s.get("ciks") or [] if str(int(c)) in watch), None)
        if item and who and acc and acc not in have:
            out[acc] = f"{who[1]}（{who[0]}）{s.get('file_date')} 第 {item} 項 {S.ITEMS[item]} {acc}"
    return list(out.values())


MISSED_DAYS, MISSED_CHUNK = 2, 20                     # alerts are kept 3 days; the search answers 500 above ~20 companies a call


def _s_sec_items(rep, until):
    import requests
    from datetime import datetime, timedelta, timezone
    from tools import sec_push as P
    from wsb.data import sec_officers as S
    watch = P.watch_list()
    ciks, hits, bad = list(watch), [], 0
    now = datetime.now(timezone.utc)
    parts = [ciks[i:i + MISSED_CHUNK] for i in range(0, len(ciks), MISSED_CHUNK)]
    for n, part in enumerate(parts):
        if over(until):
            cut(rep, "sec_items", n, len(parts), "批")
            break
        for k in range(3):
            try:
                r = requests.get(S.EFTS, headers=S.HDR, timeout=20, params={
                    "forms": "8-K", "ciks": ",".join(f"{int(c):010d}" for c in part), "dateRange": "custom",
                    "startdt": (now - timedelta(days=MISSED_DAYS)).strftime("%Y-%m-%d"), "enddt": now.strftime("%Y-%m-%d")})
                r.raise_for_status()
                hits += ((r.json().get("hits") or {}).get("hits")) or []
                break
            except (requests.RequestException, ValueError):
                time.sleep(1)
        else:
            bad += 1
    rep["missed_8k"] = missed_8k(hits, S.load().get("alerts") or [], watch)
    rep["missed_8k_unread"] = bad


def _s_late_index(rep, until):
    try:                                                      # 12-11: an index crash that waited in the hourly digest
        rep["late_index"] = scan_late_index(time.time())
    except Exception as e:  # noqa: BLE001
        rep["late_index"], rep["late_index_error"] = [], str(e)


def _s_hand_seeds(rep, until):
    try:
        from datetime import date
        feed = Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed"
        from wsb.data import policy_dates as PD
        rep["hand_seeds"] = stale_hand_seeds(feed, time.time()) + missing_etf_reviews(feed, date.today()) + PD.stale(date.today())
    except Exception as e:  # noqa: BLE001
        rep["hand_seeds"], rep["hand_seeds_error"] = [], str(e)


def unread_filings() -> List[str]:
    """12-19: hand-read SEC maps whose company has filed a newer 10-Q/10-K.  The card marked Oracle ⚠️ from 12/15, but nothing
    told the daily run, so the old backlog number stayed four days."""
    from tools import site_nvda_links as SNL, site_openai_links as SOL
    feed = Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed"     # on this PC the maps live in the site repo
    out = []
    for zh, name, extra in (("OpenAI 依賴地圖", "openai_links.json", None), ("輝達依賴地圖", "nvda_links.json", SNL.NVDA_CIK)):
        d = SOL.load(feed / name)
        if not d.get("items"):
            out.append(f"{zh}：讀不到 {name}")
            continue
        items = d.get("items") or []
        latest = SOL.latest_periodic(sorted({int(x["cik"]) for x in items if x.get("cik")} | ({extra} if extra else set())))
        out += [f"{zh}：{sym} {day}" for sym, day in SOL.stale(items, latest).items()]
        if extra and str(latest.get(str(extra)) or "") > str(d.get("self_filed") or "9999"):
            out.append(f"{zh}：輝達自己 {latest[str(extra)]}")
    return out


MOVED_RX = re.compile(r"\b410\b|'Gone'|relocated|has moved|deprecated", re.I)


def moved_sources(path: Path, since: float) -> List[str]:
    """12-20: the poll source answered 410 Gone (API moved) for two days and only showed up as 「偏舊」.  Waiting never fixes a moved
    address, so name it on the first day: [module｜first message] from the bot's own log."""
    from datetime import datetime
    out: Dict[str, str] = {}
    last: Dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()[-40000:]
    except OSError:
        return []
    for line in lines:
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ (?:WARNING|ERROR) ([^:]+): (.*)", line)
        if m and MOVED_RX.search(m.group(3)) and datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp() >= since:
            out.setdefault(m.group(2).strip(), m.group(3)[:160])
            last[m.group(2).strip()] = m.group(1)
    # 12-21: the poll source was fixed at 12-20 ~13:00 but was still reported the next morning; say when it last happened, and
    # mark a module whose last error is older than MOVED_QUIET_H hours as probably fixed (it would have errored again by now).
    quiet = time.time() - MOVED_QUIET_H * 3600
    def tag(k):
        t = last[k]
        old = datetime.strptime(t, "%Y-%m-%d %H:%M:%S").timestamp() < quiet
        return f"（最後一次 {t[5:16]}" + ("，之後沒再出現，可能已修好）" if old else "）")
    return [f"{k}｜{v}{tag(k)}" for k, v in out.items()]


MOVED_QUIET_H = 6   # sources the bot polls run at least every few hours; 6 h of silence after a 410 means the new address works


def _s_moved(rep, until):
    from wsb.config import DATA_DIR
    rep["moved"] = moved_sources(DATA_DIR / "sentinel.log", time.time() - 86400)


def _s_unread(rep, until):
    try:
        rep["unread"] = unread_filings()
    except Exception as e:  # noqa: BLE001
        rep["unread"], rep["unread_error"] = [], str(e)


def _s_gemini(rep, until):
    try:
        gr = Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed" / "gemini_reply.md"
        rep["gemini_groups"] = gemini_unknown_groups(gr.read_text(encoding="utf-8")) if gr.exists() else []
        rep["read"] = read_items(gr.read_text(encoding="utf-8")) if gr.exists() else {}
        rep["gemini_parse"] = gemini_parse_fault(gr.read_text(encoding="utf-8")) if gr.exists() else ""
    except Exception as e:  # noqa: BLE001
        rep["gemini_groups"], rep["gemini_groups_error"] = [], str(e)


# Cheap local checks first, the slow network scans last: when time runs out, what is skipped is the scan, not the basics.
STEPS = [("site", _s_site), ("hardcode", _s_hardcode), ("ipo", _s_ipo), ("routines", _s_routines), ("holdings", _s_holdings),
         ("relay", _s_relay), ("late_index", _s_late_index), ("hand_seeds", _s_hand_seeds), ("unread", _s_unread), ("moved", _s_moved), ("gemini", _s_gemini),
         ("ahead", _s_ahead), ("lagging", _s_lagging), ("reads", _s_reads), ("selfcheck", _s_selfcheck),
         ("officers", _s_officers), ("sec_items", _s_sec_items), ("stopped", _s_stopped), ("blind", _s_blind), ("tw_clusters", _s_tw_clusters)]
STEP_ZH = {"site": "讀網站", "hardcode": "寫死數字", "ipo": "IPO 發行價", "routines": "排程燈號", "holdings": "持股檔", "relay": "電腦端接力",
           "late_index": "急跌通知", "hand_seeds": "手寫資料檔", "unread": "待重讀財報", "moved": "來源搬家", "gemini": "Gemini 回答", "ahead": "接下來 3 天", "lagging": "總經儀表",
           "reads": "手寫判讀", "selfcheck": "網站自我檢查", "officers": "人事警報原文", "sec_items": "SEC 重大申報漏報", "stopped": "停止交易股票",
           "blind": "沒追蹤的美股大動", "tw_clusters": "沒追蹤的台股族群"}


def _save(rep: Dict) -> None:
    try:
        OUT.write_text(json.dumps({k: v for k, v in rep.items() if not k.startswith("_")}, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def main(total_s: float = TOTAL_S, steps=None) -> Dict:
    rep: Dict = {"ts": int(time.time()), "timing": {}, "unfinished": []}
    end = time.time() + total_s
    for name, fn in steps or STEPS:
        if time.time() >= end:
            rep["unfinished"].append(f"{STEP_ZH.get(name, name)}：總時限 {total_s / 60:g} 分鐘到了，這步沒跑")
            continue
        t = time.time()
        try:
            fn(rep, min(end, t + STEP_S.get(name, DEFAULT_STEP_S)))
        except Exception as e:  # noqa: BLE001
            rep[f"{name}_error"] = str(e) or type(e).__name__
        rep["timing"][name] = round(time.time() - t, 1)
        _save(rep)
    rep.pop("_html", None)
    rep["total_s"] = round(time.time() - rep["ts"], 1)
    _save(rep)
    return rep


READ_MAX_H = 48


def old_reads(threads: List[Dict], updated: Dict[str, str], now: float) -> List[str]:
    """Hand-written reads (no cloud routine rewrites them) that are older than 48 h while a thread is 升溫 or has a new official paper.
    11-25: they still said the NVIDIA chair would not take the CEO back, two days after the board did."""
    from tools.site_routines import parse_updated
    hot = [t.get("id") for t in threads if t.get("state") in ("升溫", "官方新文件")]
    if not hot:
        return []
    out = []
    for name, raw in updated.items():
        ts = parse_updated(raw)
        if ts is None or now - ts > READ_MAX_H * 3600:
            out.append(f"{name}（{raw or '沒有時間'}；升溫主線 {len(hot)} 條）")
    return out


# Files only Gemini (or a hand) writes — no program refreshes them — with the most days they may go unwritten.
# 12-09: tw_flow_seed.json (announced index constituent changes) sat empty from 11-21 while Gemini paused;
# 0050／0056 changes announced 12/4 (effective 12/18) never reached the card, and nothing said so.
HAND_SEEDS = {"tw_flow_seed.json": 10}


INDEX_SINCE = "2026-12-11"        # the day the direct index alert went live; earlier crash days had none
DANGER_INDEX = {"tw": "^TWII", "us": "^GSPC"}


def late_index_alerts(danger_keys: List[str], push_keys) -> List[str]:
    """Market-danger days (bot key danger:<mkt>:<day>:<level>) without the direct alert index:<symbol>:<day>:<lv> from
    tools/sec_push.  12-11: 台股 opened 3 % down and the bot's first two levels sat in the hourly digest until 10:21."""
    out = []
    for mkt, day in sorted({tuple(k.split(":")[1:3]) for k in danger_keys if k.startswith("danger:") and k.endswith(":3")}):
        sym = DANGER_INDEX.get(mkt)
        if sym and day >= INDEX_SINCE and not any(str(k).startswith(f"index:{sym}:{day}:") for k in push_keys):
            out.append(f"{day} {'台股' if mkt == 'tw' else '美股'}")
    return out


def scan_late_index(now: float) -> List[str]:
    import sqlite3
    c = sqlite3.connect(f"file:{(DATA_DIR / 'sentinel.db').as_posix()}?mode=ro", uri=True, timeout=5)
    try:
        keys = [k for (k,) in c.execute("select key from alert_log where ts > ? and key like 'danger:%'", (now - 3 * 86400,))]
    finally:
        c.close()
    return late_index_alerts(keys, json.loads((DATA_DIR / "sec_push.json").read_text(encoding="utf-8")).get("acc") or {})


def officer_titles(alerts: List[Dict], read=None, limit: int = 12, until: Optional[float] = None, rep: Optional[Dict] = None) -> List[str]:
    """12-10: 「輝達執行長離職」 was a pay filing and 「Constellation 執行長離職」 a title change; nobody compared the headline with the
    filing.  Each personnel headline of the last 3 days next to the first words of its own Item 5.02, for the daily run to read."""
    import asyncio
    from wsb.data import sec_officers as S

    async def fetch(url):
        doc = S.main_doc(await S.http.get(url, kind="text", headers=S.HDR, timeout=20, retries=1))
        return S._text(await S.http.get("https://www.sec.gov" + doc, kind="text", headers=S.HDR, timeout=20, retries=1)) if doc else ""

    async def go():
        out = []
        todo = [x for x in alerts if x.get("item") == "5.02"][:limit]
        for i, a in enumerate(todo):
            if over(until):
                cut(rep, "officers", i, len(todo), "則人事警報對過原文")
                break
            try:
                said = S.item502(await (read or fetch)(a.get("u") or a.get("url")))[:220]
            except Exception as e:  # noqa: BLE001
                said = f"讀不到原文（{str(e)[:40]}）"
            out.append(f"{a['t']} ← 原文：{said}")
        return out
    return S.http.run(go())                    # closes its HTTP session


def stale_hand_seeds(feed: Path, now: float, table: Optional[Dict[str, int]] = None) -> List[str]:
    from tools.site_routines import parse_updated
    out = []
    for name, days in (table or HAND_SEEDS).items():
        try:
            raw = json.loads((feed / name).read_text(encoding="utf-8")).get("updated")
        except Exception:  # noqa: BLE001
            out.append(f"{name}（讀不到）")
            continue
        ts = parse_updated(raw)
        if ts is None or now - ts > days * 86400:
            age = "—" if ts is None else f"{(now - ts) / 86400:.0f}"
            out.append(f"{name}（上次寫入 {raw or '沒有時間'}，{age} 天；應每 {days} 天內）")
    return out


ETF_REVIEW_DAY = 15        # from this day of a review month, an announce-rule ETF should already have its list in the seed


def missing_etf_reviews(feed: Path, today, rules: Optional[List[Dict]] = None) -> List[str]:
    """12-23: 00919 (the largest high-dividend ETF) reshuffled 8 in 8 out from 12/17, but tw_flow_seed.json had only 0050／0056 —
    the seed was fresh enough for HAND_SEEDS a week earlier, so nothing flagged it.  ETFs whose provider announces the date
    (rule "announce" in wsb.data.tw_desk.ETF_RULES) get only a month on the card; past mid-month the seed must name them."""
    if rules is None:
        from wsb.data.tw_desk import ETF_RULES as rules
    try:
        seed = json.loads((feed / "tw_flow_seed.json").read_text(encoding="utf-8"))
        items, note = seed.get("items") or [], seed.get("note") or ""
    except Exception:  # noqa: BLE001
        return []
    if today.day < ETF_REVIEW_DAY:
        return []
    ym = today.strftime("%Y-%m")
    out = []
    for r in rules:
        if r.get("rule") != "announce" or today.month not in r.get("months", ()):
            continue
        code = r["code"]
        hit = any(code in (x.get("what") or "") and str(x.get("date") or "").startswith(ym) for x in items)
        if not hit and f"{code}" not in note:          # the note may say "checked, not yet announced"
            out.append(f"tw_flow_seed.json 缺 {code} {ym} 定審（{r.get('index')}；到官方公告頁補，或在 note 寫「尚未公告」）")
    return out


def empty_threads(threads: List[Dict]) -> List[str]:
    """Story threads with no news at all in the window: usually the keyword set, not a quiet world.
    11-27: 中國經濟與政策 had 0 items in 7 days while China trade-surplus and AI-rout headlines ran (curly apostrophe in 「China’s」)."""
    return [f"{t.get('zh') or t.get('id')}（{t.get('id')}）" for t in threads if not (t.get("items") or [])]


def timing_lines(rep: Dict) -> List[str]:
    """12-16: how long the audit took, its slowest steps, and anything it stopped early (so 'none found' is not misread)."""
    tm = rep.get("timing") or {}
    if not tm:
        return []
    slow = sorted(tm.items(), key=lambda kv: -kv[1])[:4]
    out = [f"稽核耗時 {float(rep.get('total_s') or sum(tm.values())) / 60:.1f} 分鐘；最慢："
           + "、".join(f"{STEP_ZH.get(k, k)} {v:.0f} 秒" for k, v in slow)]
    out += ["⚠ 未完成（結果只有一部分，不代表沒有問題）：" + x for x in rep.get("unfinished") or []]
    return out


def summary(rep: Dict) -> str:
    # 2026-11-17: the site read timed out (home internet down) and this still printed 「偏舊卡片 0 張」 as if all were fresh
    lines = ([f"⚠ 讀不到網站（{rep['site_error']}）：偏舊卡片無法判斷，不是 0 張"] if rep.get("site_error")
             else [f"偏舊卡片 {len(rep.get('stale') or [])} 張："])
    lines = timing_lines(rep) + lines
    lines += ["⚠ " + i["text"] for i in rep.get("offline") or []]
    for c in rep.get("stale") or []:
        lines.append("  - " + c["card"] + "｜" + "；".join(
            f"{t['src']}（檢查 {t['checked']}，資料日 {t['data'] or '—'}"
            + ("；⚠ 抓取超過 " + str(t.get("max_hours")) + " 小時" if t.get("why") == "fetch" else "")
            + ("；⚠ 這次建置完全沒有檢查紀錄：抓取失敗，或程式漏了蓋時間" if t.get("why") == "never" else "")
            + ("；⚠ 資料日晚 " + str(t.get("data_age_d")) + " 天，容許 " + str(t.get("lag_days")) + " 天" if t.get("why") == "date" else "") + "）"
            for t in c["tips"] if t.get("why")) or ("（標記偏舊，但個別來源都在容許內）" if c["tips"] else ""))
    if rep.get("lagging_rows"):
        lines.append("⚠ 每日總經儀表有幾列的資料日落後其他列（當地休市可忽略，否則查 wsb/data/market.fill_meta_close）：" + "、".join(rep["lagging_rows"]))
    lines.append(f"寫死數字候選 {len(rep.get('hardcode') or [])} 處（最近 26 小時改過的行）：")
    for h in (rep.get("hardcode") or [])[:15]:
        lines.append(f"  - {h['file']}:{h['line']} 「{h['text']}」 {h['context']}")
    lines.append("排程紅黃燈：" + ("、".join(f"{r['zh']}（{r['st']}，{r['age_h']} 小時／應每 {r['every_h']} 小時）"
                                             for r in rep.get("routines") or []) or "沒有"))
    if rep.get("holdings_mismatch"):
        lines.append("⚠ 持股檔對不起來（只列代號）：" + "、".join(rep["holdings_mismatch"]))
    lines.append(f"自我檢查 {len(rep.get('selfcheck') or [])} 項：" + "；".join(i["text"] for i in rep.get("selfcheck") or []))
    if rep.get("ipo_blank"):
        lines.append("⚠ 剛掛牌的 IPO 沒有發行價（424B4 沒讀懂？查 wsb/data/ipo_data.offer_price，修好後把 OFFER_V 加一）：" + "、".join(rep["ipo_blank"]))
    if rep.get("relay"):
        lines.append("⚠ " + rep["relay"] + "（tools/relay_push：看 data_cache/relay_push.log）")
    if rep.get("old_reads"):
        lines.append("⚠ 手寫判讀比新聞舊（先讀原文再改寫）：" + "、".join(rep["old_reads"]))
    if rep.get("officers"):
        lines.append("人事警報標題對原文（逐則看標題有沒有說過頭）：" + "".join("\n  - " + x for x in rep["officers"]))
    if rep.get("missed_8k"):
        lines.append("⚠ 追蹤公司有重大 8-K，本站沒有發警報（查 wsb/data/sec_officers.refresh 讀到的項目）：" + "、".join(rep["missed_8k"]))
    if rep.get("missed_8k_unread") or rep.get("sec_items_error"):
        lines.append(f"⚠ SEC 重大申報漏報檢查沒跑完（{rep.get('missed_8k_unread') or rep.get('sec_items_error')} 批讀不到），不代表沒有漏報")
    if rep.get("late_index"):
        lines.append("⚠ 大盤急跌卻沒有立即通知（查 tools/sec_push.index_alerts 的報價與門檻）：" + "、".join(rep["late_index"]))
    if rep.get("hand_seeds"):
        lines.append("⚠ 只有 Gemini／手寫會更新的資料檔太久沒寫（Gemini 暫停時由 Claude 到官方公告頁補，或改成程式抓）：" + "、".join(rep["hand_seeds"]))
    if rep.get("moved"):
        lines.append("⚠ 來源說它搬家或停用了（等不會好，要改網址或換來源）：" + "；".join(rep["moved"]))
    if rep.get("unread"):
        lines.append("⚠ 手工讀的 SEC 對照表有公司交了更新的財報，今天要重讀原文並更新那一列：" + "、".join(rep["unread"]))
    if rep.get("empty_threads"):
        lines.append("⚠ 主線整段時間 0 則新聞（多半是關鍵字漏了，到 wsb/analytics/threads.py THREADS 對新聞標題補字）：" + "、".join(rep["empty_threads"]))
    rd = rep.get("read") or {}
    if rd.get("lag"):
        lines.append("⚠ Gemini READ：官方已公布更新一期、本站還沒有（先點開官方網址確認，再改成讀原始來源）：" + "；".join(
            f"{x['card']} 本站 {x['site']} → 官方 {x['official']} {x['url']}" for x in rd["lag"]))
    if rd.get("wording"):
        lines.append("Gemini READ：寫了等於沒寫（讀卡片原文確認後改寫）：" + "；".join(f"{x['card']} {x['text']}" for x in rd["wording"][:10]))
    if rd.get("scope"):
        lines.append("Gemini READ 本輪範圍：" + rd["scope"])
    if rep.get("gemini_parse"):
        lines.append("⚠ " + rep["gemini_parse"])
    if rep.get("gemini_groups"):
        lines.append("⚠ Gemini 回答有網站不認得的段落代碼（加到 tools/site_gemini.py GROUP 和 order）：" + "、".join(rep["gemini_groups"]))
    lines.append(f"即時推送超時：" + ("；".join(i["text"] for i in rep.get("overrun") or []) or "沒有"))
    if rep.get("blind"):
        lines.append(f"⚠ 沒追蹤的大公司大動（市值 {BLIND_MCAP / 1e8:,.0f} 億美元以上、近 5 天單日 ≥ {BLIND_Z:g} 倍平常波動；台股已追蹤的 ADR 不列；先讀原因，AI／台灣供應鏈相關的加進 settings.yaml 追蹤名單）："
                     + "；".join(f"{x['sym']} {x['name']}（{x['ind']}，{x['mcap_b']}B）{x['pct']:+.1f}%＝{x['z']:+.1f} 倍，20 天 {x['m20']:+.1f}%" for x in rep["blind"][:12]))
    if rep.get("tw_clusters"):
        lines.append(f"⚠ 台股沒追蹤的族群同步大動（扣掉加權指數後 ≥ {TW_Z:g} 倍平常差距、同一天同產業 {TW_GROUP} 檔以上，或單檔 ≥ {TW_SOLO_Z:g} 倍；先查原因：新聞、公告、政策，再決定加進追蹤名單或主線）："
                     + "；".join(f"{c['day'][5:]} {c.get('ind', '')} {c['n']} 檔：" + "、".join(f"{x['name']}{x['sym'].split('.')[0]}（{x['ind'] or '—'}）{x['ex']:+.1f}%" for x in c["names"][:6])
                                for c in rep["tw_clusters"][:5]))
    lines.append("停止交易的追蹤股票：" + ("、".join(f"{x['sym']}（最後 {x['last']}；SEC：{'、'.join(x.get('why') or []) or '查不到原因'}）"
                                                for x in rep.get("stopped") or []) or "沒有"))
    lines.append("接下來 3 天：" + "、".join(f"{x.get('zh')} {str(x.get('tpe'))[:10] if x.get('date_only') else x.get('tpe')}"
                                          for x in (rep.get("ahead") or [])[:10]))
    if rep.get("ahead_missing"):
        lines.append("⚠ 固定規則排得出、但 upcoming.json 沒有的總經發布（倒數與口播都會漏）：" + "、".join(rep["ahead_missing"]))
    if rep.get("ahead_twins"):
        lines.append("⚠ 同一份報告在幾天內列了兩個日期（其中一個是錯的）：" + "、".join(rep["ahead_twins"]))
    lines += scan_lines(rep)
    return "\n".join(lines)


def scan_lines(rep: Dict) -> List[str]:
    """Pure: the run's timing, and a warning when a market scan hit its budget (its blind-spot list is then incomplete)."""
    out = []
    names = {"us": "美股沒追蹤大公司", "tw": "台股沒追蹤族群"}
    for k, v in (rep.get("scan") or {}).items():
        if v.get("cut") and "timing" not in rep:          # step-timed runs already list it under 未完成 (cut())
            out.append(f"⚠ {names.get(k, k)}掃描到 {SCAN_BUDGET_S // 60} 分鐘上限就停：只看了 {v.get('done')}／{v.get('total')} 檔，名單不完整（Yahoo 慢；明天再看是否常態）")
    s = rep.get("secs") or {}
    if s:
        out.append("稽核耗時（秒）：" + "、".join(f"{k} {v}" for k, v in s.items()))
    return out


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):        # 11-26: a cp950 console crashed on ⚠ after the report was written
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    r = main()
    print(summary(r))
