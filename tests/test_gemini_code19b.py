"""Gemini CODE batch 19, second pass (2026-12-06): next-report EPS pick, US-date aging, atomic auction cache, and the
stat.gov.tw old-snapshot retry + field-by-field merge.
Run: python -m tests.test_gemini_code19b"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date

os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp(prefix="wsb_g19b_"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wsb.analytics.sector_companies import next_revs  # noqa: E402
from wsb.data import earn_release, ust_auctions  # noqa: E402,F401  (import check)


def test_next_revs_skips_reported_quarter():
    snap = {"NVDA|2026-12-01": [["2026-11-20", 1.0]], "NVDA|2027-02-24": [["2026-12-05", 1.2]],
            "AMD|2026-12-10": [["2026-12-05", 0.9]]}
    assert next_revs(snap, {"NVDA"}, date(2026, 12, 6)) == [["2026-12-05", 1.2]]
    assert next_revs({"NVDA|2026-12-01": [["2026-11-20", 1.0]]}, {"NVDA"}, date(2026, 12, 6)) == []
    assert next_revs(snap, {"AMD"}, date(2026, 12, 6)) == [["2026-12-05", 0.9]]
    assert next_revs({}, {"X"}, date(2026, 12, 6)) == []


def _page(title, months):
    import html
    import json
    data = [{"Date": f"{m[:4]}/{int(m[5:])}/1", "Value": "1.5"} for m in months]
    return '<input id="ContentPlaceHolder1_hidChartData" value="%s">' % html.escape(json.dumps([{"Title": title, "data": data}]))


def test_tw_stat_retries_old_snapshot_and_merges():
    from wsb.data import tw_macro2 as T
    calls = {}
    now_ym = T._tpe_today().isoformat()[:7]

    def get(url):
        calls[url] = calls.get(url, 0) + 1
        if "t.5" in url:   # first copy is the stale 2024-08 snapshot, second is current
            return _page("工業生產指數", ["2024-08"] if calls[url] == 1 else ["2024-08", now_ym])
        return ""
    rows = T.fetch_stat(get=get)
    assert any(r.get("ip") for r in rows if r["ym"] == now_ym)
    m = T.merge_rows([{"ym": "2026-10", "cpi_yoy": 2.3, "ip": 151.3}], [{"ym": "2026-10", "ip": 151.4}, {"ym": "2026-11", "fxres": 589.6}])
    assert m == [{"ym": "2026-10", "cpi_yoy": 2.3, "ip": 151.4}, {"ym": "2026-11", "fxres": 589.6}]


def test_tw_wage_retries_old_snapshot():
    """12-07: the wage page (same server) fell back to a 2024-07 snapshot; retry keeps the newest copy."""
    from wsb.data import tw_macro2 as T
    now_ym = T._tpe_today().isoformat()[:7]
    n = {"c": 0}

    def get(url):
        n["c"] += 1
        return _page("經常性薪資", ["2024-07"] if n["c"] == 1 else ["2024-07", now_ym])
    rows = T.fetch_wage(get=get)
    assert rows[-1]["ym"] == now_ym and n["c"] == 2


if __name__ == "__main__":
    test_tw_stat_retries_old_snapshot_and_merges()
    test_tw_wage_retries_old_snapshot()
    test_next_revs_skips_reported_quarter()
    print("ok test_gemini_code19b")
