"""時光機：下單前，把這筆當沖剩下的盤用這檔股票自己近 60 天的 5 分 K 重演 1 萬次，再把同一條規則套在過去每一個交易日。

做法（day-trader-skill 的 trader-timemachine，改成四個市場、含午休與交易成本）：
  1. 取 60 天 5 分 K，只留計畫日以前「完整」的交易日（安靜沒成交的 K 用前一根收盤補平，缺超過 15% 的日子不用）。
  2. 每個時段格子 j，收集每一天那根 K 相對前一根收盤的 (開, 高, 低, 收) 比例。午休後第一根自然包含午休跳空。
  3. 一次重演：從進場價開始，進場後每一格 i 隨機挑 j = i ± window 的格子、再隨機挑一天那格的 K，乘上目前價格。
     每根先檢查停損、再檢查停利（同一根兩個都碰到算停損，保守）。走到平倉時間還沒碰到＝「都沒碰到」，用當時價格算。
  4. R：停利＝目標倍數，停損＝−1，其他＝(平倉價 − 進場) ÷ 風險。另外算「扣成本後」：來回手續費與稅換算成 R 扣掉。
  5. 歷史：同一條開盤區間突破規則（同樣的區間長度、停損規則、R 倍數）在過去每一個完整交易日重跑，數停利、停損、都沒碰到。
固定亂數種子（預設 19），任何人都能重現。限制：只用近 60 天、沒有財報、停牌、漲跌停鎖死、跳空穿價這類事件；是模擬，不是預測。"""
from __future__ import annotations

import random
from datetime import date
from statistics import mean
from typing import Dict, List, Optional

from . import bars as B
from . import markets as M
from . import plan as P


def pool(sessions: Dict[date, List[Dict]]) -> List[List[tuple]]:
    days = list(sessions.values())
    n = len(days[0]) if days else 0
    out: List[List[tuple]] = [[] for _ in range(n)]
    for prev_day, day in zip([None] + days[:-1], days):
        for j in range(n):
            ref = day[j - 1]["c"] if j else (prev_day[-1]["c"] if prev_day else day[0]["o"])
            b = day[j]
            if ref:
                out[j].append((b["o"] / ref, b["h"] / ref, b["l"] / ref, b["c"] / ref))
    return out


def _walk(path_bars, long_: bool, entry: float, stop: float, target: float):
    """(outcome, exit price) over a list of (o, h, l, c) absolute bars."""
    px = entry
    for o, h, lo, c in path_bars:
        if long_:
            if lo <= stop:
                return "stop", min(stop, o)                    # a gap through the stop fills at the open
            if h >= target:
                return "target", max(target, o)
        else:
            if h >= stop:
                return "stop", max(stop, o)
            if lo <= target:
                return "target", min(target, o)
        px = c
    return "neither", px


def simulate(pl: Dict, sessions: Dict[date, List[Dict]], replays: int = 10000, seed: int = 19, window: int = 1,
             cost_r: float = 0.0) -> Dict:
    mk = pl["mk"]
    sl = M.slots(mk)
    start = int(pl.get("entry_slot") if pl.get("entry_slot") is not None else 0) + 1
    end = _end(sl, pl["flat_by"])
    pl_ = pool(sessions)
    if not pl_ or not any(pl_):
        raise ValueError("沒有足夠的完整交易日可以重演")
    rnd = random.Random(seed)
    long_ = pl["side"] == "buy"
    e, st, tg = float(pl["entry"]), float(pl["stop"]), float(pl["target"])
    risk = abs(e - st)
    tr = abs(tg - e) / risk
    outs = {"target": 0, "stop": 0, "neither": 0}
    rs, finals, green = [], [], 0
    n = len(pl_)
    for _ in range(replays):
        px = e
        path = []
        for i in range(start, end):
            j = min(max(i + rnd.randint(-window, window), 0), n - 1)
            cand = pl_[j] or pl_[i]
            o, h, lo, c = rnd.choice(cand)
            path.append((px * o, px * h, px * lo, px * c))
            px = px * c
        out, xp = _walk(path, long_, e, st, tg)
        outs[out] += 1
        r = tr if out == "target" else -1.0 if out == "stop" else ((xp - e) if long_ else (e - xp)) / risk
        rs.append(r)
        finals.append(xp)
        green += out == "target" or (out == "neither" and ((xp > e) if long_ else (xp < e)))
    finals.sort()

    def pct(q):
        return finals[min(int(q * len(finals)), len(finals) - 1)]
    k = replays
    return {"replays": k, "seed": seed, "days": len(sessions), "target": outs["target"] / k, "stop": outs["stop"] / k,
            "neither": outs["neither"] / k, "green": green / k, "avg_r": mean(rs), "avg_r_net": mean(rs) - cost_r,
            "p5": pct(0.05), "p50": pct(0.5), "p95": pct(0.95), "bars": end - start}


def _end(sl: List[int], flat_by: str) -> int:
    h, m = flat_by.split(":")
    fm = int(h) * 60 + int(m)
    return sum(1 for s in sl if s + 5 <= fm)


def history(pl: Dict, sessions: Dict[date, List[Dict]], cost_r: float = 0.0) -> Dict:
    """The plan's own rule re-run on every past full session."""
    mk = pl["mk"]
    sl = M.slots(mk)
    end = _end(sl, pl["flat_by"])
    or_min = int(pl.get("or_minutes") or 15)
    fired, res = 0, {"target": 0, "stop": 0, "neither": 0}
    rs = []
    for d, day in sessions.items():
        t = P.orb_trigger(mk, day, or_min, allow_short=pl["side"] == "sell")
        if t.get("status") != "triggered" or t["side"] != pl["side"]:
            continue
        chk = {"sym": pl["sym"], "mk": mk, "date": d.isoformat(), "prev_close": None, **t}
        try:
            p = P.make_plan(chk, stop=pl.get("stop_rule") or "or-mid", target_r=float(pl.get("target_r") or 1.0),
                            flat_by=pl["flat_by"])
        except ValueError:
            continue
        fired += 1
        path = [(b["o"], b["h"], b["l"], b["c"]) for b in day[t["slot"] + 1:end]]
        out, xp = _walk(path, p["side"] == "buy", p["entry"], p["stop"], p["target"])
        res[out] += 1
        risk = abs(p["entry"] - p["stop"])
        rs.append(p["target_r"] if out == "target" else -1.0 if out == "stop" else
                  ((xp - p["entry"]) if p["side"] == "buy" else (p["entry"] - xp)) / risk)
    return {"days": len(sessions), "fired": fired, **res, "avg_r": mean(rs) if rs else None,
            "avg_r_net": (mean(rs) - cost_r) if rs else None}


def run(pl: Dict, replays: int = 10000, seed: int = 19, data: Optional[Dict] = None, cfg: Optional[Dict] = None) -> Dict:
    data = data or B.fetch(pl["sym"], "60d", "5m")
    ses = B.full_sessions(pl["mk"], data["bars"], before=date.fromisoformat(pl["date"]))
    if len(ses) < 10:
        raise ValueError(f"完整交易日只有 {len(ses)} 天，太少，不重演")
    qty = 1
    try:
        qty = M.lot(pl["mk"], pl["sym"], cfg)
    except ValueError:
        pass
    risk_amt = abs(pl["entry"] - pl["stop"]) * qty
    cost = M.round_trip(pl["mk"], pl["entry"], pl["entry"], qty, cfg, short=pl["side"] == "sell")
    cost_r = cost / risk_amt if risk_amt else 0.0
    return {"plan": pl, "sim": simulate(pl, ses, replays, seed, cost_r=cost_r), "history": history(pl, ses, cost_r),
            "cost_r": cost_r, "cost_qty": qty}


def verdict(r: Dict) -> str:
    s, h = r["sim"], r["history"]
    edge = s["avg_r_net"]
    if edge > 0.1 and (h["avg_r_net"] or 0) > 0.1:
        v = "模擬和歷史扣完成本都還是正的，但樣本只有 60 天"
    elif edge < -0.1 or (h["avg_r_net"] is not None and h["avg_r_net"] < -0.1):
        v = "扣完成本是負的，這條規則在這檔股票最近不划算"
    else:
        v = "接近丟銅板，扣完成本差不多打平"
    return v
