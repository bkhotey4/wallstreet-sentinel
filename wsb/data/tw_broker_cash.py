"""證券劃撥存款（2026-12-28，台股覆蓋清單的「缺」）：散戶放在券商交割帳戶、隨時能買股票的錢。

官方來源：中央銀行「證券劃撥存款」月表（1991 年起，單位新台幣億元），同一張表附股票融資餘額、日均成交值、月均股價指數。
  入口 https://www.cbc.gov.tw/tw/np-974-1.html → 當月頁（cp-974-…）→ ODS 檔；檔案網址每月換，所以每次從入口找，不寫死。
  每月 20 幾日公布上個月（和「金融情況」新聞稿同一天）。
注意：官方註解寫明，存款包含證券自營商自有資金、客戶交割帳戶、與交易所的交割專戶，所以不是「純散戶」的錢。
快取 data_cache/econ_tw_broker_cash.json；雲端抓不到時用電腦端接力的 research_feed/tw_broker_cash_seed.json。"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import time
import zipfile
from statistics import median
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_tw_broker_cash.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_broker_cash_seed.json"
BASE = "https://www.cbc.gov.tw"
PAGE = BASE + "/tw/np-974-1.html"
TTL = 12 * 3600
MIN_ROWS = 300                                     # the table has 400+ months; far fewer means the layout changed
BIG_DROP = -10.0                                   # % in one month (ten-day average): rare enough to replay, see view()
COLS = ("end", "end_chg", "avg", "avg_chg", "m1b", "margin", "turnover", "index")
CELL = re.compile(r"<table:(?:covered-)?table-cell\b([^>]*?)(?:/>|>(.*?)</table:(?:covered-)?table-cell>)", re.S)


def parse(ods: bytes) -> Dict[str, Dict]:
    """{「2026-11」: {end, end_chg, avg, avg_chg, m1b, margin, turnover, index}} from the ODS file (exact cell values, not the rounded text)."""
    try:
        x = zipfile.ZipFile(io.BytesIO(ods)).read("content.xml").decode("utf-8")
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError):
        return {}
    out: Dict[str, Dict] = {}
    for row in re.findall(r"<table:table-row\b.*?</table:table-row>", x, re.S):
        cells: List = []
        for attrs, body in CELL.findall(row):
            v = re.search(r'office:value="([^"]+)"', attrs)
            val = float(v.group(1)) if v else re.sub(r"<[^>]+>", "", body or "").strip()
            n = re.search(r'number-columns-repeated="(\d+)"', attrs)
            cells += [val] * min(int(n.group(1)) if n else 1, 12)
        m = re.fullmatch(r"(\d{2,3})/(\d{1,2})", str(cells[0]).strip()) if cells else None
        nums = [c for c in cells[1:9]]
        if m and len(nums) == 8 and all(isinstance(c, float) for c in nums):
            out[f"{int(m.group(1)) + 1911}-{int(m.group(2)):02d}"] = dict(zip(COLS, nums))     # 2010 is typed 「99/1」, other years 「100/01」
    return out


def _get(url: str) -> bytes:
    import requests
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    return r.content


def fetch(get=None) -> Dict[str, Dict]:
    get = get or _get
    m = re.search(r"/tw/cp-974-[\w-]+\.html", get(PAGE).decode("utf-8", "replace"))
    if not m:
        raise ValueError("no month page behind np-974")
    page = get(BASE + m.group(0)).decode("utf-8", "replace")
    f = re.search(r'href="([^"]*/dl-[^"]+)"[^>]*>(?:\s|<[^>]+>)*ODS', page)
    if not f:
        raise ValueError("no ODS link on the month page")
    rows = parse(get(f.group(1) if f.group(1).startswith("http") else BASE + f.group(1)))
    if len(rows) < MIN_ROWS:
        raise ValueError(f"only {len(rows)} months parsed")
    ks = [int(k[:4]) * 12 + int(k[5:]) for k in sorted(rows)]
    if ks[-1] - ks[0] + 1 != len(ks):                        # month-on-month changes and forward returns count rows: no holes allowed
        raise ValueError(f"{ks[-1] - ks[0] + 1 - len(ks)} months missing inside the table")
    return rows


def _read(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    """The copy with the newer month; on a tie the one read later."""
    return max((_read(FILE), _read(SEED)), key=lambda d: (max(d.get("m") or {"": 0}), float(d.get("ts") or 0)))


def refresh(force: bool = False, get=None, now: Optional[float] = None) -> Dict:
    now = time.time() if now is None else now
    d = _read(FILE)
    if not force and now - float(d.get("try") or 0) < TTL and d.get("m"):
        return load()
    if get is None and os.environ.get("WSB_OFFLINE"):
        return load()
    from ..health import HEALTH
    try:
        d = {"m": fetch(get), "ts": now, "try": now}
        HEALTH.ok("tw_broker_cash", len(d["m"]), every=TTL)
    except Exception as e:  # noqa: BLE001                  (keep the last good table with its own read time)
        d["try"] = now - TTL + 3600                          # try again in an hour
        HEALTH.fail("tw_broker_cash", e, every=TTL)
        log.warning("CBC brokerage deposits: %s", e)
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass
    return load()


def write_seed(path=None) -> str:
    d = load()
    if len(d.get("m") or {}) < MIN_ROWS:                     # never overwrite the relay copy with a stub
        return ""
    Path(path or SEED).write_text(json.dumps({"m": d["m"], "ts": d.get("ts")}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return max(d["m"])


def view(d: Optional[Dict] = None) -> Dict:
    """The newest month against the table's own history, and what the index did after earlier months with a drop this large."""
    m = (d or load()).get("m") or {}
    ks = sorted(m)
    if len(ks) < 24:
        return {}
    pct = {k: (m[k]["avg"] / m[p]["avg"] - 1) * 100 for p, k in zip(ks, ks[1:]) if m[p]["avg"]}
    k, cur = ks[-1], m[ks[-1]]
    peak = max(ks[-24:], key=lambda x: m[x]["avg"])
    ratio = {x: m[x]["margin"] / m[x]["end"] * 100 for x in ks if m[x]["end"]}
    out = {"ym": k, **cur, "pct": pct[k], "since": ks[0], "n": len(ks),
           "biggest": cur["avg_chg"] == min(v["avg_chg"] for v in m.values()),                     # in 億元
           "rank_pct": 1 + sum(v < pct[k] for v in pct.values()),                                    # in %: 1 = the largest fall ever
           "peak": peak, "from_peak": (cur["avg"] / m[peak]["avg"] - 1) * 100,
           "ratio": ratio[k], "ratio_rank": round(sum(v < ratio[k] for v in ratio.values()) / len(ratio) * 100),
           "series": [{"ym": x, **m[x], "pct": pct.get(x)} for x in ks[-24:]]}
    ix, ahead = [m[x]["index"] for x in ks], {}
    for h in (3, 6):
        fwd = {ks[i]: (ix[i + h] / ix[i] - 1) * 100 for i in range(len(ks) - h) if ix[i]}
        hit = [fwd[x] for x in fwd if pct.get(x, 0) <= BIG_DROP]
        if len(hit) >= 8:
            a = list(fwd.values())
            ahead[h] = {"n": len(hit), "med": median(hit), "up": sum(v > 0 for v in hit) / len(hit) * 100,
                        "all_med": median(a), "all_up": sum(v > 0 for v in a) / len(a) * 100}
    out["ahead"] = ahead
    return out
