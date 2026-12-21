"""earn_cal.json：給雲端排程讀的美股財報日曆（2026-12-21）。

雲端排程（財報前瞻、財報後白話解讀）原本直接打 api.nasdaq.com 的財報日曆；那裡從 12-17 起擋掉所有程式連線，排程的
「未來 3 天誰要公布」核對只能改用網路搜尋。網站建置時已經有日曆快取（data_cache/earn_days.json：Nasdaq 能連時用 Nasdaq，
過去的日子可用 SEC 8-K 補），只將可公開的日曆資料整理成小檔。缺少某日不等於沒有財報，排程仍須以公司投資人關係頁或 SEC 申報核對。

範圍：美東今天往前 2 天到往後 14 天；市值 ≥ 20 億美元（排程 D 層的門檻）或在本站追蹤清單的公司。市值與產業沿用本站清單，
是排序與篩選用的約略值。fresh 是日曆最後一次更新的時間：超過 36 小時沒更新時 stale=true，排程要改用其他方法核對。"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional
from zoneinfo import ZoneInfo

from wsb.data.earn_public import load_days, public_rows

TPE = ZoneInfo("Asia/Taipei")
FLOOR = 2e9
BACK, AHEAD = 2, 14
STALE_H = 36
SRC_ZH = {"sec": "SEC 8-K", "nasdaq": "Nasdaq", "": "Nasdaq"}


def build(days: Dict[str, Dict], today: date, info: Optional[Dict[str, Dict]] = None, curated: Iterable[str] = (),
          now: Optional[float] = None) -> Dict:
    """Pure: the calendar cache → the public file (no I/O)."""
    now = time.time() if now is None else now
    info, cur = info or {}, set(curated)
    lo, hi = (today - timedelta(days=BACK)).isoformat(), (today + timedelta(days=AHEAD)).isoformat()
    out: Dict[str, List[Dict]] = {}
    fresh, srcs = 0.0, set()
    for d, rec in sorted(public_rows(days).items()):
        if not (lo <= d <= hi) or not isinstance(rec, dict):
            continue
        if d >= today.isoformat():
            fresh = max(fresh, float(rec.get("ts") or 0))
        rows = []
        for r in rec.get("rows") or []:
            s = r.get("sym")
            m = info.get(s) or {}
            mcap = r.get("mcap") or m.get("mcap")
            if not s or (float(mcap or 0) < FLOOR and s not in cur):
                continue
            src = r.get("src") or ""
            srcs.add(src)
            rows.append({"sym": s, "name": (r.get("name") if r.get("name") != s else None) or m.get("name") or s,
                         "time": {"pre": "盤前", "after": "盤後"}.get(r.get("time") or "", "時間未定"),
                         "mcap_b": round(float(mcap) / 1e9, 1) if mcap else None, "ind": m.get("ind") or "", "sub": m.get("sub") or "",
                         "eps_f": r.get("eps_f"), "eps": r.get("eps"), "src": SRC_ZH.get(src, src), "curated": s in cur})
        if rows:
            out[d] = sorted(rows, key=lambda x: -(x["mcap_b"] or 0))
    age_h = (now - fresh) / 3600 if fresh else None
    return {"updated": datetime.fromtimestamp(now, TPE).strftime("%Y-%m-%d %H:%M 台北"),
            "today_et": today.isoformat(),
            "fresh": datetime.fromtimestamp(fresh, TPE).strftime("%Y-%m-%d %H:%M 台北") if fresh else None,
            "stale": age_h is None or age_h > STALE_H,
            "sources": sorted(SRC_ZH.get(s, s) for s in srcs),
            "note": "美股財報日曆（日期為美東）。市值≥20 億美元或在本站追蹤清單。市值與產業是本站清單的約略值，只供排序篩選。"
                    "stale=true 代表沒有近期已驗證的日曆更新，或已超過 36 小時。缺少某日不等於沒有財報，請以公司投資人關係頁或 SEC 申報核對。",
            "days": out}


def write(out_dir, eng=None) -> Dict:
    from wsb.config import DATA_DIR
    from wsb.data.earn_finnhub import _known, _lists_us, meta
    from wsb.data.econcal import us_today
    days = load_days(DATA_DIR / "earn_days.json", public=True)
    try:
        from wsb.data.stocks import universe
        cur = list((universe().get("us") or {}).get("symbols") or {})
    except Exception:  # noqa: BLE001
        cur = []
    d = build(days, us_today(), meta(days, _lists_us(), _known()), cur)
    (out_dir / "earn_cal.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d
