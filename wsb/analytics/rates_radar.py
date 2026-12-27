"""利率衝擊雷達 — the chain from Treasury yields to AI / tech stocks, in one place, from data only.

1. Why yields moved: 10-year nominal = real yield (DFII10) + breakeven inflation (T10YIE); plus the ACM term premium
   (THREEFYTP10).  The 3-month change of each says which part drove it.
2. Stocks vs bonds ("Fed model" / 1987 check): aggregate earnings yield = non-financial corporate after-tax profits
   (NFCPATAX) ÷ their equity market value (NCBEILQ027S, rolled forward with the S&P 500 since the quarter end),
   minus the 10-year yield (DGS10, since 1962 — covers 1987) and minus the real yield (DFII10, since 2003).
   History shows a negative gap is a valuation statement, not a timing signal: it was negative for most of 1980–1997.
3. Tech's sensitivity to yields: rolling 126-day beta of QQQ and SOX daily returns to the 10-year change (per +10bp),
   with its percentile in its own history.
4. Watch lines that commentators cite (configurable): distance to each line, never a prediction.
5. Fiscal strain: federal interest payments ÷ federal tax receipts (BEA, quarterly), total public debt.
6. Long-end auctions: the latest 10/20/30-year results vs their recent average (from the Treasury module).
7. AI borrowing: implied cost of debt (interest ÷ debt) and debt growth of the AI ledger companies (SEC filings).
8. Global long bonds: US, Japan (MOF, daily), UK and Germany (OECD via FRED, monthly) — level and 20-day change, each
   against its own history; a "together" flag when the US 10-year and both JGB tenors all rise at the top of their own
   20-day-change history; and the US 10-year a Japanese investor keeps after hedging the yen (≈ 10-year minus the
   1-year US–Japan rate gap) compared with simply buying a 10-year JGB.
Descriptive, not a forecast."""
from __future__ import annotations

from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from ..config import SETTINGS

FRED_IDS = ("DGS10", "DFII10", "T10YIE", "THREEFYTP10", "NFCPATAX", "NCBEILQ027S", "A091RC1Q027SBEA", "W006RC1Q027SBEA", "GFDEBTN",
            "DGS1", "DGS30", "IRLTLT01GBM156N", "IRLTLT01DEM156N")
LONG_IDS = tuple(x for x in FRED_IDS if x not in ("DGS1", "DGS30"))   # full history (DGS1/30 keep the usual start)


def cfg() -> Dict:
    d = {"beta_window": 126,
         "watch": [{"t": "^MOVE", "zh": "MOVE 美債波動率", "en": "MOVE bond volatility", "line": 125, "side": "above"},
                   {"t": "IXG", "zh": "全球金融股 ETF（IXG）", "en": "Global financials ETF (IXG)", "line": 125, "side": "below"},
                   {"t": "^TNX", "zh": "美債 10 年殖利率", "en": "10-year yield", "line": 5.25, "side": "above"},
                   {"t": "^TYX", "zh": "美債 30 年殖利率", "en": "30-year yield", "line": 5.5, "side": "above"}],
         "global_hot_pct": 85.0, "global_step": 20}
    return {**d, **(SETTINGS.get("rates_radar", {}) or {})}


def _pct(s: pd.Series, v: float) -> Optional[float]:
    s = s.dropna()
    return float((s < v).mean() * 100) if len(s) > 20 else None


def _chg(s: pd.Series, months: int = 3) -> Optional[float]:
    s = s.dropna()
    if len(s) < 5:
        return None
    past = s[s.index <= s.index[-1] - pd.DateOffset(months=months)]
    return float(s.iloc[-1] - past.iloc[-1]) if len(past) else None


def decompose(get) -> Optional[Dict]:
    nom, real, be, tp = get("DGS10"), get("DFII10"), get("T10YIE"), get("THREEFYTP10")
    if nom is None or not len(nom.dropna()):
        return None
    out = {"nominal": float(nom.dropna().iloc[-1]), "date": nom.dropna().index[-1].strftime("%Y-%m-%d"), "d_nominal": _chg(nom)}
    for k, s in (("real", real), ("breakeven", be), ("term_premium", tp)):
        if s is not None and len(s.dropna()):
            out[k], out["d_" + k] = float(s.dropna().iloc[-1]), _chg(s)
    drv = {k: out.get("d_" + k) for k in ("real", "breakeven")}
    if all(v is not None for v in drv.values()) and out["d_nominal"] is not None and abs(out["d_nominal"]) >= 0.05:
        out["driver"] = max(drv, key=lambda k: abs(drv[k]))
    return out


def yield_gap(get, spx: Optional[pd.Series]) -> Optional[Dict]:
    prof, mv, nom, real = get("NFCPATAX"), get("NCBEILQ027S"), get("DGS10"), get("DFII10")
    if prof is None or mv is None or nom is None or not len(prof.dropna()) or not len(mv.dropna()):
        return None
    ey = (prof * 1000 / mv * 100).dropna()                    # bn → mn; earnings yield in %
    if not len(ey):
        return None
    q_end = ey.index[-1] + pd.offsets.QuarterEnd(0)
    ey_now, rolled = float(ey.iloc[-1]), False
    if spx is not None and len(spx.dropna()):
        s = spx.dropna()
        base = s[s.index <= q_end]
        if len(base):                                         # market value rolled forward with the S&P since quarter end
            ey_now = ey_now * float(base.iloc[-1]) / float(s.iloc[-1])
            rolled = True
    nq = nom.dropna().resample("QS").mean()
    gap_hist = (ey - nq.reindex(ey.index)).dropna()
    n_now = float(nom.dropna().iloc[-1])
    gap_now = ey_now - n_now
    out = {"ey": ey_now, "ey_q": ey.index[-1].strftime("%Y-%m"), "rolled": rolled, "nominal": n_now, "gap": gap_now,
           "gap_pct": _pct(gap_hist, gap_now), "since": gap_hist.index[0].strftime("%Y") if len(gap_hist) else None}
    for label, d in (("y1987", "1987-07-01"), ("y2000", "2000-01-01"), ("y2007", "2007-04-01")):
        t = pd.Timestamp(d)
        if t in gap_hist.index:
            out[label] = float(gap_hist[t])
    neg = gap_hist[gap_hist < 0]
    out["neg_share"] = float(len(neg) / len(gap_hist) * 100) if len(gap_hist) else None
    if real is not None and len(real.dropna()):
        r = real.dropna()
        out["erp"] = ey_now - float(r.iloc[-1])
        rq = r.resample("QS").mean()
        erp_hist = (ey - rq.reindex(ey.index)).dropna()
        out["erp_pct"], out["erp_since"] = _pct(erp_hist, out["erp"]), (erp_hist.index[0].strftime("%Y") if len(erp_hist) else None)
    return out


def tech_beta(px: Dict[str, pd.Series], tnx: pd.Series, window: int, assets=None) -> List[Dict]:
    y = tnx.dropna()
    y = y / 10 if len(y) and y.median() > 20 else y
    dy = y.diff() * 100                                       # bp
    out = []
    if assets is None:
        assets = (("QQQ", "那斯達克 100（QQQ）", "Nasdaq 100 (QQQ)"),
                  ("^SOX", "費城半導體", "Semiconductors (SOX)"), ("SPY", "標普 500（SPY）", "S&P 500 (SPY)"))
    for t, zh, en in assets:
        s = px.get(t)
        if s is None or len(s.dropna()) < window + 60:
            continue
        r = s.dropna().pct_change(fill_method=None) * 100
        j = pd.concat([r.rename("r"), dy.rename("y")], axis=1).dropna()
        if len(j) < window + 60:
            continue
        cov = j["r"].rolling(window).cov(j["y"])
        var = j["y"].rolling(window).var()
        beta = (cov / var * 10).dropna()                      # % move per +10bp
        corr = j["r"].rolling(window).corr(j["y"]).dropna()
        if not len(beta):
            continue
        out.append({"t": t, "zh": zh, "en": en, "beta": float(beta.iloc[-1]), "beta_pct": _pct(beta, float(beta.iloc[-1])),
                    "corr": float(corr.iloc[-1]) if len(corr) else None})
    return out


def watch_lines(series_of, items: List[Dict]) -> List[Dict]:
    out = []
    for w in items:
        s = series_of(w["t"])
        if s is None or not len(s.dropna()):
            continue
        v = float(s.dropna().iloc[-1])
        if w["t"] in ("^TNX", "^TYX") and v > 20:
            v /= 10
        hit = v >= w["line"] if w["side"] == "above" else v <= w["line"]
        dist = (w["line"] - v) if w["side"] == "above" else (v - w["line"])
        out.append({**w, "now": v, "hit": hit, "dist": dist, "dist_pct": dist / w["line"] * 100, "asof": s.dropna().index[-1].strftime("%Y-%m-%d")})
    return out


def fiscal(get) -> Optional[Dict]:
    ip, rc, debt = get("A091RC1Q027SBEA"), get("W006RC1Q027SBEA"), get("GFDEBTN")
    if ip is None or rc is None or not len(ip.dropna()) or not len(rc.dropna()):
        return None
    ratio = (ip / rc * 100).dropna()
    if not len(ratio):
        return None
    out = {"ratio": float(ratio.iloc[-1]), "q": ratio.index[-1].strftime("%Y-%m"), "pct": _pct(ratio, float(ratio.iloc[-1])),
           "since": ratio.index[0].strftime("%Y"), "interest_bn": float(ip.dropna().iloc[-1]),
           "ratio_1y": float(ratio.iloc[-5]) if len(ratio) > 5 else None, "max": float(ratio.max()), "max_q": ratio.idxmax().strftime("%Y")}
    if debt is not None and len(debt.dropna()):
        out["debt_tn"], out["debt_q"] = float(debt.dropna().iloc[-1]) / 1e6, debt.dropna().index[-1].strftime("%Y-%m")
    return out


def long_auctions(eng) -> List[Dict]:
    tr = getattr(eng, "treasury", None)
    rows = [a for a in (getattr(tr, "auctions", None) or []) if a.get("term") in ("10-Year", "20-Year", "30-Year")]
    return sorted(rows, key=lambda a: str(a.get("date", "")), reverse=True)[:4]


def ai_borrowing(eng) -> List[Dict]:
    led = (getattr(eng, "sector_health", None) or {}).get("ledger") or []
    from ..data import fundamentals as FU
    out = []
    for r in led:
        rec = FU.load().get(r["sym"]) or {}
        p = rec.get("p") or {}
        intr, debt = (p.get("interest") or {}).get("v"), r["m"].get("debt")
        d_end = next(((p.get(k) or {}).get("end") for k in ("debt_all", "debt", "debt_nc") if (p.get(k) or {}).get("v") is not None), None)
        out.append({"sym": r["sym"], "cost": (intr / debt * 100) if intr and debt else None, "debt_growth": r["m"].get("debt_growth"),
                    "int_burden": r["m"].get("int_burden"), "end": r["m"].get("end"), "debt_end": d_end, "debt_bn": debt / 1e9 if debt else None})
    return out


def _row(key, zh, en, s: pd.Series, step: Optional[int], freq: str) -> Optional[Dict]:
    """Level and recent change (bp) of one yield, each against its own history.  step = trading days (daily series);
    None = monthly series, compared month on month."""
    if s is None or len(s.dropna()) < 30:
        return None
    ch = (s.diff(step) if step else s.diff()) * 100
    ch = ch.dropna()
    if not len(ch):
        return None
    v, c = float(s.iloc[-1]), float(ch.iloc[-1])
    return {"key": key, "zh": zh, "en": en, "now": v, "chg_bp": c, "chg_pct": _pct(ch, c), "lvl_pct": _pct(s, v),
            "since": s.index[0].strftime("%Y"), "asof": s.index[-1].strftime("%Y-%m-%d"), "freq": freq}


def global_long(get, jgb, hot_pct: float, step: int) -> Optional[Dict]:
    """jgb: callable tenor → Series (MOF).  Rows that have no data are left out."""
    rows = [r for r in (
        _row("us10", "美國 10 年", "US 10-year", get("DGS10"), step, "d"),
        _row("us30", "美國 30 年", "US 30-year", get("DGS30"), step, "d"),
        _row("jp10", "日本 10 年", "Japan 10-year", jgb("10Y"), step, "d"),
        _row("jp30", "日本 30 年", "Japan 30-year", jgb("30Y"), step, "d"),
        _row("uk10", "英國 10 年（月）", "UK 10-year (monthly)", get("IRLTLT01GBM156N"), None, "m"),
        _row("de10", "德國 10 年（月）", "Germany 10-year (monthly)", get("IRLTLT01DEM156N"), None, "m")) if r]
    if not rows:
        return None
    by = {r["key"]: r for r in rows}
    trio = [by.get(k) for k in ("us10", "jp10", "jp30")]
    out = {"rows": rows, "step": step, "hot_pct": hot_pct,
           "together": all(r and r["chg_bp"] > 0 and r["chg_pct"] is not None and r["chg_pct"] >= hot_pct for r in trio)}
    us10, us1, jp10, jp1 = get("DGS10"), get("DGS1"), jgb("10Y"), jgb("1Y")
    if all(x is not None and len(x.dropna()) for x in (us10, us1, jp10, jp1)):
        j = pd.concat([us10.rename("u10"), us1.rename("u1"), jp10.rename("j10"), jp1.rename("j1")], axis=1).dropna()
        if len(j) > 60:
            hedged = j["u10"] - (j["u1"] - j["j1"])                  # 1-year FX hedge ≈ the 1-year rate gap
            pickup = hedged - j["j10"]
            out["hedged"] = {"us10": float(j["u10"].iloc[-1]), "hedge_cost": float(j["u1"].iloc[-1] - j["j1"].iloc[-1]),
                             "hedged": float(hedged.iloc[-1]), "jgb10": float(j["j10"].iloc[-1]), "pickup": float(pickup.iloc[-1]),
                             "pickup_pct": _pct(pickup, float(pickup.iloc[-1])), "since": j.index[0].strftime("%Y"),
                             "asof": j.index[-1].strftime("%Y-%m-%d")}
    return out


# ---- 2026-11-29 backlog (11-15 Sunday look: the 10-year rose 17bp in three sessions while chips fell, and the site said each
# piece on its own card).  One line when, over the same 3 trading days, the 10-year rises ≥ K × its usual 3-day move AND
# 費半 falls ≥ K × its usual 3-day move (usual = std of 3-day changes over the prior 252 days).  Replayed 1996→2026-11:
# K = 1.5 fires ~0.9 episodes a year (2σ: ~0.3); the next 20 days of 費半 look like any other month (median +2.0 % vs +1.7 %),
# so it says what is happening now, not what comes next.  The replay is recomputed on every build.
JOINT_K = 1.5
JOINT_DAYS = 3


def joint_shock(dgs10: Optional[pd.Series], sox: Optional[pd.Series], k: float = JOINT_K, n: int = JOINT_DAYS) -> Dict:
    if dgs10 is None or sox is None or not len(dgs10.dropna()) or not len(sox.dropna()):
        return {}
    df = pd.concat([sox.dropna().rename("s"), dgs10.dropna().rename("y")], axis=1, join="inner").dropna()
    df = df[df["s"] > 0]
    if len(df) < 600:
        return {}
    ls = np.log(df["s"])
    dy, rs = df["y"].diff(n), ls.diff(n) * 100
    sy, ss = dy.rolling(252).std().shift(n), rs.rolling(252).std().shift(n)
    hit = ((dy >= k * sy) & (rs <= -k * ss)).fillna(False)
    ep, last = [], None
    for d in df.index[hit.values]:
        if last is None or (d - last).days > 10:
            ep.append(d)
        last = d
    fwd = (ls.shift(-20) - ls) * 100
    fe, base = fwd.reindex(ep).dropna(), fwd.dropna()
    start = df.index[252 + n]
    yrs = max((df.index[-1] - start).days / 365.25, 1)
    recent = [d for d in df.index[-5:] if hit.get(d)]
    d0 = recent[-1] if recent else df.index[-1]
    return {"now": bool(recent), "asof": d0.strftime("%Y-%m-%d"), "dy_bp": float(dy[d0] * 100), "sy_bp": float(sy[d0] * 100),
            "rs": float(rs[d0]), "ss": float(ss[d0]), "k": k, "n_ep": len(ep), "per_yr": len(ep) / yrs, "since": start.strftime("%Y"),
            "fwd_med": float(fe.median()) if len(fe) else None, "base_med": float(base.median()), "n_fwd": len(fe),
            "last_ep": ep[-1].strftime("%Y-%m-%d") if ep else ""}


def build(eng) -> Dict:
    fr, m = getattr(eng, "fred", None), getattr(eng, "market", None)
    if fr is None or m is None:
        return {"available": False}
    get = lambda sid: fr.get(sid)  # noqa: E731
    c = cfg()
    px = {t: m.series(t) for t in ("QQQ", "^SOX", "SPY")}
    out = {"available": True, "decomp": decompose(get), "gap": yield_gap(get, m.series("^GSPC")),
           "beta": tech_beta(px, m.series("^TNX"), int(c["beta_window"])), "watch": watch_lines(m.series, c["watch"]),
           "fiscal": fiscal(get), "auctions": long_auctions(eng), "joint": joint_shock(get("DGS10"), px["^SOX"])}
    stocks = getattr(eng, "stockprices", None)
    if stocks is not None and hasattr(stocks, "series"):
        from .sector_health import AI_LEDGER
        series = {sym: stocks.series(sym) for sym in AI_LEDGER}
        # Ignore stale names and keep the existing benchmark universe unchanged.
        rates = m.series("^TNX")
        last = rates.dropna().index.max()
        names = [(t, t, t) for t, s in series.items() if s is not None and last in s.dropna().index]
        out["ai_beta"] = tech_beta(series, rates, int(c["beta_window"]), names)
    out["beta_window"] = int(c["beta_window"])
    gy = getattr(eng, "global_yields", None)
    jgb = gy.get if gy is not None else (lambda t: pd.Series(dtype=float))  # noqa: E731
    out["global"] = global_long(get, jgb, float(c["global_hot_pct"]), int(c["global_step"]))
    try:
        out["ai"] = ai_borrowing(eng)
    except Exception:  # noqa: BLE001
        out["ai"] = []
    return out
