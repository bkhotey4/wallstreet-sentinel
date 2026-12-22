"""泰勒法則：照現在的通膨與失業率，聯準會的利率「應該」在哪裡（2026-12-21，SK 選「19 項分批做」的第 11 項）。

聯準會每半年的《貨幣政策報告》都會列這幾條規則；本站用同樣的寫法：
  泰勒（1993）     i = r* + π + 0.5 (π − 2) + 0.5 × 產出缺口
  平衡法           i = r* + π + 0.5 (π − 2) + 1.0 × 產出缺口
  慣性法           i = 0.85 × 一季前的利率 + 0.15 × 平衡法
  一階差分法       i = 一季前的利率 + 0.5 (π − 2) + 0.5 × (產出缺口 − 一年前的產出缺口)
  π＝核心 PCE 年增（沒有時改用核心 CPI，卡片會標出）；產出缺口用歐肯法則從失業率換算：2 ×（自然失業率 − 失業率），
  自然失業率用國會預算辦公室（CBO）的估計 NROU；r*（中性實質利率）用設定檔 taylor.r_star，預設 1.0%，卡片另列 0.5%／1.5%。
「歷史上同樣情況」：1996 年以來每個月，實際利率比平衡法高（或低）同樣多的時候，之後 12 個月聯邦基金利率真的怎麼變。
規則沒有用歷史資料去擬合（係數是固定的），所以這份統計不是事後挑出來的；但 r* 固定一個數，1990 年代的 r* 其實比較高。
不是預測聯準會一定會怎麼做，只是一把常用的尺。"""
from __future__ import annotations

import logging
from datetime import date
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from ..config import SETTINGS
from .analog_fc import asof, known

log = logging.getLogger(__name__)

FRED_IDS = ("PCEPILFE", "NROU", "CPILFESL", "UNRATE", "FEDFUNDS", "EFFR", "DFEDTARU", "DFEDTARL")
PI_STAR = 2.0
OKUN = 2.0
LAG_PCE, LAG_UN = 60, 40                 # days after the month's first day when PCE / unemployment are out
BUCKETS: List[Tuple[float, float, str]] = [(-99, -1.0, "比規則低 1 個百分點以上"), (-1.0, -0.25, "比規則低 0.25～1 個百分點"),
                                           (-0.25, 0.25, "跟規則差不多（±0.25）"), (0.25, 1.0, "比規則高 0.25～1 個百分點"),
                                           (1.0, 99, "比規則高 1 個百分點以上")]
RULES = (("t93", "泰勒（1993）"), ("bal", "平衡法"), ("inert", "慣性法"), ("fdiff", "一階差分法"))


def cfg() -> Dict:
    c = SETTINGS.get("taylor") or {}
    return {"r_star": float(c.get("r_star", 1.0)), "pi_star": float(c.get("pi_star", PI_STAR)), "okun": float(c.get("okun", OKUN))}


def _yoy(s):
    if s is None or len(s.dropna()) < 13:
        return None
    s = s.dropna()
    return (s / s.shift(12) - 1) * 100


def rules(pi: float, gap: float, gap_4q: Optional[float], i_prev: Optional[float], r_star: float, pi_star: float = PI_STAR) -> Dict[str, Optional[float]]:
    bal = r_star + pi + 0.5 * (pi - pi_star) + 1.0 * gap
    out = {"t93": r_star + pi + 0.5 * (pi - pi_star) + 0.5 * gap, "bal": bal,
           "inert": (0.85 * i_prev + 0.15 * bal) if i_prev is not None else None,
           "fdiff": (i_prev + 0.5 * (pi - pi_star) + 0.5 * (gap - gap_4q)) if i_prev is not None and gap_4q is not None else None}
    return out


def monthly(get, idx: pd.DatetimeIndex) -> pd.DataFrame:
    """Inputs as known at each date: inflation, unemployment, natural rate, the policy rate."""
    pce = _yoy(get("PCEPILFE"))
    cpi = _yoy(get("CPILFESL"))
    pi = asof(known(pce, LAG_PCE), idx)
    src = pd.Series("PCE", index=idx)
    if cpi is not None:
        alt = asof(known(cpi, LAG_UN), idx)
        src[pi.isna() & alt.notna()] = "CPI"
        pi = pi.fillna(alt)
    un = asof(known(get("UNRATE"), LAG_UN), idx)
    nr = get("NROU")
    ustar = asof(nr, idx) if nr is not None and len(nr.dropna()) else pd.Series(np.nan, index=idx)
    ff_m = get("FEDFUNDS")
    ff = pd.Series(np.nan, index=idx)
    if ff_m is not None and len(ff_m.dropna()):
        f = ff_m.dropna().copy()
        f.index = f.index + pd.offsets.MonthEnd(0)
        ff = asof(f, idx)
    return pd.DataFrame({"pi": pi, "src": src, "u": un, "ustar": ustar, "ff": ff}, index=idx)


def target_mid(get) -> Tuple[Optional[float], Optional[str]]:
    lo, hi = get("DFEDTARL"), get("DFEDTARU")
    if lo is None or hi is None or not len(lo.dropna()) or not len(hi.dropna()):
        e = get("EFFR")
        if e is None or not len(e.dropna()):
            return None, None
        return float(e.dropna().iloc[-1]), e.dropna().index[-1].strftime("%Y-%m-%d")
    lo, hi = lo.dropna(), hi.dropna()
    return (float(lo.iloc[-1]) + float(hi.iloc[-1])) / 2, hi.index[-1].strftime("%Y-%m-%d")


def market_path(eng, today: date) -> List[Dict]:
    """Average fed funds rate each futures month prices (100 − ZQ price), from wsb.data.fedwatch quotes."""
    fw = getattr(eng, "fedwatch", None)
    q = getattr(fw, "quotes", None) or {}
    from ..data.fedwatch import CODES
    out = []
    for t, (px, _d) in q.items():
        try:
            y, m = 2000 + int(t[3:5]), CODES.index(t[2]) + 1
        except (ValueError, IndexError):
            continue
        months = (y - today.year) * 12 + m - today.month
        if months >= 0:
            out.append({"ym": f"{y}-{m:02d}", "ahead": months, "rate": round(100 - float(px), 3)})
    return sorted(out, key=lambda r: r["ym"])


def history(df: pd.DataFrame, c: Dict) -> pd.DataFrame:
    """Monthly rules over the history (r* fixed), the gap ff − balanced rule, and the next-12-month change in ff."""
    d = df.copy()
    d["gap_y"] = c["okun"] * (d["ustar"] - d["u"])
    d["bal"] = c["r_star"] + d["pi"] + 0.5 * (d["pi"] - c["pi_star"]) + d["gap_y"]
    d["t93"] = c["r_star"] + d["pi"] + 0.5 * (d["pi"] - c["pi_star"]) + 0.5 * d["gap_y"]
    d["bal_floor"] = d["bal"].clip(lower=0.125)
    d["gap"] = d["ff"] - d["bal_floor"]
    d["ff12"] = d["ff"].shift(-12) - d["ff"]
    return d


def bucket_of(g: float) -> int:
    for i, (lo, hi, _z) in enumerate(BUCKETS):
        if lo <= g < hi:
            return i
    return len(BUCKETS) - 1


def stats(h: pd.DataFrame) -> Dict:
    d = h.dropna(subset=["gap", "ff12"])
    out = []
    for i, (lo, hi, zh) in enumerate(BUCKETS):
        m = d[(d["gap"] >= lo) & (d["gap"] < hi)]
        if not len(m):
            out.append({"zh": zh, "n": 0})
            continue
        out.append({"zh": zh, "n": int(len(m)), "med": float(m["ff12"].median()), "cut": float((m["ff12"] <= -0.125).mean()),
                    "hike": float((m["ff12"] >= 0.125).mean()), "years": sorted({t.year for t in m.index})})
    big = d[d["gap"].abs() >= 0.5]
    hit = float((np.sign(-big["gap"]) == np.sign(big["ff12"].where(big["ff12"].abs() >= 0.125, 0))).mean()) if len(big) else None
    moved = big[big["ff12"].abs() >= 0.125]
    hit_moved = float((np.sign(-moved["gap"]) == np.sign(moved["ff12"])).mean()) if len(moved) else None
    return {"buckets": out, "n": int(len(d)), "since": d.index[0].strftime("%Y-%m") if len(d) else None,
            "hit": hit, "n_big": int(len(big)), "hit_moved": hit_moved, "n_moved": int(len(moved))}


def build(eng=None, get=None, today: Optional[date] = None) -> Optional[Dict]:
    if get is None:
        fr = getattr(eng, "fred", None)
        if fr is None:
            return None
        get = fr.get
    today = today or date.today()
    c = cfg()
    t = pd.Timestamp(today)
    idx = pd.date_range("1995-01-31", t, freq="ME")
    idx = idx[idx < t.normalize()].append(pd.DatetimeIndex([t]))
    df = monthly(get, idx)
    if df["ustar"].isna().all():                      # NROU not fetched yet: CBO's long-run 4.2% (2026 vintage) as a stand-in
        df["ustar"] = 4.2
        ustar_src = "fixed"
    else:
        df["ustar"] = df["ustar"].ffill()
        ustar_src = "NROU"
    now = df.iloc[-1]
    if pd.isna(now["pi"]) or pd.isna(now["u"]):
        return None
    i_now, i_day = target_mid(get)
    if i_now is None:
        return None
    gap_y = c["okun"] * (float(now["ustar"]) - float(now["u"]))
    q_ago = df[df.index <= t - pd.DateOffset(months=3)]
    y_ago = df[df.index <= t - pd.DateOffset(months=12)]
    i_prev = float(q_ago["ff"].dropna().iloc[-1]) if len(q_ago["ff"].dropna()) else None
    gap4 = (c["okun"] * (float(y_ago["ustar"].iloc[-1]) - float(y_ago["u"].iloc[-1]))) if len(y_ago) and not pd.isna(y_ago["u"].iloc[-1]) else None
    r_now = rules(float(now["pi"]), gap_y, gap4, i_prev, c["r_star"], c["pi_star"])
    sens = {rs: rules(float(now["pi"]), gap_y, gap4, i_prev, rs, c["pi_star"])["bal"] for rs in (c["r_star"] - 0.5, c["r_star"], c["r_star"] + 0.5)}
    h = history(df.iloc[:-1], c)
    st = stats(h)
    gap_now = i_now - max(r_now["bal"], 0.125)
    b = bucket_of(gap_now)
    path = market_path(eng, today) if eng is not None else []
    vals = [v for v in r_now.values() if v is not None]
    return {"asof": today.isoformat(), "pi": float(now["pi"]), "pi_src": now["src"], "u": float(now["u"]), "ustar": float(now["ustar"]),
            "ustar_src": ustar_src, "gap_y": gap_y, "i_now": i_now, "i_day": i_day, "i_prev": i_prev, "rules": r_now,
            "rule_lo": min(vals), "rule_hi": max(vals), "sens": sens, "gap": gap_now, "bucket": b, "stats": st,
            "path": path, "r_star": c["r_star"],
            "hist": h[["ff", "bal_floor", "gap"]].dropna().loc["2000":].round(3)}
