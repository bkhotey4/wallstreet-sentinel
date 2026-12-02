"""IPO 觀察: prospectus cover / 424B4 / submissions parsers, IPO vs follow-on / SPAC / fund, TWSE 公開申購 and TPEx 興櫃 parsers,
the timing window from past cases, the after-listing record, the card (no trading words) and the AI line parser.
Run: python -m tests.test_ipo"""
from __future__ import annotations

import os
import sys
import tempfile
import types
from datetime import date

os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp(prefix="wsb_ipo_"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "加碼", "進場參考區", "值得申購")
TODAY = date(2026, 11, 3)


def test_cover_and_offer():
    from wsb.data import ipo_data as I
    raw = ("<html><p>We are offering 12,500,000 shares of our Class A common stock. We expect the initial public offering price "
           "per share will be between $16.00 and $18.00 per share. We have applied to list our Class A common stock on the "
           "Nasdaq Global Select Market under the symbol &#8220;ACME.&#8221;</p>" + "x " * 9000
           + "<p>Prospectus Summary</p><p>We build widgets.</p><p>Summary Consolidated Financial Data Revenue $ 120 $ 300</p>"
           "<p>lock-up agreements under which they agree for a period of 180 days after the date of this prospectus</p></html>")
    cv = I.parse_cover(I.text_of(raw))
    assert cv["exchange"] == "Nasdaq Global Select Market" and cv["symbol"] == "ACME"
    assert (cv["lo"], cv["hi"]) == (16.0, 18.0) and cv["shares"] == 12_500_000 and cv["lockup"] == 180
    assert "Revenue $ 120" in cv["excerpt"] and "We build widgets" in cv["excerpt"]
    assert I.offer_price("This is the initial public offering of ... The initial public offering price is $17.00 per share.") == 17.0
    assert I.offer_price("The initial public offering price of our ordinary shares is US$4.00 per ordinary share.") == 4.0
    assert I.offer_price("PRICE US$9.25 PER ADS") == 9.25
    assert I.offer_price("We will offer our shares at a fixed price of US$1.5 per Share for the duration of the offering.") == 1.5  # 12-02 Uptrend
    assert I.parse_cover("units ... to complete our initial business combination within 24 months")["spac"]
    blank = I.parse_cover(I.text_of("<p>initial public offering price per share will be between $ and $ . Nasdaq Global Market under the symbol “ZZ”</p>"))
    assert "lo" not in blank and blank["symbol"] == "ZZ"


def _sub(forms, name="Acme Corp", sic="7372", tickers=()):
    f = [x[0] for x in forms]
    return {"name": name, "sic": sic, "sicDescription": "Software", "tickers": list(tickers), "exchanges": [],
            "filings": {"recent": {"form": f, "filingDate": [x[1] for x in forms], "accessionNumber": [f"acc{i}" for i in range(len(f))],
                                   "primaryDocument": [f"d{i}.htm" for i in range(len(f))]}}}


def test_timeline_and_kind():
    from wsb.data import ipo_data as I
    t = I.timeline(_sub([("DRS", "2026-03-01"), ("S-1", "2026-06-01"), ("S-1/A", "2026-07-01"), ("S-1/A", "2026-07-20"),
                         ("424B4", "2026-07-30"), ("S-1MEF", "2026-07-29"), ("10-Q", "2026-09-10")], tickers=["ACME"]))
    assert t["drs"] == "2026-03-01" and t["s1"] == "2026-06-01" and t["amends"] == 2 and t["priced"] == "2026-07-30"
    assert t["last_pre"] == "2026-07-20" and not t["prior_public"] and I.kind(t) == "ipo"
    fo = I.timeline(_sub([("10-K", "2025-03-01"), ("S-1", "2026-06-01")]))
    assert fo["prior_public"] and I.kind(fo) == "followon"
    assert I.kind(I.timeline(_sub([("S-1", "2026-06-01")], name="Blue Sky Acquisition Corp II", sic="6770"))) == "spac"
    assert I.kind(I.timeline(_sub([("S-1", "2026-06-01")], name="Grayscale Solana Trust", sic="6221"))) == "fund"
    rw = I.timeline(_sub([("S-1", "2026-01-01"), ("RW", "2026-05-01")]))
    assert rw["rw"] == "2026-05-01"


def test_taiwan_parsers():
    from wsb.data import ipo_data as I
    js = {"fields": ["序號", "抽籤日期", "證券名稱", "證券代號", "發行市場", "申購開始日", "申購結束日", "承銷股數", "實際承銷股數", "承銷價(元)",
                     "實際承銷價(元)", "撥券日期(上市、上櫃日期)", "主辦券商", "申購股數", "總承銷金額(元)", "總合格件", "中籤率(%)", "取消公開抽籤 "],
          "data": [["1", "115/11/13", "宏偉", "4565", "初上櫃", "115/11/09", "115/11/11", "1,449,000", "1,449,000", "90", "未訂出", "115/11/19", "中國信託", "1,000", "未訂出", "0", "0", ""],
                   ["2", "115/11/04", "115央債甲10", "A151JA", "中央登錄公債", "115/10/27", "115/11/02", "60,000", "60,000", "100", "100", "115/11/09", "郵政", "1,000", "", "0", "0", ""],
                   ["3", "115/06/04", "某某", "6999", "初上市", "115/06/01", "115/06/03", "2,000,000", "2,000,000", "50", "55", "115/06/12", "元大", "1,000", "", "1", "1.25", ""]]}
    rows = I.parse_public(js)
    assert [r["code"] for r in rows] == ["4565", "6999"]
    assert rows[0]["list"] == "2026-11-19" and rows[0]["price"] == 90 and not rows[0]["final"] and rows[1]["price"] == 55 and rows[1]["win"] == 1.25
    esb = I.parse_esb([{"SecuritiesCompanyCode": "4565", "CompanyName": "宏偉", "Average": "126.51", "PreviousAveragePrice": "130.18",
                        "TransactionVolume": "171908", "ApplyingDate": "20260826", "ApplyingStatus": "E"},
                       {"SecuritiesCompanyCode": "1260", "CompanyName": "富味鄉", "Average": "31.46", "ApplyingDate": "", "ApplyingStatus": ""}])
    assert esb["4565"]["apply"] == "2026-08-26" and esb["4565"]["to"] == "上櫃" and esb["1260"]["apply"] is None
    inc = []
    for i, q in enumerate(["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30"]):
        inc += [{"date": q, "type": "Revenue", "value": 100 + 10 * i}, {"date": q, "type": "IncomeAfterTaxes", "value": 10}]
    f = I.tw_fin(inc)
    assert f["q"] == "2026-06-30" and abs(f["yoy"] - (150 / 110 - 1) * 100) < 1e-9 and abs(f["nm_ttm"] - 40 / (120 + 130 + 140 + 150) * 100) < 1e-9


def _d(**kw):
    return kw


def test_views():
    from wsb.analytics import ipo as IP
    filers = {}
    for i in range(12):                                   # 12 past IPOs: 60 days from S-1 to pricing, 10 from the last amendment
        s1 = date(2025, 1 + i % 10, 5)
        pr = date.fromordinal(s1.toordinal() + 60)
        filers[str(i)] = {"kind": "ipo", "name": f"P{i}", "s1": str(s1), "priced": str(pr), "last_pre": str(date.fromordinal(pr.toordinal() - 10)),
                          "tickers": [f"P{i}"], "offer": 10.0, "offer_shares": 20_000_000 if i % 2 else 1_000_000, "cover": {"lockup": 180}}
    filers["a"] = {"kind": "ipo", "name": "Anthro", "s1": "2026-10-26", "last": "2026-11-02", "amends": 1, "doc": {"acc": "A1"},
                   "cover": {"exchange": "Nasdaq Global Select Market", "symbol": "ANT"}}
    filers["b"] = {"kind": "ipo", "name": "RangeCo", "s1": "2026-09-01", "last": "2026-10-29", "amends": 3, "doc": {"acc": "B1"},
                   "cover": {"exchange": "NYSE", "symbol": "RNG", "lo": 14.0, "hi": 16.0}}
    filers["c"] = {"kind": "ipo", "name": "Shell", "s1": "2026-08-01", "last": "2026-10-01", "cover": {}}
    filers["d"] = {"kind": "followon", "name": "Old", "s1": "2026-08-01", "last": "2026-10-01"}
    idx = pd.bdate_range("2025-01-01", "2026-11-02")
    px = pd.DataFrame({f"P{i}": np.linspace(12, 9, len(idx)) for i in range(12)}, index=idx)
    spx = pd.Series(np.linspace(100, 110, len(idx)), index=idx)
    u = IP.us_view({"us": {"filers": filers}}, px, spx, TODAY)
    assert [r["name"] for r in u["pending"]] == ["RangeCo", "Anthro"] and u["other"] == 1
    assert u["t_first"]["med"] == 60 and u["t_last"]["med"] == 10
    a = next(r for r in u["pending"] if r["name"] == "Anthro")
    assert a["win_lo"] == a["win_hi"] == "2026-12-25" and not a["slow"]
    assert next(r for r in u["pending"] if r["name"] == "RangeCo")["near"] == "2026-11-09"   # 11-08 is a Sunday → next trading day
    st = u["stats"]
    assert st["day1"]["n"] == 12 and st["day1"]["med"] > 0 and st["x120"]["med"] < 0
    assert st["big"]["day1"] is None and st["small"]["day1"] is None          # 6 each: below the 10-company floor
    tw = {"public": {"2026": {"rows": [{"code": "4565", "name": "宏偉", "mk": "初上櫃", "list": "2026-11-19", "price": 90.0, "final": False},
                                      {"code": "6999", "name": "某某", "mk": "初上市", "list": "2025-03-03", "price": 50.0, "final": True, "win": 1.2}]}},
          "esb": {"rows": {"4565": {"name": "宏偉", "avg": 126.5, "apply": "2026-08-26", "to": "上櫃"},
                           "7777": {"name": "排隊", "avg": 40.0, "apply": "2026-09-01", "to": "上市"}}},
          "fin": {"7777": {"ts": 1, "yoy": 12.0, "nm_ttm": 8.0}}, "apply_log": {"6999": {"apply": "2024-10-01"}}}
    px2 = pd.DataFrame({"6999.TW": np.linspace(60, 55, len(idx))}, index=idx)
    t = IP.tw_view({"tw": tw}, px2, None, TODAY)
    assert [r["code"] for r in t["upcoming"]] == ["4565"] and t["upcoming"][0]["disc"] < 0
    assert [r["code"] for r in t["applying"]] == ["7777"] and t["applying"][0]["fin"]["yoy"] == 12.0
    p = t["past"][0]
    assert p["day1"] > 0 and p["wait"] == (date(2025, 3, 3) - date(2024, 10, 1)).days


def test_card_and_ai_parse():
    from tools import site_ipo as S
    from wsb.ai import ipo_ai
    b = {"us": {"pending": [{"cik": "1", "name": "Anthro", "symbol": "ANT", "exchange": "Nasdaq", "s1": "2026-10-26", "last": "2026-11-02",
                             "amends": 1, "since": 8, "win_lo": "2026-11-23", "win_hi": "2027-05-25", "slow": False,
                             "ai": {"業務": "做 AI 模型。", "財務": "營收 4,585 百萬美元。"}}],
                "other": 3, "recent": [], "t_first": {"p25": 28, "med": 78, "p75": 212, "n": 367}, "t_last": {"med": 9, "n": 280},
                "stats": {"big": {"day1": {"n": 40, "med": 15.0, "pos": 70.0}, "x120": {"n": 30, "med": -5.0, "pos": 40.0}}}, "lock_soon": []},
         "tw": {"upcoming": [{"code": "4565", "name": "宏偉", "mk": "初上櫃", "list": "2026-11-19", "price": 90.0, "final": False, "esb_avg": 126.5, "disc": -28.9}],
                "applying": [], "past": [], "stats": {"day1": {"n": 150, "med": 18.0, "pos": 80.0}, "x60": {"n": 140, "med": -19.0, "pos": 19.0}}}}
    out = S.sec_ipo(types.SimpleNamespace(ipo=b))
    assert "一句話看懂" in out and "Anthro" in out and "宏偉" in out and "招股書重點" in out and "不是申購或買賣建議" in out
    assert "第一天收盤比發行價中位數 +15%" in out and "60 天後比加權指數 -19%" in out
    for w in BANNED[:-1]:
        assert w not in out, w
    b["us"]["filling"] = True
    assert "第一次建立" in S.lead(b)
    p = ipo_ai.parse("業務：做 AI 模型。\n財務：營收 4,585 百萬美元。\n資金用途：一般營運。\n主要風險：競爭。\n要留意：建議買進。")
    assert p and set(p) == {"業務", "財務", "資金用途", "主要風險"}                      # the advice sentence is scrubbed


def test_exchange_registration_means_days():
    """11-17: Anthropic filed its 8-A12B (exchange registration) on 11-17 for an 11-19 listing, but the card still said
    'about 11-26' from the median wait after the last amendment.  The 8-A12B / EFFECT step now sets the date."""
    from datetime import date
    import pandas as pd
    from wsb.analytics import ipo as IP
    from wsb.data import ipo_data as I
    sub = {"name": "Anthropic, PBC", "tickers": ["ANT"], "filings": {"recent": {
        "form": ["8-A12B", "S-1/A", "S-1/A", "S-1/A", "S-1", "DRS"],
        "filingDate": ["2026-11-17", "2026-11-17", "2026-11-10", "2026-11-02", "2026-10-26", "2026-07-13"],
        "accessionNumber": ["a6", "a5", "a4", "a3", "a2", "a1"], "primaryDocument": ["x"] * 6}}}
    tl = I.timeline(sub)
    assert tl["a12"] == "2026-11-17" and tl["eff"] is None and tl["amends"] == 3 and tl["tl_v"] == I.TL_V
    past = []                                          # 6 priced IPOs, each priced 1 day after its 8-A12B
    for k in range(6):
        past.append({"kind": "ipo", "name": f"P{k}", "s1": "2026-06-01", "last": "2026-07-01", "last_pre": "2026-07-01",
                     "a12": f"2026-07-0{k + 2}", "priced": f"2026-07-0{k + 3}", "cover": {"exchange": "Nasdaq"}})
    me = dict(tl, kind="ipo", cover={"exchange": "Nasdaq Global Select Market", "symbol": "ANT", "lo": 70.0, "hi": 78.0})
    d = {"us": {"filers": {"2130357": me, **{str(k): p for k, p in enumerate(past)}}}}
    v = IP.us_view(d, pd.DataFrame(), None, date(2026, 11, 17))
    r = v["pending"][0]
    assert r["name"] == "Anthropic, PBC" and r["stage"] == "已向交易所登記股票" and r["near"] == "2026-11-18", r
    assert v["t_a12"]["med"] == 1 and r["stage_n"] == 6


def test_company_timetable_wins():
    """11-17: Anthropic's UK / Australian FWPs gave the listing date (19 Nov US) while the card estimated 23 Nov."""
    from datetime import date
    import pandas as pd
    from wsb.analytics import ipo as IP
    from wsb.data import ipo_data as I
    uk = "Expected timetable Registration Statement declared effective 18 November 2026 Listing on the Nasdaq Global Select Market 19 November 2026"
    au = "All dates are in Australian Eastern Daylight Time (AEDT). It is expected that trading of the Shares will commence trading on Nasdaq on 20 November 2026."
    assert I.listing_date(uk) == {"list": "2026-11-19", "tz": "倫敦時間"}
    assert I.listing_date(au)["list"] == "2026-11-19"                  # AEDT date → previous US day
    assert I.listing_date("no dates here") is None
    me = {"kind": "ipo", "name": "Anthropic, PBC", "s1": "2026-10-26", "last": "2026-11-17", "a12": "2026-11-17", "doc": {"acc": "x"},
          "cover": {"exchange": "Nasdaq", "symbol": "ANT", "lo": 70.0, "hi": 78.0},
          "fwp_list": {"list": "2026-11-19", "tz": "倫敦時間", "filed": "2026-11-12", "url": "u"}}
    v = IP.us_view({"us": {"filers": {"1": me}}}, pd.DataFrame(), None, date(2026, 11, 17))
    r = v["pending"][0]
    assert r["listing"] == "2026-11-19" and r["near"] == "2026-11-18" and r["stage"] == "公司公布的時間表", r


def test_already_listed_company_is_not_an_ipo():
    """11-19 (Gemini SITE-1): MapLight listed in 2025-10, filed a resale S-1 in 2026-09 that SEC declared effective on 11-17,
    and the card showed it as 「即將定價 11-19」.  An exchange registration months before the newest S-1 = already listed."""
    from datetime import date
    import pandas as pd
    from wsb.analytics import ipo as IP
    from wsb.data import ipo_data as I
    old = I.timeline(_sub([("DRS", "2024-03-08"), ("S-1", "2025-09-19"), ("8-A12B", "2025-10-24"), ("10-K", "2026-03-20"),
                           ("S-1", "2026-09-01"), ("S-1/A", "2026-09-18"), ("EFFECT", "2026-11-17")], tickers=["MPLT"]))
    assert old["prior_public"] and I.kind(old) == "followon"
    new = I.timeline(_sub([("DRS", "2026-06-01"), ("S-1", "2026-10-26"), ("S-1/A", "2026-11-17"), ("8-A12B", "2026-11-17")]))
    assert not new["prior_public"] and I.kind(new) == "ipo"
    # the saved record (read before the rule existed) is also kept out of 申請中
    rec = {"kind": "ipo", "name": "MapLight Therapeutics, Inc.", "s1": "2025-09-19", "last": "2026-09-18", "a12": "2025-10-24",
           "eff": "2026-11-17", "exchanges": ["Nasdaq"], "doc": {"acc": "x"}, "cover": {"exchange": "Nasdaq", "symbol": "MPLT"}}
    ant = {"kind": "ipo", "name": "Anthropic, PBC", "s1": "2026-10-26", "last": "2026-11-17", "a12": "2026-11-17", "exchanges": [],
           "doc": {"acc": "y"}, "cover": {"exchange": "Nasdaq", "symbol": "ANT", "lo": 70.0, "hi": 78.0}}
    v = IP.us_view({"us": {"filers": {"1": rec, "2": ant}}}, pd.DataFrame(), None, date(2026, 11, 18))
    assert [r["symbol"] for r in v["pending"]] == ["ANT"], v["pending"]


def test_priced_this_morning_still_lists_today():
    """11-19: Anthropic's 424B4 arrived before the open; the listing must stay on the 72-hour list until 09:30 New York."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from tools import site_events as E
    et = ZoneInfo("America/New_York")
    v = {"pending": [], "recent": [{"name": "Anthropic, PBC", "sym": "ANT", "priced": "2026-11-19"},
                                   {"name": "Old Co", "sym": "OLD", "priced": "2026-11-16"}]}
    r = E.ipo_rows(v, datetime(2026, 11, 19, 7, 45, tzinfo=et))
    assert [x["sym"] for x in r] == ["ANT"] and r[0]["next"].startswith("2026-11-19T09:30") and r[0]["exact"]
    assert E.ipo_rows(v, datetime(2026, 11, 19, 9, 31, tzinfo=et)) == []


def test_released_report_leaves_the_countdown():
    """11-19 (Gemini SITE-2): Walmart's 8-K was in at 07:00 New York but the countdown still said 21:00 Taipei."""
    from tools import site_events as E
    rel = {"WMT|2026-11-19": {"sym": "WMT", "date": "2026-11-19", "cal_date": "2026-11-19"},
           "HD|2026-11-17": {"sym": "HD", "date": "2026-11-17", "cal_date": "2026-11-17"},
           "BABA|2026-11-19": {"sym": "BABA", "date": "2026-11-18", "cal_date": "2026-11-19"}}      # an older 6-K: not the results
    assert E.released_today("2026-11-19", rel) == {"WMT"}


def test_reported_rows_leave_the_calendar_table():
    """11-20 (Gemini SITE-1): at 11:31 New York the 美股財報日曆 still listed WMT / BABA / PDD as upcoming."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from tools import site_events as E
    et = ZoneInfo("America/New_York")
    row = lambda s, d, t: {"date": d, "sym": s, "time": t, "eps": None}  # noqa: E731
    cal = {"up": [row("WMT", "2026-11-19", "pre"), row("PDD", "2026-11-19", "pre"), row("INTU", "2026-11-19", "after"),
                  row("DE", "2026-11-25", "pre")], "past": [row("HD", "2026-11-17", "pre")]}
    early = E.split_reported(cal, datetime(2026, 11, 19, 7, 30, tzinfo=et), {"WMT"})          # filed, market not open yet
    assert [x["sym"] for x in early["up"]] == ["PDD", "INTU", "DE"] and early["past"][0]["sym"] == "WMT" and early["past"][0]["just"]
    late = E.split_reported(cal, datetime(2026, 11, 19, 11, 31, tzinfo=et), {"WMT"})          # open: every 盤前 row is out
    assert [x["sym"] for x in late["up"]] == ["INTU", "DE"] and [x["sym"] for x in late["past"]] == ["WMT", "PDD", "HD"]
    assert len(cal["up"]) == 4                                                                # the input is not changed
    done = E.split_reported(cal, datetime(2026, 11, 19, 17, 0, tzinfo=et), {"WMT", "INTU"})   # after-close filing arrived
    assert [x["sym"] for x in done["up"]] == ["DE"]


def test_cancelled_taiwan_offering_is_not_upcoming():
    """11-20 (Gemini SITE-3): 宏偉 and 耐特 carried 取消公開抽籤 in the exchange file but stayed under 即將掛牌 11-19."""
    from tools import site_ipo as S
    from wsb.analytics import ipo as IP
    rows = [{"code": "4565", "name": "宏偉", "mk": "初上櫃", "list": "2026-11-19", "price": 90.0, "cancel": True},
            {"code": "7869", "name": "宏于電機", "mk": "初上櫃", "list": "2026-11-26", "price": 50.0, "cancel": False}]
    t = IP.tw_view({"tw": {"public": {"2026": {"rows": rows}}}}, pd.DataFrame(), None, date(2026, 11, 18))
    assert [r["name"] for r in t["upcoming"]] == ["宏于電機"] and [r["name"] for r in t["cancelled"]] == ["宏偉"]
    assert not t["past"]
    assert S._usd(7.2e6) == "7.2 百萬美元" and S._usd(8.1e10) == "810 億美元"                  # was 「0 億美元」


def test_tips_auction_is_labelled():
    """11-20 (Gemini SITE-2): a 10-year TIPS reopening was printed as the nominal 10-year auction."""
    import asyncio
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from wsb.data import http, liquidity as L
    d = (datetime.now(ZoneInfo("America/New_York")).date() + timedelta(days=2)).isoformat() + "T00:00:00"
    base = {"securityType": "Note", "originalSecurityTerm": "10-Year", "auctionDate": d, "reopening": "Yes"}
    js = [{**base, "offeringAmount": "19000000000", "inflationProtected": "Yes", "type": "TIPS"},
          {**base, "offeringAmount": "42000000000", "inflationProtected": "No", "type": "Note"},
          {**base, "offeringAmount": "30000000000", "floatingRate": "Yes"}]
    async def fake(*a, **k):
        return js
    old, http.get = http.get, fake
    try:
        ev = asyncio.run(L.treasury_auctions())
    finally:
        http.get = old
    assert len(ev) == 2, ev
    tips = [e for e in ev if "TIPS" in e["event"]]
    assert len(tips) == 1 and "$19B" in tips[0]["event"] and tips[0]["importance"] == 2
    assert any(e["event"].startswith("美債 10 年期標售") and "$42B" in e["event"] for e in ev)


def test_year_guidance_range_is_one_range():
    """11-20 (Gemini CODE-1): re-labelled at 2.5–5.5× then dropped by a 3.0–5.0× test."""
    from wsb.data import earn_release as ER
    act = {"revenue": {"USD": {"v": 10.0}}}
    g = lambda mid, per: {"metric": "revenue", "unit": "B", "cur": "USD", "period": per, "mid": mid}  # noqa: E731
    keep = lambda mid, per: [x["period"] for x in ER.sanitize(act, [g(mid, per)], 10.0, "8-K")[1]]   # noqa: E731
    assert keep(28.0, "next_q") == ["year"] and keep(53.0, "next_q") == ["year"] and keep(28.0, "year") == ["year"]
    assert keep(20.0, "next_q") == [] and keep(60.0, "year") == [] and keep(11.0, "next_q") == ["next_q"]


def test_final_prospectus_price_and_deal():
    """11-20: Anthropic's 424B4 wording (sentences copied from the filing). The offer price was not read, so the 已掛牌
    row showed — for 發行價／第一天收盤／至今, and the 承銷結構 fold vanished the day the deal priced."""
    from wsb.data import ipo_data as I
    from wsb.analytics import ipo as A
    from tools import site_ipo as S
    t = ("We are selling 956,351,354 shares of Class A common stock and the selling stockholders identified in this prospectus "
         "are selling an additional 23,648,646 shares of Class A common stock. Prior to this offering, there has been no public "
         "market for our Class A common stock. The initial public offering price per share is $83.00 . We have been approved to "
         "list our Class A common stock on the Nasdaq Global Select Market under the symbol “ANT.” Per share Total Initial public "
         "offering price $ 83.00 $ 81,340,000,000 Underwriting discount (1) $ 0.56122 $ 550,000,000 . Based on the initial "
         "public offering price of $83.00 per share, Google LLC will purchase 120,481,927 shares of our Class N common stock "
         "for approximately $10.0 billion , NVIDIA Corporation (“NVIDIA”) will purchase 120,481,927 shares of our Class N "
         "common stock for approximately $10.0 billion .")
    assert I.offer_price(t) == 83.0
    assert I.offer_price("Per share Total Initial public offering price $ 21.00 $ 420,000,000 Underwriting discounts") == 21.0
    assert I.offer_price("initial public offering price per share will be between $ and $ .") is None    # a blank range is not a price
    pp = I.parse_cover(t).get("pp") or []
    assert [(p["name"], p["shares"], p["usd"]) for p in pp] == [("Google LLC", 120481927.0, 1e10), ("NVIDIA Corporation", 120481927.0, 1e10)], pp
    # the row carries the 424B4's numbers and renders the fold at the offer price, with no range wording
    fin = {"shares": 956351354.0, "sell_shares": 23648646.0, "gs_shares": 147000000.0, "gs_days": 30, "pp": pp, "pp_total": 2.6e10}
    d = {"us": {"filers": {"1": {"name": "Anthropic, PBC", "kind": "ipo", "s1": "2026-10-26", "last": "2026-11-17", "priced": "2026-11-19",
                                 "offer": 83.0, "offer_shares": 956351354.0, "tickers": ["ANT"], "final": fin, "doc": {"acc": "a"}}}}}
    rec = A.us_view(d, pd.DataFrame(), None, date(2026, 11, 20))["recent"][0]
    assert rec["final"] == fin and rec["offer"] == 83.0, rec
    html = S._us_done({"recent": [rec]})
    assert "以發行價 83.00 美元算約 813 億美元" in html and "股數已照最終發行價" in html and "424B4" in html, html[:900]
    assert "價格區間" not in html and not any(b in html for b in BANNED)
    assert S._final_block({"offer": 83.0}) == "" and S._final_block({"final": fin}) == ""       # nothing invented without both


if __name__ == "__main__":
    fails = 0
    for n, f in list(globals().items()):
        if n.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", n)
            except Exception as ex:  # noqa: BLE001
                fails += 1
                import traceback
                traceback.print_exc()
                print("FAIL", n, repr(ex))
    sys.exit(1 if fails else 0)
