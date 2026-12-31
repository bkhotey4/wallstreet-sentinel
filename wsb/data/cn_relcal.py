"""中國官方統計的發布日（2026-12-27）：12/31 的官方採購經理人指數（PMI）不在任何倒數，因為沒有來源給中國的日期。

來源：中國國家統計局「Regular Press Release Calendar of NBS in <年>」（https://www.stats.gov.cn/english/PressRelease/ReleaseCalendar/）。
目錄頁列出每年一份；年度頁是一張表：每項一列，12 欄是 1～12 月，格子寫「31/Thu」，下一列寫時間（9:30／10:00，北京＝台北時間）。
一格可能有兩個日期（2026 年 3 月的 PMI：4/Wed、31/Tue）；沒有發布寫「……」。表註：日期是預定的，可能調整。
只收會動市場的三類（KEYS）。快取 data_cache/econ_cn_relcal.json，每 3 天重抓；雲端讀不到時用電腦接力的 cn_relcal_seed.json。"""
from __future__ import annotations

import html as _html
import json
import logging
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_cn_relcal.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "cn_relcal_seed.json"
INDEX = "https://www.stats.gov.cn/english/PressRelease/ReleaseCalendar/"
HDR = {"User-Agent": "WallStreetSentinel research (public data reader)"}
TTL = 3 * 86400
RETRY = 6 * 3600
TPE = timezone(timedelta(hours=8))                       # Beijing time is the same
# phrase in the table's own item name → (key, 中文名)
KEYS = (("Purchasing Managers", "cn_pmi", "中國{m}官方採購經理人指數（PMI）"),
        ("National Economic Performance", "cn_activity", "中國{m}工業生產、零售與投資"),
        ("Consumer Price Index", "cn_cpi", "中國{m}消費者與生產者物價（CPI、PPI）"))
PMI_NEXT_MONTH_DAYS = 10                                  # a PMI dated 1st–10th is the previous month's (3/4 = February)


def _read(p: Path) -> Dict:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _txt(h: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def year_pages(index: str) -> Dict[int, str]:
    """{year: absolute url} from the index page."""
    out: Dict[int, str] = {}
    for href, y in re.findall(r'href="([^"]+)"[^>]*>[^<]*Release Calendar of NBS in (\d{4})', index or ""):
        out.setdefault(int(y), href if href.startswith("http") else INDEX + href.lstrip("./"))
    return out


def _period(key: str, d: date) -> str:
    """The month a release describes: PMI = its own month (unless dated early next month), the rest = the month before."""
    if key == "cn_pmi" and d.day > PMI_NEXT_MONTH_DAYS:
        return f"{d:%Y-%m}"
    return f"{d.replace(day=1) - timedelta(days=1):%Y-%m}"


def parse(page: str, year: int) -> List[Dict]:
    """[{key, date, time, period}] of the KEYS rows.  A row without exactly 12 month cells is skipped, never guessed."""
    rows = [[_txt(c) for c in re.findall(r"(?s)<t[dh]\b.*?</t[dh]>", tr)] for tr in re.findall(r"(?s)<tr\b.*?</tr>", page or "")]
    for r in rows:
        while len(r) > 1 and not r[-1]:                   # 12-31: the 2027 table ends every row with an empty cell → 0 rows were read
            r.pop()
    out: List[Dict] = []
    for i, r in enumerate(rows):
        hit =next((k for k in KEYS if len(r) == 14 and k[0] in r[1]), None)
        if not hit:
            continue
        tm = next((c for c in (rows[i + 1] if i + 1 < len(rows) else []) if re.fullmatch(r"\d{1,2}:\d{2}", c)), None)
        for m, cell in enumerate(r[2:], 1):
            for dd, wd in re.findall(r"(\d{1,2})\s*/\s*(Mon|Tue|Wed|Thu|Fri|Sat|Sun)", cell):
                try:
                    d = date(year, m, int(dd))
                except ValueError:
                    continue
                if d.strftime("%a") != wd:                # the weekday is the table's own check digit
                    log.warning("NBS calendar: %s %s is not a %s", hit[1], d, wd)
                    continue
                out.append({"key": hit[1], "date": d.isoformat(), "time": tm.zfill(5) if tm else None, "period": _period(hit[1], d)})
    return sorted(out, key=lambda x: (x["date"], x["key"]))


def load() -> Dict:
    """Own cache; the PC-relayed copy fills years the cloud could not read."""
    d, sd = _read(FILE), _read(SEED)
    years = {**(sd.get("years") or {}), **(d.get("years") or {})}
    return {**d, "years": years, "ts": max(float(d.get("ts") or 0), float(sd.get("ts") or 0))}


def write_seed(path=SEED) -> int:
    d = _read(FILE)
    n = sum(len(v.get("rows") or []) for v in (d.get("years") or {}).values())
    if n >= 12:                                           # never overwrite the relay copy with a broken read
        Path(path).write_text(json.dumps({"years": d["years"], "ts": d.get("ts")}, ensure_ascii=False), encoding="utf-8")
    return n


def refresh(force: bool = False, get=None, now: Optional[float] = None) -> Dict:
    """Synchronous; `get(url) -> str` can be faked.  A failed read keeps the last good years and tries again in RETRY."""
    now = now or time.time()
    st = _read(FILE)
    if (not force and now < float(st.get("next") or 0)) or (get is None and os.environ.get("WSB_OFFLINE")):
        return load()
    if get is None:
        import requests

        def get(url: str) -> str:
            r = requests.get(url, headers=HDR, timeout=20)
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.text
    y = datetime.fromtimestamp(now, TPE).year
    years, ok, bad = dict(st.get("years") or {}), False, []
    try:
        pages = year_pages(get(INDEX))
        for yy in (y, y + 1):                             # next year's table is posted in late December
            if yy in pages:
                rows = parse(get(pages[yy]), yy)
                if len(rows) >= 12:
                    years[str(yy)], ok = {"url": pages[yy], "rows": rows}, True
                else:                                     # posted but not understood ≠ not posted yet: say which (daily audit)
                    bad.append(str(yy))
                    log.warning("NBS calendar %s is posted but only %d rows were understood: %s", yy, len(rows), pages[yy])
    except Exception as e:  # noqa: BLE001
        log.info("NBS release calendar: %s", e)
    st = {"years": years, "ts": now if ok else st.get("ts"), "next": now + (TTL if ok and not bad else RETRY), "bad": bad}
    try:
        FILE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        log.info("NBS release calendar cache: %s", e)
    return load()


def items(now: datetime, days: int, d: Optional[Dict] = None) -> List[Dict]:
    """upcoming.json rows (kind cn_stat) inside the window.  No published time → date_only."""
    from zoneinfo import ZoneInfo
    d = refresh() if d is None else d
    lo, hi = now.astimezone(TPE), now.astimezone(TPE) + timedelta(days=days)
    zh = {k: z for _p, k, z in KEYS}
    out = []
    for v in (d.get("years") or {}).values():
        for r in v.get("rows") or []:
            tp = datetime.fromisoformat(f"{r['date']} {r.get('time') or '23:58'}").replace(tzinfo=TPE)
            if lo <= tp <= hi and r["key"] in zh:
                out.append({"kind": "cn_stat", "key": r["key"], "zh": zh[r["key"]].format(m=f" {int(r['period'][5:])} 月"),
                            "et": tp.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%dT%H:%M") if r.get("time") else "",
                            "tpe": tp.strftime("%Y-%m-%d %H:%M"), **({} if r.get("time") else {"date_only": True}), "src": v.get("url") or INDEX})
    return sorted(out, key=lambda x: x["tpe"])


def missing(ahead: List[Dict], now: datetime, days: int = 7, d: Optional[Dict] = None) -> List[str]:
    """Daily audit: official dates in the window that upcoming.json lacks; also says when no table covers the window."""
    d = refresh() if d is None else d
    have = {(x.get("key"), str(x.get("tpe"))[:10]) for x in ahead}
    out = [f"{x['zh']} {x['tpe'][:10]}" for x in items(now, days, d) if (x["key"], x["tpe"][:10]) not in have]
    end = (now + timedelta(days=days)).year
    if str(end) not in (d.get("years") or {}) and (end == now.year or now.day > 5):
        out.append(f"中國國家統計局 {end} 年發布日程" + ("已經公布，但程式看不懂表格（格式變了，要修 cn_relcal.parse）" if str(end) in (d.get("bad") or []) else "還沒讀到"))
    return out
