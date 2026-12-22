"""中國信用脈衝：中國新增借款佔 GDP 的比例，比一年前多還是少（2026-12-21，SK 選「19 項分批做」的第 14 項）。

信用脈衝＝（過去 4 季新增的非金融民間部門信貸 ÷ GDP）−（一年前同樣的比例）。華爾街常拿它當中國景氣、
銅價、原物料國貨幣和新興市場的領先指標，因為中國借錢花錢的速度變快，通常幾個季度後才反映在需求上。

資料：BIS 的中國非金融民間部門信貸總額（FRED CRDQCNAPABIS，季資料，人民幣十億）與信貸佔 GDP 比（QCNPAM770A），
GDP 用兩者相除還原（BIS 用的是近 4 季 GDP）。BIS 大約在季末後 5 個月公布，所以每一季的數字只在
「季末 + 160 天」之後才拿來用，不偷看。
檢驗：每季公布那天，看之後 6、12 個月銅價、港股、上證、澳幣／日圓、台股、新興市場、中國出口變多少；
算全部期間與 2009 年以後的相關係數，並把樣本切兩半看方向是否一致。另外比較「脈衝在變大」和「在變小」
兩種狀態之後的中位數表現。關係不穩定就照實說。統計描述，不是買賣建議。
"""
from __future__ import annotations

from datetime import date
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd

FRED_IDS = ("CRDQCNAPABIS", "QCNPAM770A", "XTEXVA01CNM667S", "PCOPPUSDM")
LAG_D = 160
POST = "2009-01-01"
TARGETS = [("PCOPPUSDM", "銅價（國際貨幣基金月均價）", "fred"), ("HG=F", "銅期貨", "px"), ("XTEXVA01CNM667S", "中國出口金額", "fred"),
           ("^HSI", "恆生指數", "px"), ("000001.SS", "上證指數", "px"), ("AUDJPY=X", "澳幣兌日圓", "px"),
           ("EEM", "新興市場 ETF", "px"), ("^TWII", "台股加權", "px")]
HZ = (6, 12)


def _s(fn: Callable, sid: str) -> Optional[pd.Series]:
    try:
        s = fn(sid)
    except Exception:  # noqa: BLE001
        s = None
    if s is None or len(s) == 0:
        return None
    s = pd.Series(s).dropna().astype(float)
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def impulse(credit: pd.Series, ratio: pd.Series) -> pd.Series:
    """Quarterly credit impulse in % of GDP, indexed by quarter start (FRED's convention)."""
    d = pd.concat([credit, ratio], axis=1, keys=["c", "r"]).dropna()
    gdp = d["c"] / (d["r"] / 100.0)
    flow = d["c"] - d["c"].shift(4)
    return ((flow / gdp - flow.shift(4) / gdp.shift(4)) * 100).dropna()


def known_on(imp: pd.Series) -> pd.Series:
    """Same values, indexed by the day each quarter's figure could be known (quarter end + LAG_D)."""
    k = imp.copy()
    k.index = imp.index + pd.DateOffset(months=3) - pd.Timedelta(days=1) + pd.Timedelta(days=LAG_D)
    return k


def samples(k: pd.Series, target: pd.Series, h: int) -> pd.DataFrame:
    """One row per release day: impulse, its change vs two quarters before, and the target's log change over h months."""
    t = target.dropna()
    t = t[t > 0]
    rows = []
    kv = k.values
    for i, (d, x) in enumerate(k.items()):
        if i < 2:
            continue
        a = t[t.index <= d]
        if not len(a) or (d - a.index[-1]).days > 40:
            continue
        end = d + pd.DateOffset(months=h)
        b = t[t.index <= end]
        if not len(b) or b.index[-1] <= d or (end - b.index[-1]).days > 40:
            continue
        rows.append({"d": d, "x": float(x), "dx": float(x - kv[i - 2]), "y": float(np.log(b.iloc[-1] / a.iloc[-1]))})
    return pd.DataFrame(rows).set_index("d") if rows else pd.DataFrame(columns=["x", "dx", "y"])


def _corr(d: pd.DataFrame, col: str) -> Optional[float]:
    if len(d) < 12 or d[col].std() == 0 or d["y"].std() == 0:
        return None
    return float(np.corrcoef(d[col], d["y"])[0, 1])


def link(k: pd.Series, target: pd.Series, h: int, rising_now: bool) -> Optional[Dict]:
    d = samples(k, target, h)
    if len(d) < 24:
        return None
    post = d[d.index >= POST]
    half = len(post) // 2
    c1, c2 = _corr(post.iloc[:half], "dx"), _corr(post.iloc[half:], "dx")
    up, dn = post[post["dx"] > 0], post[post["dx"] <= 0]
    same = up if rising_now else dn
    stable = c1 is not None and c2 is not None and c1 * c2 > 0 and min(abs(c1), abs(c2)) >= 0.1
    return {"n": len(d), "n_post": len(post), "since": d.index[0].year,
            "c_all": _corr(d, "x"), "c_post": _corr(post, "x"), "cd_post": _corr(post, "dx"), "cd_a": c1, "cd_b": c2,
            "stable": bool(stable),
            "up_med": float(up["y"].median()) if len(up) >= 6 else None, "dn_med": float(dn["y"].median()) if len(dn) >= 6 else None,
            "same_med": float(same["y"].median()) if len(same) >= 6 else None,
            "same_win": float((same["y"] > 0).mean()) if len(same) >= 6 else None, "n_same": len(same),
            "all_med": float(post["y"].median()) if len(post) else None, "all_win": float((post["y"] > 0).mean()) if len(post) else None}


def build(get: Callable, px: Callable, today: Optional[date] = None) -> Optional[Dict]:
    c, r = _s(get, "CRDQCNAPABIS"), _s(get, "QCNPAM770A")
    if c is None or r is None or len(c) < 40:
        return None
    imp = impulse(c, r)
    if len(imp) < 30:
        return None
    k = known_on(imp)
    t = pd.Timestamp(today or date.today())
    k = k[k.index <= t]
    if len(k) < 30:
        return None
    now, prev2, prev4 = float(k.iloc[-1]), float(k.iloc[-3]), float(k.iloc[-5])
    q = imp.index[len(k) - 1]
    rising = now > prev2
    rows = []
    for sid, zh, src in TARGETS:
        s = _s(get if src == "fred" else px, sid)
        if s is None or len(s) < 60:
            continue
        for h in HZ:
            lk = link(k, s, h, rising)
            if lk:
                rows.append({"sym": sid, "zh": zh, "h": h, "src": src, **lk})
    pct = float((imp.values[:-1] < imp.values[-1]).mean())
    return {"now": now, "q": f"{q.year} 年第 {(q.month - 1) // 3 + 1} 季", "q_day": q.date().isoformat(), "known": k.index[-1].date().isoformat(),
            "prev2": prev2, "prev4": prev4, "rising": rising, "pct": pct, "since": imp.index[0].year,
            "min": float(imp.min()), "min_q": imp.idxmin().strftime("%Y-%m"), "max": float(imp.max()), "max_q": imp.idxmax().strftime("%Y-%m"),
            "ratio": float(r.iloc[-1]), "rows": rows,
            "hist": [(d.strftime("%Y-%m"), round(float(v), 2)) for d, v in imp.items()]}
