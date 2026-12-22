"""情緒反指標：大家太悲觀或太樂觀之後，標普通常怎麼走（2026-12-21，SK 選「19 項分批做」的第 9 項）。

「抄底四訊號」卡只看恐慌到極點那一邊；這張兩邊都看，而且每個訊號都附歷史：
  恐慌側：AAII 散戶看多減看空 ≤ −20 個百分點、VIX ≥ 30、RSI(14) ≤ 30
  過熱側：AAII 看多 ≥ 50%、VIX ≤ 12、RSI(14) ≥ 75、標普高於 200 日均線 12% 以上
每次訊號只算一段（前 20 個交易日沒亮過才算新的一段），看之後 1／3／6 個月標普漲跌的中位數、上漲比例、
3 個月內先跌 5% 以上的比例，跟「隨便哪一天」比。AAII 是每週資料（週四公布），舊於 14 天就不算「現在亮著」。
NAAIM 經理人曝險要付費訂閱，沒有放。統計描述，不是買賣建議。"""
from __future__ import annotations

import logging
from datetime import date
from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .signals import rsi_series

log = logging.getLogger(__name__)
GAP = 20
STALE_D = 14
HZ = ((21, "1 個月"), (63, "3 個月"), (126, "6 個月"))
# key, side, 中文, series key, test
SIGNALS: List[Tuple[str, str, str, str, Callable[[float], bool]]] = [
    ("aaii_fear", "fear", "AAII 看多減看空 ≤ −20", "aaii_spread", lambda x: x <= -0.20),
    ("vix_fear", "fear", "VIX ≥ 30", "vix", lambda x: x >= 30),
    ("rsi_fear", "fear", "RSI(14) ≤ 30", "rsi", lambda x: x <= 30),
    ("aaii_greed", "greed", "AAII 看多 ≥ 50%", "aaii_bull", lambda x: x >= 0.50),
    ("vix_greed", "greed", "VIX ≤ 12", "vix", lambda x: x <= 12),
    ("rsi_greed", "greed", "RSI(14) ≥ 75", "rsi", lambda x: x >= 75),
    ("ext_greed", "greed", "標普高於 200 日均線 12% 以上", "ext200", lambda x: x >= 0.12),
]


def episodes(mask: pd.Series, gap: int = GAP) -> pd.DatetimeIndex:
    m = mask.fillna(False).astype(bool)
    out, last = [], None
    pos = {d: i for i, d in enumerate(m.index)}
    for d in m.index[m.values]:
        if last is None or pos[d] - pos[last] > gap:
            out.append(d)
        last = d
    return pd.DatetimeIndex(out)


def fwd_stats(spx: pd.Series, days: pd.DatetimeIndex) -> Dict:
    s = spx.dropna()
    pos = s.index.searchsorted(days)
    out = {}
    for n, lab in HZ:
        r = [float(s.iloc[p + n] / s.iloc[p] - 1) for p in pos if p + n < len(s)]
        out[n] = {"n": len(r), "med": float(np.median(r)) if r else None, "up": float(np.mean([x > 0 for x in r])) if r else None}
    dd = []
    for p in pos:
        if p + 63 < len(s):
            w = s.iloc[p:p + 64]
            dd.append(float(w.min() / w.iloc[0] - 1) <= -0.05)
    out["dd5"] = float(np.mean(dd)) if dd else None
    return out


def series(px, extra: Dict) -> Dict[str, pd.Series]:
    spx = px("^GSPC")
    out: Dict[str, pd.Series] = {}
    if spx is not None and len(spx.dropna()):
        s = spx.dropna()
        out["rsi"] = rsi_series(s)
        out["ext200"] = s / s.rolling(200).mean() - 1
    v = px("^VIX")
    if v is not None and len(v.dropna()):
        out["vix"] = v.dropna()
    a = (extra or {}).get("aaii") or {}
    if a:
        idx = pd.to_datetime(list(a))
        vals = np.array(list(a.values()), dtype=float)
        out["aaii_bull"] = pd.Series(vals[:, 0], index=idx).sort_index()
        out["aaii_spread"] = pd.Series(vals[:, 0] - vals[:, 2], index=idx).sort_index()
    return out


def build(eng=None, px=None, extra: Optional[Dict] = None, today: Optional[date] = None) -> Optional[Dict]:
    if px is None:
        m = getattr(eng, "market", None)
        if m is None:
            return None
        px = m.series
    if extra is None:
        from ..data import fc_extra as FX
        extra = FX.load()
    today = today or date.today()
    spx = px("^GSPC")
    if spx is None or len(spx.dropna()) < 2000:
        return None
    spx = spx.dropna()
    S = series(px, extra)
    base = fwd_stats(spx, spx.index[::5])
    rows = []
    for key, side, zh, sk, test in SIGNALS:
        s = S.get(sk)
        if s is None or len(s.dropna()) < 100:
            continue
        s = s.dropna()
        weekly = sk.startswith("aaii")
        if weekly:                                        # a weekly survey: hold its reading until the next one
            s_d = s.reindex(spx.index, method="ffill", limit=7)
        else:
            s_d = s.reindex(spx.index)
        mask = s_d.map(lambda x: bool(test(x)) if pd.notna(x) else False)
        eps = episodes(mask)
        st = fwd_stats(spx, eps)
        last_day = s.index[-1]
        stale = (pd.Timestamp(today) - last_day).days > (STALE_D if weekly else 7)
        now_v = float(s.iloc[-1])
        rows.append({"key": key, "side": side, "zh": zh, "now": now_v, "day": last_day.strftime("%Y-%m-%d"), "stale": stale,
                     "on": (not stale) and bool(test(now_v)), "n_ep": len(eps), "since": s.index[0].strftime("%Y"),
                     "stats": st, "last_ep": eps[-1].strftime("%Y-%m-%d") if len(eps) else None, "kind": sk})
    if not rows:
        return None
    fg = None
    try:
        from . import bottom as BT
        a = BT.load()
        fgs = a.get("fg") or {}
        if fgs:
            d = max(fgs)
            fg = {"day": d, "v": float(fgs[d])}
    except Exception:  # noqa: BLE001
        fg = None
    on = [r for r in rows if r["on"]]
    return {"rows": rows, "base": base, "on_fear": [r for r in on if r["side"] == "fear"], "on_greed": [r for r in on if r["side"] == "greed"],
            "fg": fg, "aaii_day": (extra or {}).get("aaii") and max(extra["aaii"]), "asof": today.isoformat()}
