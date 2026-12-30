"""每日稽核：偏舊卡片解析與原因分類、寫死數字候選，不連網。Run: python -m tests.test_daily_audit"""
from __future__ import annotations

import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import daily_audit as A  # noqa: E402


def test_stale_and_classify():
    html = ('<section class="card wide"><h2>債務到期牆</h2><p class="upd" title="x">ok</p></section>'
            '<section class="card"><h2><span>財報後白話解讀</span></h2><p class="upd old" title="財報後解讀（雲端 AI） 檢查 11-13 22:47・資料日 2026-11-13">'
            '</p></section>')
    st = A.stale_cards(html)
    assert len(st) == 1 and st[0]["card"] == "財報後白話解讀" and st[0]["tips"][0] == {"src": "財報後解讀（雲端 AI）", "checked": "11-13 22:47", "data": "2026-11-13"}
    from datetime import datetime
    now = datetime(2026, 11, 16, 23, 0).timestamp()
    c = A.classify(st[0]["tips"], now)
    assert c[0]["why"] == "fetch" and c[0]["fetch_age_h"] > 72


def test_hardcode_candidates():
    p = pathlib.Path(tempfile.mkdtemp()) / "x.py"
    p.write_text('a = f"規模約 {x:,.0f} 億美元"\nb = "基差交易約 8,300 億美元"\nc = "每 10 天公布一次"\nd = "目前約 3.2%"\n'
                 'e = "但泰達幣和 USDC 仍守在 1 美元附近"\nf = "比特幣跌到 1 美元"\n', encoding="utf-8")
    A.ROOT = p.parent
    got = [h["text"] for h in A.hardcode_candidates(p, [1, 2, 3, 4, 5, 6])]
    assert got == ["8,300 億美元", "約 3.2%", "1 美元"], got     # the peg (line 5) is a definition; line 6 is not


def test_lagging_rows():
    from datetime import date
    dash = {"rows": [{"zh": "標普 500", "kind": "pct", "date": "11-20"}, {"zh": "日經 225", "kind": "pct", "date": "11-19"},
                     {"zh": "日本 10 年期公債殖利率", "kind": "bp", "date": "11-19"}]}
    assert A.lagging_rows(dash, date(2026, 11, 21)) == ["日經 225（11-19，其他列 11-20）"]
    assert A.lagging_rows(dash, date(2026, 11, 20)) == []             # the newest day is not over yet
    assert "日經 225" in A.summary({"lagging_rows": A.lagging_rows(dash, date(2026, 11, 21))})
    # 12-27: a Sunday after Christmas — weekend currency stamps made 13 rows look late
    row = lambda sym, zh, d: {"sym": sym, "zh": zh, "kind": "pct", "date": d}  # noqa: E731
    xmas = {"rows": [row("^GSPC", "標普 500", "12-24"), row("^N225", "日經 225", "12-25"), row("CNY=X", "美元兌人民幣", "12-27")]}
    assert A.lagging_rows(xmas, date(2026, 12, 27)) == []
    xmas["rows"][0]["date"] = "12-23"                                 # 12/24 was a (half) trading day: this one is late
    assert A.lagging_rows(xmas, date(2026, 12, 27)) == ["標普 500（12-23，其他列 12-25）"]


def test_fetch_many():
    def one(s):
        if s == "BAD":
            raise OSError("x")
        return s.lower()
    assert A.fetch_many(["A", "BAD", "C"], one, lambda: False, 0) == ({"a".upper(): "a", "C": "c"}, 3)
    n = [0]

    def stop():
        n[0] += 1
        return n[0] > 1
    out, done = A.fetch_many([str(i) for i in range(20)], one, stop, 0, workers=4)
    assert done == 4 and len(out) == 4                                # time is up: no new batch, and it says how far it got


def test_summary_routines_and_tw_forecast_listed():
    import tools.daily_audit as A
    from tools import site_routines as SR
    assert "tw_forecast.json" in [e[0] for e in SR.EXPECT]          # 11-21: the daily TW outlook missed a run unflagged
    s = A.summary({"routines": [{"zh": "台灣總經展望", "st": "late", "age_h": 50.0, "every_h": 24}], "holdings_mismatch": []})
    assert "排程紅黃燈：台灣總經展望（late" in s and "持股檔" not in s


def test_read_items():
    """Gemini READ (11-26): scope line, official-domain lag lines only, the rest as wording problems."""
    from tools import daily_audit as A
    r = "\n".join(["### READ-範圍｜本輪看了：#39-01～#39-03（共 3 張）",
                   "### READ-1｜#39-03：外銷訂單停在 9 月", "資料期：本站 2026-09｜官方 2026-10｜https://www.stat.gov.tw/Point.aspx?sid=t.5",
                   "### READ-2｜#44-01：燈號說明只有顏色", "文字",
                   "### READ-3｜#01-02：新聞說法", "資料期：本站 2026-09｜官方 2026-10｜https://news.cnyes.com/x", "### SITE-1｜x", ""])
    d = A.read_items(r)
    assert d["scope"].startswith("本輪看了") and [x["card"] for x in d["lag"]] == ["#39-03"]
    assert d["lag"][0]["official"] == "2026-10" and [x["card"] for x in d["wording"]] == ["#44-01", "#01-02"]
    assert "READ" not in A.gemini_unknown_groups(r)


def test_gemini_parse_fault():
    from tools import daily_audit as A
    assert A.gemini_parse_fault("以下是 Gemini 的回答\n短短的回答") == ""            # short answer, few items: fine
    bad = A.gemini_parse_fault("以下是 Gemini 的回答\n" + "沒有日期行的長文。" * 5000)   # 11-19: long file, parser stopped early
    assert "只解析出 0 家公司" in bad, bad
    link = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/" + "A" * 200
    ok = "# WallStreet Sentinel 回覆（台北 2026-12-25 09:44）\n" + "".join(
        f"### D-{i}｜標題\n- 事實：" + "內容" * 2500 + f"（{link}）\n" for i in range(1, 8))
    assert A.gemini_parse_fault(ok) == ""                                   # 12-25: 7 blocks written, 7 read


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)


def test_stopped_trading():
    import pandas as pd
    from tools import daily_audit as A
    idx = pd.date_range("2026-10-01", "2026-11-17", freq="B")
    c = pd.DataFrame({"AAA": 1.0, "CCO": 1.0}, index=idx)
    c.loc[c.index > "2026-10-15", "CCO"] = None
    assert A.stopped_trading(c) == [{"sym": "CCO", "last": "2026-10-15"}]
    assert A.stopped_trading(pd.DataFrame()) == []
    sub = {"filings": {"recent": {"form": ["SCHEDULE 13G", "15-12G", "8-K/A", "4"], "items": ["", "", "5.01,9.01", ""]}}}
    assert A.stop_reason(sub) == ["撤銷 SEC 登記（不再是上市公司）", "控制權變更（被收購）"], A.stop_reason(sub)


def test_ipo_blank_price():
    """11-20: rows rendered by the real renderer; a fresh listing without an offer price is flagged, an old one and a
    priced one are not."""
    from datetime import date
    from tools import site_ipo as S
    rows = [{"name": "Delta, PBC", "sym": "DLT", "priced": "2026-11-19", "offer": None, "lockup": 180},
            {"name": "Epsilon Ltd", "sym": "EPS", "priced": "2026-11-18", "offer": 21.0, "lockup": 180,
             "final": {"shares": 2e7, "gs_shares": 3e6, "gs_days": 30}},
            {"name": "Old Co", "sym": "OLD", "priced": "2026-09-01", "offer": None, "lockup": 180}]
    html = S._us_done({"recent": rows})
    assert A.ipo_blank_price(html, date(2026, 11, 20)) == ["Delta, PBC（11-19 定價）"], A.ipo_blank_price(html, date(2026, 11, 20))
    assert "Delta" in A.summary({"ipo_blank": A.ipo_blank_price(html, date(2026, 11, 20))})
    assert A.ipo_blank_price("", date(2026, 11, 20)) == []


def test_gemini_unknown_groups():
    reply = "### TWC-1｜x\n### D-1｜y\n### CODE-2｜z\n### ZZZ-1｜new\n"
    assert A.gemini_unknown_groups(reply) == ["ZZZ"], A.gemini_unknown_groups(reply)
    assert "ZZZ" in A.summary({"gemini_groups": ["ZZZ"]})


def test_old_reads_and_shared_cause():
    import time as _t
    from datetime import datetime, timedelta, timezone
    from tools import daily_audit as A, sys_health as H
    now = _t.time()
    f = lambda h: datetime.fromtimestamp(now - h * 3600, timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")      # noqa: E731
    hot = [{"id": "a", "state": "升溫"}]
    assert len(A.old_reads(hot, {"x.json": f(60), "y.json": f(3)}, now)) == 1
    assert A.old_reads([{"id": "a", "state": "安靜"}], {"x.json": f(60)}, now) == []
    row = lambda i: {"file": f"{i}.json", "zh": str(i), "st": "stop", "age": 30, "every": 6}                             # noqa: E731
    assert "共同原因" in H.routine_issues([row(i) for i in range(4)])[0]["text"]
    assert "共同原因" not in H.routine_issues([row(i) for i in range(3)])[0]["text"]


def test_stale_hand_seeds():
    import json as _j, time as _t
    from datetime import datetime, timedelta, timezone
    now = _t.time()
    f = lambda d: datetime.fromtimestamp(now - d * 86400, timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M") + " 台北"  # noqa: E731
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td)
        (p / "old.json").write_text(_j.dumps({"updated": f(18), "items": []}), encoding="utf-8")
        (p / "new.json").write_text(_j.dumps({"updated": f(2), "items": []}), encoding="utf-8")
        out = A.stale_hand_seeds(p, now, {"old.json": 10, "new.json": 10, "gone.json": 10})
        assert len(out) == 2 and any("old.json" in x and "18 天" in x for x in out) and any("gone.json" in x for x in out)
    assert "old.json" in A.summary({"hand_seeds": ["old.json（x）"]})


def test_missing_etf_reviews():
    """12-23: 00919 reshuffled from 12/17 with no row in tw_flow_seed.json and nothing flagged it."""
    import json as _j
    from datetime import date
    rules = [{"code": "00919", "index": "x", "months": (5, 12), "rule": "announce"},
             {"code": "00929", "index": "y", "months": (6, 12), "rule": "announce"},
             {"code": "0050", "index": "z", "months": (3, 6, 9, 12), "rule": "3rd_fri"}]
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td)
        (p / "tw_flow_seed.json").write_text(_j.dumps({"note": "", "items": []}), encoding="utf-8")
        out = A.missing_etf_reviews(p, date(2026, 12, 23), rules)
        assert len(out) == 2 and "00919" in out[0] and "00929" in out[1]          # computed-date ETFs (0050) are not asked for
        assert A.missing_etf_reviews(p, date(2026, 12, 10), rules) == []          # before mid-month: not yet expected
        assert A.missing_etf_reviews(p, date(2026, 11, 23), rules) == []          # not a review month
        (p / "tw_flow_seed.json").write_text(_j.dumps({"note": "00929 尚未公告", "items": [
            {"date": "2026-12-17", "what": "精選高息指數（00919 追蹤）"}]}), encoding="utf-8")
        assert A.missing_etf_reviews(p, date(2026, 12, 23), rules) == []
        (p / "tw_flow_seed.json").write_text(_j.dumps({"note": "", "items": [
            {"date": "2026-05-15", "what": "（00919 追蹤）"}]}), encoding="utf-8")
        assert any("00919" in x for x in A.missing_etf_reviews(p, date(2026, 12, 23), rules))   # last cycle's row does not count


if __name__ == "__main__":
    test_missing_etf_reviews()
    print("ok test_missing_etf_reviews")
    test_stale_hand_seeds()
    print("ok test_stale_hand_seeds")
    test_old_reads_and_shared_cause()
    print("ok test_old_reads_and_shared_cause")
    test_gemini_unknown_groups()
    print("ok test_gemini_unknown_groups")
    test_lagging_rows()
    print("ok test_lagging_rows")
    test_fetch_many()
    print("ok test_fetch_many")
    test_stopped_trading()
    print("ok test_stopped_trading")
    test_ipo_blank_price()
    print("ok test_ipo_blank_price")


def test_blind_movers():
    """11-26: an untracked large cap with a 4σ day is listed; a calm one and a short history are not."""
    import random
    from tools import daily_audit as A
    random.seed(1)
    calm = [100.0]
    for _ in range(120):
        calm.append(calm[-1] * (1 + random.gauss(0, 0.01)))
    shock = calm[:-2] + [calm[-3] * 0.86, calm[-3] * 0.85]
    got = A.blind_movers({"SNDK": shock, "CALM": calm, "NEW": calm[:30]}, {"SNDK": {"name": "Sandisk", "ind": "科技", "mcap": 1e11}})
    assert [x["sym"] for x in got] == ["SNDK"] and got[0]["pct"] == -14.0 and got[0]["z"] < -4, got


if __name__ == "__main__":
    test_blind_movers()
    print("ok test_blind_movers")


def test_tw_clusters():
    """Three untracked names beating the index by ~16% on the same day are one theme; one quiet name is not listed."""
    import random
    from datetime import date, timedelta
    from tools import daily_audit as A
    random.seed(2)
    days = [(date(2026, 6, 1) + timedelta(days=i)).isoformat() for i in range(120)]
    bench = {}
    v = 100.0
    for d in days:
        v *= 1 + random.gauss(0, 0.01)
        bench[d] = v
    def follow(jump):
        s, x = {}, 50.0
        for i, d in enumerate(days):
            r = (bench[d] / bench[days[i - 1]] - 1) if i else 0.0
            x *= 1 + r + random.gauss(0, 0.008) + (jump if i == len(days) - 2 else 0.0)
            s[d] = x
        return s
    ser = {"6614.TW": follow(0.16), "2471.TW": follow(0.16), "7765.TW": follow(0.16), "1101.TW": follow(0.0)}
    meta = {s: {"name": s, "ind": "資訊服務"} for s in ("6614.TW", "2471.TW", "7765.TW")}
    got = A.tw_clusters(ser, bench, meta)
    assert len(got) == 1 and got[0]["day"] == days[-2] and got[0]["n"] == 3 and got[0]["ind"] == "資訊服務", got
    assert "1101.TW" not in [x["sym"] for x in got[0]["names"]]


if __name__ == "__main__":
    test_tw_clusters()
    print("ok test_tw_clusters")


def test_untracked_us_skips_tracked_adr():
    """11-27: ASX (ASE ADR) +21% was listed as untracked although 3711.TW is tracked; the summary text derives its thresholds."""
    from tools import daily_audit as A
    rows = [{"sym": "ASX", "mcap": 7e10, "name": "ASE"}, {"sym": "SNY", "mcap": 1e11, "name": "Sanofi"},
            {"sym": "TINY", "mcap": 1e9, "name": "x"}, {"sym": "UMC", "mcap": 5e10, "name": "UMC"}]
    got = A.untracked_us(rows, {"3711.TW"})
    assert set(got) == {"SNY", "UMC"}, got
    txt = A.summary({"blind": [{"sym": "SNY", "name": "Sanofi", "ind": "醫療", "mcap_b": 112, "pct": 11.0, "z": 7.5, "m20": 28.8}],
                     "tw_clusters": [{"day": "2026-11-20", "ind": "資訊服務", "n": 2, "names": []}]})
    assert f"{A.BLIND_MCAP / 1e8:,.0f} 億美元" in txt and f"單檔 ≥ {A.TW_SOLO_Z:g} 倍" in txt, txt
    assert A.empty_threads([{"id": "china_econ", "zh": "中國經濟與政策", "items": []}, {"id": "x", "items": [{"t": "a"}]}]) == ["中國經濟與政策（china_econ）"]


if __name__ == "__main__":
    test_untracked_us_skips_tracked_adr()
    print("ok test_untracked_us_skips_tracked_adr")


def test_officer_titles():
    """12-10: the headline is set next to the filing's own words; an unreadable filing says so."""
    async def read(u):
        if u == "bad":
            raise OSError("403")
        return "cover Item 5.02 (e) On December 7, 2026, the Committee approved certain compensation changes."
    got = A.officer_titles([{"t": "輝達執行長離職", "u": "x", "item": "5.02"}, {"t": "B", "u": "bad", "item": "5.02"},
                            {"t": "C", "u": "x", "item": "13D"}], read=read)
    assert len(got) == 2 and "compensation changes" in got[0] and "讀不到原文" in got[1], got


if __name__ == "__main__":
    test_officer_titles()
    print("ok test_officer_titles")


def test_late_index_alerts():
    """12-11: a crash day must have the direct index alert, not only the bot's digest."""
    ks = ["danger:tw:2026-12-11:1", "danger:tw:2026-12-11:3", "danger:us:2026-12-10:3", "danger:us:2026-12-14:2"]
    assert A.late_index_alerts(ks, {"index:^TWII:2026-12-11:2": 1.0}) == []
    assert A.late_index_alerts(ks, {}) == ["2026-12-11 台股"]                     # 12-10 is before the alert existed; level 2 is not a crash
    assert "大盤急跌卻沒有立即通知" in A.summary({"late_index": ["2026-12-11 台股"]})


if __name__ == "__main__":
    test_late_index_alerts()
    print("ok test_late_index_alerts")


def test_time_limits():
    """12-16: the 12-15 audit ran ~50 minutes.  Steps are timed, a step past the total limit is skipped and said so, a loop
    past its own limit says how far it got, and the report file is written after every step."""
    import time
    import tools.daily_audit as A2
    tmp = pathlib.Path(tempfile.mkdtemp()) / "daily_audit.json"
    old = A2.OUT
    A2.OUT = tmp
    try:
        def fast(rep, until):
            rep["fast"] = 1

        def slow(rep, until):
            time.sleep(0.3)

        def loop(rep, until):
            for i in range(10):
                if A2.over(until):
                    A2.cut(rep, "blind", i, 10, "檔沒追蹤的美股掃過")
                    break
                time.sleep(0.05)
        old_s = dict(A2.STEP_S)
        A2.STEP_S["blind"] = 0.12
        rep = A2.main(total_s=0.2, steps=[("site", fast), ("hardcode", slow), ("blind", loop), ("ipo", fast)])
        assert rep["fast"] == 1 and set(rep["timing"]) == {"site", "hardcode"}, rep
        assert any("IPO 發行價" in x and "沒跑" in x for x in rep["unfinished"]), rep
        assert tmp.exists() and '"timing"' in tmp.read_text(encoding="utf-8")
        rep = A2.main(total_s=5, steps=[("blind", loop)])
        A2.STEP_S.clear()
        A2.STEP_S.update(old_s)
        assert any("沒追蹤的美股大動：時間到，只有" in x for x in rep["unfinished"]), rep
        s = A2.summary(rep)
        assert s.startswith("稽核耗時") and "未完成" in s, s
        assert A2.timing_lines({}) == []
    finally:
        A2.OUT = old


if __name__ == "__main__":
    test_time_limits()
    print("ok test_time_limits")


def test_scan_budget_and_timing():
    """12-16: the audit ran ~50 min on 12-15; a scan that hits its budget says it is incomplete, and timing is printed."""
    assert A.budget_left(100.0, 60, now=150.0) and not A.budget_left(100.0, 60, now=161.0)
    s = A.summary({"scan": {"us": {"done": 40, "total": 120, "cut": True}, "tw": {"done": 9, "total": 9, "cut": False}},
                   "secs": {"blind": 480, "total": 900}})
    assert "只看了 40／120 檔" in s and "台股沒追蹤族群掃描" not in s, s
    assert "稽核耗時（秒）：blind 480、total 900" in s, s
    assert A.SCAN_BUDGET_S * 2 < 40 * 60                  # both scans together must fit the daily 40-minute run


if __name__ == "__main__":
    test_scan_budget_and_timing()
    print("ok test_scan_budget_and_timing")


def test_moved_sources():
    # 12-20: 410 Gone (the poll API moved) sat two days as a plain "stale" card
    import time
    f = pathlib.Path(tempfile.mkdtemp()) / "s.log"
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    f.write_text(f"{now},001 WARNING wsb.data.migration_polls: polls: 410, message='Gone', url='https://api.x.org'\n"
                 f"{now},002 WARNING wsb.data.migration_polls: polls: 410, message='Gone', url='https://api.x.org'\n"
                 f"{now},003 WARNING wsb.data.eia: EIA failed: 403, message='Forbidden'\n"
                 "2026-01-01 00:00:00,001 WARNING wsb.data.old: 410, message='Gone'\n", encoding="utf-8")
    r = A.moved_sources(f, time.time() - 86400)
    assert len(r) == 1 and r[0].startswith("wsb.data.migration_polls"), r
    assert "最後一次" in r[0] and "可能已修好" not in r[0], r
    # 12-21: fixed at 12-20 13:00, still reported 12-21 morning: an error older than MOVED_QUIET_H is marked probably fixed
    old = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - (A.MOVED_QUIET_H + 2) * 3600))
    g = f.with_name("o.log")
    g.write_text(f"{old},001 WARNING wsb.data.migration_polls: polls: 410, message='Gone'\n", encoding="utf-8")
    assert "可能已修好" in A.moved_sources(g, time.time() - 86400)[0]
    assert A.moved_sources(f.with_name("none.log"), 0) == []


def test_missed_8k():
    """12-30: a material 8-K of a watched company that never became an alert is named; routine items and known filings are not."""
    from tools import daily_audit as A
    h = lambda acc, items, cik="0001652044": {"_id": acc + ":x.htm", "_source": {"adsh": acc, "items": items, "ciks": [cik], "file_date": "2026-12-29"}}  # noqa: E731
    w = {"1652044": ["GOOGL", "Alphabet"]}
    hits = [h("a-1", ["1.05"]), h("a-1", ["1.05"]), h("a-2", ["8.01", "9.01"]), h("a-3", ["5.02"]), h("a-4", ["1.05"], "0000000009")]
    got = A.missed_8k(hits, [{"acc": "a-3"}], w)
    assert len(got) == 1 and "GOOGL" in got[0] and "1.05" in got[0] and "a-1" in got[0], got
    assert A.missed_8k(hits, [{"acc": "a-1"}, {"acc": "a-3"}], w) == []
    assert "沒有發警報" in A.summary({"missed_8k": got}) and "不代表沒有漏報" in A.summary({"missed_8k_unread": 1})


if __name__ == "__main__":
    test_moved_sources()
    test_missed_8k()
    print("ok moved sources")
