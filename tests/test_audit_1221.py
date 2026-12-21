"""12-21 deep check: the morning brief's earnings list falls back to the site's own calendar cache when Nasdaq blocks scripts,
and the Minneapolis Fed card says so (and its stamp turns ⚠) when the Fed's weekly file stops updating.
Offline.  Run: python -m tests.test_audit_1221"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp(prefix="wss_audit1221_"))
os.environ.setdefault("WSB_OFFLINE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wsb.data import earnings_data as ED  # noqa: E402
from wsb.data import fed_research as FR  # noqa: E402
from wsb.data import street  # noqa: E402


def test_street_fallback():
    day = "2027-01-13"
    ED.F_DAYS.write_text(json.dumps({day: {"ts": 1, "rows": [
        {"sym": "JPM", "name": "JPMorgan Chase", "time": "pre", "fq": "", "fy_q": "2026Q4", "eps_f": 4.85, "n_est": None,
         "eps_ly": None, "mcap": 8.1e11, "src": "finnhub"},
        {"sym": "TINY", "name": "Tiny Co", "time": "after", "eps_f": 0.1, "mcap": 2e9, "src": "finnhub"}]}}), encoding="utf-8")
    street._cache.clear()
    rows = asyncio.run(street.earnings_on(date.fromisoformat(day)))          # WSB_OFFLINE: Nasdaq raises → cache rows
    assert [r["symbol"] for r in rows] == ["JPM", "TINY"]
    assert rows[0]["when"] == "盤前" and rows[1]["when"] == "盤後" and rows[0]["eps_fc"] == 4.85 and rows[0]["quarter"] == "2026Q4"
    imp = street.important(rows, [])
    assert [r["symbol"] for r in imp] == ["JPM"]                              # the ≥50B filter still works on cache rows
    street._cache.clear()
    try:                                                                      # no cache row for the day: the error still shows
        asyncio.run(street.earnings_on(date(2027, 1, 14)))
        raise AssertionError("expected the Nasdaq error")
    except ConnectionError:
        pass
    print("  street fallback ok")


def _mpd(last: date, n: int = 30):
    rows = [[(last - timedelta(days=7 * (n - 1 - i))).isoformat(), 5.0 + i * 0.1, 4.0, -0.15, 0.05, 0.16, -1.3, 0.0] for i in range(n)]
    FR._save({"ts": 1, "mpd": {"sp6m": rows, "sp12m": rows}, "ebp": [["2026-11", 1.0, 0.1, 20.0]]})


def test_mpd_stale():
    from tools import site_slow as SL
    from tools import site_stamp as ST
    _mpd(date.today() - timedelta(days=3))
    h = SL.sec_mpd(None)
    assert "選擇權隱含的大跌機率" in h and "之後沒有新資料" not in h
    _mpd(date(2026, 11, 18) if date.today() > date(2026, 12, 2) else date.today() - timedelta(days=33))
    h = SL.sec_mpd(None)
    assert "之後沒有新資料" in h and "不是本站抓不到" in h
    assert ST.CARD["sec_mpd"] == ["mpd"] and ST.SOURCES["mpd"][3] == 14
    assert ST._mpd_date() == FR.load()["mpd"]["sp6m"][-1][0]
    print("  mpd stale note ok")


def main():
    test_street_fallback()
    test_mpd_stale()
    print("test_audit_1221 ok")


if __name__ == "__main__":
    main()
