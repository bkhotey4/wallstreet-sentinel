"""Missing sessions inside Yahoo's bulk download (12-24: 202 US stocks had no 12-22).  Run: python -m tests.test_bar_holes"""
import asyncio

import numpy as np
import pandas as pd

from wsb.data import bar_holes as BH
from wsb.data import stocks as ST

IDX = pd.to_datetime(["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23"])
D = pd.Timestamp("2026-12-22")
AFTER = pd.Timestamp("2026-12-22 16:00", tz="America/New_York").timestamp() + 3600


def _new():
    return pd.DataFrame({"CDNS": [322.16, 324.33, 322.41, np.nan, 278.68], "SNPS": [474.32, 480.88, 472.57, np.nan, 422.41],
                         "OPTU": [1.0, 1.1, 1.2, 1.3, 1.4], "2330.TW": [2300.0, 2125.0, 2195.0, 2145.0, 2065.0]}, IDX)


def _old(scale=1.0):
    return pd.DataFrame({"CDNS": np.array([322.16, 324.33, 322.41, 277.71]) * scale}, IDX[:4])


def test_find():
    assert BH.find(_new()) == {D: ["CDNS", "SNPS"]}
    x = _new()
    x.loc[D, "OPTU"] = np.nan                              # the whole US market blank on a day the calendar says was open
    assert BH.find(x)[D] == ["CDNS", "SNPS", "OPTU"]
    i = pd.to_datetime(["2026-11-25", "2026-11-26", "2026-11-27"])
    assert BH.find(pd.DataFrame({"CDNS": [1.0, np.nan, 2.0], "2330.TW": [1.0, 2.0, 3.0]}, i)) == {}      # Thanksgiving
    assert BH.find(pd.DataFrame({"0700.HK": [1.0, np.nan, 2.0], "2330.TW": [1.0, 2.0, 3.0]}, i)) == {}   # nobody traded in HK
    assert BH.find(pd.DataFrame({"JPY=X": [1.0, np.nan, 2.0], "CDNS": [1.0, 2.0, 2.0]}, IDX[:3])) == {}   # FX keeps its own days
    x = _new()
    x.loc[IDX[-1], "CDNS"] = np.nan                        # the newest bar not there yet is lateness, not a hole
    assert BH.find(x) == {D: ["SNPS"]}


def test_repair_from_old_then_fetch():
    asked = []

    def fetch(names):
        asked.append(names)
        return pd.DataFrame({"SNPS": [474.32, 480.88, 472.57, 422.10, 422.41]}, IDX)
    out, left, n = BH.repair(_new(), _old(scale=2.0), AFTER, fetch)          # old cache on another price basis
    assert asked == [["SNPS"]] and left == {} and n == 2
    assert abs(out.at[D, "CDNS"] - 277.71) < 1e-6 and out.at[D, "SNPS"] == 422.10
    assert abs((out["CDNS"].iloc[-1] / out["CDNS"].iloc[-2] - 1) * 100 - 0.349) < 0.01        # one day's move again
    # a bar cached while the market was still open is a live price, not a close
    out, left, _ = BH.repair(_new(), _old(), AFTER - 3 * 3600, None)
    assert np.isnan(out.at[D, "CDNS"]) and "CDNS" in left[D] and BH.spans_hole(out, left, "CDNS")


def test_refresh_keeps_the_day():
    p = ST.StockPrices.__new__(ST.StockPrices)
    long = pd.bdate_range(end="2026-12-16", periods=30)
    pad = lambda f: pd.concat([pd.DataFrame({c: np.full(30, float(f[c].iloc[0])) for c in f}, long), f])   # noqa: E731
    p.close, p.volume, p.ts, p.holes = pad(_old()), pad(_old()), AFTER, {}
    keep = ST._download, ST.all_symbols, ST._FILE, ST.pd.to_pickle, ST.os.replace
    ST._download = lambda s, period: (pad(_new()), pad(_new())) if period != "1mo" else (pd.DataFrame(), pd.DataFrame())
    ST.all_symbols = lambda: ["CDNS", "SNPS", "OPTU", "2330.TW"]
    ST.pd.to_pickle, ST.os.replace = (lambda *a, **k: None), (lambda *a, **k: None)
    try:
        asyncio.run(p.refresh(force=True))
        assert abs(p.close.at[D, "CDNS"] - 277.71) < 1e-6 and abs(p.volume.at[D, "CDNS"] - 277.71) < 1e-6
        assert p.holes == {D: ["SNPS"]}                    # nothing had it: said so, and asked again sooner
        every = float(ST.cfg().get("refresh_hours", 3)) * 3600
        import time
        assert time.time() - p.ts > every - 1900
    finally:
        ST._download, ST.all_symbols, ST._FILE, ST.pd.to_pickle, ST.os.replace = keep


def test_newest_session_late():
    now = pd.Timestamp("2026-12-24 04:00", tz="UTC").timestamp()                       # 7 h after the 12-23 US close
    us = pd.DataFrame({"CDNS": [322.41, 277.71, np.nan], "SNPS": [472.57, 422.10, np.nan], "2330.TW": [2195.0, 2145.0, 2065.0]}, IDX[2:])
    assert BH.late(us, now) == ["CDNS", "SNPS"]
    assert BH.late(us, pd.Timestamp("2026-12-23 18:00", tz="UTC").timestamp()) == []     # session still open: 12-22 is the newest close
    ok = us.assign(SNPS=[472.57, 422.10, 422.41], NVDA=[1.0, 1.0, 1.0])
    assert BH.late(ok, now) == []                                                        # one name behind: halted, not a late file
    got = pd.DataFrame({"CDNS": [322.41, 277.71, 278.68], "SNPS": [472.57, 422.10, 422.41]}, IDX[2:])
    out, left = BH.catch_up(us.iloc[:2], now, lambda names: got)                         # the row itself may be absent
    assert left == [] and out.at[IDX[-1], "CDNS"] == 278.68 and np.isnan(out.at[IDX[-1], "2330.TW"])
    out, left = BH.catch_up(us, now, lambda names: pd.DataFrame())
    assert left == ["CDNS", "SNPS"]


def test_newest_session_kept_from_cache():
    """12-31: from about 00:45 Taipei the bulk file has no 12-30 bar for the Taiwan names; the cache saved at 20:00 has it."""
    i = pd.to_datetime(["2026-12-28", "2026-12-29", "2026-12-30"])
    now = pd.Timestamp("2026-12-30 17:00", tz="UTC").timestamp()                       # 01:00 Taipei on 12-31
    new = pd.DataFrame({"2330.TW": [2100.0, 2110.0], "2317.TW": [200.0, 201.0], "CDNS": [280.0, 281.0]}, i[:2])
    old = pd.DataFrame({"2330.TW": [2100.0, 2110.0, 2150.0], "2317.TW": [100.0, 100.5, 102.0], "CDNS": [280.0, 281.0, 290.0]}, i)
    asked, real = [], BH.F.closed_days
    BH.F.closed_days = lambda mk, y: frozenset({"2026-12-25"}) if mk == "tw" else real(mk, y)     # the official file is not in a test's data folder

    def fetch(names):
        asked.append(names)
        return pd.DataFrame()
    saved = pd.Timestamp("2026-12-30 20:00", tz="Asia/Taipei").timestamp()
    noon = pd.Timestamp("2026-12-30 12:00", tz="Asia/Taipei").timestamp()              # a cache saved mid-session has a live price
    try:
        out, left = BH.catch_up(new, now, fetch, old, saved)
        n_asked = len(asked)
        out2, left2 = BH.catch_up(new, now, fetch, old, noon)
    finally:
        BH.F.closed_days = real
    assert left == [] and n_asked == 0 and out.at[i[2], "2330.TW"] == 2150.0
    assert abs(out.at[i[2], "2317.TW"] - 204.0) < 1e-9                                 # on the new download's price basis
    assert np.isnan(out.at[i[2], "CDNS"])                                              # New York is still trading: no close yet
    assert left2 == ["2330.TW", "2317.TW"] and len(asked) == 1 and i[2] not in out2.index


def test_health_line():
    from tools import sys_health as H
    n = H.HOLE_MIN
    cl = pd.DataFrame({f"S{i}": [1.0, 1.0, 1.0, np.nan, 1.0] for i in range(n)} | {"OPTU": [1.0] * 5}, IDX)
    got = H.hole_issues(cl)
    assert len(got) == 1 and "12/22" in got[0]["text"] and str(n) in got[0]["text"]
    assert H.hole_issues(cl.iloc[:, 1:]) == [] and H.hole_issues(None) == []


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("ok test_bar_holes")
