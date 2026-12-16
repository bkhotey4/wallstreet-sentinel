"""掃描：盤中開盤區間突破（orb）與盤前日線型態（daily），四個市場。

名單：本站追蹤池（config.yaml markets）＋全市場名單裡最近 20 天成交金額最大的前 N 檔（網站全市場掃描的本機價格檔，
data_cache/fullmarket_<市場>.pkl），日股沒有追蹤池就只用成交金額排行。也可以用 --symbols 自己給。
orb：每檔抓今天的 5 分 K，開盤區間走完後第一根收盤站上區間高點（或跌破低點，放空要開）就列出，附突破幅度與「同時段量能倍數」
（今天到目前的量 ÷ 過去幾天同一段時間的平均量）。
daily（不連網，用日線檔）：①昨天收盤創 20 日新高、量 ≥ 20 日均量 1.5 倍；②站在 200 日線上、RSI(2) < 10 的超跌。
列出來的是符合規則的股票，不是推薦。"""
from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from . import bars as B
from . import markets as M
from . import plan as P


def universe(mk: str, top: int = 150) -> Dict[str, str]:
    """{sym: name} — the curated list first, then the most-traded names of the whole market."""
    mk = M.get(mk).key
    out: Dict[str, str] = {}
    try:
        from ..data.stocks import universe as U
        for s, v in ((U().get(mk) or {}).get("symbols") or {}).items():
            out[s] = v[0]
    except Exception:  # noqa: BLE001
        pass
    try:
        from ..data import fullmarket as FM
        close, vol = FM.load_prices(mk)
        if not close.empty and top:
            tv = (close.tail(20) * vol.reindex_like(close).tail(20)).median().dropna().sort_values(ascending=False)
            names = {}
            try:
                import json
                from ..config import DATA_DIR
                d = json.loads((DATA_DIR / "fullmarket_lists.json").read_text(encoding="utf-8"))
                names = {r["sym"]: r.get("name") or r["sym"] for r in (d.get("markets") or {}).get(mk) or []}
            except Exception:  # noqa: BLE001
                pass
            for s in list(tv.index[:top]):
                out.setdefault(str(s), names.get(str(s), str(s)))
    except Exception:  # noqa: BLE001
        pass
    return out


def orb(mk: str, syms: Dict[str, str], or_min: int = 15, allow_short: bool = False, now: Optional[datetime] = None,
        data: Optional[Dict[str, Dict]] = None) -> Dict:
    m = M.get(mk)
    tz = ZoneInfo(m.tz)
    now = (now or datetime.now(tz)).astimezone(tz)
    data = data if data is not None else B.fetch_many(list(syms), "5d", "5m")
    hits, n_ok = [], 0
    for s, js in data.items():
        if not js or not js.get("bars"):
            continue
        ses = B.sessions(mk, js["bars"])
        if not ses:
            continue
        n_ok += 1
        d = max(ses)
        day = ses[d]
        done = len(day)
        if d == now.date():
            nm = now.hour * 60 + now.minute
            done = sum(1 for x in M.slots(mk) if x + 5 <= nm)
        t = P.orb_trigger(mk, day, or_min, allow_short, upto=done)
        if t.get("status") != "triggered":
            continue
        rng = t["range"]
        edge = (t["entry"] / rng["hi"] - 1) * 100 if t["side"] == "buy" else (1 - t["entry"] / rng["lo"]) * 100
        upto = t["slot"] + 1
        vol_today = sum(b["v"] for b in day[:upto] if b)
        past = [sum(b["v"] for b in ses[x][:upto] if b) for x in sorted(ses) if x < d]
        rvol = vol_today / (sum(past) / len(past)) if past and sum(past) else None
        prior = [x for x in sorted(ses) if x < d and ses[x][-1]]
        prev_c = ses[prior[-1]][-1]["c"] if prior else js.get("prev")
        gap = round((day[0]["o"] / prev_c - 1) * 100, 2) if prev_c and day[0] else None
        hits.append({"sym": s, "name": syms.get(s, s), "date": d.isoformat(), "side": t["side"], "time": t["time"], "entry": t["entry"],
                     "or_hi": rng["hi"], "or_lo": rng["lo"], "edge_pct": round(edge, 2), "rvol": round(rvol, 2) if rvol else None,
                     "gap_pct": gap})
    hits.sort(key=lambda h: -(h["rvol"] or 0))
    return {"mk": m.key, "at": now.isoformat(timespec="minutes"), "scanned": n_ok, "of": len(syms), "hits": hits}


def rsi2(c) -> Optional[float]:
    d = c.diff().dropna().tail(2)
    if len(d) < 2:
        return None
    up, dn = d.clip(lower=0).mean(), (-d.clip(upper=0)).mean()
    return 100.0 if dn == 0 else 100 - 100 / (1 + up / dn)


def daily(mk: str, syms: Optional[Dict[str, str]] = None) -> Dict:
    from ..data import fullmarket as FM
    mk = M.get(mk).key
    close, vol = FM.load_prices(mk)
    out = {"mk": mk, "breakout": [], "oversold": []}
    if close.empty:
        out["why"] = "本機沒有全市場日線檔（網站建置會產生）"
        return out
    names = syms or universe(mk, top=0)
    cols = [s for s in (syms or close.columns) if s in close.columns]
    for s in cols:
        c = close[s].dropna()
        if len(c) < 30:
            continue
        v = vol[s].reindex(c.index).fillna(0) if s in vol.columns else None
        last = c.iloc[-1]
        if last >= c.tail(20).max() and v is not None and v.iloc[-1] >= 1.5 * v.tail(21).iloc[:-1].mean() > 0:
            out["breakout"].append({"sym": s, "name": names.get(s, s), "close": float(last),
                                    "vol_x": round(float(v.iloc[-1] / v.tail(21).iloc[:-1].mean()), 2)})
        if len(c) >= 200 and last > c.tail(200).mean():
            r = rsi2(c)
            if r is not None and r < 10:
                out["oversold"].append({"sym": s, "name": names.get(s, s), "close": float(last), "rsi2": round(r, 1)})
    out["breakout"].sort(key=lambda x: -x["vol_x"])
    out["oversold"].sort(key=lambda x: x["rsi2"])
    out["date"] = str(close.index[-1].date())
    return out
