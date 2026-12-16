"""12-16: the BOJ's 12/18 decision was missing from the countdown; dates come from the BOJ's own schedule table."""
from __future__ import annotations

import pathlib
import sys
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wsb.data import boj_meetings as B  # noqa: E402

PAGE = """<h2 id="p2026">2026</h2><table><caption class="non-caption">Table : 2026</caption><thead><tr><th>Date of MPM</th></tr></thead>
<tbody><tr><td><a href="/x.pdf">Jan. 22 (Thurs.), 23 (Fri.) [PDF 171KB]</a></td><td>-</td></tr>
<tr><td><a href="/y.pdf">Sept. 17 (Thurs.), 18 (Fri.) [PDF 204KB]</a></td><td>-</td></tr>
<tr><td>Dec. 17 (Thurs.), 18 (Fri.)</td><td>-</td><td>Dec. 28 (Mon.)</td><td>Jan. 27 (Wed.), 2027</td></tr></tbody></table>
<table><caption class="non-caption">Table : 2027</caption><tbody><tr><td>Jan. 21 (Thurs.), 22 (Fri.)</td></tr>
<tr><td>Apr. 30 (Fri.), May 1 (Sat.)</td></tr></tbody></table>"""


def test_parse_and_next():
    got = B.parse_page(PAGE)
    assert got == {"2026": ["2026-01-23", "2026-09-18", "2026-12-18"], "2027": ["2027-01-22", "2027-05-01"]}, got
    st = {"years": got, "url": B.URL}
    assert B.next_decision(st, datetime(2026, 12, 16).date())["date"] == "2026-12-18"
    assert B.next_decision(st, datetime(2026, 12, 19).date())["date"] == "2027-01-22"
    assert B.next_decision({"years": {}}, datetime(2026, 12, 16).date()) is None


def test_upcoming_row():
    from tools import site_events as E
    tpe = timezone(timedelta(hours=8))
    st = {"years": {"2026": ["2026-12-18"]}, "url": B.URL}
    rows = E.jp_items(datetime(2026, 12, 16, 10, tzinfo=tpe), 3, boj=st)
    assert rows and rows[0]["tpe"].startswith("2026-12-18") and rows[0]["date_only"] and rows[0]["kind"] == "jp_macro", rows
    assert E.jp_items(datetime(2026, 12, 10, 10, tzinfo=tpe), 3, boj=st) == []
    from tools import site_event_board as EB
    assert "jp_macro" in EB.AUTO_KINDS


if __name__ == "__main__":
    test_parse_and_next()
    print("ok test_parse_and_next")
    test_upcoming_row()
    print("ok test_upcoming_row")
