"""12-27: China's official PMI (12/31 09:30) was in no countdown.  Offline.  Run: python -m tests.test_cn_relcal"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

os.environ.setdefault("WSB_OFFLINE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import site_events as SE  # noqa: E402
from tools.site_event_board import auto_events  # noqa: E402
from wsb.data import cn_relcal as C  # noqa: E402

D = "……"


def _tr(cells):
    return "<tr>" + "".join(f"<td><p>{c}</p></td>" for c in cells) + "</tr>"


PMI = ["31/Sat", D, "4/Wed Note5</p><p>31/Tue", "30/Thu", "31/Sun", "30/Tue", "31/Fri", "31/Mon", "30/Wed", "31/Sat", "30/Mon", "31/Thu"]
CPI = ["9/Fri", "11/Wed", "9/Mon", "10/Fri", "11/Mon", "10/Wed", "9/Thu", "9/Sun", "9/Wed", "14/Wed", "9/Mon", "8/Wed"]     # 12/8 is a Tuesday
PAGE = "<table>" + _tr(["4", "Monthly Report on Purchasing Managers’ Index (PMI)"] + PMI) + _tr(["9:30"] * 11) \
    + _tr(["5", "Monthly Report on Consumer Price Index (CPI)"] + CPI) + _tr(["9:30"] * 12) \
    + _tr(["9", "National Economic Performance", "19/Mon"]) + "</table>"
INDEX = '<a href="./202512/t1.html" title="x">1.Regular Press Release Calendar of NBS in 2026</a>'


def test_parse():
    rows = C.parse(PAGE, 2026)
    pmi = [r for r in rows if r["key"] == "cn_pmi"]
    assert len(pmi) == 12 and pmi[-1] == {"key": "cn_pmi", "date": "2026-12-31", "time": "09:30", "period": "2026-12"}, pmi
    assert [(r["date"], r["period"]) for r in pmi if r["date"][5:7] == "03"] == [("2026-03-04", "2026-02"), ("2026-03-31", "2026-03")]
    cpi = [r for r in rows if r["key"] == "cn_cpi"]
    assert len(cpi) == 11 and cpi[0]["period"] == "2025-12", cpi       # the row whose weekday does not match is dropped
    assert not any(r["key"] == "cn_activity" for r in rows)            # a short row is skipped, not guessed
    assert C.year_pages(INDEX) == {2026: C.INDEX + "202512/t1.html"}


def test_trailing_empty_cell_and_unreadable_table():
    """12-31: the 2027 table (posted 12-29) ends each row with an empty cell, so every row was skipped without a word."""
    page27 = PAGE.replace("</tr>", "<td></td></tr>")
    assert C.parse(page27, 2026) == C.parse(PAGE, 2026) and len(C.parse(page27, 2026)) == 23
    with tempfile.TemporaryDirectory() as tmp:
        f0, s0 = C.FILE, C.SEED
        C.FILE, C.SEED = Path(tmp) / "c.json", Path(tmp) / "s.json"
        try:
            now = datetime(2026, 12, 31, 11, 0, tzinfo=C.TPE)
            idx = INDEX + '<a href="./202612/t2.html" title="x">1.Regular Press Release Calendar of NBS in 2027</a>'
            d = C.refresh(True, lambda u: idx if u == C.INDEX else PAGE if u.endswith("t1.html") else "<table></table>", now.timestamp())
            assert d["bad"] == ["2027"] and d["next"] - now.timestamp() == C.RETRY
            assert any("看不懂" in x for x in C.missing([], now, 7, d))
        finally:
            C.FILE, C.SEED = f0, s0


def test_refresh_and_items():
    with tempfile.TemporaryDirectory() as tmp:
        f0, s0 = C.FILE, C.SEED
        C.FILE, C.SEED = Path(tmp) / "c.json", Path(tmp) / "s.json"
        try:
            now = datetime(2026, 12, 27, 11, 0, tzinfo=C.TPE)
            d = C.refresh(True, lambda u: INDEX if u == C.INDEX else PAGE, now.timestamp())
            assert list(d["years"]) == ["2026"] and C.write_seed(C.SEED) == 23
            it = C.items(now, 7, d)
            assert len(it) == 1 and it[0]["tpe"] == "2026-12-31 09:30" and it[0]["et"] == "2026-12-30T20:30", it
            assert it[0]["zh"] == "中國 12 月官方採購經理人指數（PMI）"

            def boom(u):
                raise OSError("blocked")
            C.FILE.unlink()                                                # a cloud machine that cannot read the page
            assert C.items(now, 7, C.refresh(True, boom, now.timestamp())) == it
            assert C.missing([], now, 4, d) == ["中國 12 月官方採購經理人指數（PMI） 2026-12-31"]
            assert C.missing(it, now, 7, d) == ["中國國家統計局 2027 年發布日程還沒讀到"]      # the window reaches a year with no table
            assert C.missing(it, now, 4, d) == []
            tiles = SE.cn_tiles(now, d)
            assert tiles[0]["days"] == 4 and "50" in SE._cn_tile(tiles[0]) and "台北" in SE._cn_tile(tiles[0])
            assert auto_events(it, [])
        finally:
            C.FILE, C.SEED = f0, s0


if __name__ == "__main__":
    test_parse()
    test_trailing_empty_cell_and_unreadable_table()
    test_refresh_and_items()
    print("ok")
