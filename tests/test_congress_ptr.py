"""國會議員交易申報（眾議院 PTR）：索引、交易解析（保留版面與壓平兩種）、第一次執行不通知、挑哪些要送、卡片文字（不連網）。
Fixtures are cut from real House Clerk data (via day-trader-skill's test fixtures, MIT).
Run: python -m tests.test_congress_ptr"""
from __future__ import annotations

import pathlib
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wsb.data import congress_ptr as CG  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "congress"


def _txt(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


def test_index():
    rows = CG.parse_index((FX / "2026FD.zip").read_bytes(), 2026)
    assert rows and all(r["url"].endswith(r["doc"] + ".pdf") for r in rows)
    assert [r["filed"] for r in rows] == sorted((r["filed"] for r in rows), reverse=True)
    assert CG.parse_index(b"not xml", 2026) == []
    assert CG.iso("8/21/2026") == "2026-08-21" and CG.iso("6/17/27") == "2027-06-17" and CG.iso("13/40/2026") is None


def test_parse_layout():
    rows = CG.parse_text(_txt("ptr-20035143.txt"), "2026-08-21")
    assert len(rows) == 7
    be = rows[0]
    assert (be["ticker"], be["kind"], be["type"], be["owner"], be["date"]) == ("BE", "ST", "P", "SP", "2026-07-24")
    assert (be["low"], be["high"], be["days"]) == (1_000_001, 5_000_000, 28)
    assert "Bloom Energy" in be["asset"] and "(BE)" not in be["asset"] and "Purchased 10,000 shares" in be["desc"]
    assert rows[1]["kind"] == "OP" and rows[-1]["ticker"] is None                 # the LLC investment has no ticker
    sells = CG.parse_text(_txt("ptr-20035562-excerpt.txt"), "2026-10-28")
    assert sells[0]["ticker"] == "BRK.B" and sells[0]["type"] == "S (partial)"


def test_parse_flat():
    """pypdf without layout: every space collapsed. The fallback still finds the tickers, dates and full ranges."""
    flat = " ".join(_txt("ptr-20035143.txt").split())
    rows = CG.parse_text(flat, "2026-08-21")
    assert len(rows) >= 6 and {r["ticker"] for r in rows} == {"BE", "INTC"}
    assert rows[0]["low"] == 1_000_001 and rows[0]["high"] == 5_000_000 and rows[0]["type"] == "P"
    assert CG.parse_text("", None) == []


def test_first_run_and_todo():
    idx = CG.parse_index((FX / "2026FD.zip").read_bytes(), 2026)
    today = date(2026, 10, 14)
    st: dict = {}
    assert CG.merge(st, idx, today) == []                                        # first run: everything is old, nothing to read
    assert all(v["base"] for v in st["filings"].values())
    new = {"doc": "99999999", "name": "Nancy Pelosi", "last": "Pelosi", "district": "CA11", "filed": "2026-10-13", "year": 2026,
           "url": CG.PTR_URL.format(y=2026, doc="99999999")}
    old = dict(new, doc="99999998", filed="2026-09-01")                         # new to us, but filed long ago
    need = CG.merge(st, [new, old] + idx, today)
    assert [v["doc"] for v in need] == ["99999999"]
    st["filings"]["99999999"]["rows"] = CG.parse_text(_txt("ptr-20035143.txt"), "2026-10-13")
    watch = {"INTC": "英特爾"}
    t = CG.todo(st, watch, {}, today)
    assert len(t) == 1 and t[0]["key"] == "cg:99999999"
    assert {r["ticker"] for r in t[0]["hit"]} == {"BE", "INTC"}                 # BE: not watched, but ≥ $250,001
    assert CG.todo(st, watch, {"cg:99999999": 1.0}, today) == []                 # already sent
    st["filings"]["99999999"]["rows"] = CG.parse_text(_txt("ptr-20035562-excerpt.txt"), "2026-10-13")
    assert CG.todo(st, {}, {}, today) == []                                      # small trades in stocks nobody watches


def test_embed():
    rows = CG.parse_text(_txt("ptr-20035143.txt"), "2026-10-13")
    item = {"doc": "1", "name": "Nancy Pelosi", "district": "CA11", "filed": "2026-10-13", "url": "https://x/1.pdf", "key": "cg:1",
            "hit": [r for r in rows if r["ticker"]]}
    e = CG.embed([item], {"INTC": "英特爾"})
    assert "Nancy Pelosi" in e["title"] and "BE" in e["title"] and "INTC" in e["title"]
    d = e["description"]
    assert "英特爾（INTC）" in d and "配偶買進" in d and "$1,000,001–$5,000,000" in d and "交易後 81 天才申報（超過 45 天期限）" in d
    assert "不是內線" in d and len(d) <= 4000 and len(e["title"]) <= 256


def test_sec_push_block_has_no_shadowed_datetime():
    """12-13 PC run: run_once imports datetime locally further down, so using `datetime` in the congress block raised
    UnboundLocalError every round (swallowed by its try).  The block must not name `datetime`."""
    src = (ROOT / "tools" / "sec_push.py").read_text(encoding="utf-8")
    a = src.index("國會議員交易申報（眾議院 PTR）")
    b = src.index("congress PTR check failed")
    assert "datetime" not in src[a:b]


def test_parse_plain_mode_after():
    """pypdf plain mode: the transaction follows its asset.  Reading it the pdftotext way put JPM on T's sale (12-13 PC run)."""
    txt = ("Name: Hon. A Member\nID Owner Asset Transaction\nType\nDate Notification\nDate\nAmount Cap.\nGains >\n$200?\n"
           "AT&T Inc. (T) [ST]\nS 11/03/2026 11/05/2026 $1,001 - $15,000\nF S : New\n"
           "JPMorgan Chase & Co. Common\nStock (JPM) [ST]\nP 11/04/2026 11/05/2026 $15,001 - $50,000\nF S : New\n"
           "SP Amazon.com, Inc. - Common Stock\n(AMZN) [ST]\nP 11/20/2026 11/24/2026 $1,001 - $15,000\nF S : New\n")
    rows = CG.parse_text(txt, "2026-12-01")
    got = [(r["ticker"], r["type"], r["date"], r["low"], r["high"], r["owner"]) for r in rows]
    assert got == [("T", "S", "2026-11-03", 1001, 15000, ""), ("JPM", "P", "2026-11-04", 15001, 50000, ""),
                   ("AMZN", "P", "2026-11-20", 1001, 15000, "SP")], got


def test_parse_real_plain_filings():
    """pypdf plain-mode text of four real December 2026 PTRs (first page; NUL bytes as in the PDF), read on the home PC."""
    def rows(name):
        return [(r["owner"], r["ticker"], r["kind"], r["type"], r["date"], r["low"], r["high"])
                for r in CG.parse_text(_txt(name), "2026-12-10", "plain")]
    assert rows("plain-20038015-taylor.txt") == [("", "T", "ST", "S", "2026-12-09", 1001, 15000)] * 2 + \
        [("", "JPM", "ST", "P", "2026-12-09", 1001, 15000)] * 2
    assert rows("plain-20037961-kelly.txt") == [("SP", None, "GS", "P", "2026-11-18", 50001, 100000),
                                                ("SP", "MCD", "ST", "S", "2026-11-12", 1001, 15000)]
    sal = rows("plain-20037940-salazar-p1.txt")
    assert [r[1] for r in sal] == ["MMM", "MMM", "AMZN", "AMZN", "AAPL", "AAPL"] and all(r[3] == "P" for r in sal)
    assert rows("plain-20037975-cohen.txt") == [("", None, "GS", "P", "2026-11-25", 250001, 500000)]
    names = [r["asset"] for r in CG.parse_text(_txt("plain-20038015-taylor.txt"), None, "plain")]
    assert names[0] == "AT&T Inc." and names[2] == "JP Morgan Chase & Co. Common Stock"       # no subholding text leaks in
    # Treasury bills and municipal bonds have no ticker: never a message, even at $250,001+
    st = {"filings": {"1": {"doc": "1", "name": "Steve Cohen", "filed": "2026-12-03", "base": False, "url": "u",
                            "rows": CG.parse_text(_txt("plain-20037975-cohen.txt"), "2026-12-03", "plain")}}}
    assert CG.todo(st, {}, {}, date(2026, 12, 4)) == []


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
