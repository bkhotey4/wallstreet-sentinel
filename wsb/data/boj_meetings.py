"""日本央行（BOJ）貨幣政策會議的官方預定日期（2026-12-16，每日排程發現 12/18 的日銀利率決策不在倒數與 upcoming.json）。

來源：日本銀行英文網站的會議表 https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm（每年一張表，第一欄是會議日，
例如「Dec. 17 (Thurs.), 18 (Fri.)」）。決策在會議最後一天公布，時間不固定（通常東京中午前後），所以只給日期。
讀到的日期只增不減，存 data_cache/econ_boj_meet.json（CI 保留 econ_*）。讀不到就不列，不推算。"""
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
FILE = DATA_DIR / "econ_boj_meet.json"
URL = "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm"
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
TTL = 86400
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
CELL = re.compile(r"^\s*([A-Z][a-z]+)\.?\s+(\d{1,2})\s*\([^)]*\)(?:\s*,\s*(?:([A-Z][a-z]+)\.?\s+)?(\d{1,2})\s*\([^)]*\))?")


def _text(h: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", h or ""))).strip()


def parse_page(html: str) -> Dict[str, List[str]]:
    """Year → the decision days (the last day of each meeting), ISO, from the BOJ schedule page."""
    out: Dict[str, List[str]] = {}
    for part in re.split(r"<caption[^>]*>", html or "")[1:]:
        m = re.match(r"\s*Table\s*:\s*(\d{4})", _text(part[:80]))
        if not m:
            continue
        yr = int(m.group(1))
        body = part.split("</table>")[0]
        days = []
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
            td = re.search(r"<td[^>]*>(.*?)</td>", row, re.S)
            if not td:
                continue
            c = CELL.match(_text(td.group(1)))
            if not c:
                continue
            mon = MONTHS.get(c.group(1)[:3].lower())
            if not mon:
                continue
            if c.group(4):                                  # two-day meeting: the decision is the second day
                mon2 = MONTHS.get((c.group(3) or "")[:3].lower(), mon) if c.group(3) else mon
                d, mon = int(c.group(4)), mon2
            else:
                d = int(c.group(2))
            try:
                days.append(date(yr, mon, d).isoformat())
            except ValueError:
                pass
        if days:
            out[str(yr)] = sorted(set(days))
    return out


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def refresh(force: bool = False, get=None) -> Dict:
    """Synchronous; `get(url) -> str` can be faked in tests.  Keeps earlier years when a fetch fails."""
    st = load()
    if not force and time.time() - float(st.get("try") or 0) < TTL and st.get("years"):
        return st
    if get is None:
        import requests

        def get(url: str) -> str:
            r = requests.get(url, headers=UA, timeout=20)
            r.raise_for_status()
            return r.text
    years = dict(st.get("years") or {})
    try:
        for y, ds in parse_page(get(URL)).items():
            years[y] = sorted(set(years.get(y) or []) | set(ds))
    except Exception as e:  # noqa: BLE001
        log.info("BOJ schedule: %s", e)
    st = {"years": years, "try": time.time(), "url": URL}
    try:
        FILE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        log.info("BOJ schedule cache: %s", e)
    return st


def next_decision(st: Dict, today: date) -> Optional[Dict]:
    """{date, url} of the next decision day on or after today, or None."""
    ds = sorted(d for y in (st.get("years") or {}).values() for d in y if d >= today.isoformat())
    return {"date": ds[0], "url": st.get("url") or URL} if ds else None
