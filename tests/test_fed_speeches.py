"""聯準會官員講話：RSS／行事曆解析、重點句與方向、殖利率反應、卡片輸出（不連網）。"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

RSS = """<rss><channel><item><title>Waller, The Economic Outlook</title>
<link><![CDATA[https://www.federalreserve.gov/newsevents/speech/waller20261110a.htm]]></link>
<description><![CDATA[Speech At a conference, London]]></description><category>Speech</category>
<pubDate><![CDATA[Tue, 10 Nov 2026 09:00:00 GMT]]></pubDate></item></channel></rss>"""
PAGE = ('<html><div id="article"><p>Thank you. Today I will discuss the outlook.</p><p>Inflation remains too high and prices keep rising. '
        'The labor market is solid. I will then turn to monetary policy. '
        'But inflation remains too high, so I believe further tightening of monetary policy will be needed. '
        'Inflation expectations matter.</p></div><div>Last Update: November 10, 2026</div></html>')


def main() -> None:
    from wsb.data import fed_speeches as FS
    it = FS.parse_rss(RSS)
    assert it[0]["who"] == "Waller" and it[0]["time"] == "2026-11-10T09:00Z" and it[0]["topic"] == "The Economic Outlook", it
    t = FS.text_of(PAGE)
    assert "Last Update" not in t and t.startswith("Thank you")
    sc = FS.score(t)
    assert sc["key"].startswith("But inflation remains too high"), sc["key"]          # agenda sentence skipped
    assert sc["key_dir"] == "tight" and sc["infl"] >= 4 and sc["jobs"] == 1
    assert FS.lean(sc) == "多談通膨"
    assert FS.key_dir("My view is that further changes in the policy rate should wait, despite the recent rate increase.") == "hold"
    assert FS.key_dir("I support further rate cuts this year.") == "ease"
    # 11-13: Waller's agenda line was picked as the key sentence
    assert FS.AGENDA.search("I'll follow that by a discussion of recent inflation data and then describe my views about the future path of monetary policy.")
    assert FS.AGENDA.search("In my remarks today, I’ll describe my outlook for economic activity, then discuss how monetary policy should adjust.")
    assert FS.key_dir("Even if this occurs, I would still support a 25 basis point increase in the FOMC's policy rate at our December meeting.") == "tight"
    assert FS.key_dir("In my view, accommodative monetary policy is adding to inflationary pressures.") == "tight"
    assert FS.key_dir("I would support providing more accommodation through further rate cuts.") == "ease"
    # regional bank (Dallas Fed): speaker from the description, local day, 45-day window
    dal = ("<rss><channel><item><title>Economic and monetary policy outlook</title><link>https://www.dallasfed.org/news/speeches/logan/2026/lkl261110</link>"
           "<pubDate>Tue, 10 Nov 2026 21:50:00 CST</pubDate><description>Remarks delivered by Dallas Fed President Lorie Logan at the energy conference.</description></item>"
           "<item><title>Old talk</title><link>https://www.dallasfed.org/x/old</link><pubDate>Fri, 02 Jan 2026 09:00:00 CST</pubDate>"
           "<description>Remarks delivered by Dallas Fed President Lorie Logan.</description></item></channel></rss>")
    rg = FS.parse_regional(dal, "dallas", date(2026, 11, 13))
    assert len(rg) == 1 and rg[0]["who"] == "Logan" and rg[0]["day"] == "2026-11-10" and rg[0]["role"] == "達拉斯聯準會總裁", rg
    assert rg[0]["time"] == "2026-11-11T03:50Z" and "_raw" not in rg[0]                # UTC time, local-day kept separately
    # Richmond Fed (11-29): every field in CDATA (real 11/9 item); a First Vice President's talk is not a president's
    ric = ("<rss><channel><item><title><![CDATA[The Rooms Driving the Economy]]></title>"
           "<link><![CDATA[https://www.richmondfed.org/press_room/speeches/thomas_i_barkin/2026/barkin_speech_20261109]]></link>"
           "<pubDate><![CDATA[Mon, 9 Nov 2026 12:15:00 EST]]></pubDate><description><![CDATA[<p>President Tom Barkin explores how business and "
           "household decisions are shaping today&rsquo;s economy.</p>]]></description></item>"
           "<item><title><![CDATA[Bank talk]]></title><link><![CDATA[https://www.richmondfed.org/press_room/speeches/anna_kovner/2026/x]]></link>"
           "<pubDate><![CDATA[Tue, 10 Nov 2026 09:00:00 EST]]></pubDate><description><![CDATA[<p>First Vice President Anna Kovner discusses banking.</p>]]>"
           "</description></item></channel></rss>")
    rr = FS.parse_regional(ric, "richmond", date(2026, 11, 13))
    assert [(x["who"], x["day"], x["role"]) for x in rr] == [("Barkin", "2026-11-09", "里奇蒙聯準會總裁")], rr
    assert rr[0]["topic"] == "The Rooms Driving the Economy" and rr[0]["url"].endswith("barkin_speech_20261109")
    dpage = '<div id="content" class="x"><p>Thank you.</p><p>I think the policy rate should stay restrictive for some time.</p><p>The views expressed are my own.</p>Footer</div>'
    assert "Footer" not in FS.text_of(dpage) and FS.text_of(dpage).startswith("Thank you")
    cal = {"events": [{"type": "Speeches", "month": "2026-11", "days": "13", "time": "7:00 p.m.", "title": "Speech - Vice Chair Philip N. Jefferson",
                       "description": "Productivity", "location": "UCSD"},
                      {"type": "Speeches", "month": "2027-01", "days": "5", "title": "too far"}, {"month": "2026-11", "days": "12"}]}
    up = FS.parse_cal(cal, date(2026, 11, 11))
    assert len(up) == 1 and up[0]["date"] == "2026-11-13"

    import tools.site_fedspeech as S
    assert S._cal_time("2026-11-13", "7:00 p.m.") == "11/14 08:00 台北"
    assert S._role("Speech - Vice Chair for Supervision Michelle W. Bowman") == "監理副主席"
    idx = pd.bdate_range("2026-06-01", "2026-11-10")
    y = pd.Series(3.5 + np.cumsum(np.random.default_rng(1).normal(0, 0.03, len(idx))), index=idx)
    y.iloc[-1] = y.iloc[-2] + 0.15                                                   # a 15bp day
    m = S.yield_move(y, pd.Timestamp("2026-11-10"))
    assert round(m["bp"]) == 15 and m["k"] > 2, m
    assert S.yield_move(y, pd.Timestamp("2026-11-08")) is None                      # weekend: no row

    # upcoming list: real time order (text order puts 12:00 p.m. before 5:00 a.m.), finished talks dropped, no-time talks kept for the day
    from datetime import datetime as _dt
    cal_up = [{"date": "2026-11-13", "time": "10:50 a.m.", "title": "a"}, {"date": "2026-11-13", "time": "7:00 p.m.", "title": "b"},
              {"date": "2026-11-16", "time": "12:00 p.m.", "title": "c"}, {"date": "2026-11-16", "time": "5:00 a.m.", "title": "d"},
              {"date": "2026-11-13", "time": "", "title": "e"}, {"date": "2026-11-12", "time": "", "title": "f"}]
    got = [u["title"] for u in S.upcoming_talks(cal_up, _dt(2026, 11, 13, 17, 50, tzinfo=S.NY))]
    assert got == ["b", "e", "d", "c"], got
    assert [u["title"] for u in S.upcoming_talks(cal_up[:1], _dt(2026, 11, 13, 11, 30, tzinfo=S.NY))] == ["a"]     # within the hour of grace

    S._now = lambda: _dt(2026, 11, 11, 9, 0, tzinfo=S.NY)
    d = {"ts": 1.0, "speeches": [{**it[0], **sc}, {**rg[0], **sc}], "upcoming": up}
    FS.load, real = (lambda: d), FS.load

    class F:
        def get(self, sid):
            return y

    class E:
        fred = F()
    try:
        html = S.sec_fed_speeches(E())
    finally:
        FS.load = real
    assert "Waller" in html and "重點句偏向再收緊" in html and "+15bp，比平常一天大很多" in html, html[:600]
    assert "11/14 08:00 台北" in html
    assert "2 位聯準會官員" in html and "Logan（達拉斯聯準會總裁）" in html and "達拉斯聯準會總裁演講" in html, html[:900]
    for w in ("買進", "賣出", "目標價", "低估", "高估"):
        assert w not in html

    # FRED lags a day: Treasury's same-evening 2-year fills the speech day
    xml = ('<feed><entry><content><m:properties><d:NEW_DATE m:type="Edm.DateTime">2026-11-09T00:00:00</d:NEW_DATE>'
           '<d:BC_1YEAR m:type="Edm.Double">4.1</d:BC_1YEAR><d:BC_2YEAR m:type="Edm.Double">4.56</d:BC_2YEAR></m:properties></content></entry>'
           '<entry><content><m:properties><d:NEW_DATE m:type="Edm.DateTime">2026-11-10T00:00:00</d:NEW_DATE>'
           '<d:BC_2YEAR m:type="Edm.Double">4.73</d:BC_2YEAR></m:properties></content></entry></feed>')
    u = FS.parse_ust2(xml)
    assert u == {"2026-11-09": 4.56, "2026-11-10": 4.73}, u
    lag = y.iloc[:-1]                                                                # FRED ends 11/09
    lag.iloc[-1] = 4.56
    s2, extra = S.with_treasury(lag, u)
    assert extra == {pd.Timestamp("2026-11-10")} and s2.index.is_monotonic_increasing and len(s2) == len(lag) + 1
    assert round(S.yield_move(s2, pd.Timestamp("2026-11-10"))["bp"]) == 17
    assert S.with_treasury(y, u)[1] == set()                                         # FRED already has it: Treasury unused
    d["ust2"] = u
    F.get = lambda self, sid: lag
    FS.load = lambda: d
    try:
        html = S.sec_fed_speeches(E())
    finally:
        FS.load = real
    assert "+17bp" in html and "財政部" in html and "11/10 先用" in html, html[-900:]
    print("test_fed_speeches ok")


if __name__ == "__main__":
    main()


def test_risk_lines_without_rate_words():
    """11-28: Warsh's 11/16 remarks (Board staff AI scenarios) had no rate words, so the card showed only a count."""
    from wsb.data import fed_speeches as F
    sents = ["SI is an entirely new force in economic life and society, and super intelligence demands our attention.",
             "The Board's staff has begun to evaluate various contingencies for AI and super intelligence outcomes.",
             "At one end, SI leads to an increase in productivity and economic gains that are shared broadly.",
             "After significant capital investment and stock market gains, expected returns could turn down and equity valuations "
             "could fall, leading to an economic slowdown and a more notable rise in unemployment.",
             "I'm grateful to Mary and her colleagues for helping to arrange this gathering."]
    r = F.risk_lines(sents)
    assert r["theme"] == "AI" and r["risk"][0].startswith("After significant capital investment"), r


if __name__ == "__main__":
    test_risk_lines_without_rate_words()
    print("ok risk lines")


def test_big_move_line():
    """11-29 (backlog 11-12): a rate talk on a ≥2σ 2-year day gets a 🟡 line, worded 「同一天」."""
    from tools import site_fedspeech as F
    a = {"who": "Christopher J. Waller", "title": "Governor", "date": "2026-11-10", "_mv": {"bp": 17.0, "sig": 6.0, "k": 2.83}}
    b = {"who": "John C. Williams", "title": "President", "date": "2026-11-12", "_mv": {"bp": 3.0, "sig": 6.0, "k": 0.5}}
    t = F.big_move_line([b, a])
    assert t.startswith("🟡") and "+17bp" in t and "2.8 倍" in t and "同一天" in t and "不能直接說是演講造成" in t, t
    assert F.big_move_line([b]) == "" and F.big_move_line([{"_mv": None}]) == ""
    print("ok big move line")


if __name__ == "__main__":
    test_big_move_line()
