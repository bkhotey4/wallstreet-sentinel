"""USD/TWD official close (wsb.data.twd_official): the strip and the numbers dashboard follow 台北外匯收盤, not Yahoo's
offshore bar.  12-01 audit: the site said 32.87 −0.4% (台幣升) while 11/30's official close was 收貶.
Run: python -m tests.test_twd_official"""
from datetime import datetime, timezone

import pandas as pd

from wsb.data import twd_official as TWD

ROWS = [["2026-11-25", 33.10], ["2026-11-26", 32.947], ["2026-11-27", 32.90], ["2026-11-30", 32.98]]


def utc(s: str) -> datetime:                    # Taipei = UTC+8
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def test_parse_picks_nt_column():
    j = {"meta": {"last_updated": "2026-12-01"},
         "data": {"structure": {"Table1": [{"data": "日圓JPY/USD"}, {"data": "新臺幣NTD/USD"}, {"data": "人民幣CNY/USD"}]},
                  "dataSets": [["20261127", "155.2", "32.900", "7.10"], ["20261130", "156.0", "32.980", "7.11"],
                               ["20261126", "-", "-", "7.09"], ["bad", "1", "2", "3"]]}}
    assert TWD.parse(j) == [["2026-11-27", 32.9], ["2026-11-30", 32.98]], TWD.parse(j)
    j["data"]["structure"]["Table1"][1]["data"] = "港幣HKD/USD"            # no NT$ column: first column, rejected by range
    assert TWD.parse(j) == []


def test_before_open_shows_official_close():
    yahoo = {"price": 32.87, "prev": 33.00, "chg_pct": -0.39, "asof": "2026-12-01"}
    q = TWD.apply(yahoo, ROWS, now=utc("2026-12-01T00:31:00"))           # 08:31 Taipei, Tuesday
    assert q["price"] == 32.98 and q["asof"] == "2026-11-30" and q["src"] == "official", q
    assert q["chg_pct"] > 0                                                # 收貶: USD/TWD up, as 中央社 reported


def test_in_session_live_against_official():
    yahoo = {"price": 32.90, "prev": 33.00, "chg_pct": -0.3, "asof": "2026-12-01"}
    q = TWD.apply(yahoo, ROWS, now=utc("2026-12-01T03:00:00"))           # 11:00 Taipei
    assert q["price"] == 32.90 and q["prev"] == 32.98 and q["prev_from"] == "official", q
    assert abs(q["chg_pct"] - (32.90 / 32.98 - 1) * 100) < 1e-9
    assert "11/30" in q["src_label"]
    done = ROWS + [["2026-12-01", 32.91]]                                   # today's close published (16:24)
    q = TWD.apply(yahoo, done, now=utc("2026-12-01T08:30:00"))
    assert q["price"] == 32.91 and q["prev"] == 32.98 and q["src"] == "official", q


def test_holiday_and_weekend_keep_last_close():
    yahoo = {"price": 32.80, "prev": 32.85, "chg_pct": -0.15, "asof": "2026-11-26"}
    rows = [["2026-11-24", 33.0]] + ROWS[:1]                               # 11-26 close not published: market shut
    q = TWD.apply(yahoo, rows, now=utc("2026-11-26T04:00:00"), closed={"2026-11-26": "休市"})
    assert q["src"] == "official" and q["asof"] == "2026-11-25", q
    q = TWD.apply(yahoo, ROWS[:3], now=utc("2026-11-28T04:00:00"))       # Saturday
    assert q["price"] == 32.90 and q["asof"] == "2026-11-27"


def test_stale_file_or_no_file_keeps_yahoo():
    yahoo = {"price": 32.87, "prev": 33.0, "chg_pct": -0.39, "asof": "2026-12-20"}
    assert TWD.apply(yahoo, ROWS, now=utc("2026-12-20T03:00:00")) == yahoo
    assert TWD.apply(yahoo, [], now=utc("2026-12-01T03:00:00")) == yahoo
    s = pd.Series([33.0, 32.9], index=pd.to_datetime(["2026-12-18", "2026-12-19"]))
    assert TWD.overlay(s, ROWS, now=utc("2026-12-20T03:00:00")).equals(s)
    old = {"price": 30.1, "prev": 30.0, "chg_pct": 0.33, "asof": "2025-03-05"}   # a fixture far from the official file
    assert TWD.apply(old, ROWS, now=utc("2026-12-01T03:00:00")) == old


def test_overlay_dashboard_matches_strip():
    idx = pd.to_datetime(["2026-11-24", "2026-11-25", "2026-11-27", "2026-11-28", "2026-11-30", "2026-12-01"])
    s = pd.Series([33.2, 33.19, 32.97, 32.95, 33.00, 32.87], index=idx)   # Yahoo: no 11-26 bar, a Saturday bar
    o = TWD.overlay(s, ROWS, now=utc("2026-12-01T00:31:00"))
    assert list(o.index.strftime("%Y-%m-%d")) == ["2026-11-24", "2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30"], o
    assert o.iloc[-1] == 32.98 and o.iloc[-2] == 32.90
    q = TWD.apply({"price": 32.87, "prev": 33.0, "chg_pct": -0.39, "asof": "2026-12-01"}, ROWS, now=utc("2026-12-01T00:31:00"))
    assert abs((o.iloc[-1] / o.iloc[-2] - 1) * 100 - q["chg_pct"]) < 1e-9
    o = TWD.overlay(s, ROWS, now=utc("2026-12-01T03:00:00"))              # in session: today's live bar stays
    assert o.index[-1] == pd.Timestamp("2026-12-01") and o.iloc[-1] == 32.87 and o.iloc[-2] == 32.98


def test_market_q_and_series_use_official():
    from wsb.data.market import MarketData
    import time
    m = MarketData.__new__(MarketData)
    idx = pd.to_datetime(["2026-11-27", "2026-11-30"])
    m.history = pd.DataFrame({"TWD=X": [32.97, 33.0]}, index=idx)
    m.quotes = {"TWD=X": {"price": 32.87, "prev": 33.0, "chg_pct": -0.39, "asof": "2026-11-30"}}
    m.__dict__["_twd_cache"] = (time.time(), ROWS)
    m.__dict__["_twc_cache"] = (time.time(), {})

    class _Frozen(datetime):                     # 12-09: MarketData passes no `now`, so the real clock ran past the
        @classmethod                             # fixture's 7-day staleness guard and the test began failing a week on
        def now(cls, tz=None):
            return utc("2026-12-01T00:31:00").astimezone(tz) if tz else utc("2026-12-01T00:31:00")
    real, TWD.datetime = TWD.datetime, _Frozen
    try:
        q = m.q("TWD=X")
        s = m.series("TWD=X")
    finally:
        TWD.datetime = real
    assert q.get("src_label"), q                                          # official close or live vs it, never raw Yahoo
    assert s.loc["2026-11-30"] == 32.98 and s.loc["2026-11-26"] == 32.947


def test_parse_day_open_data_file():
    j = [{"日期": "20261204", "NTD_USD": "32.981"}, {"日期": "20261208", "NTD_USD": "32.979"},
         {"日期": "20261207", "NTD_USD": "32.955"}, {"日期": "bad", "NTD_USD": "32.9"},
         {"日期": "20261209", "NTD_USD": "-"}, {"日期": "20261210", "NTD_USD": "1.23"}, "junk"]
    assert TWD.parse_day(j) == [["2026-12-04", 32.981], ["2026-12-07", 32.955], ["2026-12-08", 32.979]]
    assert TWD.parse_day({"error": "x"}) == [] and TWD.parse_day(None) == []


def test_merge_daily_wins_and_fills_the_backfill_gap():
    back = [["2026-11-27", 32.935], ["2026-11-30", 32.946]]              # BP01D01 stopped at 11-30
    day = [["2026-11-30", 32.950], ["2026-12-01", 32.943], ["2026-12-08", 32.979]]
    assert TWD.merge(day, back) == [["2026-11-27", 32.935], ["2026-11-30", 32.950],
                                    ["2026-12-01", 32.943], ["2026-12-08", 32.979]]
    assert TWD.merge([], back) == back and TWD.merge(day, []) == day


def test_daily_rows_keep_the_official_close_live_after_a_week():
    # 12-09 before the open: with BP01D01 alone (ends 11-30) the 7-day guard fell back to Yahoo; with the daily file it shows 12-08
    rows = TWD.merge([["2026-12-07", 32.955], ["2026-12-08", 32.979]], ROWS)
    q = TWD.apply({"price": 32.80, "prev": 32.9, "chg_pct": -0.3, "asof": "2026-12-08"}, rows, now=utc("2026-12-09T00:30:00"))
    assert q.get("src_label") and q["price"] == 32.979, q
    q = TWD.apply({"price": 32.80, "prev": 32.9, "chg_pct": -0.3, "asof": "2026-12-08"}, ROWS, now=utc("2026-12-09T00:30:00"))
    assert not q.get("src_label"), q                                    # BP01D01 alone: stale → Yahoo kept


def main():
    for f in (test_parse_picks_nt_column, test_before_open_shows_official_close, test_in_session_live_against_official,
              test_holiday_and_weekend_keep_last_close, test_stale_file_or_no_file_keeps_yahoo,
              test_overlay_dashboard_matches_strip, test_market_q_and_series_use_official,
              test_parse_day_open_data_file, test_merge_daily_wins_and_fills_the_backfill_gap,
              test_daily_rows_keep_the_official_close_live_after_a_week):
        f()
        print("ok", f.__name__)


if __name__ == "__main__":
    main()
