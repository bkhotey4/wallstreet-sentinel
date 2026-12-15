"""進場時機（開盤區間突破，ORB）與出場計畫（停損、停利、收盤前平倉），四個市場共用。

規則（和 day-trader-skill 的 trader-entry / trader-exit 同一套想法）：
  開盤區間＝開盤後 or_minutes 分鐘（預設 15）的最高與最低。之後第一根「收盤」站上區間高點的 5 分 K 就是觸發，進場價＝那根的收盤。
  （allow_short 打開時，第一根收盤跌破區間低點的也算，方向相反。）超過最後進場時間還沒觸發＝過期。
  停損：or-mid（區間中點，預設）、or-low（區間另一端）或 pct（進場價的固定百分比）。停利：風險的 R 倍（預設 1R）。
  價格都對齊到該市場的跳動單位，而且往「虧損比較大、獲利比較小」的方向取整，算出來的最大虧損不會比實際少。
  台股、日股有漲跌停：停利超過漲停價就壓到漲停價並註明；停損超過跌停價亦同。
  平倉時間預設在收盤競價前（美 15:55、台 13:20、港 15:50、日 15:20）。
這是規則的計算，不是預測，也不是買賣建議。"""
from __future__ import annotations

from datetime import date, datetime
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from . import bars as B
from . import markets as M


def opening_range(mk: str, day: List[Optional[Dict]], or_min: int = 15) -> Optional[Dict]:
    """High / low of the first or_min minutes.  One missing bar is tolerated (12-13 PC run: Yahoo's 5-day 5-minute
    feed for Tokyo stocks drops the 09:00 bar on every day but the oldest), as long as the range's last bar is there."""
    k = max(1, or_min // 5)
    seg = [b for b in day[:k] if b]
    if len(seg) < max(1, k - 1) or day[k - 1] is None:
        return None
    hi, lo = max(b["h"] for b in seg), min(b["l"] for b in seg)
    return {"hi": hi, "lo": lo, "mid": (hi + lo) / 2, "bars": k, "end": M.hm(M.slots(mk)[k - 1] + 5), "partial": len(seg) < k}


def orb_trigger(mk: str, day: List[Optional[Dict]], or_min: int = 15, allow_short: bool = False,
                last_entry: Optional[int] = None, upto: Optional[int] = None) -> Dict:
    """Scan one session's slots for the first close beyond the opening range.  upto = number of completed bars."""
    m = M.get(mk)
    rng = opening_range(mk, day, or_min)
    if not rng:
        return {"status": "waiting", "why": "開盤區間還沒走完"}
    last = M.mins(m.last_entry) if last_entry is None else last_entry
    n = len(day) if upto is None else min(upto, len(day))
    sl = M.slots(mk)                       # the slot clock, not b["m"]: a quiet 5 minutes filled flat (bars.filled) has m = None
    for j in range(rng["bars"], n):
        b = day[j]
        if not b:
            continue
        if sl[j] + 5 > last:
            return {"status": "expired", "why": f"過了最後進場時間 {M.hm(last)} 還沒突破", "range": rng}
        if b["c"] > rng["hi"]:
            return {"status": "triggered", "side": "buy", "slot": j, "time": M.hm(sl[j] + 5), "entry": b["c"], "range": rng}
        if allow_short and b["c"] < rng["lo"]:
            return {"status": "triggered", "side": "sell", "slot": j, "time": M.hm(sl[j] + 5), "entry": b["c"], "range": rng}
    if n >= len(day) or (n and sl[n - 1] + 5 > last):
        return {"status": "expired", "why": "整個時段都沒有突破", "range": rng}
    return {"status": "waiting", "why": f"還沒有收盤站上區間高點 {rng['hi']:g}", "range": rng}


def check(sym: str, mk: Optional[str] = None, or_min: int = 15, allow_short: bool = False, now: Optional[datetime] = None,
          data: Optional[Dict] = None) -> Dict:
    """Today's (or the latest session's) ORB status for one symbol, using only bars that have finished."""
    mk = M.get(mk or M.market_of(sym)).key
    data = data or B.fetch(sym, "5d", "5m")
    ses = B.sessions(mk, data["bars"])
    if not ses:
        return {"sym": sym, "mk": mk, "status": "no-data", "why": "抓不到 5 分 K"}
    tz = ZoneInfo(M.get(mk).tz)
    now = (now or datetime.now(tz)).astimezone(tz)
    day_d = max(ses)
    day = ses[day_d]
    done = len(day)
    if day_d == now.date():
        nm = now.hour * 60 + now.minute
        done = sum(1 for s in M.slots(mk) if s + 5 <= nm)
    r = orb_trigger(mk, day, or_min, allow_short, upto=done)
    prev = None
    prior = [d for d in ses if d < day_d]
    if prior and ses[max(prior)][-1]:
        prev = ses[max(prior)][-1]["c"]
    prev = prev or data.get("prev")
    return {"sym": sym, "mk": mk, "date": day_d.isoformat(), "prev_close": prev, **r}


def make_plan(chk: Dict, stop: str = "or-mid", target_r: float = 1.0, stop_pct: float = 1.0, flat_by: Optional[str] = None,
              strategy: str = "orb") -> Dict:
    if chk.get("status") != "triggered":
        raise ValueError(f"{chk.get('sym')} 還沒觸發進場（{chk.get('status')}：{chk.get('why', '')}），不能做出場計畫")
    mk, side, e = chk["mk"], chk["side"], float(chk["entry"])
    rng = chk["range"]
    long_ = side == "buy"
    if stop == "or-mid":
        raw = rng["mid"]
    elif stop == "or-low":
        raw = rng["lo"] if long_ else rng["hi"]
    elif stop == "pct":
        raw = e * (1 - stop_pct / 100) if long_ else e * (1 + stop_pct / 100)
    else:
        raise ValueError("stop 只能是 or-mid、or-low 或 pct")
    notes: List[str] = []
    st = M.round_tick(mk, raw, "down" if long_ else "up")
    if (long_ and st >= e) or (not long_ and st <= e):
        raise ValueError(f"停損 {st:g} 不在進場價 {e:g} 的{'下方' if long_ else '上方'}，這筆不成立")
    risk = abs(e - st)
    tg = M.round_tick(mk, e + target_r * risk if long_ else e - target_r * risk, "down" if long_ else "up")
    lim = M.limits(mk, chk.get("prev_close"))
    if lim:
        lo, hi = lim
        if long_ and tg > hi:
            tg, _ = hi, notes.append(f"停利超過漲停 {hi:g}，壓到漲停價")
        if not long_ and tg < lo:
            tg, _ = lo, notes.append(f"停利超過跌停 {lo:g}，壓到跌停價")
        if long_ and st < lo:
            st, _ = lo, notes.append(f"停損低於跌停 {lo:g}，改用跌停價（跌停鎖死時可能賣不掉）")
        if not long_ and st > hi:
            st, _ = hi, notes.append(f"停損高於漲停 {hi:g}，改用漲停價（漲停鎖死時可能買不回）")
    m = M.get(mk)
    return {"sym": chk["sym"], "mk": mk, "date": chk["date"], "side": side, "entry": e, "entry_time": chk.get("time"),
            "entry_slot": chk.get("slot"), "stop": st, "target": tg, "risk_per_share": round(abs(e - st), 6),
            "target_r": round(abs(tg - e) / abs(e - st), 3), "stop_rule": stop, "or_hi": rng["hi"], "or_lo": rng["lo"],
            "or_minutes": rng["bars"] * 5, "flat_by": flat_by or m.flat_by.strftime("%H:%M"), "prev_close": chk.get("prev_close"),
            "limits": list(lim) if lim else None, "currency": m.currency, "notes": notes, "strategy": strategy}
