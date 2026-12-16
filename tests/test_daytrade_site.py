"""當沖情報上網站（2026-12-13）：公開掃描／時光機／回測帳本、眾議員交易表、卡片用詞、績效檢討、私人頁上傳（不連網）。
Run: python -m tests.test_daytrade_site"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile
from datetime import date, datetime
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ["WSB_TRADER_DIR"] = tempfile.mkdtemp(prefix="daytrade_site_")
os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp(prefix="daytrade_data_"))
os.environ["WSB_OFFLINE"] = "1"
os.environ.pop("TRADER_PUSH_KEY", None)

from tests.test_daytrade import synth  # noqa: E402
from wsb.daytrade import public as PB  # noqa: E402
from wsb.daytrade import store as S  # noqa: E402

BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "何時放棄", "加碼參考區", "進場參考區", "精選池", "未實現", "持倉",
          "data-private")
TPE = ZoneInfo("Asia/Taipei")


def _fake_fetch(mk, days=25, n_syms=3, start=date(2026, 10, 1)):
    data = {}
    for i in range(n_syms):
        js, last = synth(mk, days, start, 100.0 + 10 * i, seed=7 + i)
        data[f"S{i}.TW" if mk == "tw" else f"S{i}"] = js
    return data, last


def test_ledger_and_summary():
    data, last = _fake_fetch("tw")
    st = {"ledger": {"tw": {"days": {}, "rows": [], "syms": list(data)}}}
    now = datetime(last.year, last.month, last.day, 15, 0, tzinfo=TPE)
    n = PB.update_ledger(st, "tw", now, fetch_many=lambda syms, rng, iv: (data if rng == "60d" else {}))
    led = st["ledger"]["tw"]
    assert n > 0 and len(led["days"]) == 25 and max(led["days"]) == last.isoformat()
    r = led["rows"][0]
    assert {"s", "d", "side", "t", "r1", "r2", "c", "cl", "m1", "m2", "mc", "l1", "l2", "lc", "rv", "w", "g"} <= set(r) and r["c"] > 0
    assert r["cl"] <= r["c"] + 1e-9                                                         # a wider stop costs fewer R
    assert any(x["rv"] is not None for x in led["rows"]) and any(x["g"] is not None for x in led["rows"])
    assert led["v"] == PB.LEDGER_V
    assert all(x["r1"] in (1.0,) or x["r1"] <= 1.0 for x in led["rows"])
    # a second run the same evening adds nothing; the next day uses the 5-day feed
    assert PB.update_ledger(st, "tw", now, fetch_many=lambda *a: data) == 0
    sm = PB.summary(st)["tw"]
    assert sm["days"] == 25 and sm["syms"] == 3 and sm["sides"]["buy"]["t1"]["n"] >= 1
    assert sm["sides"]["buy"]["by_time"] and sm["sides"]["buy"]["by_time"][0]["k"].startswith("09:")
    assert PB.bucket("tw", "09:20") == "09:15–09:45" and PB.bucket("hk", "13:05") == "12:45–13:15"


def test_quiet_filled_bar_does_not_break_orb():
    """12-13 PC run: TW / HK sessions with a quiet 5 minutes (filled flat, m = None) crashed orb_trigger (b["m"] + 5)."""
    from wsb.daytrade import bars as B
    from wsb.daytrade import plan as P
    js, last = synth("tw", 3, date(2026, 12, 8), 100.0, seed=5)
    ses = B.sessions("tw", js["bars"])
    day = ses[max(ses)]
    day[6] = None                                                   # a quiet bar after the opening range
    f = B.filled(day)
    assert f[6]["m"] is None
    t = P.orb_trigger("tw", f, 15)
    assert t["status"] in ("triggered", "expired") and (t["status"] != "triggered" or t["time"])
    rows = PB.day_trades("tw", "2330.TW", max(ses), f, 1000)
    assert isinstance(rows, list)
    noise = [None] * len(f)
    noise[:3] = f[:3]                                               # only the range, then nothing: expires cleanly
    assert P.orb_trigger("tw", [x or {"o": 1, "h": 1, "l": 1, "c": 1, "v": 0, "m": None} for x in noise], 15)["status"] == "expired"


def _lab_rows():
    """30 days × 4 trades: high-volume breakouts win 1.5R (gross) in both halves, the rest lose; cost 0.1R."""
    import random
    rnd = random.Random(3)
    rows = []
    for i in range(30):
        d = f"2026-{10 + i // 28:02d}-{1 + i % 28:02d}"
        for k in range(4):
            hi = k < 2
            r = (1.0 if rnd.random() < 0.8 else -1.0) if hi else (-1.0 if rnd.random() < 0.7 else 1.0)
            rows.append({"s": f"S{k}", "d": d, "side": "buy", "t": "09:30" if k % 2 else "11:30", "rv": 2.5 if hi else 0.8,
                         "w": 1.0, "g": 0.5, "c": 0.1, "cl": 0.05, "m1": r, "m2": r, "mc": r * 0.5, "l1": r, "l2": r, "lc": r,
                         "r1": r, "r2": r})
    return rows


def test_rule_lab_picks_in_sample_and_checks_out_of_sample():
    st = {"ledger": {"tw": {"v": PB.LEDGER_V, "days": {}, "rows": _lab_rows(), "syms": ["S0"]}}}
    lb = PB.lab(st, "tw", "buy")
    assert lb["days"] == 30 and lb["is_days"] == 20 and lb["oos_days"] == 10 and lb["tested"] > 20
    assert lb["base"] and lb["base"]["is"]["n"] == 80                                       # 20 in-sample days × 4
    assert lb["held"] and lb["held"]["rule"]["rv"] in (1.5, 2.0) and lb["held"]["oos"]["avg_r"] > 0
    assert "量能" in lb["held"]["name"] and lb["held"]["oos"]["avg_r"] >= PB.MIN_OOS_R
    old_min, PB.MIN_OOS_R = PB.MIN_OOS_R, 5.0                                                # a bar no rule can clear → no ✅
    try:
        assert PB.lab(st, "tw", "buy")["held"] is None
    finally:
        PB.MIN_OOS_R = old_min
    # the scan marks hits that meet the held rule
    r = {"hits": [{"sym": "2330.TW", "side": "buy", "time": "09:35", "entry": 101.0, "or_hi": 100.5, "or_lo": 99.0, "rvol": 3.0, "gap_pct": 0.4},
                  {"sym": "2303.TW", "side": "buy", "time": "09:35", "entry": 50.2, "or_hi": 50.1, "or_lo": 49.5, "rvol": 0.7, "gap_pct": 0.4}]}
    PB.tag_hits(st, "tw", r)
    assert r["rules"]["buy"] and r["hits"][1]["rule_ok"] is False
    assert r["hits"][0]["rule_ok"] == PB.passes(PB.hit_row("tw", r["hits"][0]), "tw", lb["held"]["rule"])
    # too few days: no verdict
    assert "不夠" in PB.lab({"ledger": {"tw": {"rows": _lab_rows()[:40]}}}, "tw")["why"]
    # an old ledger (no conditions) is rebuilt from 60 days
    old = {"ledger": {"tw": {"days": {"2026-12-10": 3}, "rows": [{"s": "x", "d": "2026-12-10", "side": "buy", "t": "09:30", "r1": 1}]}}}
    seen = []
    PB.update_ledger(old, "tw", datetime(2026, 12, 11, 15, 0, tzinfo=TPE), fetch_many=lambda syms, rng, iv: seen.append(rng) or {})
    assert seen == ["60d"] and old["ledger"]["tw"]["v"] == PB.LEDGER_V and not old["ledger"]["tw"]["rows"]


def test_scan_due_and_last_session():
    fri = datetime(2026, 12, 11, 10, 0, tzinfo=TPE)                       # Friday 10:00 Taipei: TW open
    assert PB.scan_due("tw", {"date": "2026-12-11", "final": False}, fri)
    sat = datetime(2026, 12, 12, 10, 0, tzinfo=TPE)
    assert PB.last_session("tw", sat) == date(2026, 12, 11)
    assert not PB.scan_due("tw", {"date": "2026-12-11", "final": True}, sat)           # weekend: nothing new to scan
    assert PB.scan_due("tw", {"date": "2026-12-10", "final": True}, sat)
    assert PB.scan_due("tw", None, sat)


def test_scan_and_time_machine_public():
    js, last = synth("tw", 30, date(2026, 10, 1), 100.0, seed=3)
    now = datetime(last.year, last.month, last.day, 14, 0, tzinfo=TPE)
    old_liquid, PB.liquid = PB.liquid, lambda mk, n: ["2330.TW"]
    try:
        r = PB.scan("tw", now, fetch_many=lambda syms, rng, iv: {"2330.TW": js}, fetch=lambda s, rng, iv: js)
    finally:
        PB.liquid = old_liquid
    assert r["final"] and r["date"] == last.isoformat() and r["hits"]
    h = r["hits"][0]
    assert h["side"] == "buy" and h["tm"].get("replays") == PB.TM_REPLAYS, h.get("tm")
    tm = h["tm"]
    assert abs(tm["target"] + tm["stop"] + tm["neither"] - 1) < 0.01
    assert not {"stop_px", "entry_px", "qty", "budget"} & set(tm)                           # odds and R only


def test_congress_public_and_site_mode():
    from wsb.data import congress_ptr as CG
    st = {}
    idx = [{"doc": "1", "name": "A B", "district": "CA12", "filed": "2026-12-10", "url": "u1"},
           {"doc": "2", "name": "C D", "district": "TX02", "filed": "2026-11-01", "url": "u2"}]
    todo = CG.merge(st, idx, date(2026, 12, 13), site=True)
    assert [v["doc"] for v in todo] == ["1"] and not st["filings"]["1"]["base"]          # site: nothing is base, last 30 days
    st2 = {}
    assert CG.merge(st2, idx, date(2026, 12, 13)) == [] and st2["filings"]["1"]["base"]   # push bot: first run = base
    st["filings"]["1"]["rows"] = [{"owner": "SP", "asset": "Apple Inc.", "ticker": "AAPL", "kind": "ST", "type": "P", "date": "2026-11-20",
                                   "amount": "$1,001 - $15,000", "low": 1001, "days": 20},
                                  {"owner": "", "asset": "Muni bond", "ticker": None, "kind": "GS", "type": "S", "date": "2026-11-20"}]
    cg = PB.congress_public(st, {"AAPL": "蘋果"}, today=date(2026, 12, 13))
    assert cg["n"] == 1 and cg["rows"][0]["ticker"] == "AAPL" and cg["rows"][0]["watch"] and cg["rows"][0]["owner"] == "配偶"
    assert cg["top"][0] == {"ticker": "AAPL", "buy": 1, "sell": 0, "who": 1}


def test_cards_render_without_banned_words():
    from tools import site_daytrade as SDT
    data, last = _fake_fetch("tw")
    st = {"ts": "2026-12-11T15:00", "ledger": {"tw": {"days": {}, "rows": [], "syms": list(data)}},
          "scan": {"tw": {"mk": "tw", "date": "2026-12-11", "final": True, "scanned": 80, "of": 80,
                          "hits": [{"sym": "2330.TW", "name": "台積電", "date": "2026-12-11", "side": "buy", "time": "09:35", "entry": 1010.0,
                                    "or_hi": 1005.0, "or_lo": 995.0, "edge_pct": 0.5, "rvol": 1.8,
                                    "tm": {"replays": 2000, "days": 59, "target": 0.41, "stop": 0.45, "neither": 0.14, "avg_r_net": -0.12,
                                           "cost_r": 0.3, "hist_fired": 20, "hist_target": 8, "hist_stop": 10, "hist_avg_r_net": -0.2}},
                                   {"sym": "2303.TW", "name": "聯電", "date": "2026-12-11", "side": "sell", "time": "09:40", "entry": 49.0,
                                    "or_hi": 50.0, "or_lo": 49.2, "edge_pct": 0.4, "rvol": None, "tm": {"why": "完整交易日只有 3 天"}}]}}}
    PB.update_ledger(st, "tw", datetime(last.year, last.month, last.day, 15, 0, tzinfo=TPE), fetch_many=lambda *a: data)
    PB.save(st)
    from wsb.data import congress_ptr as CG
    CG.save_state({"ts": 1.0, "filings": {"1": {"doc": "1", "name": "A B", "district": "CA12", "filed": datetime.now(ZoneInfo("America/New_York")).date().isoformat(),
                                                "url": "https://disclosures-clerk.house.gov/x.pdf", "base": False, "tries": 1,
                                                "rows": [{"owner": "", "asset": "NVIDIA", "ticker": "NVDA", "kind": "ST", "type": "S", "date": "2026-12-01",
                                                          "amount": "$15,001 - $50,000", "low": 15001, "days": 50}]}}}, PB._path("econ_congress.json"))
    html_ = SDT.sec_dt_orb() + SDT.sec_dt_backtest() + SDT.sec_dt_congress() + SDT.sec_dt_private()
    assert "台積電" in html_ and "向上突破" in html_ and "41%" in html_ and "歷史回測" in html_ and "NVDA" in html_ and "賣掉" in html_
    assert "/me/trader" in html_ and "日股" in html_ and "-0.40%" in html_                    # a break down shows a minus sign
    assert "規則實驗室" in html_ and "出場方式比較" in html_
    assert "1797" not in SDT.sec_dt_congress() and "（台北）" in SDT.sec_dt_congress()
    for w in BANNED:
        assert w not in html_, w
    # the public file never carries anything from trader/
    S.write("orders.json", [{"fp": "secret-order", "sym": "2330.TW"}])
    out = pathlib.Path(tempfile.mkdtemp())
    PB.write_out(out, PB.load(), SDT._congress())
    j = (out / "daytrade.json").read_text(encoding="utf-8")
    assert "secret-order" not in j and "budget" not in j and "NVDA" in j
    S.write("orders.json", [])


def test_review():
    from wsb.daytrade import review as RV
    tz = "+08:00"
    orders, fills = {}, []
    for i, (mk, pnl, why, hh, strat) in enumerate([("tw", 900, "target", "09:05", "orb"), ("tw", -1000, "stop", "09:25", "orb"),
                                                   ("tw", -1000, "stop", "11:00", "orb"), ("tw", -1000, "stop", "11:05", "orb"),
                                                   ("tw", -1000, "stop", "11:10", "orb"), ("tw", -1300, "stop", "11:20", "orb"),
                                                   ("tw", 950, "target", "09:10", "orb"), ("tw", 900, "target", "09:15", "orb"),
                                                   ("tw", 880, "target", "09:20", "orb"), ("tw", 300, "manual", "11:25", "daily-breakout")]):
        fp = f"f{i}"
        orders[fp] = {"fp": fp, "max_loss": 1000.0, "target_gain": 900.0, "strategy": strat}
        d = f"2026-12-{1 + i:02d}"
        fills.append({"kind": "open", "fp": fp, "sym": "2330.TW", "mk": mk, "date": d, "side": "buy", "price": 100, "qty": 1000,
                      "at": f"{d}T{hh}:00{tz}", "paper": True})
        fills.append({"kind": "close", "fp": fp, "sym": "2330.TW", "mk": mk, "date": d, "side": "buy", "price": 101, "qty": 1000,
                      "at": f"{d}T13:00:00{tz}", "paper": True, "pnl": pnl, "why": why})
    ts = RV.trades(fills, orders)
    assert len(ts) == 10 and ts[0]["bucket"] == "09:00–09:30" and ts[0]["r"] == 0.9 and ts[0]["hold"] == 235
    rv = RV.review(ts)
    assert rv["all"]["n"] == 10 and abs(rv["all"]["win"] - 0.5) < 1e-9
    by_b = {g["k"]: g for g in rv["by"]["bucket"]}
    assert by_b["11:00–11:30"]["n"] == 5 and abs(by_b["11:00–11:30"]["avg_r"] - (-0.8)) < 1e-9
    txt = RV.text(rv)
    assert "依時段" in txt and "超過原本算好的最大虧損" in txt                              # the −1.3R trade
    assert any("時段" in n and "停掉" in n for n in rv["notes"]), rv["notes"]
    assert RV.weekly_due(datetime(2026, 12, 12, 9, 5, tzinfo=TPE), None) == "2026-W50"
    assert RV.weekly_due(datetime(2026, 12, 12, 9, 5, tzinfo=TPE), "2026-W50") is None
    assert RV.weekly_due(datetime(2026, 12, 11, 9, 5, tzinfo=TPE), None) is None
    assert RV.review([])["notes"] == ["還沒有平倉紀錄，先累積幾筆再檢討。"]


def test_private_page_and_push():
    from wsb.daytrade import cloud as CL
    from wsb.daytrade import page as PG
    html_ = PG.render(datetime(2026, 12, 11, 14, 0, tzinfo=TPE), web=True)
    assert "登入保護" in html_ and "績效檢討" in html_ and html_.lower().startswith("<!doctype html>")
    sent = []

    def send(url, body, key):
        sent.append((url, body, key))
        return 200
    os.environ.pop("TRADER_PUSH_KEY", None)
    assert not CL.push(html_, send=send)["ok"] and not sent                                # no key → nothing leaves the PC
    os.environ["TRADER_PUSH_KEY"] = "k" * 40
    try:
        r = CL.push(html_, send=send, now=1000.0)
        assert r["ok"] and len(sent) == 1 and sent[0][0].endswith("/api/trader_push") and sent[0][2] == "k" * 40
        assert CL.push(html_.replace("14:00", "14:01"), send=send, now=2000.0)["ok"] and len(sent) == 1   # only the clock changed
        assert CL.push(html_ + "<p>new</p>", send=send, now=1050.0)["ok"] and len(sent) == 1           # too soon
        assert CL.push(html_ + "<p>new</p>", send=send, now=1300.0)["ok"] and len(sent) == 2
        assert not CL.push(html_ + "<p>x</p>", send=lambda *a: 401, now=9000.0)["ok"]
        os.environ["WSB_CLOUD"] = "1"
        assert not CL.push(html_ + "<p>y</p>", send=send, force=True)["ok"] and len(sent) == 2       # cloud backup never sends
    finally:
        os.environ.pop("WSB_CLOUD", None)
        os.environ.pop("TRADER_PUSH_KEY", None)


def test_strategy_and_exit_reason_recorded():
    from wsb.daytrade import orders as O
    from wsb.daytrade import plan as P
    chk = {"sym": "2330.TW", "mk": "tw", "date": "2026-12-11", "status": "triggered", "side": "buy", "entry": 100.0, "time": "09:35",
           "slot": 6, "range": {"hi": 99.5, "lo": 98.0, "mid": 98.75, "bars": 3}, "prev_close": 99.0}
    pl = P.make_plan(chk, strategy="daily-breakout")
    cfg = {"paper": True, "markets": {"tw": {"budget": 300000, "max_loss_per_trade": 6000, "max_daily_loss": 6000, "max_trades_per_day": 3,
                                             "max_position_pct": 100, "min_reward_risk": 0.5}}}
    o = O.size(pl, cfg)
    assert o["strategy"] == "daily-breakout"
    O.record("open", o, 100.0, o["qty"], "2026-12-11T09:35:00+08:00", paper=True, cfg=cfg)
    f = O.record("close", o, 98.7, o["qty"], "2026-12-11T10:00:00+08:00", paper=True, cfg=cfg, why="stop")
    assert f["why"] == "stop"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
