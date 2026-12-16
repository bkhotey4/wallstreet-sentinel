"""當沖情報（公開網站用，2026-12-13）：雲端建站時算，只用公開市場資料，不碰 trader/ 的任何私人檔案。

使用者 12-13：「有辦法推到網站嗎?」→ 資訊類放公開網站（國會議員交易、開盤區間突破掃描、時光機），個人的單、價位、預算只放
登入保護的私人分頁；接著「你剛的建議都做吧」→ 四個市場的開盤區間突破歷史回測。

三份資料，都存在 data_cache/econ_daytrade*.json（GitHub Actions 的資料快取會還原 econ_*，所以不用改 workflow）：
1. 今日掃描：四個市場成交金額最大的 N 檔，今天（或最近一個交易日）5 分 K 的開盤區間突破。只在該市場開盤中、或收盤後還沒掃過
   最後一盤時重掃。列出來的是符合規則的股票，不是推薦。
2. 時光機：今天觸發的前幾檔，用同一套通用規則（區間中點停損、1R 停利、收盤競價前平倉）在這檔自己近 60 天的 5 分 K 上重演，
   只公開機率與 R，不公開價位（價位屬於個人交易計畫，放私人分頁）。
3. 歷史回測：每個市場固定一批高成交金額的股票，每個完整交易日都套開盤區間突破規則（做多與放空分開、1R 與 2R 兩種停利），
   逐筆記帳。Yahoo 的 5 分 K 只給 60 天，所以第一次回補 60 天，之後每天收盤後加新的一天，樣本會一天天變長（最多留 400 天）。
   成本：每檔一手的來回手續費與稅換算成 R 扣掉（港股一手股數取自港交所名單，查不到用 1,000 股估）。
"""
from __future__ import annotations

import json
import logging
import time as _time
from datetime import date, datetime, timedelta
from statistics import mean
from typing import Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

from . import bars as B
from . import markets as M
from . import plan as P
from . import timemachine as TM

log = logging.getLogger(__name__)

N_SCAN = 80             # 每個市場掃描幾檔（依近 20 日成交金額）
N_BT = 30               # 每個市場回測幾檔
N_TM = 5                # 每個市場今天觸發的前幾檔跑時光機
TM_REPLAYS = 2000
KEEP_DAYS = 400
OR_MIN = 15
TARGETS = (1.0, 2.0)
SIDES = ("buy", "sell")


def _path(name: str):
    from ..config import DATA_DIR
    return DATA_DIR / name


def load(name: str = "econ_daytrade.json") -> Dict:
    try:
        return json.loads(_path(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(st: Dict, name: str = "econ_daytrade.json") -> None:
    p = _path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(p)


def _cfg(mk: str) -> Dict:
    """Default fee settings (never the owner's trader/ config: the cloud build has none, and it is private)."""
    from .store import DEFAULTS
    return dict((DEFAULTS.get("markets") or {}).get(mk) or {})


def _hk_lots() -> Dict[str, int]:
    from .store import hk_lots
    return hk_lots()


# ------------------------------------------------------------------ names
def names(mk: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    try:
        d = json.loads(_path("fullmarket_lists.json").read_text(encoding="utf-8"))
        out = {r["sym"]: r.get("name") or r["sym"] for r in (d.get("markets") or {}).get(mk) or []}
    except Exception:  # noqa: BLE001
        pass
    try:
        from ..data.stocks import universe as U
        for s, v in ((U().get(mk) or {}).get("symbols") or {}).items():
            out[s] = v[0]
    except Exception:  # noqa: BLE001
        pass
    return out


def liquid(mk: str, n: int) -> List[str]:
    """The n most-traded names (median 20-day trade value) from the site's full-market price file; the curated list if missing."""
    try:
        from ..data import fullmarket as FM
        close, vol = FM.load_prices(mk)
        if not close.empty:
            tv = (close.tail(20) * vol.reindex_like(close).tail(20)).median().dropna().sort_values(ascending=False)
            return [str(s) for s in tv.index[:n]]
    except Exception:  # noqa: BLE001
        pass
    try:
        from ..data.stocks import universe as U
        return list(((U().get(mk) or {}).get("symbols") or {}))[:n]
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------ timing
def _close_min(m: M.Market) -> int:
    return m.close.hour * 60 + m.close.minute


def last_session(mk: str, now: datetime) -> Optional[date]:
    """The latest session that has finished (local date), looking back up to 10 days."""
    m = M.get(mk)
    loc = now.astimezone(ZoneInfo(m.tz))
    d = loc.date()
    if loc.hour * 60 + loc.minute < _close_min(m) + 20:
        d -= timedelta(days=1)
    for _ in range(10):
        if M.is_trading_day(mk, d):
            return d
        d -= timedelta(days=1)
    return None


def scan_due(mk: str, prev: Optional[Dict], now: datetime) -> bool:
    m = M.get(mk)
    loc = now.astimezone(ZoneInfo(m.tz))
    nm = loc.hour * 60 + loc.minute
    open_ = M.mins(m.sessions[0][0])
    if M.is_trading_day(mk, loc.date()) and open_ + OR_MIN <= nm <= _close_min(m) + 20:
        return True
    if not prev or not prev.get("date"):
        return True
    ls = last_session(mk, now)
    return bool(ls and prev.get("date") < ls.isoformat()) or not prev.get("final")


# ------------------------------------------------------------------ 1. today's scan + 2. time machine
def scan(mk: str, now: datetime, fetch_many: Callable = B.fetch_many, fetch: Callable = B.fetch) -> Dict:
    from . import scan as SC
    syms = liquid(mk, N_SCAN)
    if not syms:
        return {"mk": mk, "date": None, "final": False, "scanned": 0, "of": 0, "hits": [], "why": "沒有股價清單（全市場名單還沒建好）"}
    nm = names(mk)
    r = SC.orb(mk, {s: nm.get(s, s) for s in syms}, OR_MIN, allow_short=True, now=now.astimezone(ZoneInfo(M.get(mk).tz)),
               data=fetch_many(syms, "5d", "5m"))
    m = M.get(mk)
    loc = now.astimezone(ZoneInfo(m.tz))
    dates = sorted({h["date"] for h in r["hits"]})
    r["date"] = dates[-1] if dates else (last_session(mk, now) or loc.date()).isoformat()
    r["final"] = loc.hour * 60 + loc.minute >= _close_min(m) + 20 or r["date"] < loc.date().isoformat()
    r["hits"] = [h for h in r["hits"] if h["date"] == r["date"]]
    for h in r["hits"][:N_TM]:
        try:
            h["tm"] = tm_public(mk, h, fetch)
        except Exception as e:  # noqa: BLE001
            h["tm"] = {"why": str(e)[:120]}
    return r


def tm_public(mk: str, h: Dict, fetch: Callable = B.fetch) -> Dict:
    """Generic rule (OR-mid stop, 1R target, flat before the auction) replayed on the stock's own last 60 days.
    Only probabilities and R go out; the prices stay private."""
    data = fetch(h["sym"], "60d", "5m")
    ses = B.full_sessions(mk, data["bars"], before=date.fromisoformat(h["date"]))
    if len(ses) < 10:
        raise ValueError(f"完整交易日只有 {len(ses)} 天")
    rng = {"hi": h["or_hi"], "lo": h["or_lo"], "mid": (h["or_hi"] + h["or_lo"]) / 2, "bars": OR_MIN // 5}
    day = B.sessions(mk, data["bars"]).get(date.fromisoformat(h["date"])) or []
    sl = M.slots(mk)
    slot = next((j for j in range(len(day)) if M.hm(sl[j] + 5) == h["time"]), None)
    chk = {"sym": h["sym"], "mk": mk, "date": h["date"], "status": "triggered", "side": h["side"], "entry": h["entry"],
           "time": h["time"], "slot": slot, "range": rng, "prev_close": None}
    pl = P.make_plan(chk)
    qty = _qty(mk, h["sym"])
    risk_amt = abs(pl["entry"] - pl["stop"]) * qty
    cost_r = M.round_trip(mk, pl["entry"], pl["entry"], qty, _cfg(mk), short=pl["side"] == "sell") / risk_amt if risk_amt else 0.0
    s = TM.simulate(pl, ses, TM_REPLAYS, 19, cost_r=cost_r)
    hi = TM.history(pl, ses, cost_r)
    return {"replays": s["replays"], "days": s["days"], "target": round(s["target"], 3), "stop": round(s["stop"], 3),
            "neither": round(s["neither"], 3), "avg_r_net": round(s["avg_r_net"], 3), "cost_r": round(cost_r, 3),
            "hist_fired": hi["fired"], "hist_target": hi["target"], "hist_stop": hi["stop"],
            "hist_avg_r_net": None if hi["avg_r_net"] is None else round(hi["avg_r_net"], 3)}


def _qty(mk: str, sym: str) -> int:
    try:
        return M.lot(mk, sym, _cfg(mk), _hk_lots() if mk == "hk" else None)
    except ValueError:
        return 1000


# ------------------------------------------------------------------ 3. backtest ledger
LEDGER_V = 2            # 12-15：每筆多記條件（量能、區間寬度、跳空、成本）與 6 種出場；舊版帳本重建
RVOL_DAYS = 4           # 量能倍數：和前 4 個交易日同一段時間比（和盤中掃描用的 5 天資料一致）
EXITS = (("m1", "or-mid", 1.0), ("m2", "or-mid", 2.0), ("mc", "or-mid", None),
         ("l1", "or-low", 1.0), ("l2", "or-low", 2.0), ("lc", "or-low", None))
EXIT_ZH = {"m1": "區間中點停損・賺 1R 出場", "m2": "區間中點停損・賺 2R 出場", "mc": "區間中點停損・抱到收盤前",
           "l1": "區間另一端停損・賺 1R 出場", "l2": "區間另一端停損・賺 2R 出場", "lc": "區間另一端停損・抱到收盤前"}


def day_trades(mk: str, sym: str, d: date, day: List[Dict], qty: int, prev_close: Optional[float] = None,
               past: Optional[List[List[Dict]]] = None) -> List[Dict]:
    """Every ORB trigger of one full session, both sides.  Per row: the conditions at the trigger (rv = volume so far vs the
    same minutes of the previous days, w = range width % of price, g = opening gap %, c / cl = round-trip cost in R for the
    two stop rules) and the gross R of each exit in EXITS (m1 … lc).  r1 / r2 / c stay as before (= m1 / m2 / c)."""
    out = []
    m = M.get(mk)
    end = TM._end(M.slots(mk), m.flat_by.strftime("%H:%M"))
    cfg = _cfg(mk)
    for side in SIDES:
        t = P.orb_trigger(mk, day, OR_MIN, allow_short=side == "sell")
        if t.get("status") != "triggered" or t["side"] != side:
            continue
        chk = {"sym": sym, "mk": mk, "date": d.isoformat(), "prev_close": None, **t}
        long_ = side == "buy"
        e, rng = float(t["entry"]), t["range"]
        upto = t["slot"] + 1
        vol = sum(b["v"] for b in day[:upto] if b)
        pv = [sum(b["v"] for b in x[:upto] if b) for x in (past or [])[-RVOL_DAYS:]]
        row = {"s": sym, "d": d.isoformat(), "side": side, "t": t["time"],
               "rv": round(vol / (sum(pv) / len(pv)), 2) if pv and sum(pv) > 0 else None,
               "w": round((rng["hi"] - rng["lo"]) / e * 100, 3),
               "g": round((day[0]["o"] / prev_close - 1) * 100, 2) if prev_close and day[0] else None}
        path = [(b["o"], b["h"], b["l"], b["c"]) for b in day[t["slot"] + 1:end]]
        ok = True
        for key, stop, tr in EXITS:
            try:
                p = P.make_plan(chk, stop, tr or 1.0)
            except ValueError:
                ok = False
                break
            risk = abs(p["entry"] - p["stop"])
            tg = p["target"] if tr else (float("inf") if long_ else -float("inf"))
            out_, xp = TM._walk(path, long_, p["entry"], p["stop"], tg)
            r = p["target_r"] if out_ == "target" else -1.0 if out_ == "stop" else ((xp - p["entry"]) if long_ else (p["entry"] - xp)) / risk
            row[key] = round(r, 3)
            cost = round(M.round_trip(mk, p["entry"], p["entry"], qty, cfg, short=not long_) / (risk * qty), 3)
            row["c" if stop == "or-mid" else "cl"] = cost
        if ok:
            row["r1"], row["r2"] = row["m1"], row["m2"]
            out.append(row)
    # 做多＝當天第一根收盤站上區間高點；放空＝當天第一個突破就是往下（先往上突破的日子不算放空），兩種分開記
    return out


def update_ledger(st: Dict, mk: str, now: datetime, fetch_many: Callable = B.fetch_many, budget_s: float = 60) -> int:
    """Add every finished session not in the ledger yet.  First run per market (or an older ledger version): 60 days; then 5."""
    led = st.setdefault("ledger", {}).setdefault(mk, {"days": {}, "rows": []})
    if led.get("v") != LEDGER_V:                      # the frozen symbol list is kept (no picking after the fact)
        syms = led.get("syms")
        led.clear()
        led.update({"days": {}, "rows": [], "v": LEDGER_V, **({"syms": syms} if syms else {})})
    ls = last_session(mk, now)
    if not ls or (led["days"] and max(led["days"]) >= ls.isoformat()):
        return 0
    t0 = _time.time()
    syms = led.get("syms") or liquid(mk, N_BT)
    if not syms:
        return 0
    led["syms"] = syms
    rng = "5d" if led["days"] else "60d"
    data = fetch_many(syms, rng, "5m")
    if _time.time() - t0 > budget_s:
        log.info("daytrade ledger %s: fetch took %.0f s", mk, _time.time() - t0)
    added = 0
    seen = {(r["s"], r["d"], r["side"]) for r in led["rows"]}
    for s in syms:
        js = data.get(s)
        if not js or not js.get("bars"):
            continue
        q = _qty(mk, s)
        prev_c, past = None, []
        for d, day in B.full_sessions(mk, js["bars"], before=ls + timedelta(days=1)).items():
            ds = d.isoformat()
            try:
                rows = day_trades(mk, s, d, day, q, prev_c, past)
            except Exception as e:  # noqa: BLE001   (one bad day never stops the ledger, and is not counted as done)
                log.warning("daytrade ledger %s %s %s: %s", mk, s, ds, e)
                rows = None
            prev_c, past = day[-1]["c"], (past + [day])[-RVOL_DAYS:]
            if rows is None:
                continue
            led["days"][ds] = led["days"].get(ds, 0) + 1
            for r in rows:
                if (r["s"], r["d"], r["side"]) not in seen:
                    led["rows"].append(r)
                    added += 1
    cut = (ls - timedelta(days=KEEP_DAYS)).isoformat()
    led["rows"] = [r for r in led["rows"] if r["d"] >= cut]
    led["days"] = {k: v for k, v in led["days"].items() if k >= cut}
    led["updated"] = now.isoformat(timespec="minutes")
    return added


# ------------------------------------------------------------------ 4. rule lab: pick on the first 2/3 of the days, check on the rest
FILTERS = {
    "rv": ((None, "不看量能"), (1.5, "量能 ≥ 1.5 倍"), (2.0, "量能 ≥ 2 倍")),
    "cost": ((None, "不看成本"), (0.15, "成本 ≤ 0.15R")),
    "early": ((False, "任何時間突破"), (True, "開盤後 1 小時內突破")),
    "gap": ((False, "不看跳空"), (True, "跳空方向和突破同向")),
}
MIN_IS, MIN_OOS = 30, 15
MIN_OOS_R = 0.10        # 12-15 PC 實測：台股放空一條後段只有 +0.01R 也算「站得住」→ 後段至少要 +0.1R（扣成本）


def _net(r: Dict, ex: str) -> Optional[float]:
    if ex not in r:
        return None
    return r[ex] - (r.get("c" if ex[0] == "m" else "cl") or 0)


def passes(r: Dict, mk: str, rule: Dict) -> bool:
    if rule.get("rv") and (r.get("rv") is None or r["rv"] < rule["rv"]):
        return False
    if rule.get("cost") is not None and (r.get("c" if rule["exit"][0] == "m" else "cl") or 9) > rule["cost"]:
        return False
    if rule.get("early"):
        h, mi = (int(x) for x in r["t"].split(":"))
        if h * 60 + mi > M.mins(M.get(mk).sessions[0][0]) + 60:
            return False
    if rule.get("gap") and (r.get("g") is None or (r["g"] <= 0 if r["side"] == "buy" else r["g"] >= 0)):
        return False
    return True


def rule_name(rule: Dict) -> str:
    parts = [dict(FILTERS["rv"]).get(rule.get("rv")), dict(FILTERS["cost"]).get(rule.get("cost")),
             dict(FILTERS["early"]).get(bool(rule.get("early"))), dict(FILTERS["gap"]).get(bool(rule.get("gap")))]
    conds = [p for p in parts if p and not p.startswith(("不看", "任何"))]
    return ("、".join(conds) or "不加條件") + "；" + EXIT_ZH[rule["exit"]]


def _stats(rs: List[float]) -> Dict:
    if not rs:
        return {"n": 0}
    return {"n": len(rs), "win": round(sum(x > 0 for x in rs) / len(rs), 3), "avg_r": round(mean(rs), 3), "total_r": round(sum(rs), 2)}


def lab(st: Dict, mk: str, side: str = "buy", top: int = 3) -> Dict:
    """Every combination of FILTERS × EXITS: ranked on the first 2/3 of the trading days (in-sample, ≥ MIN_IS trades), then the
    same rule on the last 1/3 (out-of-sample).  Only rows from LEDGER_V 2 (with the conditions) take part."""
    led = (st.get("ledger") or {}).get(mk) or {}
    rows = [r for r in led.get("rows") or [] if r["side"] == side and "m1" in r]
    days = sorted({r["d"] for r in rows})
    if len(days) < 15:
        return {"days": len(days), "why": "回測天數還不夠（至少 15 天）"}
    cut = days[int(len(days) * 2 / 3)]
    ins = [r for r in rows if r["d"] < cut]
    oos = [r for r in rows if r["d"] >= cut]
    import itertools
    res = []
    for rv, cost, early, gap in itertools.product(*(tuple(v for v, _ in FILTERS[k]) for k in ("rv", "cost", "early", "gap"))):
        for ex, _stop, _tr in EXITS:
            rule = {"rv": rv, "cost": cost, "early": early, "gap": gap, "exit": ex}
            a = [_net(r, ex) for r in ins if passes(r, mk, rule)]
            a = [x for x in a if x is not None]
            if len(a) < MIN_IS:
                continue
            b = [x for x in (_net(r, ex) for r in oos if passes(r, mk, rule)) if x is not None]
            res.append({"rule": rule, "name": rule_name(rule), "is": _stats(a), "oos": _stats(b)})
    base_rule = {"rv": None, "cost": None, "early": False, "gap": False, "exit": "m1"}
    base = next((x for x in res if x["rule"] == base_rule), None)
    res.sort(key=lambda x: -x["is"]["avg_r"])
    best = res[:top]
    held = [x for x in best if x["oos"].get("n", 0) >= MIN_OOS and x["oos"]["avg_r"] >= MIN_OOS_R and x["is"]["avg_r"] > 0]
    return {"days": len(days), "split": cut, "is_days": sum(1 for x in days if x < cut), "oos_days": sum(1 for x in days if x >= cut),
            "tested": len(res), "base": base, "best": best, "held": held[0] if held else None}


def _agg(rows: List[Dict], key: str) -> Dict:
    rs = [r[key] - r.get("c", 0) for r in rows if key in r]
    if not rs:
        return {"n": 0}
    wins = [x for x in rs if x > 0]
    loss = [x for x in rs if x <= 0]
    return {"n": len(rs), "win": round(len(wins) / len(rs), 3), "avg_r": round(mean(rs), 3),
            "avg_win": round(mean(wins), 3) if wins else None, "avg_loss": round(mean(loss), 3) if loss else None,
            "total_r": round(sum(rs), 2)}


def bucket(mk: str, t: str) -> str:
    """Trigger time → half-hour bucket label in local time ("09:15–09:45")."""
    h, m_ = (int(x) for x in t.split(":"))
    mi = h * 60 + m_
    first = M.mins(M.get(mk).sessions[0][0]) + OR_MIN
    k = max(0, (mi - first - 1) // 30)
    a = first + 30 * k
    return f"{M.hm(a)}–{M.hm(a + 30)}"


def summary(st: Dict) -> Dict:
    out = {}
    for mk, led in (st.get("ledger") or {}).items():
        rows = led.get("rows") or []
        days = sorted(led.get("days") or {})
        res = {"days": len(days), "from": days[0] if days else None, "to": days[-1] if days else None, "syms": len(led.get("syms") or []),
               "updated": led.get("updated"), "sides": {}}
        for side in SIDES:
            rr = [r for r in rows if r["side"] == side]
            sd = {f"t{int(t)}": _agg(rr, f"r{int(t)}") for t in TARGETS}
            by_t: Dict[str, List[Dict]] = {}
            for r in rr:
                by_t.setdefault(bucket(mk, r["t"]), []).append(r)
            sd["by_time"] = [{"k": k, **_agg(v, "r1")} for k, v in sorted(by_t.items())]
            by_s: Dict[str, List[Dict]] = {}
            for r in rr:
                by_s.setdefault(r["s"], []).append(r)
            ss = [{"sym": k, **_agg(v, "r1")} for k, v in by_s.items()]
            ss = [x for x in ss if x["n"] >= 8]
            ss.sort(key=lambda x: -x["avg_r"])
            sd["best"], sd["worst"] = ss[:5], ss[-5:][::-1]
            sd["cost_r"] = round(mean(r.get("c", 0) for r in rr), 3) if rr else None
            sd["exits"] = [{"k": ex, "name": EXIT_ZH[ex], **_stats([x for x in (_net(r, ex) for r in rr) if x is not None])}
                           for ex, _s, _t in EXITS]
            sd["lab"] = lab(st, mk, side)
            res["sides"][side] = sd
        out[mk] = res
    return out


# ------------------------------------------------------------------ build entry point
def refresh(now: Optional[datetime] = None, fetch_many: Callable = B.fetch_many, fetch: Callable = B.fetch,
            budget_s: float = 150) -> Dict:
    now = now or datetime.now(ZoneInfo("Asia/Taipei"))
    t0 = _time.time()
    st = load()
    st.setdefault("scan", {})
    for mk in M.MARKETS:
        if _time.time() - t0 > budget_s:
            break
        try:
            if scan_due(mk, st["scan"].get(mk), now):
                st["scan"][mk] = scan(mk, now, fetch_many, fetch)
        except Exception as e:  # noqa: BLE001
            log.warning("daytrade scan %s failed: %s", mk, e)
    for mk in M.MARKETS:
        if _time.time() - t0 > budget_s:
            break
        try:
            n = update_ledger(st, mk, now, fetch_many)
            if n:
                log.info("daytrade ledger %s: +%d rows", mk, n)
        except Exception as e:  # noqa: BLE001
            log.warning("daytrade ledger %s failed: %s", mk, e)
    for mk, r in (st.get("scan") or {}).items():
        try:
            tag_hits(st, mk, r)
        except Exception as e:  # noqa: BLE001
            log.warning("daytrade rule tag %s failed: %s", mk, e)
    st["ts"] = now.isoformat(timespec="minutes")
    save(st)
    return st


def hit_row(mk: str, h: Dict) -> Dict:
    """A scan hit in the ledger's shape, so the lab's rule can be checked on it."""
    e, hi, lo = float(h["entry"]), float(h["or_hi"]), float(h["or_lo"])
    q = _qty(mk, h["sym"])
    mid_risk = abs(e - (hi + lo) / 2) or None
    low_risk = abs(e - (lo if h["side"] == "buy" else hi)) or None
    cost = M.round_trip(mk, e, e, q, _cfg(mk), short=h["side"] == "sell") / q
    return {"side": h["side"], "t": h["time"], "rv": h.get("rvol"), "g": h.get("gap_pct"),
            "c": round(cost / mid_risk, 3) if mid_risk else 9, "cl": round(cost / low_risk, 3) if low_risk else 9}


def tag_hits(st: Dict, mk: str, r: Dict) -> None:
    """Mark the hits that meet the rule that held up out-of-sample (if any) for their side."""
    held = {side: (lab(st, mk, side).get("held") or None) for side in SIDES}
    r["rules"] = {side: (x["name"] if x else None) for side, x in held.items()}
    for h in r.get("hits") or []:
        x = held.get(h["side"])
        h["rule_ok"] = bool(x and passes(hit_row(mk, h), mk, x["rule"]))


def public(st: Dict) -> Dict:
    """What the site (daytrade.json) shows: scans with TM odds, backtest summary.  No prices from any personal plan."""
    return {"ts": st.get("ts"), "scan": st.get("scan") or {}, "backtest": summary(st)}


# ------------------------------------------------------------------ congress trades (site state, separate from the push bot's)
async def congress_refresh(budget_s: float = 60) -> Dict:
    """The site keeps its own PTR state (econ_congress.json) and reads every filing of the last 30 days — the Discord push
    (tools/sec_push.py, data_cache/congress_ptr.json) only reads new ones."""
    import asyncio

    import aiohttp

    from ..data import congress_ptr as CG
    p = _path("econ_congress.json")
    async with aiohttp.ClientSession() as sess:
        try:
            await asyncio.wait_for(CG.refresh(sess, path=p, site=True), budget_s)
        except Exception as e:  # noqa: BLE001
            log.warning("congress refresh: %s", e if str(e) else type(e).__name__)
    return CG.load_state(p)


def congress_public(st: Dict, watch: Optional[Dict[str, str]] = None, days: int = 30, today: Optional[date] = None) -> Dict:
    from ..data import congress_ptr as CG
    today = today or datetime.now(ZoneInfo("America/New_York")).date()
    cut = (today - timedelta(days=days)).isoformat()
    watch = watch or {}
    rows, pending = [], 0
    for v in (st.get("filings") or {}).values():
        if (v.get("filed") or "") < cut:
            continue
        if v.get("rows") is None:
            pending += 1
            continue
        for r in v["rows"]:
            if not r.get("ticker"):
                continue
            rows.append({"filed": v.get("filed"), "name": v.get("name"), "district": v.get("district"), "url": v.get("url"),
                         "owner": CG.OWNER_ZH.get(r.get("owner") or "", r.get("owner") or ""), "ticker": r["ticker"],
                         "asset": (r.get("asset") or "")[:80], "type": CG.TXN_ZH.get(r.get("type") or "", r.get("type") or ""),
                         "kind": r.get("kind"), "date": r.get("date"), "amount": r.get("amount"), "low": r.get("low"),
                         "days": r.get("days"), "watch": r["ticker"] in watch})
    rows.sort(key=lambda r: (r["filed"] or "", r["date"] or ""), reverse=True)
    tally: Dict[str, Dict] = {}
    for r in rows:
        t = tally.setdefault(r["ticker"], {"ticker": r["ticker"], "buy": 0, "sell": 0, "who": set()})
        if r["type"] == "買進":
            t["buy"] += 1
        elif "賣出" in r["type"]:
            t["sell"] += 1
        t["who"].add(r["name"])
    top = sorted(tally.values(), key=lambda t: -(t["buy"] + t["sell"]))[:12]
    for t in top:
        t["who"] = len(t["who"])
    return {"days": days, "rows": rows[:300], "n": len(rows), "pending": pending, "top": top, "ts": st.get("ts")}


def write_out(out, st: Dict, cg: Optional[Dict] = None) -> None:
    d = public(st)
    if cg is not None:
        d["congress"] = cg
    (out / "daytrade.json").write_text(json.dumps(d, ensure_ascii=False, default=str), encoding="utf-8")
