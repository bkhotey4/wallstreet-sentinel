"""上市融資餘額每日歷史（2026-11-30）：讓「融資單日增減」和自己的歷史比，不再用寫死的 −2%／+1.5%。

來源：臺灣證券交易所「融資融券彙總」MI_MARGN（selectType=MS，融資金額的前日／今日餘額，仟元→億元），
https://www.twse.com.tw/zh/trading/margin/mi-margn.html 。一次只能查一天，所以 2018 年起的歷史在電腦端慢慢補一次
（每筆間隔幾秒），寫成 research_feed/tw_mg_daily_seed.json 手動提交一次；之後雲端和電腦每次只補最近幾天
（data_cache/econ_tw_mg_daily.json）。電腦端接力不寫這個 seed，避免兩邊都產生同一個新檔而 rebase 衝突。
休市日證交所回「查無資料」：記下試過的時間，超過 3 天就不再重試。"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR
from .tw_preopen import HDR, U_MG, parse_mg

from .exchange_cal import tpe_today as _tpe_today  # noqa: E402  Taipei date on UTC runners (12-02)
log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_tw_mg_daily.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_mg_daily_seed.json"
FIRST = date(2018, 1, 2)
TTL = 3 * 3600
MIN_N = 250                       # at least about a year of days before a percentile is shown


def _load(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    d, s = _load(FILE), _load(SEED)
    days = {**(s.get("days") or {}), **(d.get("days") or {})}
    return {**d, "days": dict(sorted(days.items()))}


def todo(have: Dict, tried: Dict, today: date, now: float, start: date = FIRST) -> List[date]:
    """Weekdays without a value, newest first; a weekday tried and empty more than 3 days after it is a holiday."""
    out, a = [], today
    while a >= start:
        k = a.isoformat()
        if a.weekday() < 5 and k not in have:
            t = tried.get(k)
            if t is None or (a >= today - timedelta(days=3) and now - t > 3600):
                out.append(a)
        a -= timedelta(days=1)
    return out


def _get(day: date) -> Optional[list]:
    import requests
    r = requests.get(U_MG, params={"date": day.strftime("%Y%m%d"), "selectType": "MS", "response": "json"}, headers=HDR, timeout=30)
    r.raise_for_status()
    v = parse_mg(r.json())
    return list(v) if v else None


def refresh(force: bool = False, max_n: int = 15, pause: float = 3.0, today: Optional[date] = None, get=None,
            start: Optional[date] = None) -> Dict:
    """Fill up to max_n missing weekdays (newest first).  The cloud default only reaches the last few weeks;
    the one-off backfill calls this with a large max_n and start=FIRST."""
    d = _load(FILE)
    now = time.time()
    if not force and now - float(d.get("ts") or 0) < TTL and d.get("days"):
        return load()
    get = get or _get
    today = today or _tpe_today()
    seed = _load(SEED).get("days") or {}
    days, tried = dict(d.get("days") or {}), dict(d.get("tried") or {})
    lo = start or (today - timedelta(days=40))
    got = 0
    for i, day in enumerate(todo({**seed, **days}, tried, today, now, lo)[:max_n]):
        if i and pause:
            time.sleep(pause)
        k = day.isoformat()
        try:
            v = get(day)
        except Exception as e:  # noqa: BLE001
            log.info("TWSE margin %s: %s", k, e)
            continue
        tried[k] = now
        if v:
            days[k] = v
            got += 1
            if got % 100 == 0:                    # long backfill: keep what is done so far
                _save(days, tried, now, now)
    _save(days, tried, now, now if got else d.get("fetched"))
    return load()


def _save(days: Dict, tried: Dict, now: float, fetched) -> None:
    tried = {k: t for k, t in tried.items() if k not in days}
    d = {"days": dict(sorted(days.items())), "tried": tried, "ts": now, "fetched": fetched}
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass


def write_seed(path=SEED) -> int:
    d = load()
    if len(d["days"]) < 1000:                     # a wiped PC cache must not overwrite the 2018+ seed with a stub
        return len(d["days"])
    Path(path).write_text(json.dumps({"days": d["days"]}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(d["days"])


def chg(v) -> Optional[float]:
    try:
        return (float(v[1]) / float(v[0]) - 1) * 100 if v and float(v[0]) else None
    except (TypeError, ValueError):
        return None


def pctile(value: Optional[float], day: Optional[str], d: Optional[Dict] = None) -> Optional[Dict]:
    """Where today's % change sits among every earlier day's change since 2018 (past days only)."""
    if value is None:
        return None
    days = (d or load()).get("days") or {}
    xs = [c for k, v in days.items() if (day is None or k < day) and (c := chg(v)) is not None]
    if len(xs) < MIN_N:
        return None
    xs.sort()
    return {"p": sum(x < value for x in xs) / len(xs) * 100, "n": len(xs), "since": min(days)[:4],
            "lo1": xs[int(len(xs) * 0.01)], "hi1": xs[int(len(xs) * 0.99) - 1]}


def badge(value: Optional[float], day: Optional[str], d: Optional[Dict] = None) -> Optional[Dict]:
    """Light + plain words.  Tails are this site's own lines: lowest / highest 1 % → 🔴／🟡 strong, 5 % → 🟡."""
    q = pctile(value, day, d)
    if not q:
        return None
    p = q["p"]
    tail = f"{q['since']} 年以來第 {p:.0f} 百分位，共 {q['n']:,} 天"
    if p <= 1:
        return {**q, "emo": "🔴", "cls": "dn", "zh": f"融資單日急減，歷史最低 1%（{tail}）——借錢買股的人大量了結，可能有追繳後的斷頭賣壓"}
    if p <= 5:
        return {**q, "emo": "🟡", "cls": "warn", "zh": f"融資明顯減少，歷史最低 5%（{tail}）"}
    if p >= 99:
        return {**q, "emo": "🟡", "cls": "warn", "zh": f"融資單日急增，歷史最高 1%（{tail}）——借錢追價的人快速增加"}
    if p >= 95:
        return {**q, "emo": "🟡", "cls": "warn", "zh": f"融資明顯增加，歷史最高 5%（{tail}）"}
    return {**q, "emo": "🟢", "cls": "up", "zh": f"常態範圍（{tail}）"}


if __name__ == "__main__":                  # one-off backfill on the PC: python -m wsb.data.tw_mg_daily
    logging.basicConfig(level=logging.INFO)
    r = refresh(force=True, max_n=5000, pause=2.5, start=FIRST)
    print(len(r["days"]), min(r["days"] or {"-": 0}), max(r["days"] or {"-": 0}))
