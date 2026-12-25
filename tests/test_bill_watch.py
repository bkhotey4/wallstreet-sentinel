"""Bills on the president's desk (12-24: S.6088).  Run: python -m tests.test_bill_watch"""
import tempfile
from datetime import date, datetime
from pathlib import Path

from wsb.data import bill_watch as BW

XML = (Path(__file__).parent / "fixtures" / "bill_s6088.xml").read_text(encoding="utf-8")       # the real file, 12-23 version
VOTES = [{"legis": "S 6088", "topic": "晶片與出口管制", "sym_zh": "費城半導體", "kind": "passage", "result": "Passed", "date": "2026-12-21"},
         {"legis": "H R 11244", "topic": "國防授權", "kind": "passage", "result": "Failed", "date": "2026-12-16"},
         {"legis": "H RES 1691", "topic": "國防授權", "kind": "passage", "result": "Passed", "date": "2026-12-10"},
         {"legis": "H R 7", "topic": None, "kind": "passage", "result": "Passed", "date": "2026-12-10"}]
at = lambda *a: datetime(*a, tzinfo=BW.ET)          # noqa: E731


def _d(**kw):
    w = BW.wanted(VOTES, date(2026, 12, 24))
    assert [x["key"] for x in w] == ["119s6088"]                # failed, simple resolutions and off-topic bills are out
    return {"bills": {w[0]["key"]: {**w[0], **BW.parse(XML), **kw}}}


def test_parse_and_deadline():
    b = BW.parse(XML)
    assert b["presented"] == "2026-12-21" and not b["signed"] and not b["law"] and not b["vetoed"]
    assert b["title"].startswith("Export Controls Modernization Act") and b["updated"].startswith("2026-12-23")
    assert BW.deadline("2026-12-21") == date(2027, 1, 1)         # 22–26, (27 Sunday), 28–31, 1/1
    assert BW.deadline("2026-12-26") == date(2027, 1, 7)         # two Sundays skipped
    assert BW.parse("<html>403</html>") is None and BW.parse("") is None
    assert BW.congress_of("2026-12-21") == 119 and BW.congress_of("2027-01-02") == 119 and BW.congress_of("2027-01-03") == 120


def test_countdown_and_lines():
    d = _d()
    now = at(2026, 12, 24, 10)
    r = BW.items(now, 10, d)
    assert len(r) == 1 and r[0]["et"] == "2027-01-01T23:59" and r[0]["tpe"] == "2027-01-02 12:59" and r[0]["kind"] == "policy"
    assert BW.items(now, 5, d) == [] and BW.items(at(2027, 1, 2, 1), 10, d) == []
    b = d["bills"]["119s6088"]
    assert "晶片出口管制法案（S.6088）" in BW.line_zh(b, now.date()) and "美東 1/1 午夜" in BW.line_zh(b, now.date())
    assert "還沒寫結果" in BW.line_zh(b, date(2027, 1, 3))           # past the window: never guess the outcome
    assert "還沒有送交總統" in BW.line_zh({**b, "presented": ""}, now.date())
    assert BW.items(now, 10, _d(signed="2026-12-24")) == []


def test_alert_steps():
    steps = lambda d, t: [a["step"] for a in BW.alerts(d, t.timestamp())]        # noqa: E731
    assert steps(_d(), at(2026, 12, 24, 10)) == ["desk"] and steps(_d(), at(2026, 12, 29, 10)) == []
    assert steps(_d(), at(2026, 12, 31, 13)) == ["eve"] and steps(_d(), at(2027, 1, 2, 10)) == []
    assert steps(_d(signed="2026-12-28"), at(2026, 12, 28, 18)) == ["law"] and steps(_d(vetoed="2026-12-28"), at(2026, 12, 28, 18)) == ["vetoed"]
    a = BW.alerts(_d(signed="2026-12-28"), at(2026, 12, 28, 18).timestamp())[0]["key"]
    assert a == BW.alerts(_d(signed="2026-12-28", law="2026-12-29"), at(2026, 12, 29, 18).timestamp())[0]["key"]     # one message, not two
    from tools import sec_push as P
    for d, t in ((_d(), at(2026, 12, 24, 10)), (_d(), at(2026, 12, 31, 13)), (_d(signed="2026-12-28"), at(2026, 12, 28, 18)),
                 (_d(vetoed="2026-12-28"), at(2026, 12, 28, 18))):
        e = P.bill_embed(BW.alerts(d, t.timestamp())[0], ["x"])
        assert e["description"].startswith("一句話看懂：") and e["url"].startswith("https://www.congress.gov/")


def test_refresh_keeps_last_copy():
    keep = BW.FILE, BW.SEED
    with tempfile.TemporaryDirectory() as t:
        BW.FILE, BW.SEED = Path(t) / "b.json", Path(t) / "s.json"
        try:
            now = at(2026, 12, 24, 10).timestamp()
            d = BW.refresh(True, now, lambda u: XML, VOTES)
            assert d["bills"]["119s6088"]["presented"] == "2026-12-21" and d["ts"] == now
            d = BW.refresh(True, now + 9e3, lambda u: "", VOTES)            # source down: same copy, old read time
            assert d["bills"]["119s6088"]["read"] == now and d["ts"] == now
        finally:
            BW.FILE, BW.SEED = keep


WH = (Path(__file__).parent / "fixtures" / "wh_bills.xml").read_text(encoding="utf-8")            # real White House notices, Sep–Dec 2026


def test_white_house_notices():
    w = {(x["legis"], x["step"], x["day"]) for x in BW.parse_wh(WH)}
    assert ("S 240", "signed", "2026-10-15") in w and ("S 2403", "signed", "2026-10-15") in w and ("S 195", "signed", "2026-10-09") in w
    assert ("H R 5345", "signed", "2026-10-07") in w and ("S 766", "signed", "2026-10-07") in w                  # both chambers in one title
    assert ("H R 185", "vetoed", "2026-12-16") in w                    # posted 04:58 UTC on 12/17 = 12/16 in Washington
    assert ("H R 2347", "signed", "2026-12-03") in w and not [x for x in w if x[0].startswith("S 6088")]
    assert BW.parse_wh("<html>blocked</html>") == [] and BW.parse_wh("") == []
    b = _d()["bills"]["119s6088"]
    sign = [{"legis": "S 6088", "step": "signed", "day": "2026-12-28", "url": "https://www.whitehouse.gov/x"}]
    assert BW.status(BW.overlay(b, sign), date(2026, 12, 28)) == "signed" and "白宮公告" in BW.line_zh(BW.overlay(b, sign), date(2026, 12, 28))
    assert BW.overlay(b, [{**sign[0], "day": "2024-12-28"}]) == b and BW.overlay(b, [{**sign[0], "legis": "S 608"}]) == b      # an older Congress, another bill
    done = {**b, "vetoed": "2026-12-27"}
    assert BW.overlay(done, sign) == done                              # the official file wins


def test_white_house_refresh():
    keep = BW.FILE, BW.SEED
    signed = WH.replace("Congressional Bill H.R. 11270 Signed", "Congressional Bill S. 6088 Signed")              # the notice as it would read
    with tempfile.TemporaryDirectory() as t:
        BW.FILE, BW.SEED = Path(t) / "a" / "b" / "b.json", Path(t) / "a" / "b" / "c" / "s.json"
        BW.FILE.parent.mkdir(parents=True)
        try:
            now, seen = at(2026, 12, 24, 10).timestamp(), []
            get = lambda feed: lambda u: seen.append(u) or (feed if u == BW.WH_FEED else XML)       # noqa: E731
            d = BW.refresh(True, now, get(WH), VOTES)
            assert BW.status(d["bills"]["119s6088"], date(2026, 12, 24)) == "waiting" and seen.count(BW.WH_FEED) == 1
            BW.refresh(False, now + 300, get(signed), VOTES)
            assert seen.count(BW.WH_FEED) == 1                         # inside 15 minutes: not read again
            d = BW.refresh(False, now + 1000, get(signed), VOTES)      # the slow file is not due yet, the notice is
            assert d["bills"]["119s6088"]["signed"] == "2026-12-23" and [a["step"] for a in BW.alerts(d, now + 1000)] == ["law"]
            BW.refresh(False, now + 3000, get(""), VOTES)
            assert seen.count(BW.WH_FEED) == 2                         # nothing waiting any more: stop reading
            assert BW.load()["bills"]["119s6088"]["signed"] == "2026-12-23"
        finally:
            BW.FILE, BW.SEED = keep


def test_health_when_notices_unreadable():
    from tools import sys_health as H
    now = at(2026, 12, 25, 10).timestamp()
    assert "白宮公告讀不到" in H.bill_issues({**_d(), "wh_ts": now - 4 * 3600}, now)[0]["text"]
    assert H.bill_issues({**_d(), "wh_ts": now - 900}, now) == [] and H.bill_issues({**_d(signed="2026-12-25"), "wh_ts": 0}, now) == []
    assert H.bill_issues({}, now) == []


def test_said_is_not_signed():
    b = _d(said={"date": "2026-12-24", "zh": "川普說會簽", "src": "路透", "url": "https://x"})["bills"]["119s6088"]
    assert BW.status(b, date(2026, 12, 25)) == "waiting" and "12/24 川普說會簽（路透）；說了不等於簽了" in BW.line_zh(b, date(2026, 12, 25))
    assert "說會簽" not in BW.line_zh({**b, "signed": "2026-12-28"}, date(2026, 12, 28))


def test_cards():
    from tools import site_events as SE
    r = BW.items(at(2026, 12, 24, 10), 10, _d())[0]
    h = SE._bill_tile({**r, "ts": 1, "days": 9})
    assert "說了不等於簽了" not in h
    r2 = BW.items(at(2026, 12, 24, 10), 10, _d(said={"date": "2026-12-24", "zh": "川普說會簽", "src": "路透", "url": "https://x/1"}))[0]
    h2 = SE._bill_tile({**r2, "ts": 1, "days": 9})
    assert "川普說會簽" in h2 and "https://x/1" in h2 and h2.count("<div") == h2.count("</div>")
    assert "總統簽署或否決的期限" in h and "12/21 送交總統" in h and "01-02 12:59" in h


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("ok test_bill_watch")
