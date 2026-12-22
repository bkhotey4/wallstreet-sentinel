"""歷史相似期預測（2026-12-21，SK 選「19 項分批做」的第 1 項）。

用 11 個利率、通膨、景氣、信用、波動與行情指標，找出 1996 年以來「每月月底」裡和今天最像的 30 個月份
（彼此至少隔 3 個月，避免全挑同一年；離今天不到 24 個月的月份不算，那是「最近」不是「歷史」），
再看那些時期之後 1、3、12 個月標普 500、台股加權指數、美國 10 年期公債殖利率真的怎麼走。

* 每個指標都用「當時已經公布」的數字：CPI、失業率這類月資料晚 40 天才算知道，日資料用當天收盤。
* 距離：每個指標換成標準分數（減平均、除以標準差）後的歐氏距離，11 個指標同權重。
* 機率：30 個月份裡落在各區間的比例，再加 10 個「平常」的虛擬樣本（全部歷史的比例），避免樣本少時出現 0% 或 100%。
  （12-21 逐月實測比過 5 組設定：15 個、只加 2 個虛擬樣本時，比「一律報歷史平均」還不準；30＋10 在三區間機率上贏過平均。）
* 逐月實測（walk-forward）：2006 年起每個月底，只用「當時」已經走完的歷史重做一次，跟「一律報歷史平均」比 Brier 分數。
  本站總預測（ensemble_fc）用這份實測決定這一方的權重。
統計描述，不是買賣建議。"""
from __future__ import annotations

import logging
import math
from datetime import date
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

FRED_IDS = ("DGS10", "T10Y3M", "FEDFUNDS", "EFFR", "CPILFESL", "UNRATE", "BAA10Y", "NFCI")
LAG_MONTHLY = 40                      # days after the month's first day when a monthly figure counts as known
K = 30                                # 12-21 walk-forward: 15 was noisier than the plain base rate; 30 + 10 pseudo beat it on 3-class
GAP_M = 3                             # months between two picked analogs
RECENT_M = 24                         # months before today that never count as an analog
PSEUDO = 10.0                         # 'usual' pseudo-episodes mixed into the class shares
START = "1996-01-31"
WF_START = "2006-01-31"
# (key, 中文, 單位 for display, how to format)
FEATS: List[Tuple[str, str, str]] = [
    ("y10", "10 年期殖利率", "%"), ("slope", "10 年－3 個月利差", "pp"), ("ff", "聯邦基金利率", "%"),
    ("core", "核心 CPI 年增", "%"), ("un12", "失業率 12 個月變化", "pp"), ("baa", "Baa 公司債－10 年期利差", "pp"),
    ("vix", "VIX", ""), ("spx12", "標普 12 個月漲跌", "%"), ("spx200", "標普距 200 日均線", "%"),
    ("usd12", "美元指數 12 個月漲跌", "%"), ("nfci", "芝加哥金融狀況指數", ""),
]
# horizon key → (trading sessions, calendar months, label)
HZ: Dict[int, Tuple[int, int, str]] = {30: (21, 1, "1 個月"), 91: (63, 3, "3 個月"), 365: (252, 12, "12 個月")}
# the same bear / bull lines as the scenarios card (wsb.analytics.scenarios.HZ)
CUTS: Dict[int, Tuple[float, float]] = {91: (-0.10, 0.10), 365: (-0.15, 0.15)}
ASSETS = (("spx", "^GSPC", "標普 500"), ("twii", "^TWII", "台股加權指數"), ("y10", "DGS10", "10 年期殖利率"))
CLS = ("bear", "base", "bull")


def asof(s: Optional[pd.Series], idx: pd.DatetimeIndex) -> pd.Series:
    """Last value at or before each date of idx."""
    if s is None or not len(s.dropna()):
        return pd.Series(np.nan, index=idx)
    s = s.dropna().sort_index()
    s = s[~s.index.duplicated(keep="last")]
    return s.reindex(s.index.union(idx)).ffill().reindex(idx)


def known(s: Optional[pd.Series], lag_days: int) -> Optional[pd.Series]:
    """A monthly series re-dated to when it was published (first-of-month index + lag)."""
    if s is None or not len(s.dropna()):
        return None
    s = s.dropna().copy()
    s.index = s.index + pd.Timedelta(days=lag_days)
    return s


def _yoy(s: Optional[pd.Series]) -> Optional[pd.Series]:
    if s is None or len(s.dropna()) < 13:
        return None
    s = s.dropna()
    return (s / s.shift(12) - 1) * 100


def features(get: Callable[[str], pd.Series], px: Callable[[str], pd.Series], idx: pd.DatetimeIndex) -> pd.DataFrame:
    """Feature values as known on each date of idx."""
    spx = px("^GSPC")
    ff = get("EFFR")
    ffm = get("FEDFUNDS")
    if ffm is not None and len(ffm.dropna()):
        # monthly average before the daily EFFR starts; known at the month's end
        ffm = ffm.dropna().copy()
        ffm.index = ffm.index + pd.offsets.MonthEnd(0)
        ff = ffm if ff is None or not len(ff.dropna()) else pd.concat([ffm[ffm.index < ff.dropna().index[0]], ff.dropna()])
    un = get("UNRATE")
    f = {
        "y10": asof(get("DGS10"), idx), "slope": asof(get("T10Y3M"), idx), "ff": asof(ff, idx),
        "core": asof(known(_yoy(get("CPILFESL")), LAG_MONTHLY), idx),
        "un12": asof(known(un.dropna().diff(12) if un is not None and len(un.dropna()) else None, LAG_MONTHLY), idx),
        "baa": asof(get("BAA10Y"), idx), "nfci": asof(get("NFCI"), idx),
        "vix": asof(px("^VIX"), idx),
    }
    if spx is not None and len(spx.dropna()) > 260:
        s = spx.dropna()
        f["spx12"] = asof((s / s.shift(252) - 1) * 100, idx)
        f["spx200"] = asof((s / s.rolling(200).mean() - 1) * 100, idx)
    usd = px("DX-Y.NYB")
    if usd is not None and len(usd.dropna()) > 260:
        u = usd.dropna()
        f["usd12"] = asof((u / u.shift(252) - 1) * 100, idx)
    df = pd.DataFrame(f, index=idx)
    return df[[k for k, *_ in FEATS if k in df.columns]]


def outcomes(get, px, idx: pd.DatetimeIndex, last: pd.Timestamp) -> Dict[Tuple[str, int], pd.Series]:
    """Forward outcome from each date of idx: index simple return over N sessions, 10-year change in bp over N months.
    NaN where the window is not finished by `last`."""
    out = {}
    for key, sym, _zh in ASSETS:
        if key == "y10":
            s = get(sym)
            if s is None or not len(s.dropna()):
                continue
            s = s.dropna()
            now = asof(s, idx)
            for h, (_n, months, _l) in HZ.items():
                end = idx + pd.DateOffset(months=months)
                v = pd.Series(asof(s, pd.DatetimeIndex(end)).values, index=idx)
                v[end > last] = np.nan
                out[(key, h)] = (v - now) * 100
            continue
        s = px(sym)
        if s is None or len(s.dropna()) < 300:
            continue
        s = s.dropna()
        pos = s.index.searchsorted(idx, side="right") - 1
        for h, (n, _m, _l) in HZ.items():
            vals = []
            for p in pos:
                vals.append(np.nan if p < 0 or p + n >= len(s) else float(s.iloc[p + n] / s.iloc[p] - 1))
            out[(key, h)] = pd.Series(vals, index=idx)
    return out


def _z(df: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    mu, sd = ref.mean(), ref.std().replace(0, np.nan)
    return (df - mu) / sd


def pick(dist: pd.Series, k: Optional[int] = None, gap_m: Optional[int] = None) -> List[pd.Timestamp]:
    """The k nearest dates, each at least gap_m months from the ones already picked."""
    k, gap_m = k or K, gap_m or GAP_M
    chosen: List[pd.Timestamp] = []
    for d in dist.sort_values().index:
        if all(abs((d.year - c.year) * 12 + d.month - c.month) >= gap_m for c in chosen):
            chosen.append(d)
            if len(chosen) >= k:
                break
    return chosen


def classes(r: np.ndarray, lo: float, hi: float) -> Dict[str, float]:
    if not len(r):
        return {}
    bear, bull = float((r <= lo).mean()), float((r >= hi).mean())
    return {"bear": bear, "base": 1 - bear - bull, "bull": bull}


def shrink(picked: Dict[str, float], base: Dict[str, float], k: int, m: Optional[float] = None) -> Dict[str, float]:
    m = PSEUDO if m is None else m
    if not picked:
        return {}
    return {c: (picked[c] * k + base.get(c, 0) * m) / (k + m) for c in picked}


def p_up(r: np.ndarray, base: float, m: Optional[float] = None) -> Optional[float]:
    m = PSEUDO if m is None else m
    if not len(r):
        return None
    return float(((r > 0).sum() + base * m) / (len(r) + m))


def nearest(feat: pd.DataFrame, now: pd.Series, cands: pd.DatetimeIndex, ref: pd.DataFrame, k: Optional[int] = None):
    """(picked dates, distance of every candidate)."""
    z = _z(feat.loc[cands], ref)
    zn = _z(now.to_frame().T, ref).iloc[0]
    d = np.sqrt(((z - zn) ** 2).sum(axis=1, min_count=len(zn)))
    d = d.dropna()
    return pick(d, k), d


def walk_forward(feat: pd.DataFrame, outs: Dict, start: str = WF_START, step: int = 1) -> Dict[str, Dict]:
    """Every month end from `start`: analogs from the history finished by then (and at least RECENT_M months old),
    standardised with the history up to then.  Brier of the analog odds vs the then-known all-history share."""
    res: Dict[str, Dict] = {}
    rows: Dict[str, List] = {}
    ends = [t for t in feat.index if t >= pd.Timestamp(start)][::step]
    full = feat.dropna()
    for t in ends:
        if t not in full.index:
            continue
        past = full[full.index <= t - pd.DateOffset(months=RECENT_M)]
        if len(past) < 60:
            continue
        ref = full[full.index <= t]
        for (key, h), o in outs.items():
            months = HZ[h][1]
            ok = past.index[(past.index + pd.DateOffset(months=months)) <= t]
            ok = ok[o.reindex(ok).notna().values]
            y = o.get(t)
            if len(ok) < 40 or y is None or pd.isna(y):
                continue
            chosen, _d = nearest(full, full.loc[t], ok, ref)
            r = o.reindex(chosen).dropna().values
            allr = o.reindex(ok).dropna().values
            b_up = float((allr > 0).mean())
            p = p_up(r, b_up)
            row = {"t": t, "p": p, "b": b_up, "y": float(y)}
            if key != "y10" and h in CUTS:
                lo, hi = CUTS[h]
                base3 = classes(allr, lo, hi)
                row["p3"] = shrink(classes(r, lo, hi), base3, len(r))
                row["b3"] = base3
            rows.setdefault(f"{key}:{h}", []).append(row)
    for k, rs in rows.items():
        up = [(r["p"] - (r["y"] > 0)) ** 2 for r in rs]
        ub = [(r["b"] - (r["y"] > 0)) ** 2 for r in rs]
        o = {"n": len(rs), "since": rs[0]["t"].strftime("%Y-%m"), "brier": round(float(np.mean(up)), 4),
             "brier_base": round(float(np.mean(ub)), 4),
             "hit": round(float(np.mean([(r["p"] >= 0.5) == (r["y"] > 0) for r in rs])), 3),
             "hit_base": round(float(np.mean([(r["b"] >= 0.5) == (r["y"] > 0) for r in rs])), 3)}
        if "p3" in rs[0]:
            lo, hi = CUTS[int(k.split(":")[1])]

            def b3(p, y):
                cl = "bear" if y <= lo else "bull" if y >= hi else "base"
                return sum((p[c] - (c == cl)) ** 2 for c in CLS)
            o["brier3"] = round(float(np.mean([b3(r["p3"], r["y"]) for r in rs])), 4)
            o["brier3_base"] = round(float(np.mean([b3(r["b3"], r["y"]) for r in rs])), 4)
        res[k] = o
    return {"score": res, "rows": rows}


def _get_funcs(eng):
    fr, m = getattr(eng, "fred", None), getattr(eng, "market", None)
    get = (lambda sid: fr.get(sid)) if fr is not None else (lambda sid: None)

    def px(sym):
        try:
            return m.series(sym) if m is not None else None
        except Exception:  # noqa: BLE001
            return None
    return get, px


def build(eng=None, get=None, px=None, today: Optional[date] = None, wf: bool = True) -> Optional[Dict]:
    if get is None or px is None:
        get, px = _get_funcs(eng)
    spx = px("^GSPC")
    if spx is None or len(spx.dropna()) < 2000:
        return None
    last = spx.dropna().index[-1]
    t_now = pd.Timestamp(today) if today else last
    idx = pd.date_range(START, t_now, freq="ME")
    idx = idx[idx < t_now.normalize()]
    feat = features(get, px, idx.append(pd.DatetimeIndex([t_now])))
    now = feat.iloc[-1]
    feat = feat.iloc[:-1]
    if now.isna().any():
        missing = [k for k in now.index if pd.isna(now[k])]
        log.info("analog_fc: today's features missing %s", missing)
        now = now.dropna()
        feat = feat[now.index]
    full = feat.dropna()
    cands = full.index[full.index <= t_now - pd.DateOffset(months=RECENT_M)]
    if len(cands) < 60:
        return None
    outs = outcomes(get, px, full.index, last)
    chosen, dist = nearest(full, now, cands, full)
    pct = {d: float((dist > dist[d]).mean() * 100) for d in chosen}
    an = []
    for d in chosen:
        a = {"date": d.strftime("%Y-%m"), "sim": round(pct[d], 1)}
        for (key, h), o in outs.items():
            v = o.get(d)
            a[f"{key}:{h}"] = None if v is None or pd.isna(v) else round(float(v), 4)
        an.append(a)
    stats: Dict[str, Dict] = {}
    cls3: Dict[str, Dict] = {}
    for (key, h), o in outs.items():
        r = o.reindex(chosen).dropna().values
        allr = o.reindex(cands).dropna().values
        if not len(r) or not len(allr):
            continue
        b_up = float((allr > 0).mean())
        st = {"n": int(len(r)), "med": float(np.median(r)), "p10": float(np.percentile(r, 10)), "p90": float(np.percentile(r, 90)),
              "up": p_up(r, b_up), "raw_up": float((r > 0).mean()), "base_up": b_up, "base_med": float(np.median(allr)),
              "mean": float(np.mean(r))}
        if key != "y10" and h in CUTS:
            lo, hi = CUTS[h]
            base3 = classes(allr, lo, hi)
            st["cls"] = shrink(classes(r, lo, hi), base3, len(r))
            st["cls_base"] = base3
            cls3[f"{ASSETS[[a[0] for a in ASSETS].index(key)][1]}:{h}"] = st["cls"]
        stats[f"{key}:{h}"] = st
    zh = {k: z for k, z, _u in FEATS}
    unit = {k: u for k, _z, u in FEATS}
    avg = full.loc[chosen].mean()
    zall = _z(full, full)
    znow = _z(now.to_frame().T, full).iloc[0]
    fx = [{"key": k, "zh": zh[k], "unit": unit[k], "now": float(now[k]), "analog": float(avg[k]),
           "z": float(znow[k]), "z_an": float(zall.loc[chosen, k].mean())} for k in now.index]
    out = {"asof": t_now.strftime("%Y-%m-%d"), "since": full.index[0].strftime("%Y-%m"), "n_cand": int(len(cands)),
           "n_feat": int(len(now)), "k": len(chosen), "analogs": an, "stats": stats, "cls3": cls3, "feats": fx}
    if wf:
        try:
            w = walk_forward(full, outs)
            out["wf"] = w["score"]
            out["_wf_rows"] = w["rows"]
        except Exception as e:  # noqa: BLE001
            log.warning("analog walk-forward failed: %s", e)
    return out


def similar_now(v: Dict) -> List[Dict]:
    """The features where today and the analogs agree most / least (|z gap|)."""
    return sorted(v.get("feats") or [], key=lambda f: abs(f["z"] - f["z_an"]))


def _fmt_dist(x: float) -> str:
    return f"{x:.2f}" if math.isfinite(x) else "—"
