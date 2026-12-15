"""績效檢討（私人，2026-12-13）：模擬單和手動記錄的真單，勝率、平均賺賠、依市場／策略／時段／方向／出場原因拆開看，
再寫幾句白話的檢討。只讀 trader/global/ 的私人檔（不進版控、不上公開網站）；結果出現在私人頁（電腦上的 dashboard.html 和
登入保護的 /me/trader）以及每週六早上的私訊。

使用者 12-13 同意的建議：「模擬單（和手動記錄的真單）的勝率與績效檢討，依策略、市場和時段拆開看，並定期檢討」。
R＝這筆損益 ÷ 下單時算好的最大虧損（含成本），所以不同市場、不同幣別可以放在一起比。"""
from __future__ import annotations

from datetime import datetime, timedelta
from statistics import mean
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from . import markets as M
from . import orders as O
from . import store as S

MIN_N = 5               # 一組少於這麼多筆，不下結論
WHY_ZH = {"stop": "停損", "target": "停利", "flat": "收盤前平倉", "manual": "手動平倉", None: "沒記原因"}
STRAT_ZH = {"orb": "開盤區間突破", "daily-breakout": "日線新高帶量", "oversold": "200 日線上超跌"}


def trades(fills: Optional[List[Dict]] = None, orders: Optional[Dict[str, Dict]] = None) -> List[Dict]:
    """One row per closed trade: market, strategy, side, entry time bucket, P&L, R, paper or real, exit reason, hold."""
    fs = O.fills() if fills is None else fills
    od = {o["fp"]: o for o in (S.read("orders.json", []) or [])} if orders is None else orders
    opens = {f["fp"]: f for f in fs if f["kind"] == "open"}
    out = []
    for c in fs:
        if c["kind"] != "close":
            continue
        o, op = od.get(c["fp"]) or {}, opens.get(c["fp"]) or {}
        ml = o.get("max_loss")
        t_in = _local(op.get("at"), c["mk"])
        t_out = _local(c.get("at"), c["mk"])
        out.append({"fp": c["fp"], "sym": c["sym"], "mk": c["mk"], "date": c.get("date"), "side": c.get("side"),
                    "strategy": o.get("strategy") or "orb", "pnl": float(c.get("pnl") or 0), "r": (float(c.get("pnl") or 0) / ml) if ml else None,
                    "paper": bool(c.get("paper", True)), "why": c.get("why"), "bucket": bucket(c["mk"], t_in) if t_in else "不明",
                    "hold": int((t_out - t_in).total_seconds() // 60) if t_in and t_out else None,
                    "planned_r": (o.get("target_gain") / ml) if ml and o.get("target_gain") else None, "max_loss": ml})
    out.sort(key=lambda t: (t["date"] or "", t["fp"]))
    return out


def _local(at: Optional[str], mk: str) -> Optional[datetime]:
    if not at:
        return None
    try:
        d = datetime.fromisoformat(at)
    except ValueError:
        return None
    return d.astimezone(ZoneInfo(M.get(mk).tz)) if d.tzinfo else d


def bucket(mk: str, t: datetime) -> str:
    """Half-hour bucket from the open, local time: 開盤後 0–30 分 …"""
    m = M.get(mk)
    first = M.mins(m.sessions[0][0])
    k = max(0, (t.hour * 60 + t.minute - first) // 30)
    return f"{M.hm(first + 30 * k)}–{M.hm(first + 30 * k + 30)}"


def agg(ts: List[Dict]) -> Dict:
    rs = [t["r"] for t in ts if t["r"] is not None]
    w = [t for t in ts if t["pnl"] > 0]
    lo = [t for t in ts if t["pnl"] <= 0]
    wr = [t["r"] for t in w if t["r"] is not None]
    lr = [t["r"] for t in lo if t["r"] is not None]
    return {"n": len(ts), "win": (len(w) / len(ts)) if ts else None, "avg_r": mean(rs) if rs else None,
            "avg_win_r": mean(wr) if wr else None, "avg_loss_r": mean(lr) if lr else None,
            "payoff": (mean(wr) / abs(mean(lr))) if wr and lr and mean(lr) else None, "total_r": sum(rs) if rs else 0.0}


def group(ts: List[Dict], key: str) -> List[Dict]:
    g: Dict[str, List[Dict]] = {}
    for t in ts:
        g.setdefault(str(t.get(key)), []).append(t)
    return [{"k": k, **agg(v)} for k, v in sorted(g.items())]


def label(key: str, k: str) -> str:
    if key == "mk":
        return M.get(k).zh
    if key == "strategy":
        return STRAT_ZH.get(k, k)
    if key == "side":
        return {"buy": "做多", "sell": "放空"}.get(k, k)
    if key == "paper":
        return "模擬" if k == "True" else "真單"
    if key == "why":
        return WHY_ZH.get(None if k == "None" else k, k)
    return k


def notes(ts: List[Dict]) -> List[str]:
    """Plain-language review points.  Only groups with ≥ MIN_N trades get a verdict."""
    out: List[str] = []
    if not ts:
        return ["還沒有平倉紀錄，先累積幾筆再檢討。"]
    a = agg(ts)
    if a["n"] < MIN_N:
        out.append(f"目前只有 {a['n']} 筆，樣本太少，下面的數字先看就好，不下結論。")
    elif a["avg_r"] is not None:
        out.append(f"整體 {a['n']} 筆，平均每筆 {a['avg_r']:+.2f}R（扣完成本），勝率 {a['win']:.0%}"
                   + ("：規則目前是賺的，照做就好，不要臨場改。" if a["avg_r"] > 0.05 else
                      "：目前是賠的，先找出是哪一組在拖累。" if a["avg_r"] < -0.05 else "：差不多打平，成本吃掉了大部分優勢。"))
    for key, zh in (("mk", "市場"), ("strategy", "策略"), ("bucket", "時段"), ("side", "方向")):
        gs = [x for x in group(ts, key) if x["n"] >= MIN_N and x["avg_r"] is not None]
        if len(gs) < 2:
            continue
        best, worst = max(gs, key=lambda x: x["avg_r"]), min(gs, key=lambda x: x["avg_r"])
        if worst["avg_r"] < -0.2 and best["avg_r"] - worst["avg_r"] > 0.3:
            out.append(f"依{zh}：{label(key, worst['k'])} 平均 {worst['avg_r']:+.2f}R（{worst['n']} 筆）明顯比 {label(key, best['k'])} "
                       f"{best['avg_r']:+.2f}R 差，可以考慮先停掉 {label(key, worst['k'])}。")
    big = [t for t in ts if t["r"] is not None and t["r"] < -1.15]
    if big:
        out.append(f"有 {len(big)} 筆虧損超過原本算好的最大虧損 15% 以上（"
                   + "、".join(f"{t['sym']} {t['date']} {t['r']:+.2f}R" for t in big[:4]) + "），通常是跳空、滑價或沒在停損價出場。")
    early = [t for t in ts if t["why"] in ("manual",) and t["r"] is not None and 0 < t["r"] < 0.5 * (t["planned_r"] or 1)]
    if len(early) >= 2:
        out.append(f"有 {len(early)} 筆在停利前就手動出場、只賺不到一半，賺的單抱不住會讓勝率高但平均 R 變小。")
    real = [t for t in ts if not t["paper"]]
    if real and len(real) >= MIN_N and len(ts) - len(real) >= MIN_N:
        ar, ap = agg(real)["avg_r"], agg([t for t in ts if t["paper"]])["avg_r"]
        if ar is not None and ap is not None and ap - ar > 0.2:
            out.append(f"真單平均 {ar:+.2f}R 比模擬 {ap:+.2f}R 差不少：看看是成交價、滑價還是沒照規則出場。")
    return out


def review(ts: Optional[List[Dict]] = None, since: Optional[str] = None) -> Dict:
    ts = trades() if ts is None else ts
    if since:
        ts = [t for t in ts if (t["date"] or "") >= since]
    return {"all": agg(ts), "by": {k: group(ts, k) for k in ("mk", "strategy", "bucket", "side", "why", "paper")},
            "notes": notes(ts), "n": len(ts), "since": since}


def text(rv: Dict, title: str = "當沖績效檢討") -> str:
    a = rv["all"]
    head = f"{title}（{rv['since']} 起）" if rv.get("since") else title
    if not rv["n"]:
        return f"{head}：沒有平倉紀錄。"
    lines = [f"{head}：{rv['n']} 筆，勝率 {a['win']:.0%}，平均 {a['avg_r']:+.2f}R，累積 {a['total_r']:+.1f}R" if a["avg_r"] is not None
             else f"{head}：{rv['n']} 筆"]
    for key, zh in (("mk", "市場"), ("strategy", "策略"), ("bucket", "時段")):
        parts = [f"{label(key, g['k'])} {g['n']} 筆 {g['avg_r']:+.2f}R" for g in rv["by"][key] if g["avg_r"] is not None]
        if parts:
            lines.append(f"・依{zh}：" + "；".join(parts))
    lines += [f"・{n}" for n in rv["notes"]]
    return "\n".join(lines)


def weekly_due(now: datetime, last: Optional[str]) -> Optional[str]:
    """Saturday from 09:00 Taipei, once per ISO week.  Returns the week key when due."""
    tpe = now.astimezone(ZoneInfo("Asia/Taipei"))
    if tpe.weekday() != 5 or tpe.hour < 9:
        return None
    wk = f"{tpe.isocalendar()[0]}-W{tpe.isocalendar()[1]:02d}"
    return None if last == wk else wk


def weekly(now: Optional[datetime] = None) -> Optional[str]:
    """The Saturday review text (last 7 days + all-time), once a week; None when not due or nothing was traded."""
    now = now or datetime.now(ZoneInfo("Asia/Taipei"))
    st = S.read("review_state.json", {}) or {}
    wk = weekly_due(now, st.get("week"))
    if not wk:
        return None
    ts = trades()
    st["week"] = wk
    S.write("review_state.json", st)
    if not ts:
        return None
    since = (now.astimezone(ZoneInfo("Asia/Taipei")).date() - timedelta(days=7)).isoformat()
    week = review(ts, since)
    return text(week, "本週當沖檢討") + "\n\n" + text(review(ts), "累積")
