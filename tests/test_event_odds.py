"""重大事件的市場定價：從每天到期的價平波動拆出事件日的波動、記錄、對答案、卡片用詞（2026-12-18）。
Run: PYTHONPATH=. python tests/test_event_odds.py"""
from __future__ import annotations

import json
import math
import pathlib
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wsb.analytics import event_odds as EO  # noqa: E402
from wsb.analytics import implied_dist as I  # noqa: E402

TMP = pathlib.Path(tempfile.mkdtemp())
EO.LOG_FILE = TMP / "evo.json"
BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]
NOW = datetime(2026, 12, 18, 15, 0, tzinfo=timezone.utc)          # Fri 10:00 New York
BASE_SD, EVENT_SD = 0.009, 0.025                                     # ordinary session 0.9 %, CPI day 2.5 % (sd)
CPI = date(2027, 1, 13)
HOL = {"2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15"}


def _one(extra=None):
    """Synthetic SPX term: one expiry every weekday, total variance grows BASE_SD² a session plus the event days' extra."""
    extra = extra or {CPI: EVENT_SD ** 2 - BASE_SD ** 2}
    term, w = {}, 0.0
    d = date(2026, 12, 18)
    while d < date(2027, 2, 26):
        d += timedelta(days=1)
        if d.weekday() >= 5 or d.isoformat() in HOL:
            continue
        w += BASE_SD ** 2 + extra.get(d, 0.0)
        T = ((datetime(d.year, d.month, d.day, 21, 0, tzinfo=timezone.utc) - NOW).total_seconds()) / 86400 / 365
        term[d.isoformat()] = [round(T, 7), round(math.sqrt(w / T), 5)]
    return {"asof": NOW.strftime("%Y-%m-%d %H:%M UTC"), "term": term}


def test_event_variance_is_isolated():
    dates = {"cpi": ["2026-12-10", CPI.isoformat()], "fomc": ["2027-02-17"], "nfp": ["2027-01-08"]}
    hist = {"cpi": {"recent": {"mean": 1.1, "med": 0.9, "n": 36, "big": 40.0}, "all": {"mean": 0.9}}}
    v = EO.build(_one(), dates, hist, NOW)
    assert [r["day"] for r in v["rows"]] == ["2027-01-08", "2027-01-13"], [r["day"] for r in v["rows"]]   # 02-17 is > 50 days out
    cpi = v["rows"][1]["mkt"]
    assert abs(cpi["sd"] - EVENT_SD) < 2e-4, cpi
    assert abs(cpi["exp_abs"] - EVENT_SD * math.sqrt(2 / math.pi) * 100) < 0.02
    assert abs(cpi["prem"] - EVENT_SD / BASE_SD) < 0.05 and abs(v["base_abs"] - BASE_SD * math.sqrt(2 / math.pi) * 100) < 0.01
    assert abs(cpi["p1"] - 2 * (1 - EO._ncdf(0.01 / EVENT_SD))) < 0.01
    nfp = v["rows"][0]["mkt"]                                            # no extra priced on the jobs day → ordinary
    assert abs(nfp["prem"] - 1.0) < 0.02, nfp
    import tools.site_event_odds as S
    lead = S.lead(v)
    assert "非農就業" in lead and "±0.72%" in lead and "沒有特別替這天加價" in lead and "1/13" in lead and "2.8 倍" in lead, lead
    v["rows"] = v["rows"][1:]                                              # CPI first: medians 1.69 % vs 0.9 % → market prices more
    lead = S.lead(v)
    assert "2.8 倍" in lead and "市場 ±1.69%" in lead and "市場押得比較大" in lead, lead
    assert EO.sessions(date(2026, 12, 24), date(2026, 12, 28)) == 1 and EO.sessions(date(2026, 12, 31), date(2027, 1, 4)) == 1


def test_ledger_and_scoring():
    dates = {"cpi": [CPI.isoformat()]}
    hist = {"cpi": {"recent": {"mean": 1.1, "n": 36, "big": 40.0}}}
    v = EO.build(_one(), dates, hist, NOW)
    lg: dict = {}
    EO.record(lg, v)
    assert list(lg) == ["cpi|2027-01-13"] and lg["cpi|2027-01-13"]["hist_p1"] == 0.4
    late = dict(v, asof="2027-01-13 14:00 UTC")                         # 09:00 New York, after the 08:30 release
    lg2: dict = {}
    EO.record(lg2, late)
    assert lg2 == {}
    idx = pd.bdate_range("2027-01-04", "2027-01-20")
    px = pd.Series(np.linspace(7000, 7100, len(idx)), index=idx)
    px.loc["2027-01-13"] = px.loc["2027-01-12"] * 0.97                   # −3 % on CPI day
    EO.resolve(lg, px, date(2027, 1, 20))
    assert abs(lg["cpi|2027-01-13"]["act"] + 3.0) < 1e-6
    st = EO.stats(lg)
    assert st["n"] == 1 and st["beat"] == 1 and st["base_no"] == 0 and st["brier_hist"] == round((0.4 - 1) ** 2, 3)


def test_calendar_dates_fill_next_year():
    from wsb.analytics import macro_events as ME
    from wsb.data import econcal as EC
    real = (EC.load, EC._fomc_cached)
    try:
        EC.load = lambda: {"2027-01-08": {"rows": [{"name": "Nonfarm Payrolls", "actual": "", "consensus": "", "previous": "64K"}]},
                           "2027-01-13": {"rows": [{"name": "CPI", "actual": "", "consensus": "0.3%", "previous": "0.2%"}]}}
        EC._fomc_cached = lambda: [{"date": "2027-01-27", "sep": False, "start": "2027-01-26"}]
        got = EO.calendar_dates()
    finally:
        EC.load, EC._fomc_cached = real
    assert got["fomc"] == ["2027-01-27"] and "2027-01-13" in got["cpi"] and "2027-01-08" in got["nfp"], got
    EC.load, EC._fomc_cached = (lambda: {}), (lambda: [])
    try:
        got = EO.calendar_dates()                                          # Nasdaq empty: BLS official dates still there
    finally:
        EC.load, EC._fomc_cached = real
    assert "2027-01-13" in got["cpi"] and "2027-01-08" in got["nfp"], got
    assert ME is not None


def test_real_fixture_and_card():
    fx = json.loads((ROOT / "tests" / "fixtures" / "samples_1217" / "cboe_trim.json").read_text(encoding="utf-8"))
    one = I.build_one("_SPX", fx["_SPX"], datetime(2026, 12, 17, 12, 25, tzinfo=timezone.utc))
    assert set(one["term"]) == {"2026-12-24", "2027-01-15"} and all(0 < x[1] < 1 for x in one["term"].values())
    v = EO.build(one, {"cpi": ["2027-01-13"]}, {}, datetime(2026, 12, 17, 12, 25, tzinfo=timezone.utc))
    assert v["rows"] and v["rows"][0]["mkt"] is None                     # two expiries only: no ordinary-day estimate
    import tools.site_event_odds as S
    v2 = EO.build(_one(), {"cpi": [CPI.isoformat()], "fomc": ["2026-12-30"]}, {}, NOW)
    v2["stats"] = {"n": 0, "pending": 1}
    html = S.lead(v2) + "".join(S._row(r) for r in v2["rows"]) + S.score_block(v2["stats"]) + S.NOTE
    for w in BANNED:
        assert w not in html, w
    import tools.site_track as STK
    assert STK.event_odds_row()["zh"].startswith("重大事件的市場定價")


def test_event_clock_countdown_has_cpi_and_jobs():
    """12-19 audit: FRED's release dates stopped at 12-10 / 12-04 and the overview countdown showed no CPI or jobs report."""
    from wsb.analytics import event_clock as CLK
    from wsb.data import econcal as EC
    real = (CLK.load, EC.load, EC._fomc_cached)

    class _M:
        def series(self, sym):
            raise KeyError(sym)

    class _E:
        market = _M()
        econ = None
    try:
        CLK.load = lambda: {"cpi": ["2026-11-10", "2026-12-10"], "nfp": ["2026-11-06", "2026-12-04"], "ts": 1}
        EC.load, EC._fomc_cached = (lambda: {}), (lambda: [])
        v = CLK.build(_E(), datetime(2026, 12, 19, 9, 0, tzinfo=CLK.ET))
    finally:
        CLK.load, EC.load, EC._fomc_cached = real
    nxt = {r["key"]: (r["next"] or "")[:10] for r in v["events"]}
    assert nxt["cpi"] == "2027-01-13" and nxt["nfp"] == "2027-01-08", nxt
    assert CLK._short({"cpi": ["2026-12-10"], "nfp": ["2027-02-05"]}, date(2026, 12, 19))       # FRED list too short: ask daily
    assert not CLK._short({"cpi": ["2027-02-11"], "nfp": ["2027-02-05"]}, date(2026, 12, 19))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
    print("all event-odds tests passed")
