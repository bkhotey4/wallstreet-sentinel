"""三大法人每日買賣超（2026-12-04，反彈體檢用）：證交所 BFI82U 日表。

https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate=YYYYMMDD&response=json
一天一次請求，所以不抓全部歷史：只抓呼叫端指定的日子（反彈體檢的每一波反彈 5 天＋最近 10 個交易日）。
單位：億元（買賣差額）。f＝外資及陸資（含外資自營商），t＝投信，d＝自營商（自行買賣＋避險）。
快取 data_cache/econ_tw_inst_day.json；雲端可能被證交所擋，電腦端接力寫 research_feed/tw_inst_day_seed.json。"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Dict, Iterable, Optional

from ..config import DATA_DIR
from .tw_preopen import HDR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_tw_inst_day.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_inst_day_seed.json"
URL = "https://www.twse.com.tw/rwd/zh/fund/BFI82U"
PAGE = "https://www.twse.com.tw/zh/trading/foreign/bfi82u.html"


def _n(s) -> Optional[float]:
    s = str(s).replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse(j: Dict) -> Optional[Dict]:
    rows = {str(r[0]).strip(): _n(r[3]) for r in (j or {}).get("data") or [] if len(r) >= 4}
    if not rows or (j or {}).get("stat") != "OK":
        return None
    f = sum(v or 0 for k, v in rows.items() if k.startswith("外資"))
    d = sum(v or 0 for k, v in rows.items() if k.startswith("自營商"))
    t = rows.get("投信")
    return {"f": round(f / 1e8, 2), "t": round((t or 0) / 1e8, 2), "d": round(d / 1e8, 2)}


def _get(day: str) -> Dict:
    import requests
    r = requests.get(URL, params={"type": "day", "dayDate": day.replace("-", ""), "response": "json"}, headers=HDR, timeout=30)
    r.raise_for_status()
    return r.json()


def _read(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    d, s = _read(FILE), _read(SEED)
    return {**d, "days": dict(sorted({**(s.get("days") or {}), **(d.get("days") or {})}.items()))}


def refresh(want: Iterable[str], max_n: int = 40, pause: float = 2.5, get=None) -> Dict:
    """Fetch the wanted trading days we do not have yet (newest first); a day the exchange answers without a table is tried once."""
    if get is None and os.environ.get("WSB_OFFLINE"):
        return load()
    get = get or _get
    d = _read(FILE)
    have = load()["days"]
    days, empty = dict(d.get("days") or {}), set(d.get("empty") or [])
    todo = [k for k in sorted(set(want), reverse=True) if k not in have and k not in empty][:max_n]
    for i, k in enumerate(todo):
        if i and pause:
            time.sleep(pause)
        try:
            v = parse(get(k))
        except Exception as e:  # noqa: BLE001
            log.info("TWSE BFI82U %s: %s", k, e)
            continue
        if v:
            days[k] = v
        else:
            empty.add(k)
    if todo:
        try:
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"days": dict(sorted(days.items())), "empty": sorted(empty - set(days)), "ts": time.time()},
                                      ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, FILE)
        except OSError:
            pass
    return load()


def write_seed(path=None) -> int:
    path = path or SEED
    d = load()
    if len(d["days"]) < 100:                      # never overwrite the relay copy with a stub
        return len(d["days"])
    Path(path).write_text(json.dumps({"days": d["days"]}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(d["days"])
