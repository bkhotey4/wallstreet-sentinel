"""算股數（budget）、風控（risk）、委託單與確認（ticket）、成交紀錄與當日損益，四個市場共用。

算股數：每筆最大虧損 ÷（每股風險＋每股來回成本），往下取到整手（台股 1 張＝1,000 股，開零股就 1 股；港股每手股數各股不同；
日股 100 股；美股 1 股），再用「預算 × 單筆部位上限」壓住。不到一手就不下。最大虧損含手續費與稅，是停損價成交時的金額；
跳空穿過停損會虧更多。
風控：每一筆 PASS 或 BLOCK，附理由。檢查：有停損、停損方向對、最大虧損（含成本）、今天已實現虧損＋這筆會不會超過每日上限、
今天筆數、扣成本後的報酬風險比、進場時間窗、平倉時間在收盤競價前、部位占預算、整手、漲跌停範圍、假日、港股半日市、放空開關。
委託單：風控 PASS 之後，要你在對話裡親口打「是／確認／yes」才算核准，原話和時間都記下來；模擬模式（預設）核准後記一筆模擬成交。
真單（第三步接券商）一樣要風控 PASS＋你親口確認，少一個都不送。"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from . import markets as M
from . import store as S

YES = {"是", "確認", "確定", "好", "送出", "yes", "y", "ok", "confirm"}


def fingerprint(o: Dict) -> str:
    key = json.dumps({k: o.get(k) for k in ("sym", "mk", "date", "side", "qty", "entry", "stop", "target")}, sort_keys=True)
    return hashlib.sha1(key.encode()).hexdigest()[:12]


# ------------------------------------------------------------------ 算股數
def size(pl: Dict, cfg: Optional[Dict] = None, hk_lots: Optional[Dict[str, int]] = None) -> Dict:
    mk = pl["mk"]
    c = S.mcfg(mk, cfg)
    unit = M.lot(mk, pl["sym"], c, hk_lots)
    e, st, tg = float(pl["entry"]), float(pl["stop"]), float(pl["target"])
    short = pl["side"] == "sell"
    risk_ps = abs(e - st)
    probe = max(unit, math.floor(float(c["max_loss_per_trade"]) / risk_ps / unit) * unit)
    cost_ps = M.round_trip(mk, e, st, probe, c, short) / probe            # per share near the size we will end up with
    q = math.floor(float(c["max_loss_per_trade"]) / (risk_ps + cost_ps) / unit) * unit
    cap = math.floor(float(c["budget"]) * float(c.get("max_position_pct", 100)) / 100 / e / unit) * unit
    notes = []
    if cap < q:
        q, _ = cap, notes.append(f"部位上限（預算 {c['budget']:,} 的 {c.get('max_position_pct', 100)}%）壓住了股數")
    # minimum fees: re-check the real loss at this quantity and step down while it is over the limit
    while q >= unit and risk_ps * q + M.round_trip(mk, e, st, q, c, short) > float(c["max_loss_per_trade"]):
        q -= unit
    if q < unit:
        raise ValueError(f"每筆最大虧損 {c['max_loss_per_trade']:,} {M.get(mk).currency} 不夠買一手（{unit:,} 股；"
                         f"每股風險 {risk_ps:g}＋成本），這筆不做或放寬設定")
    loss = risk_ps * q + M.round_trip(mk, e, st, q, c, short)
    gain = abs(tg - e) * q - M.round_trip(mk, e, tg, q, c, short)
    o = {"sym": pl["sym"], "mk": mk, "date": pl["date"], "side": pl["side"], "qty": int(q), "lot": unit, "entry": e, "stop": st,
         "target": tg, "flat_by": pl["flat_by"], "currency": M.get(mk).currency, "notional": round(e * q, 2),
         "max_loss": round(loss, 2), "target_gain": round(gain, 2), "rr_net": round(gain / loss, 3) if loss else None,
         "costs_at_stop": round(M.round_trip(mk, e, st, q, c, short), 2), "prev_close": pl.get("prev_close"),
         "strategy": pl.get("strategy") or "orb",
         "notes": notes + list(pl.get("notes") or [])}
    o["fp"] = fingerprint(o)
    return o


# ------------------------------------------------------------------ 成交紀錄
def fills() -> List[Dict]:
    return S.read("fills.json", []) or []


def realized(mk: str, day: str) -> Dict:
    """Today's closed trades in one market: count of entries, realized P&L (after costs)."""
    xs = [f for f in fills() if f["mk"] == mk and f["date"] == day]
    return {"trades": sum(1 for f in xs if f["kind"] == "open"), "pnl": round(sum(f.get("pnl") or 0 for f in xs if f["kind"] == "close"), 2)}


# ------------------------------------------------------------------ 風控
def check(o: Dict, cfg: Optional[Dict] = None, now: Optional[datetime] = None) -> Dict:
    mk = o["mk"]
    m = M.get(mk)
    c = S.mcfg(mk, cfg)
    tz = ZoneInfo(m.tz)
    now = (now or datetime.now(tz)).astimezone(tz)
    d = date.fromisoformat(o["date"])
    res: List[Dict] = []

    def add(ok: bool, name: str, why: str):
        res.append({"ok": bool(ok), "check": name, "why": why})
    long_ = o["side"] == "buy"
    add(o.get("stop") is not None, "有停損", "每一筆都要有停損")
    add((o["stop"] < o["entry"] < o["target"]) if long_ else (o["target"] < o["entry"] < o["stop"]), "停損停利方向",
        f"{'買進' if long_ else '放空'}：停損 {o['stop']:g}、進場 {o['entry']:g}、停利 {o['target']:g}")
    add(long_ or c.get("allow_short"), "放空開關", "放空預設關閉" if not long_ else "買進")
    add(o["max_loss"] <= float(c["max_loss_per_trade"]) + 1e-9, "單筆最大虧損",
        f"含成本 {o['max_loss']:,.0f}，上限 {float(c['max_loss_per_trade']):,.0f} {m.currency}")
    rz = realized(mk, o["date"])
    room = float(c["max_daily_loss"]) + min(rz["pnl"], 0)
    add(o["max_loss"] <= room + 1e-9, "每日虧損上限",
        f"今天已實現 {rz['pnl']:+,.0f}，這筆最多再虧 {o['max_loss']:,.0f}，每日上限 {float(c['max_daily_loss']):,.0f}")
    add(rz["trades"] < int(c["max_trades_per_day"]), "每日筆數", f"今天已進場 {rz['trades']} 筆，上限 {c['max_trades_per_day']} 筆")
    add((o.get("rr_net") or 0) >= float(c.get("min_reward_risk", 1.0)) - 1e-9, "扣成本後報酬風險比",
        f"{o.get('rr_net')}，最低 {c.get('min_reward_risk', 1.0)}")
    add(o["qty"] > 0 and o["qty"] % int(o.get("lot") or 1) == 0, "整手", f"{o['qty']:,} 股，每手 {o.get('lot')}")
    pos = o["notional"] / float(c["budget"]) * 100
    add(pos <= float(c.get("max_position_pct", 100)) + 1e-9, "部位占預算", f"{pos:.0f}%，上限 {c.get('max_position_pct', 100)}%")
    fb = M.mins(datetime.strptime(o["flat_by"], "%H:%M").time())
    add(fb <= M.mins(m.sessions[-1][1]), "平倉時間", f"{o['flat_by']}，要在 {m.sessions[-1][1].strftime('%H:%M')} 收盤競價前")
    add(M.is_trading_day(mk, d), "交易日", f"{o['date']} {'是' if M.is_trading_day(mk, d) else '不是'}{m.zh}交易日")
    if mk == "hk":
        add(not M.hk_half_day(d), "港股半日市", "半日市只有上午盤，當沖規則不適用" if M.hk_half_day(d) else "全日市")
    lim = M.limits(mk, o.get("prev_close"))
    if lim:
        add(lim[0] <= o["stop"] <= lim[1] and lim[0] <= o["target"] <= lim[1], "漲跌停範圍", f"今天 {lim[0]:g}–{lim[1]:g}")
    if now.date() == d:
        nm = now.hour * 60 + now.minute
        add(M.mins(m.first_entry) <= nm <= M.mins(m.last_entry), "進場時間窗",
            f"現在 {now:%H:%M}，可進場 {m.first_entry:%H:%M}–{m.last_entry:%H:%M}")
    else:
        add(False, "進場時間窗", f"計畫日 {o['date']} 不是今天（{now:%Y-%m-%d}），舊計畫不送")
    ok = all(r["ok"] for r in res)
    return {"fp": o["fp"], "sym": o["sym"], "mk": mk, "verdict": "PASS" if ok else "BLOCK", "checks": res,
            "at": now.isoformat(timespec="seconds")}


# ------------------------------------------------------------------ 委託單
def ticket_text(o: Dict, r: Optional[Dict] = None) -> str:
    m = M.get(o["mk"])
    side = "買進" if o["side"] == "buy" else "放空"
    lots = f"（{o['qty'] // o['lot']:,} 張）" if o["mk"] == "tw" and o["lot"] == 1000 else ""
    head = f"{m.zh} {o['sym']}：{side} {o['qty']:,} 股{lots}，限價 {o['entry']:g} {o['currency']}"
    body = [f"・停損 {o['stop']:g}、停利 {o['target']:g}，{o['flat_by']} 前沒碰到就平倉",
            f"・停損成交時最多虧 {o['max_loss']:,.0f} {o['currency']}（含手續費與稅 {o['costs_at_stop']:,.0f}）；"
            f"停利時賺 {o['target_gain']:,.0f}；扣成本後報酬風險比 {o['rr_net']}",
            f"・部位金額 {o['notional']:,.0f} {o['currency']}"]
    body += [f"・註：{n}" for n in o.get("notes") or []]
    if r:
        bad = [x for x in r["checks"] if not x["ok"]]
        body.append("・風控：PASS" if r["verdict"] == "PASS" else "・風控：BLOCK（" + "；".join(f"{x['check']}：{x['why']}" for x in bad) + "）")
    return "\n".join([head] + body)


def approve(fp: str, reply: str, cfg: Optional[Dict] = None, now: Optional[datetime] = None) -> Dict:
    """Your own yes for one exact order.  Needs today's risk PASS for the same fingerprint and a reply that is a clear yes."""
    orders = S.read("orders.json", []) or []
    o = next((x for x in orders if x["fp"] == fp), None)
    if not o:
        raise ValueError(f"找不到委託單 {fp}")
    risk = S.read("risk.json", {}) or {}
    r = risk.get(fp)
    if not r or r.get("verdict") != "PASS":
        raise ValueError("這筆沒有通過風控（或還沒跑風控），不能核准")
    if str(reply).strip().lower() not in YES:
        raise ValueError(f"「{reply}」不是明確的同意；要送出請回覆「是」或「確認」")
    c = S.config() if cfg is None else cfg
    ap = S.read("approvals.json", []) or []
    rec = {"fp": fp, "reply": reply, "at": (now or datetime.now(ZoneInfo(M.get(o["mk"]).tz))).isoformat(timespec="seconds"),
           "paper": bool(c.get("paper", True))}
    if not rec["paper"]:
        from . import brokers as BR
        why = BR.live_ready(c, o["mk"])
        if why:
            rec["routed"], rec["manual"] = False, why
        else:
            try:
                rec["broker"] = BR.send(o, o["side"], o["qty"], o["entry"], c)
                rec["routed"] = True
            except BR.BrokerError as e:
                ap.append({**rec, "error": str(e)})
                S.write("approvals.json", ap)
                raise ValueError(f"送單失敗，沒有成交紀錄：{e}")
    ap.append(rec)
    S.write("approvals.json", ap)
    if rec["paper"]:
        record("open", o, o["entry"], o["qty"], rec["at"], paper=True)
    elif rec.get("routed"):
        record("open", o, o["entry"], o["qty"], rec["at"], paper=False)   # the limit price; correct it with ticket fill if it filled elsewhere
    return {"order": o, "approval": rec}


def record(kind: str, o: Dict, price: float, qty: int, at: str, paper: bool, cfg: Optional[Dict] = None, why: Optional[str] = None) -> Dict:
    """kind 'open' or 'close'.  A close books P&L after both sides' fees and taxes; why = stop / target / flat / manual
    (績效檢討依出場原因拆開看，2026-12-13)."""
    fs = [x for x in fills() if not (x["fp"] == o["fp"] and x["kind"] == kind)]     # a later record corrects the earlier one
    f = {"kind": kind, "fp": o["fp"], "sym": o["sym"], "mk": o["mk"], "date": o["date"], "side": o["side"], "price": float(price),
         "qty": int(qty), "at": at, "paper": paper}
    if why:
        f["why"] = why
    if kind == "close":
        opened = next((x for x in reversed(fs) if x["fp"] == o["fp"] and x["kind"] == "open"), None)
        if not opened:
            raise ValueError("這筆還沒有進場紀錄，不能記平倉")
        e = opened["price"]
        gross = (price - e) * qty if o["side"] == "buy" else (e - price) * qty
        f["pnl"] = round(gross - M.round_trip(o["mk"], e, price, qty, S.mcfg(o["mk"], cfg), o["side"] == "sell"), 2)
    fs.append(f)
    S.write("fills.json", fs)
    return f
