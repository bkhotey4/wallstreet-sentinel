"""財報前預判（量化）：每家即將公布的公司，選擇權定價的波動 vs 這家公司自己過去的財報反應，算三個數字，公布後自動對答案
（2026-12-17，SK 選 A～D 的 D）。

輸入（網站建置已經有的）：eng.sx["earn"]（未來 14 天公布、追蹤池裡有選擇權的公司：選擇權隱含的兩日波動 mv、過去 4 次反應）、
data_cache/earn_implied_log.json（財報跳空成績單：每次公布前的 mv 與公布後的實際兩日漲跌，全站累積）。
三個預估（都向全站或 50% 收縮，樣本少的公司不會給出極端數字）：
  * 超過選擇權預期的機率：這家公司過去 n 次裡有 x 次的 |實際| > 今天的 mv；收縮到全站「實際超過預期」的比例
    （全站紀錄 ≥ 20 筆才用，否則用定價剛好時的 42.5%），權重 6 筆。
  * 上漲機率：過去 n 次裡上漲 u 次，收縮到 50%，權重 4 筆。財報方向本來就難猜，數字通常離 50% 不遠，這是誠實的結果。
  * 本站估的波動：mv × k；k = 這家公司過去 |反應| 中位數 ÷ 今天 mv，向全站「實際 ÷ 預期」中位數收縮，權重 8 筆。
公布前記一筆（data_cache/earn_odds_log.json），公布後用實際兩日漲跌對答案：Brier 分數 vs 一律報全站平均／50%，
波動估計的平均誤差 vs 直接用選擇權 mv × 0.85。統計描述，不是預測，也不是買賣建議。"""
from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from typing import Dict, List, Optional

import numpy as np

from ..config import DATA_DIR

log = logging.getLogger(__name__)
LOG_FILE = DATA_DIR / "earn_odds_log.json"              # earn_* is kept by the site workflow's cache
W_OVER, W_UP, W_K = 6.0, 4.0, 8.0
MIN_SITE = 20
KEEP_DAYS = 3 * 365


def site_prior(st: Dict) -> Dict[str, float]:
    """全站：實際超過預期的比例、實際 ÷ 預期中位數（紀錄不夠時用定價剛好時的理論值）。"""
    from .implied_log import FAIR_MED, FAIR_OVER
    if (st or {}).get("n", 0) >= MIN_SITE:
        return {"over": st["over_pct"] / 100, "k": float(st["med_ratio"]), "n": st["n"], "src": "site"}
    return {"over": FAIR_OVER / 100, "k": FAIR_MED, "n": (st or {}).get("n", 0), "src": "fair"}


def past_moves(row: Dict, ilog: Dict) -> List[float]:
    """Past two-session reactions: the row's own (last 4 reports from the earnings history) plus the implied-move log's
    resolved reports of the same company, de-duplicated (both come from the same reaction(), so equal at 0.1 %)."""
    out = [float(v) for v in row.get("reacts") or [] if v is not None]
    seen = {round(v, 1) for v in out}
    for x in sorted((ilog or {}).values(), key=lambda x: x.get("date") or ""):
        if x.get("sym") == row["sym"] and x.get("act") is not None and (x.get("date") or "") < row["date"]:
            v = float(x["act"])
            if round(v, 1) not in seen:
                out.append(v)
                seen.add(round(v, 1))
    return out[-8:]


def predict(row: Dict, past: List[float], prior: Dict[str, float]) -> Optional[Dict]:
    mv = row.get("mv")
    if not mv or mv <= 0:
        return None
    n = len(past)
    a = [abs(v) for v in past]
    over_n = sum(x > mv for x in a)
    ups = sum(v > 0 for v in past)
    p_over = (over_n + W_OVER * prior["over"]) / (n + W_OVER)
    p_up = (ups + W_UP * 0.5) / (n + W_UP)
    rc = float(np.median(a)) / mv if a else prior["k"]
    k = (n * rc + W_K * prior["k"]) / (n + W_K)
    return {"sym": row["sym"], "name": row.get("name") or row["sym"], "date": row["date"], "time": row.get("time") or "",
            "mv": round(float(mv), 2), "n": n, "over_n": over_n, "ups": ups, "avg": round(float(np.mean(a)), 2) if a else None,
            "p_over": round(p_over, 3), "p_up": round(p_up, 3), "e": round(mv * k, 2), "k": round(k, 3), "asof": row.get("asof")}


def _load() -> Dict:
    try:
        d = json.loads(LOG_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: Dict) -> None:
    try:
        tmp = LOG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(LOG_FILE)
    except OSError as e:
        log.warning("earn odds log not saved: %s", e)


def record(lg: Dict, preds: List[Dict], today: str) -> None:
    """Keep the newest call made while the report was still ahead (after-close reports: also on the day)."""
    for p in preds:
        if not (p["date"] > today or (p["date"] == today and p["time"] == "after")):
            continue
        k = f'{p["sym"]}|{p["date"]}'
        if (lg.get(k) or {}).get("act") is not None:
            continue
        lg[k] = dict(p)


def resolve(lg: Dict, ilog: Dict, series, today: str) -> None:
    from .techearn import reaction
    for k, x in lg.items():
        if x.get("act") is not None or x["date"] >= today:
            continue
        v = (ilog.get(k) or {}).get("act")
        if v is None and series is not None:
            try:
                from .sessions import completed
                v = reaction(completed(series(x["sym"]), x["sym"]), x["date"])
            except Exception:  # noqa: BLE001
                v = None
        if v is not None:
            x["act"] = round(float(v), 2)
    lo = (date.fromisoformat(today) - timedelta(days=KEEP_DAYS)).isoformat()
    stale = (date.fromisoformat(today) - timedelta(days=10)).isoformat()
    for k in [k for k, x in lg.items() if x["date"] < lo or (x.get("act") is None and x["date"] < stale)]:
        del lg[k]


def stats(lg: Dict) -> Dict:
    done = [x for x in lg.values() if x.get("act") is not None]
    out: Dict = {"n": len(done), "pending": sum(1 for x in lg.values() if x.get("act") is None)}
    if not done:
        return out
    over = [abs(x["act"]) > x["mv"] for x in done]
    up = [x["act"] > 0 for x in done]
    p0 = float(np.mean(over))                                       # hindsight constant: the toughest flat baseline
    out.update({
        "brier_over": round(float(np.mean([(x["p_over"] - o) ** 2 for x, o in zip(done, over)])), 3),
        "brier_over_base": round(float(np.mean([(p0 - o) ** 2 for o in over])), 3),
        "brier_up": round(float(np.mean([(x["p_up"] - u) ** 2 for x, u in zip(done, up)])), 3),
        "hits_over": sum((x["p_over"] >= 0.5) == o for x, o in zip(done, over)), "base_over": sum(not o for o in over),
        "mae": round(float(np.mean([abs(abs(x["act"]) - x["e"]) for x in done])), 2),
        "mae_opt": round(float(np.mean([abs(abs(x["act"]) - 0.85 * x["mv"]) for x in done])), 2),
        "recent": sorted(done, key=lambda x: x["date"], reverse=True)[:10]})
    return out


def build(eng, today: Optional[str] = None) -> Dict:
    """Predictions for the upcoming reports + the ledger's record (writes the ledger: call once per site build)."""
    from . import implied_log as IL
    sx = getattr(eng, "sx", None) or {}
    today = today or sx.get("asof") or date.today().isoformat()     # the site extras' New York day
    ilog = IL.load()
    prior = site_prior(sx.get("earn_log") or IL.stats(ilog))
    preds = [p for p in (predict(r, past_moves(r, ilog), prior) for r in sx.get("earn") or [] if r.get("date", "") >= today) if p]
    preds.sort(key=lambda p: (p["date"], p["sym"]))
    lg = _load()
    record(lg, preds, today)
    sp = getattr(eng, "stockprices", None)
    resolve(lg, ilog, sp.series if sp is not None else None, today)
    _save(lg)
    return {"rows": preds, "prior": prior, "stats": stats(lg), "asof": today}


def load_stats() -> Dict:
    return stats(_load())

