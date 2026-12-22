"""財報季成績單：標普 500 這一季財報整體交出什麼成績（2026-12-21，SK 選「19 項分批做」的第 10 項）。

全部從本站財報日曆（earn_days.json：每家公司的財報日、每股盈餘預估與實際）算，不用 AI：
* 哪一季：依財報日期，10–12 月公布的算第 3 季，1–3 月算前一年第 4 季，以此類推。
* 超出／符合／低於預期：實際每股盈餘 > 預估算超出，差距在 ±2% 內另外標「大致符合」。
* 加權驚喜：每家驚喜百分比（上下限 ±50%）用標普 500 權重加權。
* 股價反應：財報前一個收盤到財報後第一個收盤（盤前公布＝前一天收盤到當天收盤；盤後＝當天到隔天），
  減掉同期標普 500，看超出預期的公司平均漲跌、有多少「超出但股價跌」。
* 季還沒結束時：已公布家數的超出比例附 80% 信賴區間，當作「這一季最後超出比例」的估計；
  並列出接下來每週要公布的成分股家數與權重。
* 每一季的總結記在 econ_earn_season.json，之後可以一季一季比。
統計描述，不是買賣建議。
"""
from __future__ import annotations

import json
import math
import os
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional

import pandas as pd

from ..config import DATA_DIR

LOG_FILE = DATA_DIR / "econ_earn_season.json"
INLINE = 2.0
CAP = 50.0
Z80 = 1.2816


def season_of(day: str) -> str:
    d = date.fromisoformat(day[:10])
    q = (d.month - 1) // 3          # report quarter 0..3 → reports the quarter before
    return f"{d.year - 1}Q4" if q == 0 else f"{d.year}Q{q}"


def season_zh(s: str) -> str:
    return f"{s[:4]} 年第 {s[-1]} 季"


def wilson(k: int, n: int, z: float = Z80):
    if n == 0:
        return None, None
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return c - h, c + h


def rows_for(earn_days: Dict, members: Dict[str, float]) -> List[Dict]:
    out, seen = [], set()
    for day, v in sorted((earn_days or {}).items()):
        for r in (v or {}).get("rows") or []:
            s = (r.get("sym") or "").upper().replace(".", "-")
            if s not in members or (s, day) in seen:
                continue
            seen.add((s, day))
            out.append({**r, "sym": s, "day": day, "season": season_of(day), "w": float(members[s])})
    return out


def _px_on(c: pd.Series, d: pd.Timestamp, after: bool) -> Optional[tuple]:
    """(timestamp, close) of the last session ≤ d (after=False) or the first session > d (after=True)."""
    x = c[c.index > d] if after else c[c.index <= d]
    if not len(x):
        return None
    i = 0 if after else -1
    return x.index[i], float(x.iloc[i])


def reaction(r: Dict, close: Callable[[str], Optional[pd.Series]], spx: Optional[pd.Series]) -> Optional[float]:
    c = close(r["sym"])
    if c is None or spx is None or not len(c):
        return None
    d = pd.Timestamp(r["day"])
    t = (r.get("time") or "").lower()
    if t == "pre":
        a, b = _px_on(c, d - timedelta(days=1), False), _px_on(c, d - timedelta(days=1), True)
    elif t == "after":
        a, b = _px_on(c, d, False), _px_on(c, d, True)
    else:
        a, b = _px_on(c, d - timedelta(days=1), False), _px_on(c, d, True)
    if not a or not b or b[0] <= a[0] or (b[0] - a[0]).days > 6:
        return None
    sa, sb = spx[spx.index <= a[0]], spx[spx.index <= b[0]]
    if not len(sa) or not len(sb):
        return None
    return (b[1] / a[1] - 1) - (float(sb.iloc[-1]) / float(sa.iloc[-1]) - 1)


def summarize(rows: List[Dict], season: str, today: date, close=None, spx=None, sector: Optional[Dict[str, str]] = None) -> Optional[Dict]:
    rs = [r for r in rows if r["season"] == season]
    if not rs:
        return None
    done = [r for r in rs if r.get("eps") is not None and r.get("eps_f") is not None and r["day"] <= today.isoformat()]
    if not done:
        return None
    tot_w = sum(r["w"] for r in rs)
    def sur(r):
        if r.get("surprise") is not None:
            return max(-CAP, min(CAP, float(r["surprise"])))
        f = float(r["eps_f"])
        return max(-CAP, min(CAP, (float(r["eps"]) - f) / abs(f) * 100)) if f else 0.0
    for r in done:
        r["_s"] = sur(r)
    beat = [r for r in done if r["_s"] > 0]
    miss = [r for r in done if r["_s"] < 0]
    big = [r for r in done if r["_s"] > INLINE]
    inl = [r for r in done if abs(r["_s"]) <= INLINE]
    w = sum(r["w"] for r in done)
    agg = sum(r["w"] * r["_s"] for r in done) / w if w else None
    lo, hi = wilson(len(beat), len(done))
    out = {"season": season, "zh": season_zh(season), "n": len(done), "n_all": len(rs), "w_done": w / tot_w if tot_w else None,
           "beat": len(beat) / len(done), "miss": len(miss) / len(done), "big": len(big) / len(done), "inline": len(inl) / len(done),
           "beat_lo": lo, "beat_hi": hi, "med": float(pd.Series([r["_s"] for r in done]).median()), "agg": agg,
           "first": min(r["day"] for r in done), "last": max(r["day"] for r in done)}
    # best / worst by weight-relevant surprise
    out["top"] = [{"sym": r["sym"], "s": r["_s"], "day": r["day"]} for r in sorted(done, key=lambda r: -r["w"])[:12]]
    if sector:
        by: Dict[str, List[Dict]] = {}
        for r in done:
            by.setdefault(sector.get(r["sym"]) or "其他", []).append(r)
        out["sectors"] = sorted(({"sec": k, "n": len(v), "beat": sum(1 for r in v if r["_s"] > 0) / len(v),
                                  "med": float(pd.Series([r["_s"] for r in v]).median())} for k, v in by.items() if len(v) >= 5),
                                key=lambda x: -x["beat"])
    if close is not None and spx is not None:
        re = [(r, reaction(r, close, spx)) for r in done]
        re = [(r, x) for r, x in re if x is not None]
        b = [x for r, x in re if r["_s"] > INLINE]
        m = [x for r, x in re if r["_s"] < -INLINE]
        out["react"] = {"n": len(re), "beat_avg": sum(b) / len(b) if b else None, "miss_avg": sum(m) / len(m) if m else None,
                        "beat_down": sum(1 for x in b if x < 0) / len(b) if b else None, "n_b": len(b), "n_m": len(m)}
    fut = [r for r in rs if r["day"] > today.isoformat()]
    out["left"] = len(fut)
    return out


def upcoming(rows: List[Dict], today: date, weeks: int = 6) -> List[Dict]:
    out: Dict[str, Dict] = {}
    end = (today + timedelta(days=weeks * 7)).isoformat()
    for r in rows:
        if today.isoformat() < r["day"] <= end:
            d = date.fromisoformat(r["day"])
            wk = (d - timedelta(days=d.weekday())).isoformat()
            x = out.setdefault(wk, {"week": wk, "n": 0, "w": 0.0, "big": []})
            x["n"] += 1
            x["w"] += r["w"]
            x["big"].append((r["w"], r["sym"]))
    for x in out.values():
        x["big"] = [s for _w, s in sorted(x["big"], reverse=True)[:6]]
    return [out[k] for k in sorted(out)]


def latest_season(rows: List[Dict], today: date) -> Optional[str]:
    """The season with the most reports so far; once fewer than 20 reported in the newest, the one before."""
    cnt: Dict[str, int] = {}
    for r in rows:
        if r.get("eps") is not None and r["day"] <= today.isoformat():
            cnt[r["season"]] = cnt.get(r["season"], 0) + 1
    if not cnt:
        return None
    ss = sorted(cnt)
    return ss[-1] if cnt[ss[-1]] >= 20 or len(ss) == 1 else ss[-2]


def load_log() -> Dict:
    try:
        return json.loads(LOG_FILE.read_text(encoding="utf-8")) if LOG_FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def update_log(summary: Optional[Dict]) -> Dict:
    lg = load_log()
    if summary:
        keep = {k: summary.get(k) for k in ("zh", "n", "n_all", "w_done", "beat", "miss", "big", "med", "agg", "first", "last")}
        keep["react"] = {k: (summary.get("react") or {}).get(k) for k in ("beat_avg", "miss_avg", "beat_down")}
        if lg.get(summary["season"]) != keep:
            lg[summary["season"]] = keep
            tmp = LOG_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(lg, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, LOG_FILE)
    return lg
