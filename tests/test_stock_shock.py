"""個股大動警報：門檻、兩個方向、新聞配對、句子、回放、Discord 一天最多 3 則個別＋1 則彙總（不連網）。"""
from __future__ import annotations

import asyncio
import pathlib
import tempfile

import numpy as np
import pandas as pd


def main() -> None:
    from wsb.analytics import stock_shock as ST

    assert ST.level(-6.2, 1.68) == 1 and ST.level(+6.2, 1.68) == 1          # 3.7× either way
    assert ST.level(-9.0, 1.68) == 2
    assert ST.level(-3.9, 0.9) == 0                                        # 4.3× but under 4 %
    assert ST.level(-6.0, 2.0) == 0 and ST.level(None, 2.0) == 0 and ST.level(-6.0, None) == 0
    # Taiwan: a normal day is ~3 %, so 3.0× and ≥ 6 % (台達電 -9.3 % on 11-16 was 3.0×; the US rule would have missed it)
    assert ST.level(-9.27, 3.06, "tw") == 1 and ST.level(-9.27, 3.06) == 0
    assert ST.level(-5.5, 1.5, "tw") == 0                                  # 3.7× but under 6 %
    assert ST.level(+9.9, 2.0, "tw") == 2

    now = 1794500000.0
    news = [{"t": "Cisco shares slide after outlook disappoints", "ts": now - 15 * 3600, "u": "https://x/1"},
            {"t": "Cisco: an old story", "ts": now - 30 * 3600, "u": "https://x/2"},
            {"t": "Nubank posts record profit", "ts": now - 600, "u": "https://x/3"},
            {"t": "A headline from the future", "ts": now + 600, "u": "https://x/4"}]
    names = {"CSCO": ["思科", "Cisco"], "NU": ["Nu Holdings（巴西數位銀行）", "Nu Holdings"], "KO": ["可口可樂", "Coca-Cola"]}
    keys = {"CSCO": ["思科", "Cisco"], "NU": ["Nubank", "Nu Holdings"], "KO": ["可口可樂", "Coca-Cola"]}
    q = {"CSCO": {"chg": -6.24, "t": now}, "NU": {"chg": 11.75, "t": now}, "KO": {"chg": -0.4, "t": now}, "XX": {"chg": -30, "t": now}}
    hits = ST.check(q, {"CSCO": 1.68, "NU": 2.35, "KO": 0.9}, names, news, now, keys)
    assert [h["sym"] for h in hits] == ["NU", "CSCO"], hits                # most unusual first; no σ → never alerts
    assert [n["u"] for n in hits[1]["news"]] == ["https://x/1"]             # 30 h old is left out
    assert [n["u"] for n in hits[0]["news"]] == ["https://x/3"]
    s = ST.sentence(hits[1], lambda ts: "08:00")
    assert s.startswith("思科（CSCO）-6.2%，是它平常一天的 3.7 倍。同時段提到它的新聞：〈Cisco shares"), s
    assert "找不到對得上的新聞" in ST.sentence({**hits[1], "news": []}, lambda ts: "")
    assert ST.check({"CSCO": {"chg": "n/a"}}, {"CSCO": 1.68}, names, [], now) == []

    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2025-06-02", periods=320)
    r = rng.normal(0, 1.5, (320, 2))
    r[-10, 0], r[-3, 1], r[-200, 0] = -9.0, 8.0, -9.0                       # two recent shocks; one outside the window
    cl = pd.DataFrame(100 * np.cumprod(1 + r / 100, axis=0), index=idx, columns=["AAA", "BBB"])
    rp = ST.replay(cl, ["AAA", "BBB", "ZZZ"], days=60)
    assert rp["total"] == 2 and rp["fired_days"] == 2 and rp["max_day"] == 1 and rp["over_cap_days"] == 0, rp
    assert set(ST.sigmas(cl, ["AAA", "ZZZ"])) == {"AAA"}
    top, rest = ST.split([{"sym": str(i)} for i in range(5)])
    assert len(top) == ST.DAY_CAP and len(rest) == 2

    # Discord: at most DAY_CAP single messages a day, then one summary; nothing twice
    import tools.sec_push as P
    P.PUSHED = pathlib.Path(tempfile.mkdtemp()) / "p.json"
    P.LAG = P.PUSHED.parent / "lag.json"                                # never write test rows into the real delay log
    sent = []
    five = [{"sym": f"S{i}", "zh": f"公司{i}", "chg": -5.0 - i, "z": -4.0 - i, "lv": 2 if i else 1, "t": now, "news": [], "day": "2026-11-13"} for i in range(5)]
    five.sort(key=lambda a: a["z"])
    calls = []

    async def fake_stocks(sess, t, news=None):
        calls.append(t)
        return [dict(a) for a in five]

    async def none(*a, **k):
        return []

    async def no_sec(watch, now=0, **kw):
        return {"alerts": []}

    async def fake_impact(sess, sym, zh):
        return [f"{zh} 今天 -5.0%", "・標普 500：它占 0.5%"]

    async def fake_post(sess, ch, emb, key=None):
        sent.append(emb)
        return True

    async def fake_news(sess):
        return {"bursts": [], "items": []}

    async def no_one(*a, **k):
        return None

    async def no_hold(sess, t, ctx=None):
        return 0

    async def no_health(t, nj, hsent):
        return [], 0

    async def fake_country(sess):
        return {}
    P.index_alerts = none                                               # 大盤急跌 reads live quotes (12-11: −5.3% blocked a publish); own test
    from wsb.data import sec_officers as SOF
    real = (SOF.refresh, P.stock_alerts, P.sector_alerts, P.impact, P.post, P.watch_list, P.DISCORD_TOKEN, P.alert_channel,
            P.news_json, P.tx_night, P.yen_jump, P.holdings_run, P.health_check, P.country_json, P.CATCH_GAP)
    try:
        SOF.refresh, P.stock_alerts, P.sector_alerts, P.impact, P.post, P.watch_list = no_sec, fake_stocks, none, fake_impact, fake_post, lambda: {}
        P.news_json, P.tx_night, P.yen_jump, P.holdings_run, P.health_check, P.country_json = fake_news, no_one, no_one, no_hold, no_health, fake_country
        P.DISCORD_TOKEN, P.alert_channel, P.CATCH_GAP = "t", lambda: "123", 10 ** 12
        P.FISCAL_EVERY = P.FORCED_EVERY = P.KOREA_EVERY = P.RULINGS_EVERY = P.EARNSOON_EVERY = P.BIS_EVERY = P.TH_EVERY = P.TB_EVERY = P.TWAL_EVERY = P.PAPER_EVERY = P.CR_EVERY = P.HOUSE_EVERY = P.CG_EVERY = 10 ** 12   # slow official-data checks have their own tests; CG = live House PTRs (12-17: a new Gottheimer filing made this count 2)
        assert asyncio.run(P.run_once(now=now)) == ST.DAY_CAP + 1, [e["title"] for e in sent]
        assert sent[0]["title"] == "🔴 個股大跌：公司4 -9.0%（平常一天的 8.0 倍）", sent[0]["title"]
        assert "找不到對得上的新聞" in sent[0]["description"] and "**可能影響**" in sent[0]["description"] and "標普 500" in sent[0]["description"]
        assert sent[3]["title"] == "🟠 今天有 5 檔追蹤的美股大動" and "公司0" in sent[3]["description"] and "公司4" not in sent[3]["description"]
        assert asyncio.run(P.run_once(now=now + 180)) == 0 and len(calls) == 1          # looked at once per 15 minutes
        assert asyncio.run(P.run_once(now=now + 1000)) == 0 and len(calls) == 2         # same day: nothing new
        for a in five:
            a["day"] = "2026-11-16"
        n0 = len(sent)
        assert asyncio.run(P.run_once(now=now + 1500)) == 3                              # 11-29: the 3 names alerted on 11-13
        t = [e["title"] for e in sent[n0:]]
        assert "公司1" in t[0] and "公司0" in t[1] and t[2].startswith("🟠 今天有 5 檔"), t        # are repeats → summary only
        for a in five:
            a["day"] = "2026-11-23"
        assert asyncio.run(P.run_once(now=now + 2000)) == ST.DAY_CAP + 1                 # a new day starts a new count
        # Taiwan hits keep their own daily count and their own summary, and use the Taiwan impact lines
        tw5 = [{**a, "sym": f"T{i}.TW", "mk": "tw", "day": "2026-11-16"} for i, a in enumerate(five)]
        five[:] = tw5
        sent.clear()
        tw_calls = []

        async def fake_tw_impact(sess, sym, zh):
            tw_calls.append(sym)
            return [f"{zh} 今天 -9.0%", "・台股加權同時 -0.50%"]
        real_tw, P.stock_tw_impact = P.stock_tw_impact, fake_tw_impact
        try:
            assert asyncio.run(P.run_once(now=now + 3000)) == ST.DAY_CAP + 1, [e["title"] for e in sent]
        finally:
            P.stock_tw_impact = real_tw
        assert len(tw_calls) == ST.DAY_CAP and "台股加權" in sent[0]["description"]
        assert sent[3]["title"] == "🟠 今天有 5 檔追蹤的台股大動", sent[3]["title"]
    finally:
        (SOF.refresh, P.stock_alerts, P.sector_alerts, P.impact, P.post, P.watch_list, P.DISCORD_TOKEN, P.alert_channel,
         P.news_json, P.tx_night, P.yen_jump, P.holdings_run, P.health_check, P.country_json, P.CATCH_GAP) = real
    for e in sent:
        for w in ("目標價", "買進", "賣出", "買點", "低估", "高估"):
            assert w not in e["title"] + e["description"]
    print("test_stock_shock ok")


if __name__ == "__main__":
    main()


def test_earnings_reaction_named():
    from wsb.analytics import stock_shock as ST
    cal = {"2026-11-17": {"rows": [{"sym": "NVDA", "time": "after"}, {"sym": "HD", "time": "pre"}]},
           "2026-11-13": {"rows": [{"sym": "AMAT", "time": "after"}]}}
    assert ST.earnings_note("NVDA", "2026-11-18", cal) == "11/17 收盤後公布財報"
    assert ST.earnings_note("HD", "2026-11-17", cal) == "今天開盤前公布財報"
    assert ST.earnings_note("NVDA", "2026-11-17", cal) is None          # the report comes after this session's close
    assert ST.earnings_note("AMAT", "2026-11-16", cal) == "11/13 收盤後公布財報"   # over the weekend
    s = ST.sentence({"zh": "輝達", "sym": "NVDA", "chg": -8.0, "z": -3.9, "earn": "11/17 收盤後公布財報", "news": []}, lambda t: "")
    assert "財報後的反應" in s and "原因還不清楚" not in s


if __name__ == "__main__":
    test_earnings_reaction_named()
    print("ok test_earnings_reaction_named")


def test_broad_day_and_repeats():
    """11-25 台股 −4.8%: 聯發科、聯電跌停沒有任何通知 — the same limit-up small caps took the slots, and the one summary went
    out before the big names fell.  Numbers from the 11/25 close replay."""
    from wsb.analytics import stock_shock as ST
    from tools import sec_push as P
    h = [{"sym": "6865", "zh": "資拓宏宇", "chg": 10.0, "z": 4.1}, {"sym": "2886", "zh": "兆豐金", "chg": -9.6, "z": -5.5},
         {"sym": "2454", "zh": "聯發科", "chg": -10.0, "z": -3.4}, {"sym": "2303", "zh": "聯電", "chg": -9.9, "z": -3.3},
         {"sym": "2882", "zh": "國泰金", "chg": -6.2, "z": -3.6}, {"sym": "3008", "zh": "大立光", "chg": -12.5, "z": -4.0}]
    solo, crowd = ST.order(h, -4.8, "tw", recent={"6865"})
    assert [a["zh"] for a in solo] == ["大立光"]                                      # 7.7 points beyond the index: its own move
    assert {a["zh"] for a in crowd} == {"資拓宏宇", "兆豐金", "聯發科", "聯電", "國泰金"}    # repeat name + with the market
    s2, c2 = ST.order(h, -1.0, "tw")                                               # not a market day: everyone may go solo
    assert len(s2) == 6 and not c2
    solo, _ = ST.order([{"sym": "X", "chg": 7.0, "z": 3.5}], -4.8, "tw")              # against the market
    assert [a["sym"] for a in solo] == ["X"]
    r = ST.summary_rank(crowd, "tw")
    assert {a["zh"] for a in r[:4]} == {"聯發科", "資拓宏宇", "聯電", "兆豐金"} and r[-1]["zh"] == "國泰金"   # limit moves first
    assert ST.summary_again({"2882"}, [{"sym": "2882", "chg": -6.2}, {"sym": "2454", "chg": -10.0}], "tw")   # new limit-down
    assert not ST.summary_again({"2882", "2454"}, [{"sym": "2882", "chg": -6.2}, {"sym": "2454", "chg": -10.0}], "tw")
    assert ST.summary_again(set(), [{"sym": str(i), "chg": -4.0} for i in range(3)], "us")          # three new names
    assert not ST.summary_again(set(), [{"sym": "a", "chg": -4.0}], "us")
    done = {"stocktw:2026-11-24:6865": 1, "stocktw:2026-11-20:2330": 1, "stock:2026-11-24:NVDA": 1,
            "stocktwmany:2026-11-24": 1, "stocktwlisted:2026-11-24:2454": 1, "stocktw:2026-11-25:9999": 1}
    assert P.stock_recent(done, "stocktw", "2026-11-25") == {"6865", "2330"}        # not today's, not the US ones, not summaries
    assert P.stock_recent(done, "stocktw", "2026-11-30") == {"9999"}                # 5 calendar days back: 11-24 has aged out
    e = P.stock_many_embed([dict(a, mk="tw", idx=-4.8) for a in r], 13, again=True)
    assert "更新" in e["title"] and "加權指數 -4.8%" in e["title"] and "聯發科 -10.0%（漲跌停）" in e["description"]
    assert e["description"].startswith("一句話看懂：")


if __name__ == "__main__":
    test_broad_day_and_repeats()
    print("ok broad day")


def test_hk():
    """港股 (11-29): 11/27 中芯 +16.4% and 11/20 網易 −17.6% had no notice."""
    from wsb.analytics import stock_shock as ST
    from tools import sec_push as P
    assert ST.level(16.4, 3.1, "hk") == 2 and ST.level(5.6, 1.5, "hk") == 1      # 匯豐 −5.6 % (3.7×) counts
    assert ST.level(4.5, 1.0, "hk") == 0                                          # under 5 %
    assert P.IDX["hk"][0] == "^HSI"
    e = P.stock_many_embed([{"sym": "0981.HK", "zh": "中芯國際", "chg": 16.4, "z": 5.3, "mk": "hk", "idx": 2.1}], 4)
    assert "港股" in e["title"] and "恒生指數 +2.1%" in e["title"] and "漲跌停" not in e["description"]


if __name__ == "__main__":
    test_hk()
    print("ok hk")
