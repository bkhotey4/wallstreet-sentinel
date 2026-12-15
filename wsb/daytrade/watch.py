"""盯盤：已進場、還沒平倉的部位，每 20 秒看一次現價；碰到停損、停利，或到了平倉時間，就出場。

模擬模式：照觸發的價格記平倉（停損、停利用計畫價；時間到用現價）。
真單（只有台股、凱基）：送可立即成交的限價賣單（brokers.exit_price），記一筆「待確認」的平倉，成交價請到凱基 App 對，
用 ticket close 更正。每一次出場都會私訊你（Discord，沒設就只印在畫面）。
報價：台股用證交所即時報價（mis.twse.com.tw，約 5 秒更新）；港、日、美用 Yahoo 1 分 K（可能延遲）。報價拿不到時不動作，
平倉時間到了也一樣要有報價才會送，畫面會提醒你自己處理。"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from . import brokers as BR
from . import markets as M
from . import orders as O
from . import store as S

MIS = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"


def open_positions() -> List[Dict]:
    fs = O.fills()
    closed = {f["fp"] for f in fs if f["kind"] == "close"}
    orders = {o["fp"]: o for o in S.read("orders.json", []) or []}
    out = []
    for f in fs:
        if f["kind"] == "open" and f["fp"] not in closed and f["fp"] in orders:
            out.append({"order": orders[f["fp"]], "open": f})
    return out


def decide(o: Dict, last: Optional[float], now: datetime) -> Optional[Dict]:
    """What to do with one open position at this quote and time: None, or {'why', 'price'}."""
    if last is None:
        return None
    long_ = o["side"] == "buy"
    if (long_ and last <= o["stop"]) or (not long_ and last >= o["stop"]):
        return {"why": "stop", "price": o["stop"]}
    if (long_ and last >= o["target"]) or (not long_ and last <= o["target"]):
        return {"why": "target", "price": o["target"]}
    fb = datetime.strptime(o["flat_by"], "%H:%M").time()
    if now.date().isoformat() > o["date"] or (now.date().isoformat() == o["date"] and now.time() >= fb):
        return {"why": "flat", "price": last}
    return None


async def _quote(sym: str, mk: str) -> Optional[float]:
    from ..data import http
    try:
        if mk == "tw":
            ex = "otc" if sym.endswith(".TWO") else "tse"
            js = await http.get(MIS, params={"ex_ch": f"{ex}_{sym.split('.')[0]}.tw", "json": "1"}, timeout=10, retries=1)
            x = (js.get("msgArray") or [{}])[0]
            z = x.get("z")
            if z and z != "-":
                return float(z)
            bid = (x.get("b") or "").split("_")[0]                    # no trade yet this tick: the best bid
            return float(bid) if bid and bid != "-" else None
        js = await http.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1d&interval=1m", timeout=10, retries=1)
        p = (((js.get("chart") or {}).get("result") or [{}])[0].get("meta") or {}).get("regularMarketPrice")
        return float(p) if p else None
    except Exception:  # noqa: BLE001
        return None


def quotes(syms: List[tuple]) -> Dict[str, Optional[float]]:
    import asyncio
    from ..data import http

    async def go():
        return dict(zip([s for s, _ in syms], await asyncio.gather(*(_quote(s, mk) for s, mk in syms))))
    return http.run(go())


def notify(text: str) -> None:
    print(text)
    try:
        import asyncio

        import aiohttp

        from tools import sec_push as SP

        async def go():
            async with aiohttp.ClientSession() as sess:
                ch = await SP.dm_channel(sess)
                if ch:
                    await SP.post(sess, ch, {"title": text.split("\n")[0][:256], "description": text[:4000], "color": 0x6E56CF,
                                             "footer": {"text": "當沖工具包 · 盯盤（私訊）"}})
        asyncio.run(go())
    except Exception:  # noqa: BLE001
        pass


def step(cfg: Optional[Dict] = None, now_fn=None, quote_fn=None) -> List[Dict]:
    cfg = cfg or S.config()
    pos = open_positions()
    if not pos:
        return []
    q = (quote_fn or quotes)([(p["order"]["sym"], p["order"]["mk"]) for p in pos])
    acts = []
    for p in pos:
        o = p["order"]
        now = now_fn(o["mk"]) if now_fn else datetime.now(ZoneInfo(M.get(o["mk"]).tz))
        last = q.get(o["sym"])
        d = decide(o, last, now)
        if not d:
            if last is None and now.time() >= datetime.strptime(o["flat_by"], "%H:%M").time():
                notify(f"⚠️ {o['sym']} 到了平倉時間卻拿不到報價，請自己確認部位")
            continue
        out_side = "sell" if o["side"] == "buy" else "buy"
        live = BR.live_ready(cfg, o["mk"]) is None and not p["open"].get("paper", True)
        rec: Dict = {"sym": o["sym"], "why": d["why"], "last": last}
        if live:
            px = BR.exit_price(o["mk"], out_side, last, o.get("prev_close"))
            try:
                rec["broker"] = BR.send(o, out_side, p["open"]["qty"], px, cfg)
                f = O.record("close", o, px, p["open"]["qty"], now.isoformat(timespec="seconds"), paper=False, cfg=cfg, why=d["why"])
                f["pending_fill"] = True
                rec["fill"] = f
            except BR.BrokerError as e:
                rec["error"] = str(e)
        else:
            rec["fill"] = O.record("close", o, d["price"], p["open"]["qty"], now.isoformat(timespec="seconds"), paper=True, cfg=cfg, why=d["why"])
        zh = {"stop": "停損", "target": "停利", "flat": "收盤前平倉"}[d["why"]]
        if rec.get("error"):
            notify(f"🚨 {o['sym']} {zh}觸發，但送單失敗：{rec['error']}。請立刻自己在券商處理。")
        else:
            f = rec["fill"]
            notify(f"🔔 {o['sym']} {zh}（現價 {last:g}）：{'已送出' if live else '模擬'}平倉 {f['qty']:,} 股 @ {f['price']:g}，"
                   f"損益 {f['pnl']:+,.0f} {o['currency']}（含成本）" + ("；成交價請到凱基 App 確認" if live else ""))
        acts.append(rec)
    return acts


def run(every: int = 20, max_minutes: int = 480) -> None:
    end = time.time() + max_minutes * 60
    print(f"盯盤中（每 {every} 秒）。沒有部位就結束。")
    while time.time() < end:
        if not open_positions():
            print("沒有未平倉部位，結束。")
            return
        step()
        try:
            from . import page as PG
            PG.build()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(every)
