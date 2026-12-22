"""錢荒預警：銀行準備金還夠不夠、月底季底資金會不會又緊起來。

和「金融穩定」分頁的 SOFR 卡分工：那張講今天；這裡講接下來。
* 準備金 / GDP：2019 年 9 月回購利率飆到 10% 那週是 6.4%。用近 13 週的變化速度往前推，看還要幾週會碰到
  2019 年水準（速度不是負的就寫「沒有在往下」）。
* 逆回購（RRP）緩衝：貨幣基金放在聯準會的錢。2022 年有 2 兆多美元可以先流出來補市場，現在幾乎用光，
  之後準備金一減就直接反映在利率上。
* 財政部帳戶（TGA）：財政部收稅、發債時錢從銀行流進 TGA，準備金就少一塊。
* 月底、季底、年底效應：2021 年 7 月有 IORB 以來，每個月最後兩個營業日加下個月第一天 SOFR − IORB 的最高值，
  比月底前 10 天的中位數高多少；分成一般月底、季底、年底三種，給下一個月底的預期範圍。
只用 FRED 已經抓的序列（WRESBAL、RRPONTSYD、WTREGEN、GDP、SOFR、IORB）。統計描述，不是買賣建議。
"""
from __future__ import annotations

from datetime import date
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd

FRED_IDS = ("WRESBAL", "RRPONTSYD", "WTREGEN", "GDP", "SOFR", "IORB")


def _s(get: Callable, sid: str) -> Optional[pd.Series]:
    try:
        s = get(sid)
    except Exception:
        s = None
    if s is None or len(s) == 0:
        return None
    s = pd.Series(s).dropna()
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def reserves_gdp(get: Callable) -> Optional[pd.Series]:
    res, gdp = _s(get, "WRESBAL"), _s(get, "GDP")
    if res is None or gdp is None:
        return None
    # GDP is quarterly and published ~1 month after the quarter: use the last value known each week
    g = gdp.copy()
    g.index = g.index + pd.DateOffset(months=4)
    g = g.reindex(g.index.union(res.index)).ffill().reindex(res.index)
    return (res / 1000 / g * 100).dropna()


def _month_end_stats(spread: pd.Series) -> Dict:
    """Peak SOFR−IORB around each month end minus the median of the 10 sessions before."""
    rows: List[Dict] = []
    s = spread.dropna()
    months = sorted(set(s.index.to_period("M")))
    for m in months[:-1]:
        cur = s[s.index.to_period("M") == m]
        nxt = s[s.index.to_period("M") == m + 1]
        if len(cur) < 12 or len(nxt) == 0:
            continue
        win = pd.concat([cur.iloc[-2:], nxt.iloc[:1]])
        base = cur.iloc[-12:-2].median()
        kind = "年底" if m.month == 12 else ("季底" if m.month in (3, 6, 9) else "月底")
        rows.append({"month": str(m), "kind": kind, "peak": float(win.max()), "jump": float(win.max() - base)})
    out: Dict = {"rows": rows[-24:]}
    for k in ("月底", "季底", "年底"):
        j = [r["jump"] for r in rows if r["kind"] == k]
        p = [r["peak"] for r in rows if r["kind"] == k]
        if j:
            out[k] = {"n": len(j), "jump_med": float(np.median(j)), "jump_max": float(max(j)),
                      "peak_med": float(np.median(p)), "peak_max": float(max(p)),
                      "last": next((r for r in reversed(rows) if r["kind"] == k), None)}
    return out


def _next_end(today: date) -> Dict:
    m = today.month
    kind = "年底" if m == 12 else ("季底" if m in (3, 6, 9) else "月底")
    end = (pd.Timestamp(today) + pd.offsets.MonthEnd(0)).date()
    return {"kind": kind, "date": end.isoformat(), "days": (end - today).days}


def build(get: Callable, today: Optional[date] = None) -> Optional[Dict]:
    today = today or date.today()
    r = reserves_gdp(get)
    if r is None or len(r) < 60:
        return None
    lvl19 = float(r["2019-01-01":"2019-12-31"].min()) if len(r["2019-01-01":"2019-12-31"]) else 6.4
    lvl19_date = r["2019-01-01":"2019-12-31"].idxmin().date().isoformat() if len(r["2019-01-01":"2019-12-31"]) else "2019-09"
    now = float(r.iloc[-1])
    wk13 = r.iloc[-14] if len(r) > 14 else r.iloc[0]
    pace = (now - float(wk13)) / 13.0          # percentage points of GDP per week
    weeks = (now - lvl19) / -pace if pace < -1e-4 and now > lvl19 else None
    peak = r["2021-01-01":]
    out: Dict = {"res_gdp": now, "res_date": r.index[-1].date().isoformat(), "lvl19": lvl19, "lvl19_date": lvl19_date,
                 "pace13": pace * 13, "weeks_to19": weeks, "peak": float(peak.max()) if len(peak) else None,
                 "peak_date": peak.idxmax().date().isoformat() if len(peak) else None,
                 "hist": [(d.date().isoformat(), float(v)) for d, v in r["2015-01-01":].resample("W").last().dropna().items()]}
    res = _s(get, "WRESBAL")
    out["res_bn"] = float(res.iloc[-1]) / 1000 if res is not None else None
    rrp = _s(get, "RRPONTSYD")
    if rrp is not None:
        out["rrp"] = float(rrp.iloc[-1])
        out["rrp_date"] = rrp.index[-1].date().isoformat()
        out["rrp_peak"] = float(rrp.max())
        out["rrp_peak_date"] = rrp.idxmax().date().isoformat()
    tga = _s(get, "WTREGEN")
    if tga is not None:
        out["tga"] = float(tga.iloc[-1]) / 1000
        out["tga_chg13"] = (float(tga.iloc[-1]) - float(tga.iloc[-14])) / 1000 if len(tga) > 14 else None
    sofr, iorb = _s(get, "SOFR"), _s(get, "IORB")
    if sofr is not None and iorb is not None:
        sp = ((sofr - iorb.reindex(sofr.index, method="ffill")) * 100).dropna()
        sp = sp[sp.index >= iorb.index[0]]
        if len(sp) > 40:
            out["spread"] = float(sp.iloc[-1])
            out["spread20"] = float(sp.iloc[-20:].mean())
            out["above20"] = int((sp.iloc[-20:] > 0).sum())
            out["me"] = _month_end_stats(sp)
            base = float(sp.iloc[-10:].median())
            st = out["me"].get(_next_end(today)["kind"])
            if st:
                out["expect"] = {"base": base, "lo": base + min(0.0, st["jump_med"]), "mid": base + st["jump_med"],
                                 "hi": base + st["jump_max"], "n": st["n"]}
            out["spread_hist"] = [(d.date().isoformat(), float(v)) for d, v in sp.iloc[-260:].items()]
    out["next"] = _next_end(today)
    # level: 0 green, 1 yellow, 2 red
    lvl, why = 0, []
    if now - lvl19 < 0.5:
        lvl, why = 2, why + [f"準備金只比 2019 年錢荒時高 {now - lvl19:.1f} 個百分點"]
    elif weeks is not None and weeks < 26:
        lvl, why = max(lvl, 1), why + [f"照近 13 週速度約 {weeks:.0f} 週碰到 2019 年水準"]
    if out.get("spread20") is not None:
        if out["spread20"] > 5 or out["above20"] >= 10:
            lvl = 2 if out["spread20"] > 5 else max(lvl, 1)
            why.append(f"近 20 天 SOFR 平均高於 IORB {out['spread20']:+.0f} bp、{out['above20']} 天在上面")
        elif out["above20"] >= 5:
            lvl = max(lvl, 1)
            why.append(f"近 20 天有 {out['above20']} 天 SOFR 高於 IORB")
    if out.get("rrp") is not None and out["rrp"] < 50:
        why.append(f"逆回購緩衝只剩 {out['rrp']:.1f}B 美元（{out.get('rrp_peak_date', '')[:4]} 年高點 {out.get('rrp_peak', 0):,.0f}B），準備金一減就直接反映在利率上")
    out["level"], out["why"] = lvl, why
    return out
