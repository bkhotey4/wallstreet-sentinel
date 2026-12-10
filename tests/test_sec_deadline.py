"""12-08: a tracked company's late-filing notice puts its extended deadline on the 72-hour list.  Run: python -m tests.test_sec_deadline"""
from datetime import datetime

from tools import site_events as E

SCAN = {"hits": [
    {"ticker": "NVDA", "form": "NT 10-Q", "date": "2026-12-04"},
    {"ticker": "NVDA", "form": "NT 10-Q", "date": "2026-12-04"},          # duplicate hit → one row
    {"ticker": "BIOM", "form": "NT 10-Q", "date": "2026-12-07"},          # not tracked
    {"ticker": "XYZ", "form": "NT 10-K", "date": "2026-11-30"},           # 10-K: 15 days → 12-15
    {"ticker": "OLD", "form": "NT 10-Q", "date": "2026-11-20"},           # deadline passed
    {"ticker": "NVDA", "form": "8-K", "date": "2026-12-05"},
]}


def main():
    now = datetime(2026, 12, 8, 11, 0, tzinfo=E.TPE)
    rows = E.deadline_items(now, 3, scan=SCAN, tracked={"NVDA", "XYZ", "OLD"})
    assert [(r["sym"], r["et"][:10]) for r in rows] == [("NVDA", "2026-12-09")], rows
    assert rows[0]["approx"] and "最晚約" in rows[0]["zh"] and rows[0]["tpe"] == "2026-12-10 06:30", rows
    rows = E.deadline_items(now, 10, scan=SCAN, tracked={"NVDA", "XYZ", "OLD"})
    assert [(r["sym"], r["et"][:10]) for r in rows] == [("NVDA", "2026-12-09"), ("XYZ", "2026-12-15")], rows
    assert E.deadline_items(now, 3, scan={}, tracked={"NVDA"}) == []
    # 12-10: the report is in → no countdown; asked about the report itself (10-Q), from the notice's date on
    asked = []
    assert E.deadline_items(now, 3, scan=SCAN, tracked={"NVDA"}, filed=lambda *a: asked.append(a) or True) == []
    assert asked == [(None, "10-Q", "2026-12-04")], asked
    r = {**rows[0], "key": "sec_deadline", "ts": 1, "days": 1}
    html = E._deadline_tile(r)
    assert "12b-25" in html and "2026-12-04" in html, html
    for bad in ("買進", "賣出", "目標價"):
        assert bad not in html
    print("ok test_sec_deadline")


if __name__ == "__main__":
    main()
