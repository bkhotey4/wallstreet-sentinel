"""財報新聞稿原文：候選名單、申報篩選、附件挑選、HTML 轉文字，不連網。Run: python -m tests.test_earn_releases"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wsb.data import earn_releases as ER  # noqa: E402


def test_pieces():
    days = {"2026-11-17": {"rows": [{"sym": "NVDA", "mcap": 4e12}, {"sym": "TINY", "mcap": 1e9}]},
            "2026-11-10": {"rows": [{"sym": "OLD", "mcap": 1e12}]}}
    assert [c["sym"] for c in ER.candidates(days, "2026-11-18")] == ["NVDA"]
    assert [c["sym"] for c in ER.candidates(days, "2026-11-18", extra=["TINY"])] == ["NVDA", "TINY"]
    js = {"filings": {"recent": {"form": ["8-K", "8-K", "6-K", "10-Q"], "items": ["2.02,9.01", "5.02", "", ""],
                                 "filingDate": ["2026-11-17", "2026-11-16", "2026-11-15", "2026-11-17"],
                                 "accessionNumber": ["a", "b", "c", "d"], "primaryDocument": ["x.htm"] * 4}}}
    assert [f["acc"] for f in ER.recent_filings(js, "2026-11-14")] == ["a", "c"]
    idx = {"directory": {"item": [{"name": "nvda-8k.htm", "size": "9000"}, {"name": "q3fy27pr-ex991.htm", "size": "50000"}]}}
    assert ER.pick_exhibit(idx) == "q3fy27pr-ex991.htm"
    assert ER.pick_exhibit({"directory": {"item": [{"name": "a.htm", "size": "10"}, {"name": "b.htm", "size": "99"}]}}) == "b.htm"
    assert ER.pick_exhibit({"directory": {"item": [{"name": "d264008d6k.htm", "size": "9000"}]}}, "6-K") is None   # cover only
    t = ER.to_text("<html><style>x{}</style><p>Revenue&nbsp;was $57.0 billion</p><p>up 62%</p></html>")
    assert t == "Revenue was $57.0 billion\nup 62%"
    # 12-05 CIBC: a 6-K whose exhibit 99.1 is the auditor's report is not a results release
    body = " ".join(["Net income was strong this quarter."] * 30)
    assert not ER.looks_like_release("EX-99.1 Exhibit 99.1 Independent auditor’s report To the shareholders " + body)
    assert ER.looks_like_release("CIBC announces fourth quarter and fiscal 2026 results. " + body)
    assert not ER.looks_like_release("short")
    # 12-06 CIBC again: the next 6-K exhibit 99.1 was a one-page earnings-coverage ratio, not the release
    cov = ("EX-99.1 Exhibit 99.1 CANADIAN IMPERIAL BANK OF COMMERCE Earnings Coverage on Subordinated Indebtedness as at "
           "October 31, 2026 Interest requirements based on subordinated indebtedness were $337 million " + "x " * 400)
    assert not ER.looks_like_release(cov, "6-K")
    assert not ER.looks_like_release("Report of foreign private issuer. " + "board " * 600, "6-K")   # long but no results words
    assert ER.looks_like_release("CIBC announces fourth quarter and fiscal 2026 results. " + body * 3, "6-K")
    assert ER.looks_like_release("Revenue was $1.2 billion this quarter. " + "word " * 120)          # 8-K keeps the old bar


def test_guide_map():
    """美股財報日曆: the company's own next-quarter range from its last release; old releases and year guidance are skipped."""
    from tools import site_econ as S
    rel = {"TXN|2026-10-21": {"sym": "TXN", "date": "2026-10-21", "guide": [
               {"metric": "revenue", "period": "next_q", "lo": 4.22, "hi": 4.58, "single": False, "cur": "USD", "unit": "B"},
               {"metric": "revenue", "period": "year", "lo": 17.0, "hi": 17.0, "single": True, "cur": "USD", "unit": "B"}]},
           "TXN|2026-07-21": {"sym": "TXN", "date": "2026-07-21", "guide": [
               {"metric": "revenue", "period": "next_q", "lo": 5.65, "hi": 6.15, "single": False, "cur": "USD", "unit": "B"}]},
           "OLD|2026-05-01": {"sym": "OLD", "date": "2026-05-01", "guide": [
               {"metric": "gross_margin", "period": "next_q", "lo": 40, "hi": 40, "single": True, "unit": "%"}]}}
    g = S.guide_map(rel, today="2026-12-04")
    assert g == {"TXN": "營收 $4.22–4.58B（10-21 財報）"}, g



if __name__ == "__main__":
    test_guide_map()
    print("ok test_guide_map")
    test_pieces()
    print("ok test_pieces")
