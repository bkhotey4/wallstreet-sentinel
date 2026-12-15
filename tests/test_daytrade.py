"""當沖工具包四市場版：交易時段格子、跳動單位、漲跌停、成本、開盤區間突破、出場計畫、時光機、算股數、風控、確認與損益（不連網）。
Run: python -m tests.test_daytrade"""
from __future__ import annotations

import os
import pathlib
import random
import sys
import tempfile
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ["WSB_TRADER_DIR"] = tempfile.mkdtemp(prefix="daytrade_")

from wsb.daytrade import bars as B  # noqa: E402
from wsb.daytrade import markets as M  # noqa: E402
from wsb.daytrade import orders as O  # noqa: E402
from wsb.daytrade import plan as P  # noqa: E402
from wsb.daytrade import store as S  # noqa: E402
from wsb.daytrade import timemachine as TM  # noqa: E402


def synth(mk: str, days: int, start: date, px: float, seed: int = 1, breakout_last: bool = True):
    """Yahoo-like 5-minute bars over `days` trading days (the market's own slots and holidays)."""
    rnd = random.Random(seed)
    tz = ZoneInfo(M.get(mk).tz)
    out, d, n = [], start, 0
    while n < days:
        if M.is_trading_day(mk, d):
            n += 1
            for j, m in enumerate(M.slots(mk)):
                o = px
                c = px * (1 + rnd.gauss(0, 0.002))
                if breakout_last and n == days and j == 4:          # the last day: a clean break above the 15-minute range
                    c = max(b["h"] for b in out[-4:]) * 1.004
                h, lo = max(o, c) * (1 + abs(rnd.gauss(0, 0.001))), min(o, c) * (1 - abs(rnd.gauss(0, 0.001)))
                t = datetime(d.year, d.month, d.day, m // 60, m % 60, tzinfo=tz).timestamp()
                out.append({"t": int(t), "o": o, "h": h, "l": lo, "c": c, "v": 1000.0 + rnd.random() * 100})
                px = c
            # an auction bar after the close and a stray pre-open bar: both must be ignored
            t = datetime(d.year, d.month, d.day, M.get(mk).close.hour, M.get(mk).close.minute, tzinfo=tz).timestamp()
            out.append({"t": int(t), "o": px, "h": px, "l": px, "c": px, "v": 5.0})
        d += timedelta(days=1)
    return {"bars": out, "prev": None}, d - timedelta(days=1)


def test_markets():
    assert {k: len(M.slots(k)) for k in M.MARKETS} == {"us": 78, "tw": 53, "hk": 66, "jp": 65}
    assert M.slot_of("hk", 12 * 60) is None and M.slot_of("hk", 13 * 60) == 30           # lunch is skipped
    assert M.slot_of("jp", 11 * 60 + 25) == 29 and M.slot_of("jp", 12 * 60 + 30) == 30
    assert (M.tick("tw", 9.99), M.tick("tw", 10), M.tick("tw", 600), M.tick("tw", 1200)) == (0.01, 0.05, 1, 5)
    assert (M.tick("hk", 0.25), M.tick("hk", 0.26), M.tick("hk", 388), M.tick("jp", 3000), M.tick("jp", 3001)) == (0.001, 0.005, 0.2, 1, 5)
    assert M.round_tick("tw", 47.33, "up") == 47.35 and M.round_tick("tw", 47.33, "down") == 47.3
    assert M.limits("tw", 1000) == (900, 1100) and M.limits("jp", 2500) == (2000, 3000) and M.limits("hk", 100) is None
    assert M.normalize("700", "hk") == "0700.HK" and M.normalize("2330", "tw") == "2330.TW" and M.normalize("7203", "jp") == "7203.T"
    assert M.market_of("6488.TWO") == "tw" and M.market_of("7203.T") == "jp" and M.market_of("AAPL") == "us"
    # 台股：1 張 1,000 元買賣（價 100）：手續費 142（各邊）、當沖證交稅 150
    assert M.fees("tw", "buy", 100, 1000) == 142 and M.fees("tw", "sell", 100, 1000) == 142 + 150
    assert M.fees("tw", "buy", 10, 10) == 20                                              # 最低 20 元
    assert M.fees("hk", "buy", 100, 1000) >= 100                                          # 印花稅 0.1% 就有 100
    assert M.lot("tw", "2330.TW") == 1000 and M.lot("tw", "2330.TW", {"odd_lot": True}) == 1 and M.lot("jp", "7203.T") == 100
    assert M.lot("hk", "0700.HK", {"lots": {"0700.HK": 100}}) == 100
    try:
        M.lot("hk", "9999.HK", {})
        raise AssertionError("unknown HK lot must fail")
    except ValueError:
        pass
    assert not M.is_trading_day("tw", date(2026, 1, 1)) and M.hk_half_day(date(2026, 12, 24))


def test_sessions_and_orb():
    for mk, px in (("tw", 1000.0), ("hk", 388.0), ("jp", 2500.0), ("us", 200.0)):
        data, last = synth(mk, 12, date(2026, 11, 2), px, seed=7)
        ses = B.sessions(mk, data["bars"])
        assert len(ses) == 12 and all(len(v) == len(M.slots(mk)) and all(v) for v in ses.values()), mk
        assert len(B.full_sessions(mk, data["bars"], before=max(ses))) == 11
        day = ses[max(ses)]
        t = P.orb_trigger(mk, day, 15)
        assert t["status"] == "triggered" and t["slot"] >= 3, (mk, t)
        assert P.orb_trigger(mk, day, 15, upto=2)["status"] == "waiting"
        chk = {"sym": "X", "mk": mk, "date": max(ses).isoformat(), "prev_close": None, **t}
        pl = P.make_plan(chk, "or-mid", 1.0)
        assert pl["stop"] < pl["entry"] < pl["target"] and pl["stop"] == M.round_tick(mk, pl["stop"], "down")
        assert pl["flat_by"] == M.get(mk).flat_by.strftime("%H:%M")


def test_plan_limits():
    chk = {"sym": "2330.TW", "mk": "tw", "date": "2026-12-11", "prev_close": 1000.0, "status": "triggered", "side": "buy",
           "slot": 3, "time": "09:20", "entry": 1095.0, "range": {"hi": 1090.0, "lo": 1050.0, "mid": 1070.0, "bars": 3, "end": "09:15"}}
    pl = P.make_plan(chk, "or-mid", 2.0)
    assert pl["target"] == 1100 and any("漲停" in n for n in pl["notes"])                 # 2R would be 1145: capped at limit up
    assert pl["stop"] == 1070
    try:
        P.make_plan({**chk, "status": "waiting"})
        raise AssertionError("waiting must not plan")
    except ValueError:
        pass


def test_timemachine():
    data, last = synth("jp", 40, date(2026, 10, 1), 2500.0, seed=3)
    ses = B.sessions("jp", data["bars"])
    d = max(ses)
    t = P.orb_trigger("jp", ses[d], 15)
    pl = P.make_plan({"sym": "7203.T", "mk": "jp", "date": d.isoformat(), "prev_close": None, **t}, "or-mid", 1.0)
    r1 = TM.run(pl, 2000, 19, data=data, cfg={})
    r2 = TM.run(pl, 2000, 19, data=data, cfg={})
    s = r1["sim"]
    assert r1["sim"] == r2["sim"]                                                        # same seed, same answer
    assert abs(s["target"] + s["stop"] + s["neither"] - 1) < 1e-9 and s["days"] == 39 and s["p5"] <= s["p50"] <= s["p95"]
    assert s["bars"] == TM._end(M.slots("jp"), pl["flat_by"]) - (pl["entry_slot"] + 1)
    h = r1["history"]
    assert h["fired"] == h["target"] + h["stop"] + h["neither"] and h["days"] == 39
    assert TM.verdict(r1)


def _plan_tw(entry=100.0, stop=98.0, target=102.0, d="2026-12-11"):
    return {"sym": "2303.TW", "mk": "tw", "date": d, "side": "buy", "entry": entry, "stop": stop, "target": target,
            "flat_by": "13:20", "prev_close": 99.0, "notes": []}


def test_size_and_risk():
    cfg = {"markets": {"tw": {"budget": 300000, "max_loss_per_trade": 6000, "max_daily_loss": 9000, "max_trades_per_day": 3,
                              "max_position_pct": 100, "min_reward_risk": 0.5}}}
    o = O.size(_plan_tw(), cfg)
    assert o["qty"] % 1000 == 0 and o["qty"] == 2000                                     # (2 + 0.54) × 2,000 ≈ 5,100 ≤ 6,000
    assert o["max_loss"] <= 6000 and o["rr_net"] < 1                                     # costs eat into a 1R target
    odd = O.size(_plan_tw(), {"markets": {"tw": {**cfg["markets"]["tw"], "odd_lot": True}}})
    assert odd["qty"] > 2000 and odd["qty"] % 1000 != 0
    try:
        O.size(_plan_tw(), {"markets": {"tw": {**cfg["markets"]["tw"], "max_loss_per_trade": 500}}})
        raise AssertionError("not enough for one lot")
    except ValueError:
        pass
    hk = O.size({**_plan_tw(), "sym": "0700.HK", "mk": "hk", "entry": 388.0, "stop": 385.0, "target": 394.0, "flat_by": "15:50"},
                {"markets": {"hk": {"budget": 80000, "max_loss_per_trade": 800, "max_position_pct": 100, "lots": {"0700.HK": 100}}}})
    assert hk["qty"] == 100 and hk["lot"] == 100
    now = datetime(2026, 12, 11, 10, 0, tzinfo=ZoneInfo("Asia/Taipei"))
    r = O.check(o, cfg, now)
    assert r["verdict"] == "PASS", r
    late = O.check(o, cfg, now.replace(hour=13, minute=10))
    assert late["verdict"] == "BLOCK" and any(x["check"] == "進場時間窗" and not x["ok"] for x in late["checks"])
    stale = O.check(o, cfg, now + timedelta(days=3))
    assert stale["verdict"] == "BLOCK"
    hol = O.check({**o, "date": "2026-01-01"}, cfg, datetime(2026, 1, 1, 10, 0, tzinfo=ZoneInfo("Asia/Taipei")))
    assert any(x["check"] == "交易日" and not x["ok"] for x in hol["checks"])
    short = O.check({**o, "side": "sell", "stop": 102.0, "target": 98.0}, cfg, now)
    assert any(x["check"] == "放空開關" and not x["ok"] for x in short["checks"])


def test_approve_and_pnl():
    cfg = {"paper": True, "markets": {"tw": {"budget": 300000, "max_loss_per_trade": 6000, "max_daily_loss": 6000,
                                             "max_trades_per_day": 1, "max_position_pct": 100, "min_reward_risk": 0.5}}}
    S.write("config.json", cfg)
    o = O.size(_plan_tw(), cfg)
    S.write("orders.json", [o])
    now = datetime(2026, 12, 11, 10, 0, tzinfo=ZoneInfo("Asia/Taipei"))
    S.write("risk.json", {o["fp"]: {**O.check(o, cfg, now), "verdict": "BLOCK"}})
    for reply in ("是",):
        try:
            O.approve(o["fp"], reply, cfg, now)
            raise AssertionError("BLOCKed order must not be approved")
        except ValueError:
            pass
    S.write("risk.json", {o["fp"]: O.check(o, cfg, now)})
    try:
        O.approve(o["fp"], "看起來不錯", cfg, now)
        raise AssertionError("a vague reply is not a yes")
    except ValueError:
        pass
    r = O.approve(o["fp"], "是", cfg, now)
    assert r["approval"]["paper"] and r["approval"]["reply"] == "是"
    assert O.realized("tw", "2026-12-11") == {"trades": 1, "pnl": 0}
    f = O.record("close", o, 98.0, o["qty"], now.isoformat(), paper=True, cfg=cfg)
    assert f["pnl"] < -4000 and f["pnl"] >= -o["max_loss"] - 1                           # stop hit: about the planned max loss
    again = O.check({**o, "fp": "other"}, cfg, now)                                      # daily count and loss room are used up
    bad = {x["check"] for x in again["checks"] if not x["ok"]}
    assert {"每日筆數", "每日虧損上限"} <= bad


def test_watch_and_live_gates():
    from wsb.daytrade import brokers as BR
    from wsb.daytrade import watch as W
    assert BR.live_ready({"paper": True}, "tw") and BR.live_ready({"paper": False}, "hk")
    assert BR.live_ready({"paper": False}, "tw") is None
    assert BR.exit_price("tw", "sell", 100.0, 99.0) == 98.5 and BR.exit_price("tw", "sell", 89.2, 99.0) == 89.1   # kept ≥ limit down
    try:
        BR.send({"sym": "2303.TW", "mk": "tw"}, "buy", 500, 100.0, {"paper": False})
        raise AssertionError("odd lots never go out live")
    except BR.BrokerError:
        pass
    tz = ZoneInfo("Asia/Taipei")
    o = {"side": "buy", "stop": 98.0, "target": 102.0, "flat_by": "13:20", "date": "2026-12-11"}
    t0 = datetime(2026, 12, 11, 10, 0, tzinfo=tz)
    assert W.decide(o, 100.0, t0) is None and W.decide(o, None, t0) is None
    assert W.decide(o, 97.9, t0) == {"why": "stop", "price": 98.0} and W.decide(o, 102.5, t0)["why"] == "target"
    assert W.decide(o, 100.5, t0.replace(hour=13, minute=20)) == {"why": "flat", "price": 100.5}
    # one paper position: the watcher books the stop and stops watching it
    cfg = {"paper": True, "markets": {"tw": {"budget": 300000, "max_loss_per_trade": 6000, "max_daily_loss": 60000,
                                             "max_trades_per_day": 9, "max_position_pct": 100, "min_reward_risk": 0.5}}}
    S.write("config.json", cfg)
    for n in ("fills.json", "approvals.json"):
        S.write(n, [])
    od = O.size(_plan_tw(d="2026-12-11"), cfg)
    S.write("orders.json", [od])
    S.write("risk.json", {od["fp"]: O.check(od, cfg, t0)})
    O.approve(od["fp"], "確認", cfg, t0)
    assert len(W.open_positions()) == 1
    acts = W.step(cfg, now_fn=lambda mk: t0, quote_fn=lambda syms: {s: 97.5 for s, _ in syms})
    assert acts and acts[0]["why"] == "stop" and acts[0]["fill"]["price"] == 98.0 and W.open_positions() == []
    # live mode on a market with no broker: the yes is recorded, nothing is routed, no fill is invented
    hk = {**od, "sym": "0700.HK", "mk": "hk", "fp": "hk1"}
    S.write("orders.json", [hk])
    S.write("risk.json", {"hk1": {"verdict": "PASS"}})
    r = O.approve("hk1", "是", {**cfg, "paper": False}, t0)
    assert r["approval"]["routed"] is False and "港股" in r["approval"]["manual"]
    assert not any(f["fp"] == "hk1" for f in O.fills())


def test_page():
    from wsb.daytrade import page as PG
    # after test_watch_and_live_gates: one closed paper trade in tw, one approved-but-manual hk order
    html_ = PG.render(datetime(2026, 12, 11, 14, 0, tzinfo=ZoneInfo("Asia/Taipei")))
    assert "當沖工具包" in html_ and "台股" in html_ and "港股" in html_ and "日股" in html_ and "美股" in html_
    assert "模擬" in html_ and "平倉紀錄" in html_ and "<script" in html_
    st = PG.stats([{"fp": "a", "at": "2026-12-01T10:00", "sym": "X", "pnl": 100.0}, {"fp": "b", "at": "2026-12-02T10:00", "sym": "Y", "pnl": -250.0},
                   {"fp": "c", "at": "2026-12-03T10:00", "sym": "Z", "pnl": 50.0}], {"a": {"max_loss": 100}, "b": {"max_loss": 250}})
    assert st["n"] == 3 and abs(st["win"] - 2 / 3) < 1e-9 and st["total"] == -100 and st["dd"] == -250 and st["avg_r"] == 0.0
    assert "<polyline" in PG.curve_svg(st["curve"], "TWD") and "兩筆以上" in PG.curve_svg(st["curve"][:1], "TWD")
    p = PG.build()
    assert p.endswith("dashboard.html")


def test_tokyo_missing_open_bar():
    """Yahoo's 5-day feed for Tokyo drops the 09:00 bar on all but the oldest day (seen on 7203, 6758, 8306, 9984)."""
    data, last = synth("jp", 12, date(2026, 11, 2), 2500.0, seed=11)
    tz = ZoneInfo("Asia/Tokyo")
    days = sorted({datetime.fromtimestamp(b["t"], tz).date() for b in data["bars"]})
    data["bars"] = [b for b in data["bars"] if not (datetime.fromtimestamp(b["t"], tz).strftime("%H:%M") == "09:00"
                                                     and datetime.fromtimestamp(b["t"], tz).date() != days[0])]
    ses = B.sessions("jp", data["bars"])
    day = ses[max(ses)]
    assert day[0] is None
    rng = P.opening_range("jp", day, 15)
    assert rng and rng["partial"] and rng["bars"] == 3
    assert P.orb_trigger("jp", day, 15)["status"] == "triggered"
    assert len(B.full_sessions("jp", data["bars"])) == 12                       # the time machine keeps these days


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
