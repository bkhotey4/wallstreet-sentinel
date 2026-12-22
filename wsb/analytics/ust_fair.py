"""10 年期美債合理殖利率模型（2026-12-21，SK 選「19 項分批做」的第 15 項）。

每個月底用五個「基本面」解釋 10 年期殖利率（線性迴歸）：
  聯邦基金利率、核心 CPI 年增、失業率、德國 10 年期公債殖利率（全球利率）、聯邦債務占 GDP 比重（供給）。
* 逐月重算（walk-forward）：每個月只用「當時以前」的資料估係數（至少 10 年），所以 2006 年以後每一個「合理值」
  都是當時就算得出來的，不是事後擬合。月資料晚 40～90 天才算知道（跟公布時間一致）。
* 偏離＝實際 − 合理。「之後會不會往合理值靠」：用 2006 年以來每個月的偏離，看之後 3 個月、6 個月殖利率實際變化，
  以及「偏離超過 0.25 個百分點時，之後方向往合理值靠」的比例（同樣只用當時已知的資料）。
* 合理值不含期限溢價與市場情緒，偏離大不代表一定會回去，只是一把常用的尺。統計描述，不是買賣建議。"""
from __future__ import annotations

import logging
from datetime import date
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .analog_fc import _yoy, asof, known

log = logging.getLogger(__name__)

FRED_IDS = ("DGS10", "FEDFUNDS", "EFFR", "CPILFESL", "UNRATE", "IRLTLT01DEM156N", "GFDEBTN", "GDP")
FACT: List[Tuple[str, str]] = [("ff", "聯邦基金利率"), ("core", "核心 CPI 年增"), ("un", "失業率"), ("bund", "德國 10 年期公債"),
                               ("debt", "聯邦債務占 GDP")]
MIN_M = 120
WF_START = "2006-01-31"
HZ = (3, 6)


def frame(get, idx: pd.DatetimeIndex) -> pd.DataFrame:
    ff = get("FEDFUNDS")
    if ff is not None and len(ff.dropna()):
        ff = ff.dropna().copy()
        ff.index = ff.index + pd.offsets.MonthEnd(0)
    e = get("EFFR")
    ffs = asof(ff, idx)
    if e is not None and len(e.dropna()):
        ffs.iloc[-1:] = asof(e, idx[-1:]).values           # today: the daily rate, not last month's average
    debt, gdp = get("GFDEBTN"), get("GDP")
    dg = None
    if debt is not None and gdp is not None and len(debt.dropna()) and len(gdp.dropna()):
        j = pd.concat([debt.dropna() / 1000, gdp.dropna()], axis=1, join="inner").dropna()
        dg = known(j.iloc[:, 0] / j.iloc[:, 1] * 100, 90)
    d = pd.DataFrame({"y10": asof(get("DGS10"), idx), "ff": ffs, "core": asof(known(_yoy(get("CPILFESL")), 40), idx),
                      "un": asof(known(get("UNRATE"), 40), idx), "bund": asof(known(get("IRLTLT01DEM156N"), 45), idx),
                      "debt": asof(dg, idx)}, index=idx)
    return d


def fit(d: pd.DataFrame) -> Tuple[np.ndarray, float]:
    X = np.column_stack([np.ones(len(d))] + [d[k].values for k, _z in FACT])
    b, *_ = np.linalg.lstsq(X, d["y10"].values, rcond=None)
    resid = d["y10"].values - X @ b
    return b, float(np.std(resid))


def predict(b: np.ndarray, row: pd.Series) -> float:
    return float(b[0] + sum(b[i + 1] * float(row[k]) for i, (k, _z) in enumerate(FACT)))


def walk(d: pd.DataFrame, start: str = WF_START) -> pd.DataFrame:
    """Fair value each month from a fit on the months before it only."""
    full = d.dropna()
    out = []
    for t in full.index:
        if t < pd.Timestamp(start):
            continue
        past = full[full.index < t]
        if len(past) < MIN_M:
            continue
        b, _sd = fit(past)
        out.append((t, predict(b, full.loc[t])))
    w = pd.DataFrame(out, columns=["t", "fair"]).set_index("t")
    w["y10"] = full["y10"].reindex(w.index)
    w["gap"] = w["y10"] - w["fair"]
    for h in HZ:
        w[f"chg{h}"] = full["y10"].shift(-h).reindex(w.index) - w["y10"]
    return w


def revert_stats(w: pd.DataFrame, gap_now: float) -> Dict:
    out: Dict = {}
    for h in HZ:
        c = f"chg{h}"
        d = w.dropna(subset=[c])
        if len(d) < 24:
            continue
        big = d[d["gap"].abs() >= 0.25]
        toward = float((np.sign(big[c]) == -np.sign(big["gap"])).mean()) if len(big) else None
        same = d[(np.sign(d["gap"]) == np.sign(gap_now)) & (d["gap"].abs() >= max(0.25, abs(gap_now) - 0.25))
                 & (d["gap"].abs() <= abs(gap_now) + 0.25)] if abs(gap_now) >= 0.25 else d[d["gap"].abs() < 0.25]
        # expected change from a slope fitted on the pairs before each month is overkill here: one slope on all
        # out-of-sample pairs, the gap itself never used the future
        slope = float(np.polyfit(d["gap"].values, d[c].values, 1)[0]) if len(d) > 10 else None
        out[h] = {"n": int(len(d)), "n_big": int(len(big)), "toward": toward, "slope": slope,
                  "same_n": int(len(same)), "same_med": float(same[c].median() * 100) if len(same) else None,
                  "same_down": float((same[c] < 0).mean()) if len(same) else None,
                  "p_up": float((same[c] > 0).mean()) if len(same) else None}
    return out


def build(eng=None, get=None, today: Optional[date] = None) -> Optional[Dict]:
    if get is None:
        fr = getattr(eng, "fred", None)
        if fr is None:
            return None
        get = fr.get
    t = pd.Timestamp(today or date.today())
    idx = pd.date_range("1995-01-31", t, freq="ME")
    idx = idx[idx < t.normalize()].append(pd.DatetimeIndex([t]))
    d = frame(get, idx)
    now = d.iloc[-1]
    hist = d.iloc[:-1]
    if now.isna().any() or len(hist.dropna()) < MIN_M:
        log.info("ust_fair: missing %s", [k for k in now.index if pd.isna(now[k])])
        return None
    b, sd = fit(hist.dropna())
    fair = predict(b, now)
    contrib = [{"key": k, "zh": z, "now": float(now[k]), "coef": float(b[i + 1]), "pp": float(b[i + 1] * now[k])}
               for i, (k, z) in enumerate(FACT)]
    w = walk(hist)
    gap = float(now["y10"]) - fair
    rs = revert_stats(w, gap)
    pct = float((w["gap"] < gap).mean() * 100) if len(w) else None
    y10_day = get("DGS10").dropna().index[-1].strftime("%Y-%m-%d")
    return {"asof": t.strftime("%Y-%m-%d"), "y10": float(now["y10"]), "y10_day": y10_day, "fair": fair, "gap": gap, "sd": sd,
            "const": float(b[0]), "contrib": contrib, "revert": rs, "gap_pct": pct, "n_fit": int(len(hist.dropna())),
            "since": hist.dropna().index[0].strftime("%Y-%m"), "wf_since": w.index[0].strftime("%Y-%m") if len(w) else None,
            "hist": w[["y10", "fair", "gap"]].round(3)}


def p_up(v: Dict, h: int = 3) -> Optional[float]:
    """P(10-year higher in h months) from the months with a gap like today's (out-of-sample fair values)."""
    r = (v.get("revert") or {}).get(h) or {}
    return r.get("p_up")
