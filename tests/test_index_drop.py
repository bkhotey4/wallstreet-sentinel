"""大盤急跌立即通知（12-11：台股開盤跌 3%，機器人的前兩級警示在摘要盒等了一小時）。Run: python -m tests.test_index_drop"""
from tools import sec_push as P

NOW = 1796957400.0                     # 2026-12-11 10:50 Taipei
MIS = {"msgArray": [{"z": "36817.47", "y": "38880.12", "tlong": "1796957400000"}]}       # the exchange's own reply that morning
SD = {"^TWII": 1.6, "^GSPC": 0.76}


def test_mis():
    x = P.mis_index(MIS)
    assert round(x["chg"], 2) == -5.31 and x["t"] == NOW
    assert P.mis_index({"msgArray": [{"z": "-", "y": "38880.12", "tlong": "1"}]}) is None      # before the first print
    assert P.mis_index({}) is None and P.mis_index({"msgArray": []}) is None


def test_levels_and_freshness():
    tw = P.mis_index(MIS)
    h = P.index_hits({"^TWII": tw}, SD, NOW)
    assert [(a["sym"], a["lv"], a["day"]) for a in h] == [("^TWII", 2, "2026-12-11")]
    assert P.index_hits({"^TWII": {**tw, "chg": -3.3}}, SD, NOW)[0]["lv"] == 1
    assert P.index_hits({"^TWII": {**tw, "chg": -2.9}}, SD, NOW) == []                          # under 2× a normal day
    assert P.index_hits({"^TWII": {**tw, "t": NOW - 3600}}, SD, NOW) == []                      # closed or stuck
    assert P.index_hits({"^TWII": tw}, {}, NOW) == []                                           # no history: say nothing
    assert P.index_hits({"^TWII": tw}, SD, NOW - 29 * 86400) == []                              # 12-13: a test clock behind the live quote
    us = {"chg": -1.6, "price": 7142.0, "prev": 7258.07, "t": 1796914800.0}                     # 12-10 10:00 New York
    a = P.index_hits({"^GSPC": us}, SD, 1796914860.0)[0]
    assert a["lv"] == 1 and a["day"] == "2026-12-10"


def test_test_clock_keeps_real_logs_clean():
    """12-13 系統健康「通知太慢：index 中位數 16.9 小時」: tests at an 11-13 clock read the live 12-11 quote, 'sent' it
    and wrote ~17 h delays into the real push_lag.json. A test clock must neither read live feeds nor write the real log."""
    import asyncio
    import json
    import pathlib
    import tempfile
    import time
    assert P.test_clock(NOW) and not P.test_clock(time.time() - 60)
    assert asyncio.run(P.index_alerts(None, NOW)) == []                                        # returns before touching the session
    real = P.LAG
    try:
        P.LAG = P.DATA_DIR / "push_lag.json"
        before = P.LAG.read_bytes() if P.LAG.exists() else None
        P.note_lag("index", NOW, time.time(), NOW)                                              # test clock + real file: nothing written
        assert (P.LAG.read_bytes() if P.LAG.exists() else None) == before
        P.LAG = pathlib.Path(tempfile.mkdtemp()) / "lag.json"
        P.note_lag("index", NOW, NOW + 60, NOW)                                                 # a test's own file still records
        assert json.loads(P.LAG.read_text(encoding="utf-8"))[0]["k"] == "index"
    finally:
        P.LAG = real


def test_embed():
    a = {**P.index_hits({"^TWII": P.mis_index(MIS)}, SD, NOW)[0], "side": ["台積電 -5.2%"], "news": []}
    e = P.index_embed(a)
    assert e["title"].startswith("🔴 台股加權盤中急跌：-5.3%") and "每 10 萬元今天約少 5,305 元" in e["description"]
    assert "少 2,063 點" in e["description"] and "原因不清楚" in e["description"] and "10:50" in e["description"]
    for w in ("目標價", "買進", "賣出", "低估", "高估", "買點", "進場"):
        assert w not in e["title"] + e["description"], w


if __name__ == "__main__":
    test_mis()
    test_levels_and_freshness()
    test_test_clock_keeps_real_logs_clean()
    test_embed()
    print("ok index drop")
