"""領先落後地圖：哪些市場先動，台股、台積電、標普之後跟著動（2026-12-21，SK 選「19 項分批做」的第 3 項）。

做法（全部用日收盤，2005 年起）：
* 領先者在「到今天為止」L 天的漲跌，對上目標在「明天起」F 天的漲跌（1 天／1 週／4 週三組，F＝L）。
  美股收盤在台股收盤之後，所以「美股今天」對「台股明天」不會偷看到答案。
* 只取不重疊的期間（每 F 天取一次），算相關係數與 t 值。
* 穩定才列：2005–2012、2013–2019、2020 至今三段的相關係數同號，而且全期 |t| ≥ 3（一次比 150 組，門檻拉高）。
* 樣本外：用 2018 年以前的資料估「領先者動 1% 目標跟著動多少」，看 2018 年以後、領先者動得比平常大（超過 1 個標準差）時，
  猜目標方向的命中率，跟「一律猜上漲」比。
* 現在：領先者最近 L 天的漲跌，以及歷史上同樣大小的移動之後，目標上漲的比例。
統計描述，不是買賣建議。"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

LEADERS: List[Tuple[str, str]] = [
    ("^SOX", "費城半導體"), ("^NDX", "那斯達克 100"), ("^GSPC", "標普 500"), ("^KS11", "韓國綜合"), ("^N225", "日經 225"),
    ("^HSI", "恆生"), ("000001.SS", "上證"), ("KRW=X", "美元兌韓元"), ("TWD=X", "美元兌台幣"), ("JPY=X", "美元兌日圓"),
    ("DX-Y.NYB", "美元指數"), ("HG=F", "銅"), ("CL=F", "原油"), ("^TNX", "美國 10 年期殖利率"), ("^VIX", "VIX"),
    ("EEM", "新興市場 ETF"), ("BTC-USD", "比特幣"),
]
TARGETS: List[Tuple[str, str]] = [("^TWII", "台股加權指數"), ("2330.TW", "台積電"), ("^GSPC", "標普 500")]
HZ: List[Tuple[int, str]] = [(1, "1 天"), (5, "1 週"), (20, "4 週")]
ERAS = (("2005-01-01", "2012-12-31"), ("2013-01-01", "2019-12-31"), ("2020-01-01", "2100-01-01"))
T_MIN = 3.0
SPLIT = "2018-01-01"
START = "2005-01-01"


def _ret(s: pd.Series, n: int, level: bool = False) -> pd.Series:
    if level:
        return s - s.shift(n)
    s = s.where(s > 0)                                     # oil settled below zero in April 2020
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.log(s / s.shift(n))


def pairs(lead: pd.Series, targ: pd.Series, n: int, level: bool = False) -> pd.DataFrame:
    """(leader move over the n days to t, target move over the n days after t), every n-th day, aligned on target days."""
    t = targ.dropna()
    t = t[t > 0]
    l = lead.dropna().reindex(t.index, method="ffill")    # the leader's last close at or before each target day
    x = _ret(l, n, level)
    y = np.log(t.shift(-n) / t)
    d = pd.DataFrame({"x": x, "y": y}).dropna()
    d = d[d.index >= START]
    return d.iloc[::n]


def corr_t(d: pd.DataFrame) -> Tuple[float, float]:
    if len(d) < 30 or d["x"].std() == 0:
        return 0.0, 0.0
    r = float(np.corrcoef(d["x"], d["y"])[0, 1])
    t = r * np.sqrt((len(d) - 2) / max(1e-12, 1 - r * r))
    return r, float(t)


def oos(d: pd.DataFrame) -> Optional[Dict]:
    tr, te = d[d.index < SPLIT], d[d.index >= SPLIT]
    if len(tr) < 40 or len(te) < 30:
        return None
    beta = float(np.polyfit(tr["x"], tr["y"], 1)[0])
    sd = float(tr["x"].std())
    big = te[te["x"].abs() > sd]
    if len(big) < 15:
        return None
    hit = float((np.sign(beta * big["x"]) == np.sign(big["y"])).mean())
    base = float(max((big["y"] > 0).mean(), (big["y"] < 0).mean()))
    return {"beta": beta, "sd": sd, "n": int(len(big)), "hit": hit, "base": base}


def now_read(lead: pd.Series, d: pd.DataFrame, n: int, level: bool, targ_last: Optional[pd.Timestamp] = None) -> Optional[Dict]:
    """played = the target has already traded since the leader's last close (a US Friday move vs a Taipei Monday close)."""
    l = lead.dropna()
    if len(l) <= n:
        return None
    mv = float(l.iloc[-1] - l.iloc[-1 - n]) if level else float(np.log(l.iloc[-1] / l.iloc[-1 - n]))
    sd = float(d["x"].std())
    z = mv / sd if sd else 0.0
    lo, hi = (z - 0.5) * sd, (z + 0.5) * sd
    sim = d[(d["x"] >= lo) & (d["x"] <= hi)]
    played = bool(targ_last is not None and targ_last.normalize() > l.index[-1].normalize() and n == 1)
    return {"move": mv, "z": z, "day": l.index[-1].strftime("%Y-%m-%d"), "n_sim": int(len(sim)), "played": played,
            "p_up": float((sim["y"] > 0).mean()) if len(sim) >= 15 else None,
            "med": float(sim["y"].median()) if len(sim) >= 15 else None, "base_up": float((d["y"] > 0).mean())}


def build(eng=None, px=None) -> Optional[Dict]:
    if px is None:
        m = getattr(eng, "market", None)
        if m is None:
            return None
        px = m.series
    rows = []
    for tsym, tzh in TARGETS:
        targ = px(tsym)
        if targ is None or len(targ.dropna()) < 2000:
            continue
        for lsym, lzh in LEADERS:
            if lsym == tsym:
                continue
            lead = px(lsym)
            if lead is None or len(lead.dropna()) < 1500:
                continue
            level = lsym in ("^TNX",)
            for n, hz in HZ:
                d = pairs(lead, targ, n, level)
                r, t = corr_t(d)
                if abs(t) < T_MIN:
                    continue
                eras = [corr_t(d[(d.index >= a) & (d.index <= b)])[0] for a, b in ERAS]
                if not all(np.sign(e) == np.sign(r) and e != 0 for e in eras):
                    continue
                o = oos(d)
                rows.append({"lead": lsym, "lead_zh": lzh, "targ": tsym, "targ_zh": tzh, "n": n, "hz": hz, "r": r, "t": t,
                             "eras": eras, "oos": o, "now": now_read(lead, d, n, level, targ.dropna().index[-1]), "level": level, "obs": int(len(d))})
    rows.sort(key=lambda x: -((x["oos"] or {}).get("hit", 0) - (x["oos"] or {}).get("base", 0)))
    if not rows:
        return None
    return {"rows": rows, "n_tests": len(TARGETS) * len(LEADERS) * len(HZ)}
