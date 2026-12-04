"""散戶開戶熱度（2026-12-04，待辦 #209）：證交所「投資人開戶數年齡分布統計表」每月累計開戶人數，相減得到每月淨新增。

官方 JSON：https://www.twse.com.tw/rwd/zh/statistics/list?type=02&subType=264&sDate=YYYYMM01&response=json
（2021 年起有資料；表是月底累計，含 0–19、20–30、31–40、41–50、51–60、61 以上與法人）。
每月新增＝本月累計−上月累計，是「淨」新增（銷戶會抵掉一些）。快取 data_cache/econ_tw_accounts.json；
雲端可能被證交所擋，電腦端接力寫 research_feed/tw_accounts_seed.json。"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR
from .exchange_cal import tpe_today as _tpe_today
from .tw_preopen import HDR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_tw_accounts.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_accounts_seed.json"
URL = "https://www.twse.com.tw/rwd/zh/statistics/list"
PAGE = "https://www.twse.com.tw/zh/trading/statistics/list02-264.html"
FIRST = (2021, 1)
TTL = 12 * 3600
AGES = ("0--19", "20--30", "31--40", "41--50", "51--60", "61以上", "其他(法人)")


def _i(s) -> Optional[int]:
    s = str(s).replace(",", "").strip()
    return int(s) if s.isdigit() else None


def parse(j: Dict) -> Optional[Dict]:
    """One month's table → {total, ages: {band: count}}; None when the month has no table."""
    flds, rows = (j or {}).get("fields") or [], (j or {}).get("data") or []
    tot = next((r for r in rows if len(r) > 2 and str(r[1]).strip() == "合計"), None)
    if not tot or "總計" not in flds:
        return None
    ages = {a: _i(tot[flds.index(a)]) for a in AGES if a in flds}
    total = _i(tot[flds.index("總計")])
    return {"total": total, "ages": {k: v for k, v in ages.items() if v is not None}} if total else None


def _get(ym: str) -> Dict:
    import requests
    r = requests.get(URL, params={"type": "02", "subType": "264", "sDate": ym.replace("-", "") + "01", "response": "json"},
                     headers=HDR, timeout=30)
    r.raise_for_status()
    return r.json()


def _read(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    d, s = _read(FILE), _read(SEED)
    return {**d, "m": dict(sorted({**(s.get("m") or {}), **(d.get("m") or {})}.items()))}


def _months(today: date) -> List[str]:
    y, m, out = today.year, today.month, []
    while (y, m) >= FIRST:
        out.append(f"{y}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def refresh(force: bool = False, max_n: int = 6, pause: float = 2.5, today: Optional[date] = None, get=None) -> Dict:
    """Newest first: the last two months are re-checked every TTL until they have a table; older empty months are tried once."""
    d = _read(FILE)
    now = time.time()
    if not force and now - float(d.get("ts") or 0) < TTL and d.get("m"):
        return load()
    if get is None and os.environ.get("WSB_OFFLINE"):
        return load()
    get = get or _get
    today = today or _tpe_today()
    have = load()["m"]
    m, empty = dict(d.get("m") or {}), list(d.get("empty") or [])
    recent = _months(today)[:2]
    todo = [ym for ym in _months(today) if ym not in have and (ym in recent or ym not in empty)][:max_n]
    for i, ym in enumerate(todo):
        if i and pause:
            time.sleep(pause)
        try:
            v = parse(get(ym))
        except Exception as e:  # noqa: BLE001
            log.info("TWSE accounts %s: %s", ym, e)
            continue
        if v:
            m[ym] = v
        elif ym not in empty:
            empty.append(ym)
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"m": dict(sorted(m.items())), "empty": sorted(set(empty) - set(m)), "ts": now},
                                  ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass
    return load()


def write_seed(path=None) -> int:
    path = path or SEED
    d = load()
    if len(d["m"]) < 24:                          # never overwrite the relay copy with a stub
        return len(d["m"])
    Path(path).write_text(json.dumps({"m": d["m"]}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(d["m"])


def _prev(ym: str) -> str:
    y, mo = int(ym[:4]), int(ym[5:7])
    return f"{y - 1}-12" if mo == 1 else f"{y}-{mo - 1:02d}"


def view(d: Optional[Dict] = None) -> Dict:
    """Net new accounts per month, the latest month against its own history, and the under-30 share of all accounts."""
    m = (d or load()).get("m") or {}
    new = []
    for ym in sorted(m):
        p = m.get(_prev(ym))
        if p and m[ym].get("total") and p.get("total"):
            young = sum(m[ym]["ages"].get(a) or 0 for a in ("0--19", "20--30"))
            new.append({"ym": ym, "new": m[ym]["total"] - p["total"], "young_share": round(young / m[ym]["total"] * 100, 2),
                        "total": m[ym]["total"]})
    if not new:
        return {}
    last = new[-1]
    hist = [x["new"] for x in new[:-1]]
    out = {"last": last, "series": new, "since": new[0]["ym"], "n": len(new)}
    if len(hist) >= 12:
        out["pct"] = round(sum(h < last["new"] for h in hist) / len(hist) * 100)
        out["avg"] = sum(hist) / len(hist)
        out["max"] = max(new, key=lambda x: x["new"])
        same = [x["new"] for x in new[:-1] if x["ym"][5:] == last["ym"][5:]]
        out["same_m"] = same                          # January is seasonal (50+ open many accounts every year)
    yr = [x for x in new if x["ym"] > f"{int(last['ym'][:4]) - 1}{last['ym'][4:]}"]
    out["y12"] = sum(x["new"] for x in yr) if len(yr) == 12 else None
    # band differences are NOT new accounts by age (people age across bands), so compare the under-30 share of all accounts instead
    y1 = [x for x in new if x["ym"] == f"{int(last['ym'][:4]) - 1}{last['ym'][4:]}"]
    out["young_1y"] = y1[0]["young_share"] if y1 else None
    return out


if __name__ == "__main__":                       # one-off backfill on the PC: python -m wsb.data.tw_accounts
    logging.basicConfig(level=logging.INFO)
    r = refresh(force=True, max_n=100)
    print(len(r["m"]), min(r["m"] or {"-": 0}), max(r["m"] or {"-": 0}))
