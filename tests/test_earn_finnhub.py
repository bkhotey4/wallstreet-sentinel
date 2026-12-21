"""財報日曆第二來源（Finnhub）與 earn_cal.json：解析、合併規則、沒有金鑰不動、公開檔篩選（不連網）。"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def main() -> None:
    from wsb.data import earn_finnhub as FH
    from tools import site_earn_cal as SEC_CAL
    from wsb.data import earn_public as EP

    today = date(2026, 12, 21)
    js = {"earningsCalendar": [
        {"symbol": "MU", "date": "2026-12-17", "hour": "amc", "year": 2027, "quarter": 1, "epsEstimate": 38.0, "epsActual": 39.93,
         "revenueEstimate": 6.2e10, "revenueActual": 6.36e10},
        {"symbol": "FDX", "date": "2026-12-22", "hour": "amc", "year": 2027, "quarter": 2, "epsEstimate": 4.1, "epsActual": None},
        {"symbol": "BRK.B", "date": "2026-12-22", "hour": "bmo", "epsEstimate": None},
        {"symbol": "TINY", "date": "2026-12-22", "hour": "", "epsEstimate": 0.01},
        {"symbol": "FDX", "date": "2026-12-22", "hour": "amc"},                       # duplicate row → kept once
        {"symbol": "", "date": "2026-12-22"}, {"symbol": "X", "date": "bad"}]}
    info = FH.meta({}, [{"sym": "FDX", "name": "FedEx", "mcap": 6.5e10, "ind": "工業", "sub": "Air Freight"}],
                   {"MU": {"name": "Micron", "mcap": 1.2e11}})
    got = FH.parse(js, info)
    assert sorted(got) == ["2026-12-17", "2026-12-22"], got
    mu = got["2026-12-17"][0]
    assert mu["time"] == "after" and mu["name"] == "Micron" and mu["mcap"] == 1.2e11 and mu["src"] == "finnhub"
    assert mu["surprise"] == round((39.93 - 38.0) / 38.0 * 100, 2) and mu["fy_q"] == "2027Q1"
    d22 = {r["sym"]: r for r in got["2026-12-22"]}
    assert set(d22) == {"FDX", "BRK-B", "TINY"} and d22["BRK-B"]["time"] == "pre" and d22["TINY"]["time"] == ""
    assert d22["FDX"]["name"] == "FedEx" and d22["TINY"]["name"] == "TINY" and d22["TINY"]["mcap"] is None
    print("parse ok")

    # merge: settled Nasdaq day untouched; future stale Nasdaq rows replaced; SEC rows kept; old name / n_est carried over
    days = {
        "2026-12-10": {"ts": 1, "final": True, "rows": [{"sym": "ORCL", "name": "Oracle", "mcap": 5e11, "eps": 1.9}]},
        "2026-12-17": {"ts": 1, "final": False, "rows": [{"sym": "MU", "name": "Micron Technology", "mcap": 1.1e11, "n_est": 20},
                                                         {"sym": "ACN", "name": "Accenture", "src": "sec", "mcap": 2e11}],
                       "src_fallback": "sec"},
        "2026-12-23": {"ts": 1, "final": False, "rows": [{"sym": "MOVED", "name": "Moved Co", "mcap": 3e10}]},
    }
    cover = ["2026-12-10", "2026-12-17", "2026-12-22", "2026-12-23"]
    n = FH.merge(days, got, cover, today, 100.0)
    assert days["2026-12-10"]["rows"][0]["sym"] == "ORCL" and days["2026-12-10"]["ts"] == 1          # settled Nasdaq day kept
    d17 = {r["sym"]: r for r in days["2026-12-17"]["rows"]}
    assert set(d17) == {"MU", "ACN"} and d17["MU"]["n_est"] == 20 and d17["MU"]["name"] == "Micron"   # finnhub name wins over old
    assert d17["ACN"]["src"] == "sec" and days["2026-12-17"]["src_fallback"] == "sec"
    assert days["2026-12-17"]["final"] is True and days["2026-12-17"]["src"] == "finnhub"   # 4 days old → settled
    assert {r["sym"] for r in days["2026-12-22"]["rows"]} == {"FDX", "BRK-B", "TINY"}
    assert days["2026-12-23"]["rows"] == [] and days["2026-12-23"]["final"] is False      # the company moved off that day
    assert n == 3, n
    assert FH.merge(days, got, cover, today, 200.0) == 0                                # same answer again → nothing changed
    # a settled day that Finnhub already wrote is refreshed again (not protected like a Nasdaq day)
    days["2026-12-10"] = {"ts": 1, "final": True, "src": "finnhub", "rows": [{"sym": "ORCL"}]}
    FH.merge(days, {"2026-12-10": [{"sym": "ORCL", "name": "Oracle", "src": "finnhub", "eps": 2.0}]}, ["2026-12-10"], today, 300.0)
    assert days["2026-12-10"]["rows"][0]["eps"] == 2.0
    print("merge ok")

    assert FH.windows(date(2026, 12, 11), date(2026, 12, 25)) == [
        (date(2026, 12, 11), date(2026, 12, 17)), (date(2026, 12, 18), date(2026, 12, 24)), (date(2026, 12, 25), date(2026, 12, 25))]
    assert FH.surprise(1.0, 0) is None and FH.surprise(None, 1.0) is None and FH.surprise(-0.5, -1.0) == 50.0

    os.environ.pop("FINNHUB_API_KEY", None)
    before = {"2026-12-22": {"ts": 1, "rows": []}}
    assert asyncio.run(FH.fill(before, today, 10, 45)) == (0, 0, 0) and before == {"2026-12-22": {"ts": 1, "rows": []}}
    print("no key ok")

    # Mixed provenance: retained SEC and Nasdaq rows are independent of the provider.
    # A provider refresh cannot mark the public calendar fresh or lend it metadata.
    now = 1_800_000_000.0
    cal = {
        "2026-12-17": {"ts": now - 7200, "rows": [{"sym": "MU", "mcap": 1.2e11}]},
        "2026-12-22": {"ts": now - 3600, "src": "finnhub", "rows": [
            {"sym": "FHONLY", "src": "Finnhub", "mcap": 9e12, "eps": 99, "eps_f": 98},
            {"sym": "AMBIGUOUS", "mcap": 8e12},
            {"sym": "ACN", "src": "sec", "mcap": 2e11, "eps": 2.1},
            {"sym": "OTHER", "src": "unknown", "mcap": 9e12},
        ]},
        "2026-12-23": {"ts": now - 7200, "rows": [
            {"sym": "FDX", "time": "after", "eps_f": 4.1},
            {"sym": "SMR", "mcap": 1e9},
            {"sym": "TINY", "mcap": 1e8},
        ]},
        "2026-12-24": {"ts": now, "rows": [{"sym": "RAW", "src": "finnhub", "eps_f": 123, "mcap": 1e12}]},
        "2027-01-30": {"ts": now, "rows": [{"sym": "AAPL", "mcap": 4e12}]},
    }
    pub = SEC_CAL.build(cal, today, info, ["SMR"], now=now)
    assert set(pub["days"]) == {"2026-12-22", "2026-12-23"}
    r22 = {r["sym"]: r for r in pub["days"]["2026-12-22"]}
    assert set(r22) == {"ACN"} and r22["ACN"]["eps"] == 2.1
    r23 = {r["sym"]: r for r in pub["days"]["2026-12-23"]}
    assert set(r23) == {"FDX", "SMR"} and r23["SMR"]["curated"]
    assert r23["FDX"]["name"] == "FedEx" and r23["FDX"]["mcap_b"] == 65.0 and r23["FDX"]["ind"] == "工業"
    assert r23["FDX"]["time"] == "盤後" and pub["sources"] == ["Nasdaq", "SEC 8-K"]
    assert pub["stale"] is False and pub["today_et"] == "2026-12-21"
    assert pub["fresh"] == SEC_CAL.datetime.fromtimestamp(now - 7200, SEC_CAL.TPE).strftime("%Y-%m-%d %H:%M 台北")
    assert SEC_CAL.build(cal, today, info, [], now=now + 40 * 3600)["stale"] is True
    mixed = SEC_CAL.build({"2026-12-22": cal["2026-12-22"]}, today, now=now)
    assert mixed["fresh"] is None and mixed["stale"] and mixed["sources"] == ["SEC 8-K"]
    restricted = SEC_CAL.build({"2026-12-24": cal["2026-12-24"]}, today, now=now)
    assert restricted["days"] == {} and restricted["sources"] == [] and restricted["fresh"] is None and restricted["stale"]
    assert cal["2026-12-22"]["rows"][0]["eps"] == 99 and cal["2026-12-22"]["src"] == "finnhub"
    assert EP.public_rows(EP.public_rows(cal)) == EP.public_rows(cal)
    # Exercise the actual public-file entry point and verify private cache isolation.
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        private = root / "earn_days.json"
        private.write_text(json.dumps(cal), encoding="utf-8")
        assert EP.load_days(private) == cal
        with EP.public_calendar():
            assert EP.cache_path(private).name == "earn_days_public.json"
            assert EP.load_days(private) == EP.public_rows(cal)
        assert EP.cache_path(private) == private
        with patch("wsb.config.DATA_DIR", root), patch("wsb.data.econcal.us_today", return_value=today), \
             patch("wsb.data.stocks.universe", return_value={"us": {"symbols": {"SMR": []}}}), \
             patch.object(FH, "_lists_us", return_value=[{"sym": "FDX", "mcap": 6.5e10}]), \
             patch.object(FH, "_known", return_value={}):
            written = SEC_CAL.write(root)
        assert written == json.loads((root / "earn_cal.json").read_text(encoding="utf-8"))
        assert written["sources"] == ["Nasdaq", "SEC 8-K"] and "2026-12-24" not in written["days"]
        assert json.loads(private.read_text(encoding="utf-8")) == cal
    print("earn_cal public source boundary ok")


if __name__ == "__main__":
    main()
