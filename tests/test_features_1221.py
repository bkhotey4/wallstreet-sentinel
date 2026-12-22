"""12-21 features: Alpha Vantage fallback for 分析師預期修正 (quarter choice, daily cap, limit note, key never logged, the
card's source line), the earnings-preview calibration (out of sample), and the monthly 長歷史 「今天像／不像」 rewrite flag.
Run: python -m tests.test_features_1221"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp(prefix="wsb_f1221_"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import site_estrev as SE  # noqa: E402
from tools import site_preview as SPV  # noqa: E402
from wsb.data import est_revisions as ER  # noqa: E402
from wsb.data import tenq as TQ  # noqa: E402

TODAY = date(2026, 12, 21)


def _row(d, eps, wk=None, mo=None, n=12, up=3, dn=1, horizon="fiscal quarter"):
    return {"date": d, "horizon": horizon, "eps_estimate_average": str(eps), "eps_estimate_analyst_count": f"{n}.0000",
            "eps_estimate_average_7_days_ago": str(eps if wk is None else wk), "eps_estimate_average_30_days_ago": str(eps if mo is None else mo),
            "eps_estimate_revision_up_trailing_30_days": f"{up}.0000", "eps_estimate_revision_down_trailing_30_days": f"{dn}.0000"}


IBM = {"symbol": "IBM", "estimates": [_row("2027-12-31", 13.26, horizon="fiscal year"), _row("2027-03-31", 2.1474),
                                      _row("2026-12-31", 4.6238, 4.6299, 4.6257, n=20, up=7, dn=8), _row("2026-09-30", 2.8722),
                                      _row("2026-06-30", 2.9331)]}


def test_parse_av():
    p = ER.parse_av(IBM, TODAY)
    assert p == {"fq": "Dec 2026", "eps": 4.6238, "wk": 4.6299, "mo": 4.6257, "up": 7.0, "dn": 8.0, "n": 20.0, "src": "av"}, p
    assert ER.parse_av(IBM, TODAY, nxt=date(2027, 1, 21))["fq"] == "Dec 2026"           # last quarter ending before the report
    assert ER.parse_av(IBM, TODAY, last=date(2026, 10, 20))["fq"] == "Dec 2026"         # first quarter ending after the last report
    # a November quarter already reported on 12-10: without the calendar it would pick the reported quarter
    orcl = {"estimates": [_row("2026-11-30", 1.5), _row("2027-02-28", 1.7)]}
    assert ER.parse_av(orcl, TODAY)["fq"] == "Nov 2026"
    assert ER.parse_av(orcl, TODAY, last=date(2026, 12, 10))["fq"] == "Feb 2027"
    assert ER.parse_av(orcl, TODAY, nxt=date(2027, 3, 12))["fq"] == "Feb 2027"
    try:
        ER.parse_av({"Information": "We have detected your API key as ... standard API rate limit is 25 requests per day."}, TODAY)
        raise AssertionError("limit note must raise")
    except ER.AVLimit:
        pass
    try:
        ER.parse_av({"Error Message": "Invalid API call."}, TODAY)
        raise AssertionError("error must raise")
    except ValueError:
        pass
    assert ER.parse_av({"symbol": "X", "estimates": []}, TODAY) is None
    assert ER.parse_av({"estimates": [_row("2026-12-31", "None")]}, TODAY) is None


def test_queue_order():
    now = time.time()
    days = {"2026-12-30": {"rows": [{"sym": "SOON2"}]}, "2026-12-23": {"rows": [{"sym": "SOON1"}]},
            "2027-02-20": {"rows": [{"sym": "LATER"}]}, "2026-11-01": {"rows": [{"sym": "OLD"}]}}
    d = {"syms": {"FRESH": {"d": "2026-12-18", "src": "av"},                 # AV, 3 days: not due (7)
                  "NQ4": {"d": "2026-12-17"},                                 # Nasdaq-era, 4 days: the view drops it → due
                  "NQ2": {"d": "2026-12-19"},                                 # Nasdaq-era, 2 days: not yet
                  "SOON2": {"d": "2026-12-18", "src": "av"},                  # reporting in 9 days, 3 days old: due (2)
                  "ASKED": {"d": "2026-12-01", "av_try": now - 3600}}}        # asked within the day: skip
    q = ER.av_queue(d, ["FRESH", "NQ4", "NQ2", "LATER", "SOON2", "SOON1", "ASKED", "OLD"], days, TODAY, now)
    assert q[:2] == ["SOON1", "SOON2"], q
    assert set(q[2:]) == {"NQ4", "LATER", "OLD"} and q[2] in ("LATER", "OLD"), q    # never-fetched (999 days) before 4-day-old
    assert "FRESH" not in q and "NQ2" not in q and "ASKED" not in q


def test_av_pass_cap_and_limit():
    calls = []

    async def fake(sym, key):
        calls.append(sym)
        return {"estimates": [_row("2026-12-31", 1.0 + len(calls) / 100, mo=1.0)]}
    orig = ER._av_get
    ER._av_get = fake
    try:
        d = {"syms": {}, "hist": {}, "av": {"day": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).date().isoformat(), "n": 22}}
        ok, bad, lim = asyncio.run(ER.av_pass(d, [f"S{i}" for i in range(10)], {}, "K", gap_s=0))
        assert (ok, bad, lim) == (2, 0, False) and len(calls) == 2 and d["av"]["n"] == 24, (ok, bad, lim, calls, d["av"])
        assert asyncio.run(ER.av_pass(d, [f"S{i}" for i in range(10)], {}, "K", gap_s=0)) == (0, 0, False) and len(calls) == 2
        r = d["syms"]["S0"]
        assert r["src"] == "av" and r["fq"] == "Dec 2026" and r["n"] == 12.0 and d["hist"]["S0"][-1][1] == "Dec 2026"

        async def limited(sym, key):
            return {"Information": "standard API rate limit is 25 requests per day"}
        ER._av_get = limited
        d2 = {"syms": {}, "hist": {}}
        assert asyncio.run(ER.av_pass(d2, ["A", "B", "C"], {}, "K", gap_s=0)) == (0, 0, True)
        assert d2["av"]["n"] == ER.AV_DAY_CAP and "A" not in d2["hist"]

        secret = "SEKRIT123"

        async def boom(sym, key):
            raise ConnectionError(f"500, message='x', url='https://www.alphavantage.co/query?function=EARNINGS_ESTIMATES&symbol={sym}&apikey={key}'")
        ER._av_get = boom
        seen = []

        class H(logging.Handler):
            def emit(self, rec):
                seen.append(rec.getMessage())
        h = H()
        ER.log.addHandler(h)
        ER.log.setLevel(logging.INFO)
        try:
            assert asyncio.run(ER.av_pass({"syms": {}, "hist": {}}, ["A"], {}, secret, gap_s=0)) == (0, 1, False)
        finally:
            ER.log.removeHandler(h)
        assert seen and not any(secret in m for m in seen), seen
    finally:
        ER._av_get = orig


def test_refresh_switches_to_av():
    tmp = Path(tempfile.mkdtemp(prefix="wsb_av_"))
    orig = (ER.FILE, ER._av_get, ER._get, os.environ.get(ER.AV_ENV))
    ER.FILE = tmp / "earn_estrev.json"
    old = time.time() - 4 * 86400
    ER.FILE.write_text(json.dumps({"ts": old, "first": "2026-11-20", "asof": "2026-12-17",
                                   "syms": {f"S{i}": {"eps": 1.0, "fq": "Dec 2026", "d": "2026-12-17", "ts": old} for i in range(12)}, "hist": {}}))
    nq, av = [], []

    async def nq_get(sym, ep):
        nq.append(sym)
        raise TimeoutError("timeout after 20s: https://api.nasdaq.com/api/analyst/x")

    async def av_get(sym, key):
        av.append(sym)
        return {"estimates": [_row("2026-12-31", 1.1, wk=1.05, mo=1.0, n=8)]}
    ER._get, ER._av_get = nq_get, av_get
    os.environ[ER.AV_ENV] = "K"
    gap = ER.AV_GAP_S
    ER.AV_GAP_S = 0
    try:
        syms = [f"S{i}" for i in range(12)]
        d = asyncio.run(ER.refresh(syms, budget_s=120))
        assert len(nq) == 1 and d.get("nq_probe") and d["src"] == "av", (nq, d.get("src"))
        assert 1 <= len(av) <= ER.AV_PER_PASS and d["av"]["n"] == len(av)
        d2 = asyncio.run(ER.refresh(syms, budget_s=120))
        assert len(nq) == 1, "Nasdaq is probed at most every 6 hours"
        assert d2["src"] == "av"
        # no key: back to the plain Nasdaq pass (which fails here and keeps the last data)
        del os.environ[ER.AV_ENV]
        n0 = len(av)
        asyncio.run(ER.refresh(syms, budget_s=5))
        assert len(av) == n0
    finally:
        ER.FILE, ER._av_get, ER._get, ER.AV_GAP_S = orig[0], orig[1], orig[2], gap
        if orig[3] is None:
            os.environ.pop(ER.AV_ENV, None)
        else:
            os.environ[ER.AV_ENV] = orig[3]


def test_view_and_card_av():
    # 12-23: the card compares the data date with the real Taipei date, so the sample data must be dated from the real
    # today, not the fixed TODAY (with TODAY = 12-21 this test started failing on 12-23, two days later, and blocked a publish)
    t0 = (datetime.now(timezone.utc) + timedelta(hours=8)).date()
    syms, hist = {}, {}
    for i in range(14):
        dd = (t0 - timedelta(days=i % 9)).isoformat()                          # AV records up to 8 days old
        syms[f"A{i}"] = {"eps": 2.0 + i / 10, "wk": 2.0 + i / 10, "mo": 1.8 + i / 10, "fq": "Dec 2026", "d": dd, "n": 6, "src": "av", "up": 3, "dn": 1}
    syms["NQ"] = {"eps": 1.0, "wk": 1.0, "mo": 1.0, "fq": "Dec 2026", "d": (t0 - timedelta(days=4)).isoformat(), "n": 6}   # Nasdaq-era, 4 days: dropped
    d = {"syms": syms, "hist": hist, "asof": t0.isoformat(), "first": (t0 - timedelta(days=31)).isoformat(), "ts": time.time(), "cov": [14, 400], "src": "av"}
    v = ER.view(d)
    assert v["available"] and v["n"] == 14 and v["n_av"] == 14 and v["src"] == "av", v
    assert v["h"][30]["up"] == 14
    orig = ER.view
    ER.view = lambda d=None: v
    try:
        html = SE.sec_est_rev(None)
    finally:
        ER.view = orig
    assert "Alpha Vantage" in html and "14／400" in html and "財報日曆" in html, html[:400]
    assert "資料停在" not in html
    assert "Alpha Vantage" in SE.frozen_note("2026-12-10", today=TODAY, src="av")
    assert "Nasdaq" in SE.frozen_note("2026-12-10", today=TODAY)


def _it(dt, outcome, p):
    return {"date": dt, "outcome": outcome, "probs": dict(zip(SPV.OUTS, p))}


def test_calibration():
    # the AI always leans 維持 while 上修 happens most: calibration must learn that only from earlier reports
    outs = (["上修"] * 6 + ["維持"] * 3 + ["下修"]) * 4
    items = [_it(f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", o, (25, 55, 20)) for i, o in enumerate(outs)]
    assert SPV.calib(items[:SPV.CAL_MIN - 1]) is None
    w = SPV.calib(items)
    assert w["n"] == 40 and w["上修"] > 1 > w["維持"], w
    q = SPV.calibrated({"上修": 25, "維持": 55, "下修": 20}, w)
    assert max(q, key=q.get) == "上修" and abs(sum(q.values()) - 100) < 1e-6
    sc = SPV.score_calibrated(items)
    assert sc["n"] == 40 - SPV.CAL_MIN and sc["raw_hits"] < sc["hits"], sc               # the first CAL_MIN have nothing earlier to learn from
    assert sc["stay"] == sum(1 for it in items[SPV.CAL_MIN:] if it["outcome"] == "維持")
    same_day = [_it("2026-05-01", "上修", (25, 55, 20))] * 30                             # nothing scored strictly before: no leak
    assert SPV.score_calibrated(same_day) is None


def test_histlike_due():
    tmp = Path(tempfile.mkdtemp(prefix="wsb_hl_")) / "history.json"
    assert TQ.histlike_due(time.time(), tmp) is None                                      # no file
    tmp.write_text(json.dumps({"updated": "2026-11-07", "patterns": [{"name": "x", "like": "a", "unlike": "b"}]}), encoding="utf-8")
    now = time.mktime(date(2026, 12, 21).timetuple()) + 12 * 3600
    age = TQ.histlike_due(now, tmp)
    assert age is not None and age >= 30, age
    tmp.write_text(json.dumps({"updated": "2026-11-07", "today_updated": "2026-12-15", "patterns": [{"name": "x"}]}), encoding="utf-8")
    assert TQ.histlike_due(now, tmp) is None
    tmp.write_text(json.dumps({"updated": "2026-11-07", "patterns": []}), encoding="utf-8")
    assert TQ.histlike_due(now, tmp) is None


if __name__ == "__main__":
    test_parse_av()
    test_queue_order()
    test_av_pass_cap_and_limit()
    test_refresh_switches_to_av()
    test_view_and_card_av()
    test_calibration()
    test_histlike_due()
    print("test_features_1221: all passed")
