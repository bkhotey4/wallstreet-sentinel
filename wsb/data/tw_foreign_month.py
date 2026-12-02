"""外資每月買賣超（證交所 BFI82U 月報，億元；2026-11-29）。

為什麼要有：台股進場環境卡的「外資動向」原本只看近 5 個交易日，沒有歷史可以檢驗。證交所的三大法人月合計
（/rwd/zh/fund/BFI82U?type=month&monthDate=YYYYMM01，2004-04 起）可以回頭看「指數在長期均線之上、外資卻連三個月賣超」
之後台股怎麼走。
- 歷史月份：research_feed/tw_foreign_month_seed.json（電腦一次抓齊，官方月合計不會再改）。
- 每次建置只補這個月和上個月（2 次請求，最多每 6 小時一次），存在 data_cache/econ_tw_foreign_month.json（CI 保留 econ_*）。
外資＝名稱以「外資」開頭的列加總（早年叫「外資」，後來是「外資及陸資（不含外資自營商）」＋「外資自營商」），和每日版同口徑。
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date
from pathlib import Path
from typing import Dict, Optional

from ..config import DATA_DIR
from . import http

from .exchange_cal import tpe_today as _tpe_today  # noqa: E402  Taipei date on UTC runners (12-02)
log = logging.getLogger(__name__)
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_foreign_month_seed.json"
FILE = DATA_DIR / "econ_tw_foreign_month.json"
URL = "https://www.twse.com.tw/rwd/zh/fund/BFI82U"
HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.twse.com.tw/"}
EVERY = 6 * 3600


def _n(s) -> Optional[float]:
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return None


def parse(js: Dict) -> Optional[float]:
    """One month's foreign net buying (億元) from the BFI82U month table; None when the table or the row is missing."""
    if js.get("stat") != "OK" or not js.get("data"):
        return None
    vals = [_n(r[3]) for r in js["data"] if str(r[0]).startswith("外資") and len(r) > 3]
    vals = [v for v in vals if v is not None]
    return round(sum(vals) / 1e8, 2) if vals else None


def _read(p: Path) -> Dict:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict[str, float]:
    """{"YYYY-MM": 億元}: the seed, then whatever the builds added (newer wins)."""
    out = {k: float(v) for k, v in (_read(SEED).get("m") or {}).items() if v is not None}
    out.update({k: float(v) for k, v in (_read(FILE).get("m") or {}).items() if v is not None})
    return out


async def refresh(today: Optional[date] = None) -> Dict:
    d = _read(FILE)
    if time.time() - float(d.get("ts") or 0) < EVERY:
        return d
    today = today or _tpe_today()
    prev = date(today.year - (today.month == 1), 12 if today.month == 1 else today.month - 1, 1)
    m = dict(d.get("m") or {})
    for x in (prev, today):
        try:
            v = parse(await http.get(URL, headers=HDR, timeout=20, retries=1,
                                     params={"type": "month", "monthDate": x.strftime("%Y%m01"), "response": "json"}))
        except Exception as e:  # noqa: BLE001
            log.info("BFI82U month %s: %s", x, e)
            continue
        if v is not None:
            m[x.strftime("%Y-%m")] = v
    d = {"m": m, "ts": time.time()}
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass
    return d
