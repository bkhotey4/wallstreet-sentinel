"""央行理監事聯席會議（利率決策）的官方預定日期（2026-11-29，待辦「台灣大事件的日期還是慣例推算」）。

央行每年 12 月中發一則新聞稿「X年中央銀行理監事聯席會議預定日期」，例如 114/12/18 的第 213 號：115 年 3/19、6/18、9/17、12/17。
這裡讀新聞稿列表前兩頁找這個標題，讀到就把日期記下來（只增不減，存 data_cache/econ_cbc_meet.json，CI 保留 econ_*）；
115 年那則已經滾出列表，所以直接列在 SEED。讀不到時，日曆照舊用「3／6／9／12 月第三個週四」推算並標「約」。"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date
from html import unescape
from typing import Dict, List, Optional

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_cbc_meet.json"
BASE = "https://www.cbc.gov.tw"
LISTS = [BASE + "/tw/lp-302-1.html", BASE + "/tw/lp-302-1-2-20.html"]
SEED = {"115": BASE + "/tw/cp-302-189514-82841-1.html"}
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
TTL = 86400
TITLE = re.compile(r"(\d{3})年中央銀行理監事聯席會議預定日期")


def _text(h: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", h or "")))


def parse_list(html: str) -> Dict[str, str]:
    """ROC year → URL of that year's schedule notice, from a press-release list page."""
    out = {}
    for href, title in re.findall(r'<a[^>]+href="([^"]*cp-302-[^"]+)"[^>]*title="([^"]*)"', html or ""):
        m = TITLE.search(unescape(title))
        if m:
            out[m.group(1)] = href if href.startswith("http") else BASE + href
    return out


def parse_notice(html: str, roc: str) -> List[str]:
    """The dates listed after 「日期如下」 in that year's notice, as ISO dates (only that year's)."""
    t = _text(html)
    i = t.find("日期如下")
    if i < 0:
        return []
    seg = t[i: i + 300]
    out = []
    for y, m, d in re.findall(r"(\d{3})年(\d{1,2})月(\d{1,2})日", seg):
        if y == roc:
            try:
                out.append(date(int(y) + 1911, int(m), int(d)).isoformat())
            except ValueError:
                pass
    return sorted(set(out))


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def refresh(force: bool = False, get=None) -> Dict:
    """Synchronous (the 台灣數據日曆 is built synchronously).  `get(url) -> str` can be faked in tests."""
    st = load()
    if not force and time.time() - float(st.get("try") or 0) < TTL and st.get("years"):
        return st
    if get is None:
        import requests

        def get(url: str) -> str:
            r = requests.get(url, headers=UA, timeout=20)
            r.raise_for_status()
            return r.text
    years: Dict[str, Dict] = dict(st.get("years") or {})
    urls = dict(SEED)
    for u in LISTS:
        try:
            urls.update(parse_list(get(u)))
        except Exception as e:  # noqa: BLE001
            log.info("CBC press list %s: %s", u, e)
    for roc, u in sorted(urls.items()):
        if roc in years and years[roc].get("dates"):
            continue
        try:
            ds = parse_notice(get(u), roc)
        except Exception as e:  # noqa: BLE001
            log.info("CBC schedule %s: %s", roc, e)
            continue
        if ds:
            years[roc] = {"dates": ds, "url": u}
    st = {"years": years, "try": time.time()}
    try:
        FILE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        log.info("CBC schedule cache: %s", e)
    return st


def next_meeting(st: Dict, today: date) -> Optional[Dict]:
    """{date, url} of the next official meeting on or after today, or None (schedule not published yet)."""
    best = None
    for roc, y in (st.get("years") or {}).items():
        for d in y.get("dates") or []:
            if d >= today.isoformat() and (best is None or d < best["date"]):
                best = {"date": d, "url": y.get("url") or ""}
    return best
