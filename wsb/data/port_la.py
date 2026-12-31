"""洛杉磯港每月貨櫃量（2026-11-30，待辦「LA/Long Beach 港口吞吐量」）。

為什麼要有：洛杉磯港是美國最大的貨櫃港，「滿櫃進口」幾乎就是美國從亞洲買多少東西；比航道船數更直接看到美國這一端的需求，
也最早看到關稅前搶進口、零售補庫存。來源：港方自己的年度統計頁
https://portoflosangeles.org/Business/statistics/Container-Statistics/Historical-TEU-Statistics-YYYY（HTML 表格，公開，
每月中旬更新上個月），以及港方每月的貨量新聞稿（「Seroka attributed …」那一句是港方自己講的原因）。
長灘港的統計頁對自動讀取回 403，不繞過，只用洛杉磯港。2019 年起逐年讀一次存起來（data_cache/econ_port_la.json，CI 保留 econ_*）；
今年與去年每天重讀（港方會修正）。雲端讀不到時用電腦端接力的 seed（research_feed/port_la_seed.json）。"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date
from html import unescape
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR
from . import http

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_port_la.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "port_la_seed.json"
BASE = "https://portoflosangeles.org"
YEAR_URL = BASE + "/Business/statistics/Container-Statistics/Historical-TEU-Statistics-{y}"
NEWS_URL = BASE + "/news/cargo-news-briefings"
PAGE = BASE + "/business/statistics/container-statistics"
HDR = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
TTL = 86400
FIRST = 2019
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
MON3 = [m[:3] for m in MONTHS]


def _cells(row: str) -> List[str]:
    return [re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", c))).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]


def _num(x: str) -> Optional[float]:
    try:
        return float(x.replace(",", ""))
    except (ValueError, AttributeError):
        return None


def parse_year(html: str, year: int) -> Dict[str, Dict]:
    """{'YYYY-MM': {li, le, tot}} from one year page: the table whose header has Loaded Imports / Loaded Exports / Total TEUs."""
    for t in re.findall(r"<table.*?</table>", html or "", re.S):
        rows = [_cells(r) for r in re.findall(r"<tr.*?</tr>", t, re.S)]
        if not rows or "Loaded Imports" not in rows[0]:
            continue
        h = rows[0]
        try:
            ci, ce, ct = h.index("Loaded Imports"), h.index("Loaded Exports"), h.index("Total TEUs")
        except ValueError:
            return {}
        out = {}
        for r in rows[1:]:
            if not r or r[0].strip().lower() not in MONTHS or len(r) <= ct:
                continue
            li, le, tot = _num(r[ci]), _num(r[ce]), _num(r[ct])
            if li is None or tot is None:
                continue
            out[f"{year}-{MONTHS.index(r[0].strip().lower()) + 1:02d}"] = {"li": li, "le": le, "tot": tot}
        return out
    return {}


def parse_news_list(html: str) -> List[str]:
    """Monthly cargo releases on the briefing page, newest first: /references/YYYY-news-releases/news_MMDDYY_<mon>_cargo."""
    seen = []
    for u in re.findall(r'href="(/references/\d{4}-news-releases/news_\d{6}_[a-z]{3,9}_cargo[^"]*)"', html or ""):
        if u not in seen:
            seen.append(u)
    return sorted(seen, key=lambda u: re.search(r"news_(\d{2})(\d{2})(\d{2})", u).group(3, 1, 2), reverse=True)


def parse_release(html: str) -> Dict:
    """The release's own month and the port's stated reason (the 'attributed … to …' sentence), verbatim English."""
    t = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>|<style.*?</style>", "", html or "", flags=re.S))))
    m = re.search(r"([A-Z][a-z]{2,3}\.? \d{1,2}, \d{4}) [–-] The Port of Los Angeles (?:handled|processed|moved)[^.]*? in (\w+)", t)
    why = re.search(r"attributed (?:the |this |October's |[A-Za-z]+'s )?[^.]*? to ([^.]+)\.", t)
    iso = ""
    if m:
        dm = re.match(r"([A-Z][a-z]{2})[a-z]?\.? (\d{1,2}), (\d{4})", m.group(1))
        if dm and dm.group(1).lower() in MON3:
            iso = f"{dm.group(3)}-{MON3.index(dm.group(1).lower()) + 1:02d}-{int(dm.group(2)):02d}"
    return {"date": iso, "month": (m.group(2) if m else ""), "why": why.group(1).strip() if why else ""}


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def _seed() -> Dict:
    try:
        return json.loads(SEED.read_text(encoding="utf-8")) if SEED.exists() else {}
    except (OSError, ValueError):
        return {}


async def refresh(force: bool = False, now: float = 0, today: Optional[date] = None) -> Dict:
    d = load()
    now = now or time.time()
    if not force and now - float(d.get("try") or 0) < TTL and d.get("m"):
        return d
    today = today or date.today()
    months: Dict[str, Dict] = dict(d.get("m") or {})
    have_years = {k[:4] for k in months}
    got, err = 0, ""
    for y in range(FIRST, today.year + 1):
        if str(y) in have_years and y < today.year - 1:          # closed years: read once
            continue
        try:
            rows = parse_year(await http.get(YEAR_URL.format(y=y), kind="text", headers=HDR, timeout=30, retries=1), y)
        except Exception as e:  # noqa: BLE001
            log.info("Port of LA %s: %s", y, e)
            err = f"{y}: {str(e)[:120]}"
            continue
        if rows:
            months.update(rows)
            got += 1
    rel = d.get("rel") or {}
    try:
        lst = parse_news_list(await http.get(NEWS_URL, kind="text", headers=HDR, timeout=30, retries=1))
        if lst and lst[0] != rel.get("url"):
            r = parse_release(await http.get(BASE + lst[0], kind="text", headers=HDR, timeout=30, retries=1))
            if r.get("month"):
                rel = {**r, "url": BASE + lst[0]}
    except Exception as e:  # noqa: BLE001
        log.info("Port of LA news: %s", e)
    d.update(m=dict(sorted(months.items())), rel=rel, **{"try": now})
    if got:
        d.update(ts=now, relayed=False, last_err="")
    else:
        d["last_err"] = err or "頁面讀到了，但找不到月統計表"
        sd = _seed()
        if sd.get("m") and float(sd.get("ts") or 0) > float(d.get("ts") or 0):
            d.update(m={**months, **sd["m"]}, rel=sd.get("rel") or rel, ts=sd["ts"], relayed=True)
    try:
        FILE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        log.info("Port of LA cache: %s", e)
    return d


def write_seed(path: Path) -> Dict:
    d = load()
    if not d.get("m") or d.get("relayed"):
        return {}
    out = {"ts": d.get("ts"), "m": d["m"], "rel": d.get("rel") or {}}
    Path(path).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def due_month(today: date) -> str:
    """The newest month the port should have posted by now: it adds a month around the middle of the next one (25th = slack)."""
    k = today.year * 12 + today.month - 1 - (1 if today.day >= 25 else 2)
    return f"{k // 12}-{k % 12 + 1:02d}"


def view(d: Optional[Dict] = None) -> Optional[Dict]:
    """Latest month: loaded imports and their year-on-year change, the same month's rank since 2019, exports, the 3-month sum."""
    d = load() if d is None else d
    m = d.get("m") or {}
    if not m:
        return None
    last = max(m)
    y, mo = int(last[:4]), int(last[5:])
    cur, prev = m[last], m.get(f"{y - 1}-{mo:02d}")
    same = {k[:4]: v["li"] for k, v in m.items() if k[5:] == last[5:]}
    rank = 1 + sum(1 for k, v in same.items() if k != last[:4] and v > cur["li"])

    def _sum3(yr: int) -> Optional[float]:
        ks = [f"{yr if mo - i > 0 else yr - 1}-{(mo - i - 1) % 12 + 1:02d}" for i in range(3)]
        return sum(m[k]["li"] for k in ks) if all(k in m for k in ks) else None

    s3, s3p = _sum3(y), _sum3(y - 1)
    pct = lambda a, b: None if a is None or not b else (a / b - 1) * 100   # noqa: E731
    rel = d.get("rel") or {}
    return {"ym": last, "li": cur["li"], "le": cur.get("le"), "tot": cur["tot"],
            "li_yoy": pct(cur["li"], prev and prev["li"]), "le_yoy": pct(cur.get("le"), prev and prev.get("le")),
            "rank": rank, "n_years": len(same), "since": min(same), "s3_yoy": pct(s3, s3p),
            "why": rel.get("why") if rel.get("month", "").lower()[:3] == MON3[mo - 1] else "",
            "rel_url": rel.get("url") or "", "rel_date": rel.get("date") or "", "ts": d.get("ts"), "relayed": d.get("relayed")}
