"""總經先行指標（2026-12-21，SK 選「19 項分批做」的第 12、13 項）。

就業先行（第 12 項）
* Indeed 職缺指數（FRED IHLIDXUS，2020-02-01＝100，每天）：最新、3 個月與 12 個月變化。
* 初領失業金 4 週平均離自己 52 週低點多遠：1996 年以來第一次升破 20% 的時候，之後 12 個月內有沒有進入衰退
  （NBER 衰退月份，FRED USREC），列出每一次（含假警報）。
* 非農未來 3 個月平均月增的推估：用初領失業金 4 週平均的年增率（當時已知）做線性迴歸，1996 年起逐月重算（每次只用當時以前的資料；
  2020-03～2021-06 疫情月份不進迴歸），附樣本外誤差，跟「照過去 3 個月平均」比。

通膨先行（第 13 項）
* Zillow 新租約租金 ZORI 年增 vs CPI 房租年增：找出 ZORI 領先幾個月最吻合（0～18 個月），用那個落後期的迴歸推估 CPI 房租年增。
  樣本只有 2016 年起，數字要打折看。
* 核心 CPI 6 個月後的年增推估：用現在的核心 CPI 年增、近 6 個月年化、CPI 房租年增做迴歸，2002 年起逐月重算，
  樣本外誤差跟「6 個月後還是現在這樣」比（時薪與密大通膨預期試過，反而比較不準，沒有用）。
二手車：Manheim 二手車價格指數的公開檔（家裡電腦 12-21 看到的連結停在 2025 年 11 月），沒有可靠的自動來源，沒有放。
統計描述，不是買賣建議。"""
from __future__ import annotations

import logging
from datetime import date
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from .analog_fc import asof, known

log = logging.getLogger(__name__)
FRED_IDS = ("IHLIDXUS", "ICSA", "PAYEMS", "USREC", "CUSR0000SEHA", "CPILFESL", "AHETPI", "MICH", "JTSHIR", "SAHMREALTIME")
COVID = ("2020-03-01", "2021-06-30")
CLAIMS_RULE = 0.20


def _m(s: Optional[pd.Series]) -> Optional[pd.Series]:
    if s is None or not len(s.dropna()):
        return None
    return s.dropna()


# ---------------------------------------------------------------- labour
def claims_rule(icsa: pd.Series, usrec: Optional[pd.Series]) -> Dict:
    c4 = icsa.dropna().rolling(4).mean()
    low = c4.rolling(52).min()
    above = (c4 / low - 1).dropna()
    above = above[above.index >= "1996-01-01"]
    trig, armed = [], True
    for d, v in above.items():
        if armed and v >= CLAIMS_RULE:
            trig.append(d)
            armed = False
        elif v < CLAIMS_RULE / 2:                          # re-arm once it is back near the low
            armed = True
    ev = []
    rec = usrec.dropna() if usrec is not None else None
    for d in trig:
        hit = None
        if rec is not None and len(rec):
            w = rec[(rec.index > d - pd.DateOffset(months=1)) & (rec.index <= d + pd.DateOffset(months=12))]
            if (d + pd.DateOffset(months=12)) <= rec.index[-1] or (len(w) and w.max() >= 1):
                hit = bool(len(w) and w.max() >= 1)
        ev.append({"day": d.strftime("%Y-%m-%d"), "rec12": hit})
    return {"now": float(above.iloc[-1]) if len(above) else None, "day": above.index[-1].strftime("%Y-%m-%d") if len(above) else None,
            "c4": float(c4.iloc[-1]), "low": float(low.iloc[-1]), "events": ev}


def payroll_fc(get, today: date) -> Optional[Dict]:
    pay, icsa = _m(get("PAYEMS")), _m(get("ICSA"))
    if pay is None or icsa is None:
        return None
    idx = pd.date_range("1996-01-31", pd.Timestamp(today), freq="ME")
    c4 = icsa.rolling(4).mean()
    x = asof(known((c4 / c4.shift(52) - 1) * 100, 5), idx)     # week ending Saturday, out the next Thursday
    dp = pay.diff()                                             # thousands per month
    avg3 = asof(known(dp.rolling(3).mean(), 35), idx)          # last 3 published months
    # target: the average of the next three monthly prints not yet out at t (at Nov 30: Nov, Dec, Jan)
    m_end = dp.copy()
    m_end.index = m_end.index + pd.offsets.MonthEnd(0)
    nxt = m_end.rolling(3).mean().shift(-2)
    fut = nxt.reindex(idx)
    d = pd.DataFrame({"x": x, "avg3": avg3, "y": fut}).dropna(subset=["x", "avg3"])
    in_covid = lambda ix: (ix >= COVID[0]) & (ix <= COVID[1])  # noqa: E731
    errs, naive = [], []
    for t in d.index[(d.index >= "2003-01-31") & ~in_covid(d.index)]:
        if pd.isna(d.loc[t, "y"]):
            continue
        past = d[d.index <= t - pd.DateOffset(months=4)].dropna()
        past = past[~in_covid(past.index)]
        if len(past) < 60:
            continue
        X = np.column_stack([np.ones(len(past)), past["x"], past["avg3"]])
        coef, *_ = np.linalg.lstsq(X, past["y"].values, rcond=None)
        p = coef[0] + coef[1] * d.loc[t, "x"] + coef[2] * d.loc[t, "avg3"]
        errs.append(abs(p - d.loc[t, "y"]))
        naive.append(abs(d.loc[t, "avg3"] - d.loc[t, "y"]))
    fit = d.dropna()
    fit = fit[~((fit.index >= COVID[0]) & (fit.index <= COVID[1]))]
    X = np.column_stack([np.ones(len(fit)), fit["x"], fit["avg3"]])
    coef, *_ = np.linalg.lstsq(X, fit["y"].values, rcond=None)
    resid = fit["y"].values - X @ coef
    now = d.iloc[-1]
    p = float(coef[0] + coef[1] * now["x"] + coef[2] * now["avg3"])
    return {"pred": p, "lo": p + float(np.percentile(resid, 10)), "hi": p + float(np.percentile(resid, 90)),
            "claims_yoy": float(now["x"]), "avg3": float(now["avg3"]), "mae": float(np.mean(errs)) if errs else None,
            "mae_naive": float(np.mean(naive)) if naive else None, "n_oos": len(errs), "coef": [float(c) for c in coef]}


def labour(get, today: date) -> Optional[Dict]:
    out: Dict = {}
    ih = _m(get("IHLIDXUS"))
    if ih is not None:
        last = ih.index[-1]
        def chg(m):
            v = ih[ih.index <= last - pd.DateOffset(months=m)]
            return float(ih.iloc[-1] / v.iloc[-1] - 1) if len(v) else None
        out["indeed"] = {"v": float(ih.iloc[-1]), "day": last.strftime("%Y-%m-%d"), "c3": chg(3), "c12": chg(12),
                         "peak": float(ih.max()), "peak_day": ih.idxmax().strftime("%Y-%m")}
    icsa = _m(get("ICSA"))
    if icsa is not None:
        out["claims"] = claims_rule(icsa, _m(get("USREC")))
    try:
        out["payroll"] = payroll_fc(get, today)
    except Exception as e:  # noqa: BLE001
        log.warning("payroll forecast failed: %s", e)
    for sid, k in (("JTSHIR", "hires"), ("SAHMREALTIME", "sahm")):
        s = _m(get(sid))
        if s is not None:
            out[k] = {"v": float(s.iloc[-1]), "day": s.index[-1].strftime("%Y-%m"),
                      "yago": float(s[s.index <= s.index[-1] - pd.DateOffset(months=12)].iloc[-1]) if len(s) > 13 else None}
    return out or None


# ---------------------------------------------------------------- inflation
def _yoy(s):
    return (s / s.shift(12) - 1) * 100


def rent_lead(zori: Dict[str, float], cpi_rent: Optional[pd.Series]) -> Optional[Dict]:
    if not zori or cpi_rent is None or len(cpi_rent.dropna()) < 40:
        return None
    z = pd.Series(list(zori.values()), index=pd.to_datetime([k + "-01" for k in zori])).sort_index()
    zy = _yoy(z).dropna()
    cy = _yoy(cpi_rent.dropna()).dropna()
    best = None
    for lag in range(0, 19):
        j = pd.concat([zy.shift(lag, freq="MS"), cy], axis=1, join="inner").dropna()
        if len(j) < 36:
            continue
        r = float(np.corrcoef(j.iloc[:, 0], j.iloc[:, 1])[0, 1])
        if best is None or r > best["r"]:
            best = {"lag": lag, "r": r, "n": len(j)}
    if not best:
        return None
    j = pd.concat([zy.shift(best["lag"], freq="MS"), cy], axis=1, join="inner").dropna()
    b = np.polyfit(j.iloc[:, 0], j.iloc[:, 1], 1)
    resid = j.iloc[:, 1] - np.polyval(b, j.iloc[:, 0])
    path = []
    for i in range(1, best["lag"] + 1):
        src_m = zy.index[-1] - pd.DateOffset(months=best["lag"] - i)
        if src_m in zy.index:
            path.append({"m": (zy.index[-1] + pd.DateOffset(months=i)).strftime("%Y-%m"), "v": float(np.polyval(b, zy.loc[src_m]))})
    return {**best, "zori_yoy": float(zy.iloc[-1]), "zori_m": zy.index[-1].strftime("%Y-%m"), "cpi_rent_yoy": float(cy.iloc[-1]),
            "cpi_m": cy.index[-1].strftime("%Y-%m"), "slope": float(b[0]), "icpt": float(b[1]), "sd": float(resid.std()),
            "end": path[-1] if path else None, "path": path}


CORE_X = ("c", "c6", "r")            # 12-21 walk-forward: wages + Michigan expectations were worse than "no change" (0.43 vs 0.41);
                                     # 6-month annualised core + CPI rent: 0.33 vs 0.41


def core_fc(get, today: date, h: int = 6) -> Optional[Dict]:
    core, rent = _m(get("CPILFESL")), _m(get("CUSR0000SEHA"))
    if core is None or rent is None:
        return None
    d = pd.DataFrame({"c": _yoy(core), "c6": ((core / core.shift(6)) ** 2 - 1) * 100, "r": _yoy(rent)}).dropna()
    d["y"] = d["c"].shift(-h)
    rows, naive = [], []
    for t in d.index[d.index >= "2002-01-01"]:
        past = d[d.index <= t - pd.DateOffset(months=h)].dropna()
        if len(past) < 60 or pd.isna(d.loc[t, "y"]):
            continue
        X = np.column_stack([np.ones(len(past))] + [past[k] for k in CORE_X])
        b, *_ = np.linalg.lstsq(X, past["y"].values, rcond=None)
        p = b[0] + sum(b[i + 1] * d.loc[t, k] for i, k in enumerate(CORE_X))
        rows.append(abs(p - d.loc[t, "y"]))
        naive.append(abs(d.loc[t, "c"] - d.loc[t, "y"]))
    fit = d.dropna()
    X = np.column_stack([np.ones(len(fit))] + [fit[k] for k in CORE_X])
    b, *_ = np.linalg.lstsq(X, fit["y"].values, rcond=None)
    resid = fit["y"].values - X @ b
    now = d.iloc[-1]
    p = float(b[0] + sum(b[i + 1] * now[k] for i, k in enumerate(CORE_X)))
    return {"h": h, "pred": p, "lo": p + float(np.percentile(resid, 10)), "hi": p + float(np.percentile(resid, 90)),
            "now": float(now["c"]), "c6": float(now["c6"]), "rent": float(now["r"]), "month": d.index[-1].strftime("%Y-%m"),
            "mae": float(np.mean(rows)) if rows else None, "mae_naive": float(np.mean(naive)) if naive else None, "n_oos": len(rows)}


def inflation(get, extra: Dict, today: date) -> Optional[Dict]:
    out = {"rent": rent_lead((extra or {}).get("zori") or {}, _m(get("CUSR0000SEHA")))}
    try:
        out["core"] = core_fc(get, today)
    except Exception as e:  # noqa: BLE001
        log.warning("core CPI forecast failed: %s", e)
    return out if any(out.values()) else None


def build(eng=None, get=None, extra: Optional[Dict] = None, today: Optional[date] = None) -> Optional[Dict]:
    if get is None:
        fr = getattr(eng, "fred", None)
        if fr is None:
            return None
        get = fr.get
    if extra is None:
        from ..data import fc_extra as FX
        extra = FX.load()
    today = today or date.today()
    return {"labour": labour(get, today), "infl": inflation(get, extra, today), "asof": today.isoformat()}
