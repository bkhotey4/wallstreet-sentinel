"""墮落天使風險：投資級最底層（BBB）被降成垃圾債時，市場準備好了嗎。

公司債約一半是 BBB，只差一級就變垃圾債（「墮落天使」）。很多基金規定不能抱垃圾債，一被降評就得賣，
所以經濟轉弱時 BBB 利差常常一次跳很多。真正的降評名單要付費資料，這裡用免費的價格訊號：
* Baa 公司債 − 10 年美債（FRED BAA10Y，1986 年起每天）：現在在自己歷史的第幾百分位（只用當時以前的資料算），
  過去同樣低（或高）的月份，之後 6、12 個月利差變多少，以及 12 個月內擴大 ≥ 0.5 個百分點的比例。
* BB − BBB 利差差距（ICE 指數，FRED 只給近 3 年）：從投資級掉到垃圾級要多付多少。差距愈窄，
  代表市場幾乎沒替「被降評」定價，一旦發生衝擊愈大。
* 過去幾次衰退：衰退開始前 6 個月的最低點到衰退期間最高點，Baa 利差擴大了多少。
統計描述，不是買賣建議。
"""
from __future__ import annotations

from datetime import date
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd

FRED_IDS = ("BAA10Y", "BAMLC0A4CBBB", "BAMLH0A1HYBB", "USREC", "DAAA", "DBAA")
BAND = 0.10          # neighbours = past months whose own-history percentile was within ±10 points
WIDEN = 0.5          # "big widening" threshold, percentage points within 12 months


def _s(get: Callable, sid: str) -> Optional[pd.Series]:
    try:
        s = get(sid)
    except Exception:
        s = None
    if s is None or len(s) == 0:
        return None
    s = pd.Series(s).dropna().astype(float)
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def _exp_pct(m: pd.Series, min_n: int = 60) -> pd.Series:
    """Percentile of each month vs all months before it (no look-ahead)."""
    v = m.values
    out = [np.nan if i < min_n else float((v[:i] < v[i]).mean()) for i in range(len(v))]
    return pd.Series(out, index=m.index)


def baa_view(b: pd.Series) -> Optional[Dict]:
    m = b.resample("ME").last().dropna()
    if len(m) < 120:
        return None
    pct = _exp_pct(m)
    f6, f12 = m.shift(-6) - m, m.shift(-12) - m
    peak12 = m[::-1].rolling(12, min_periods=12).max()[::-1].shift(-1) - m      # max over next 12 months
    now_p = float((m.values[:-1] < m.values[-1]).mean())
    d = pd.DataFrame({"p": pct, "f6": f6, "f12": f12, "pk": peak12}).dropna()
    nb = d[(d["p"] - now_p).abs() <= BAND]
    allm = d
    def st(x: pd.DataFrame) -> Dict:
        return {"n": len(x), "f6": float(x["f6"].median()), "f12": float(x["f12"].median()),
                "wide12": float((x["pk"] >= WIDEN).mean()) if len(x) else None,
                "up12": float((x["f12"] > 0).mean()) if len(x) else None}
    return {"now": float(b.iloc[-1]), "date": b.index[-1].date().isoformat(), "pct": now_p,
            "since": m.index[0].year, "min": float(m.min()), "min_date": m.idxmin().strftime("%Y-%m"),
            "near": st(nb) if len(nb) >= 12 else None, "all": st(allm),
            "hist": [(d_.strftime("%Y-%m"), float(v)) for d_, v in m.items()]}


def recessions(b: pd.Series, rec: Optional[pd.Series]) -> List[Dict]:
    if rec is None:
        return []
    r = rec.resample("ME").last().dropna()
    m = b.resample("ME").last().dropna()
    out = []
    starts = r[(r == 1) & (r.shift(1) == 0)].index
    for st in starts:
        if st < m.index[0] + pd.DateOffset(months=6):
            continue
        end = r[(r.index > st) & (r == 0)].index
        end = end[0] if len(end) else r.index[-1]
        pre = m[st - pd.DateOffset(months=6):st]
        dur = m[st:end + pd.DateOffset(months=3)]
        if len(pre) and len(dur):
            out.append({"start": st.strftime("%Y-%m"), "low": float(pre.min()), "peak": float(dur.max()),
                        "peak_date": dur.idxmax().strftime("%Y-%m"), "rise": float(dur.max() - pre.min())})
    return out


def build(get: Callable, today: Optional[date] = None) -> Optional[Dict]:
    b = _s(get, "BAA10Y")
    if b is None:
        return None
    v = baa_view(b)
    if v is None:
        return None
    out: Dict = {"baa": v, "rec": recessions(b, _s(get, "USREC"))}
    bbb, bb = _s(get, "BAMLC0A4CBBB"), _s(get, "BAMLH0A1HYBB")
    if bbb is not None and bb is not None:
        g = (bb - bbb).dropna()
        if len(g) > 60:
            out["gap"] = {"now": float(g.iloc[-1]), "date": g.index[-1].date().isoformat(), "med": float(g.median()),
                          "min": float(g.min()), "max": float(g.max()), "pct": float((g.values[:-1] < g.values[-1]).mean()),
                          "bbb": float(bbb.iloc[-1]), "bb": float(bb.iloc[-1]), "since": g.index[0].date().isoformat(),
                          "bbb_pct": float((bbb.values[:-1] < bbb.values[-1]).mean())}
    aaa, baa = _s(get, "DAAA"), _s(get, "DBAA")
    if aaa is not None and baa is not None:
        q = (baa - aaa).dropna()
        if len(q) > 250:
            out["qual"] = {"now": float(q.iloc[-1]), "date": q.index[-1].date().isoformat(), "since": q.index[0].year,
                           "pct": float((q.values[:-1] < q.values[-1]).mean()), "med": float(q.median())}
    # read: tight + compressed gap = little cushion priced for downgrades
    p, gp = v["pct"], (out.get("gap") or {}).get("pct")
    if p <= 0.2:
        out["state"], out["emoji"] = "Baa 利差在歷史低檔，整體市場沒有在擔心降評", "🟡"
    elif p >= 0.8:
        out["state"], out["emoji"] = "Baa 利差在歷史高檔，市場在擔心降評", "🔴"
    else:
        out["state"], out["emoji"] = "Baa 利差在歷史中間", "🟢"
    out["gap_tight"] = gp is not None and gp <= 0.2
    return out
