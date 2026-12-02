"""台灣官方統計的預告發布日（2026-12-02，待辦 #157「台灣數據日曆是每月第幾天的慣例推算」）。

來源：行政院主計總處統計資訊網「預告發布時間表」（https://www.stat.gov.tw/News_NoticeCalendar.aspx?n=3717）。
同一頁列出 16 個機關、約 90 項統計未來 12 個月的發布日（主計總處物價、財政部海關進出口、經濟部外銷訂單、
國發會景氣對策信號、央行存放款等），頁面把資料放在 `var VueData = {...}` 這段 JSON：
  * VueData.year／month：第一欄的民國年與月份（例如 115、10 ＝ 2026 年 10 月起 12 個月）；
  * list[].timedatas[i]：第 i 欄（月份 = 起始月 + i）的 [{"date": "23" 或 "23日以前", "time": "16:00", "notice": "(11511)"}]；
    notice 是資料所屬期間（民國年月），date 只有日。
「23日以前」這類只給上限的日子記成那一天並標 by=True（卡片寫「…以前」）。快取 data_cache/econ_tw_relcal.json，每週重抓。"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR
from .exchange_cal import tpe_today as _tpe_today

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_tw_relcal.json"
PAGE = "https://www.stat.gov.tw/News_NoticeCalendar.aspx?n=3717"
URL = PAGE + "&Dept=all&page=1&PageSize=200"
HDR = {"User-Agent": "WallStreetSentinel research (public data reader)"}
TTL = 7 * 86400
MARK = "var VueData = "
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_relcal_seed.json"   # PC relay copy (cloud may be blocked)


def _read(p: Path) -> Dict:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:  # noqa: BLE001
        return {}


def _load() -> Dict:
    """Own cache, with the PC-relayed seed's items merged under it (the seed fills dates the cloud could not read)."""
    d, sd = _read(FILE), _read(SEED)
    if sd.get("items"):
        items = {k: dict(v) for k, v in sd["items"].items()}
        for k, v in (d.get("items") or {}).items():
            items[k] = {**v, "dates": {**(items.get(k) or {}).get("dates", {}), **v.get("dates", {})}}
        d = {**d, "items": items}
    return d


def write_seed(path=SEED) -> int:
    d = _read(FILE)
    if len(d.get("items") or {}) < 20:                   # never overwrite the relay copy with a broken read
        return len(d.get("items") or {})
    Path(path).write_text(json.dumps({"items": d["items"], "fetched": d.get("fetched")}, ensure_ascii=False), encoding="utf-8")
    return len(d["items"])


def _period(notice: str) -> Optional[str]:
    """'(11511)' → '2026-11'; quarters / years / ranges → None (kept as text)."""
    m = re.fullmatch(r"\((\d{3})(\d{2})\)", (notice or "").strip())
    return f"{int(m.group(1)) + 1911}-{m.group(2)}" if m else None


def parse(html: str) -> Dict[str, Dict]:
    """{name: {"dept": ..., "dates": {iso: {"time", "notice", "period", "by"}}}} from the calendar page."""
    i = (html or "").find(MARK)
    if i < 0:
        return {}
    v, _ = json.JSONDecoder().raw_decode(html[i + len(MARK):])
    y0, m0 = int(v.get("year") or 0) + 1911, int(v.get("month") or 0)
    if y0 < 2000 or not 1 <= m0 <= 12:
        return {}
    out: Dict[str, Dict] = {}
    for it in v.get("list") or []:
        name = str(it.get("name") or "").strip()
        if not name:
            continue
        dates: Dict[str, Dict] = {}
        for k, col in enumerate(it.get("timedatas") or []):
            y, m = y0 + (m0 - 1 + k) // 12, (m0 - 1 + k) % 12 + 1
            for c in col or []:
                dm = re.match(r"(\d{1,2})", str(c.get("date") or ""))
                if not dm:
                    continue
                try:
                    day = date(y, m, int(dm.group(1)))
                except ValueError:
                    continue
                dates[day.isoformat()] = {"time": c.get("time") or "", "notice": c.get("notice") or "",
                                          "period": _period(c.get("notice") or ""), "by": "以前" in str(c.get("date"))}
        if dates:
            out[name] = {"dept": it.get("DeptName") or "", "dates": dates}
    return out


def refresh(force: bool = False, get=None) -> Dict:
    d = _load()
    if not force and time.time() - float(d.get("ts") or 0) < TTL and d.get("items"):
        return d
    if get is None and os.environ.get("WSB_OFFLINE"):          # tests never touch the network
        return d
    try:
        if get is None:
            import requests
            r = requests.get(URL, headers=HDR, timeout=40)
            r.raise_for_status()
            html = r.text
        else:
            html = get(URL)
        items = parse(html)
        if not items:
            raise ValueError("no VueData list on the calendar page")
        old = _read(FILE).get("items") or {}
        for k, v in items.items():                    # keep past dates from earlier reads (the page rolls forward)
            v["dates"] = {**(old.get(k) or {}).get("dates", {}), **v["dates"]}
        d = {"items": {**old, **items}, "ts": time.time(), "fetched": time.time()}
        FILE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        log.info("TW release calendar: %s", e)
        d = {**d, "ts": time.time() - TTL + 6 * 3600, "error": str(e)[:200]}   # retry in 6 h, keep the last good list
        try:
            FILE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    return d


def next_release(d: Dict, name: str, today: Optional[date] = None) -> Optional[Dict]:
    """The first announced date on or after today for the item called exactly `name`."""
    today = today or _tpe_today()
    ds = ((d.get("items") or {}).get(name) or {}).get("dates") or {}
    fut = sorted(k for k in ds if k >= today.isoformat())
    if not fut:
        return None
    return {"date": fut[0], **ds[fut[0]], "dept": (d["items"][name] or {}).get("dept")}


def names(d: Dict) -> List[str]:
    return sorted((d.get("items") or {}).keys())
