"""SEC 人事申報警報（建置端）：8-K 清單解析、離職／任命判斷、翻頁到上次看過的地方、保留 3 天（不連網）。"""
from __future__ import annotations

import asyncio
import pathlib
import tempfile

ENTRY = """<entry>
<title>8-K - {name} ({cik:010d}) (Filer)</title>
<link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{acc}-index.htm"/>
<summary type="html">
 &lt;b&gt;Filed:&lt;/b&gt; 2026-11-12 &lt;b&gt;AccNo:&lt;/b&gt; {acc} &lt;b&gt;Size:&lt;/b&gt; 153 KB
&lt;br&gt;Item {item}: Something
&lt;br&gt;Item 9.01: Financial Statements and Exhibits
</summary>
<updated>{upd}</updated>
<id>urn:tag:sec.gov,2008:accession-number={acc}</id>
</entry>"""


def feed(*es):
    return "<feed>" + "".join(ENTRY.format(**e) for e in es) + "</feed>"


def main() -> None:
    from wsb.data import sec_officers as S
    S.FILE = pathlib.Path(tempfile.mkdtemp()) / "s.json"
    nv = {"name": "NVIDIA CORP", "cik": 1045810, "acc": "0001045810-26-000082", "item": "5.02", "upd": "2026-11-12T08:52:41-05:00"}
    ot = {"name": "SMALL CO", "cik": 99, "acc": "0000000099-26-1", "item": "5.02", "upd": "2026-11-12T08:50:00-05:00"}
    pr = {"name": "NVIDIA CORP", "cik": 1045810, "acc": "0001045810-26-000081", "item": "7.01", "upd": "2026-11-12T08:40:00-05:00"}
    rows = S.parse_feed(feed(nv, ot, pr))
    nv_url = "https://www.sec.gov/Archives/edgar/data/1045810/0001045810-26-000082/0001045810-26-000082-index.htm"
    assert rows[0] == {"cik": "1045810", "ts": 1794491561, "acc": "0001045810-26-000082", "items": ["5.02", "9.01"],
                       "url": "https://www.sec.gov/Archives/edgar/data/1045810/0001045810-26-000082/0001045810-26-000082-index.htm"}, rows[0]

    head = ("Item 5.02. Departure of Directors or Certain Officers; Election of Directors; Appointment of Certain Officers; "
            "Compensatory Arrangements of Certain Officers. ")
    doc = ("<html><p>" + head + "</p><p>On November 11, 2026, the Board accepted the resignation of Jen-Hsun Huang, as "
           "President, Chief Executive Officer and member of the Board, effective immediately.</p><p>Item 9.01. Exhibits</p></html>")
    k0 = S.kind(S._text(doc)); assert (k0["what"], k0["seat"]) == ("離職", "執行長"), k0
    # Marvell 11/12: three new directors; a bio mentions a past CEO job and the heading says "Departure" — still 董事任命
    mr = (head + "On November 11, 2026 the Board of Directors approved the appointments of Donna Morris, Douglas Bettinger and "
          "Sasan Goodarzi to the Board. Mr. Goodarzi was Chief Executive Officer of Intuit.")
    assert S.kind(mr) == {"what": "任命", "seat": "董事"}, S.kind(mr)
    assert S.kind(head.replace("5.02.", "5.02:") + "Appointment of Chief Operating Officer. The Board appointed Ann Lee as Chief "
                  "Operating Officer.") == {"what": "任命", "seat": "營運長"}
    # Home Depot 11/17 (primary text, shortened): a planned succession — no red flags (it got three wrong ones on 11-17)
    hd = (head + "On November 13, 2026, Edward P. Decker, Chair of the Board, concluded his temporary medical leave and resumed "
          "his duties as Chair of the Company's Board. In connection with Mr. Decker's return from Leave, the Board determined "
          "that the interim Office of the CEO structure will conclude as of the Effective Date, and Mr. McPhail's designation as "
          "interim principal executive officer will cease. In connection with the Board's ongoing executive succession process, "
          "the Board and Mr. Decker agreed that Mr. Decker will step down as President and CEO of the Company, effective as of "
          "the Effective Date, and that Mr. Decker will continue to serve as Chair of the Board to support the leadership "
          "transition. Mr. McPhail has been appointed CEO of the Company.")
    assert S.kind(hd) == {"what": "離職", "seat": "執行長", "flags": []}, S.kind(hd)
    nvr = (head + "On November 11, 2026, the Board accepted the resignation of Jen-Hsun Huang, as President, Chief Executive "
           "Officer and member of the Board, effective immediately. The Board appointed Colette Kress as interim Chief Executive "
           "Officer. On November 11, 2026, the Board appointed Harvey C. Jones, age 73, as Chair of the Board.")   # real wording
    assert S.kind(nvr)["flags"] == ["沒寫原因", "立即生效", "沒有交接或留任", "由人暫代", "同時換董事長"], S.kind(nvr)
    ix = ('<tr><td>1</td><td>8-K</td><td><a href="/ix?doc=/Archives/edgar/data/1/2/a-8k.htm">a</a></td><td>8-K</td></tr>'
          '<tr><td>2</td><td>EX-99.1</td><td><a href="/Archives/edgar/data/1/2/pr.htm">pr</a></td><td>EX-99.1</td></tr>')
    assert S.main_doc(ix) == "/Archives/edgar/data/1/2/a-8k.htm"
    assert S.kind("Item 5.02 The Board appointed Jane Roe as Chief Financial Officer.") == {"what": "任命", "seat": "財務長"}
    assert S.kind("Item 5.02 The Committee approved the annual bonus plan for executive officers.")["what"] == "薪酬安排"
    # 2026-12-10: five of the ten titles of 12-07 → 12-09 were wrong (primary text, shortened; same cases in tests_js/news.test.mjs)
    lab = lambda t: (lambda k: (k["what"], k["seat"]))(S.kind(t))  # noqa: E731
    pay = ("(e) On December 7, 2026, the Compensation Committee approved certain compensation changes. Jen-Hsun Huang, the Company’s "
           "President and Chief Executive Officer, resigned on November 11, 2026 due to his violations of the Code of Conduct.")
    assert lab(head + pay) == ("薪酬安排", ""), lab(head + pay)
    cover = "Washington, DC 20549 FORM 8-K CURRENT REPORT Date of Report (Date of earliest event reported): December 7, 2026 NVIDIA "
    assert lab(cover + head + pay[4:])[0] == "薪酬安排"          # no item letter: the 11/11 date alone marks it as background
    ceg = (head + "On December 9, 2026, Constellation announced that Daniel Eggers will be promoted to President and Chief Operating Officer. "
           "In connection with this appointment, Joseph Dominguez will resign as Constellation’s President, effective January 1, 2027, and "
           "will remain as Chief Executive Officer and Chair of the Board of Directors.")
    k = S.kind(ceg); t = S.title_of("CEG", "Constellation 能源", k)
    assert t == "SEC 申報：Constellation 能源（CEG）總裁職務調整（執行長沒有換人）（8-K 第 5.02 項）" and S.severity({"item": "5.02", "t": t}) < 3, (k, t)
    assert lab(head + "On December 6, 2026, Accenture plc terminated John Walsh from his role as Chief Executive Officer—Americas, "
               "effective immediately.") == ("離職", "部門主管")
    assert lab(head + "On November 22, 2026, the Board of Directors of NVIDIA Corporation reinstated Jen-Hsun Huang as NVIDIA’s President, "
               "Chief Executive Officer and member of the Board of Directors, effective immediately.") == ("復職", "執行長")
    assert lab("x " * 9000 + head + "Pascal Desroches, Senior Executive Vice President and Chief Financial Officer of the Company, announced "
               "he was retiring from the Company effective December 31, 2026.") == ("離職", "財務長")      # AT&T's long cover page
    assert lab(head + "(d) On October 20, 2026, Daniel Brennan was appointed as a new member of the board of directors. Mr. Brennan served as "
               "the Chief Financial Officer of X until he retired in 2025.") == ("任命", "董事")
    # 2026-12-26: CrowdStrike's deferred-pay plan was titled 「高層任命」 — 「may elect to defer」 is a choice, not an election
    assert lab(head + "On December 21, 2026, the Compensation Committee approved an amendment to the Deferred Compensation Plan. Participants "
               "in the Amended DCP may elect to defer up to 100% of Equity Awards. Individual participants may elect to settle such Equity Awards "
               "on a fixed payment schedule. Participants will have the opportunity to elect during specified open window periods.") == ("薪酬安排", "")
    assert lab(head + "On December 21, 2026, the Board elected Jane Roe to serve as a director of the Company, effective immediately.") == ("任命", "董事")
    assert S.title_of("NVDA", "輝達", {"what": "", "seat": ""}) == "SEC 申報：輝達（NVDA）高層人事異動（8-K 第 5.02 項）"

    real = S.http.get
    asked = []

    async def fake(url, **k):
        asked.append(url)
        if "getcurrent" in url:
            return feed(nv, ot, pr) if "start=0" in url else feed()
        if url.endswith("-index.htm"):
            return ("Items Item " + ("7.01" if "000081" in url else "5.02") + ": x Document Format Files "
                    '<tr><td>1</td><td>8-K</td><td><a href="/ix?doc=/Archives/edgar/data/1045810/000104581026000082/nvda-20261111.htm">'
                    'nvda-20261111.htm</a></td><td>8-K</td></tr>')
        return doc
    try:
        S.http.get = fake
        now = 1794491561 + 1800
        st = asyncio.run(S.refresh({"1045810": ["NVDA", "輝達"]}, now=now))
        assert [a["t"] for a in st["alerts"]] == ["SEC 申報：輝達（NVDA）執行長離職（8-K 第 5.02 項）；文件沒寫原因、立即生效、沒有交接或留任（不像事先規劃的交接）"], st   # the test filing is a bare resignation
        assert st["last_ts"] == 1794491561
        n = len(asked)
        st = asyncio.run(S.refresh({"1045810": ["NVDA", "輝達"]}, now=now + 60))      # seen already: no second read of the filing
        assert len(st["alerts"]) == 1 and not any("nvda-2026" in u for u in asked[n:])
        st = asyncio.run(S.refresh({"1045810": ["NVDA", "輝達"]}, now=now + 4 * 86400))  # older than 3 days → dropped
        assert st["alerts"] == []
        # an alert stored under the old rules (no "v") is read again and its title corrected
        import json
        S.FILE.write_text(json.dumps({"last_ts": now, "alerts": [{"acc": "old", "ts": now - 60, "sym": "NVDA", "zh": "輝達", "item": "5.02",
                                                                 "url": nv_url, "what": "任命", "seat": "董事長", "t": "wrong"}]}), encoding="utf-8")
        st = asyncio.run(S.refresh({"1045810": ["NVDA", "輝達"]}, now=now + 120))
        assert st["alerts"][0]["t"].startswith("SEC 申報：輝達（NVDA）執行長離職（8-K 第 5.02 項）") and st["alerts"][0]["v"] == S.KIND_V, st
    finally:
        S.http.get = real
    pub = S.public({"ts": 1, "alerts": [{"acc": "a", "ts": 5, "sym": "NVDA", "url": "https://www.sec.gov/x", "t": "T", "what": "離職"}]})
    assert pub["items"][0]["alert"] and pub["items"][0]["off"] and pub["items"][0]["tags"] == ["美股", "人事"]

    # ---- 2026-11-14: more 8-K items, the loudest one wins, and Schedule 13D
    assert S.pick_item(["2.01", "2.05", "9.01"]) == "2.05" and S.pick_item(["5.02", "2.01"]) == "2.01"
    assert S.pick_item(["1.01", "9.01"]) is None and S.pick_item(["5.02", "9.01"]) == "5.02" and S.pick_item(["2.01", "1.03"]) == "1.03"
    assert S.severity({"item": "2.01", "t": "x"}) == 2 and S.severity({"item": "2.05", "t": "x"}) == 3 and S.severity({"item": "4.02", "t": "x"}) == 4
    assert S.severity({"item": "13D", "t": "x"}) == 3 and S.severity({"item": "13D/A", "t": "x"}) == 1
    assert S.severity({"item": "5.02", "t": "執行長離職"}) == 3 and S.severity({"t": "董事任命"}) == 0
    assert "裁員或關廠重整" in S.title_of("X", "某公司", {}, "2.05")
    D13 = ('<entry><title>SCHEDULE {form} - {name} ({cik:010d}) ({role})</title>'
           '<link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/{cik}/{acc}-index.htm"/>'
           '<summary type="html"> &lt;b&gt;Filed:&lt;/b&gt; 2026-11-13</summary><updated>2026-11-13T21:30:46-05:00</updated>'
           '<id>urn:tag:sec.gov,2008:accession-number={acc}</id></entry>')
    x13 = "<feed>" + "".join(D13.format(**e) for e in (
        {"form": "13D", "name": "ICAHN CARL C", "cik": 921669, "role": "Filed by", "acc": "0001-26-1"},
        {"form": "13D", "name": "NVIDIA CORP", "cik": 1045810, "role": "Subject", "acc": "0001-26-1"},
        {"form": "13D/A", "name": "NVIDIA CORP", "cik": 1045810, "role": "Subject", "acc": "0002-26-2"},
        {"form": "13D/A", "name": "SOMEONE LP", "cik": 5, "role": "Filed by", "acc": "0002-26-2"},
        {"form": "13D", "name": "NO SUBJECT LP", "cik": 7, "role": "Filed by", "acc": "0003-26-3"})) + "</feed>"
    r13 = S.parse_13d(x13)
    assert [(r["form"], r["cik"], r["filer"]) for r in r13] == [("13D", "1045810", "ICAHN CARL C"), ("13D/A", "1045810", "SOMEONE LP")], r13
    assert r13[0]["url"].endswith("/1045810/0001-26-1-index.htm")

    async def fake13(url, **k):
        if "SCHEDULE" in url:
            return x13 if "start=0" in url else "<feed></feed>"
        return "<feed></feed>"
    try:
        S.http.get = fake13
        S.FILE = pathlib.Path(tempfile.mkdtemp()) / "s13.json"
        t13 = r13[0]["ts"] + 600
        st = asyncio.run(S.refresh({"1045810": ["NVDA", "輝達"]}, now=t13))
        assert sorted(a["item"] for a in st["alerts"]) == ["13D", "13D/A"], st
        new = next(a for a in st["alerts"] if a["item"] == "13D")
        assert new["t"] == "SEC 申報：ICAHN CARL C 申報持有 輝達（NVDA）逾 5% 股權，不排除介入經營（Schedule 13D）" and st["last_13d"] == r13[0]["ts"]
        pub = S.public(st)
        by = {x["item"]: x for x in pub["items"]}
        assert by["13D"]["alert"] and by["13D"]["sev"] == 3 and by["13D"]["tags"] == ["美股", "大股東"]
        assert by["13D/A"]["alert"] is False and by["13D/A"]["sev"] == 1                 # an update is listed, never pinned
        assert len(asyncio.run(S.refresh({"1045810": ["NVDA", "輝達"]}, now=t13 + 60))["alerts"]) == 2      # not added twice
    finally:
        S.http.get = real

    # the names /api/news matches headlines with: tracked short names, legal tails dropped, everyday words left out
    from tools import site_secwatch as W
    assert W.short_en("Gilead Sciences, Inc.") == "Gilead" and W.short_en("Williams Companies, Inc. (The)") == ""
    assert W.short_en("Petroleo Brasileiro S.A.- Petrobras") == "Petrobras" and W.short_en("HSBC Holdings plc") == "HSBC"
    assert W.short_en("Progressive Corporation (The)") == "" and W.short_en("Toyota Motor Corp Ltd Ord") == "Toyota"
    assert W.zh_key("台積電 ADR") == "台積電" and W.zh_key("Constellation 能源") == "" and W.zh_key("Nu Holdings（巴西數位銀行）") == ""
    nm = W.names_of({"NVDA": ("輝達", "Nvidia"), "V": ("Visa", "Visa"), "GOOGL": ("Alphabet", "Google")}, {"GILD": {"name": "Gilead Sciences, Inc."}},
                    ["NVDA", "V", "GOOGL", "GILD"])
    assert nm == {"NVDA": ["輝達", "Nvidia"], "GOOGL": ["", "Google|Alphabet"], "GILD": ["", "Gilead"]}, nm
    # 11-17: a slow current-8-K feed must not hide a big company's results — 8-K 2.02 read straight from submissions
    import time as _t
    from wsb.data import http as _H
    now0 = _t.time()
    iso = lambda ts: _t.strftime("%Y-%m-%dT%H:%M:%S.000Z", _t.gmtime(ts))  # noqa: E731
    sub = {"filings": {"recent": {"form": ["8-K", "4", "8-K", "8-K"], "items": ["5.02", "", "2.02,9.01", "2.02"],
                                  "accessionNumber": ["a-1", "a-2", "0001045810-26-000200", "old-1"],
                                  "acceptanceDateTime": [iso(now0 - 600), iso(now0 - 700), iso(now0 - 900), iso(now0 - 30 * 86400)],
                                  "primaryDocument": ["x.htm", "y.xml", "nvda-8k.htm", "z.htm"]}}}
    real_get = _H.get

    async def fake_get(url, **kw):
        assert "data.sec.gov/submissions/CIK0001045810.json" in url
        return sub
    _H.get = fake_get
    try:
        got = asyncio.run(S.earn_direct({"1045810": ["NVDA", "輝達"]}, set(), now0))
    finally:
        _H.get = real_get
    assert [g["acc"] for g in got] == ["0001045810-26-000200"] and got[0]["sym"] == "NVDA", got
    from tools import sec_push as P
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _Z
    real_cal = P._earn_cal
    P._earn_cal = lambda: {"2026-11-17": {"rows": [{"sym": "NVDA", "mcap": 4e12}, {"sym": "TINY", "mcap": 1e9}]}}
    try:
        t = _dt(2026, 11, 18, 0, 30, tzinfo=_Z("America/New_York")).timestamp()        # the morning after: yesterday counts
        assert P.earn_due_ciks({"1045810": ["NVDA", "輝達"], "9": ["TINY", "t"]}, t) == {"1045810": ["NVDA", "輝達"]}
        assert P.earn_due_ciks({"1045810": ["NVDA", "輝達"]}, t + 2 * 86400) == {}
    finally:
        P._earn_cal = real_cal
    test_merger()
    test_13d_pct()
    test_item_missing_in_feed()
    print("test_sec_officers ok")


def test_merger():
    """1.01M (11-29): CrowdStrike's 11-23 merger 8-K was never pinned.  Real item-1.01 openings from four filings."""
    import json
    from wsb.data import sec_officers as S
    fx = json.loads((pathlib.Path(__file__).parent / "fixture_merger_8k.json").read_text(encoding="utf-8"))
    assert S.merger_of(fx["CRWD"]) == {"party": "Zscaler, Inc."}
    assert S.merger_of(fx["MRVL"]) == {"party": "Lumentum Holdings Inc."}                 # a merger sub next to it is skipped
    assert S.merger_of(fx["VRT"]) == {"party": "Utility Innovation Holdings, Inc."}       # heading and parent's own name skipped
    assert S.merger_of(fx["DUK"]) is None                                                  # a credit-line amendment
    assert S.merger_of("Item 2.02 Results ... Agreement and Plan of Merger") is None       # not in item 1.01
    assert S.merger_of("") is None
    t = S.title_of("CRWD", "CrowdStrike", {"party": "Zscaler, Inc."}, "1.01M")
    assert "簽訂併購協議" in t and "Zscaler" in t and "1.01" in t
    assert S.severity({"item": "1.01M", "t": t}) == 3
    assert S.pick_item(["1.01", "9.01"]) is None                                           # a plain 1.01 is still not an alert
    pub = S.public({"ts": 1, "alerts": [{"t": t, "url": "u", "ts": 1, "sym": "CRWD", "item": "1.01M"}]})["items"][0]
    assert "併購" in pub["tags"] and pub["sev"] == 3 and pub["alert"]
    # end to end: a merger 1.01 is pinned, a credit-line 1.01 is not
    S.FILE = pathlib.Path(tempfile.mkdtemp()) / "m.json"
    cw = {"name": "CROWDSTRIKE", "cik": 1535527, "acc": "0001104659-26-130785", "item": "1.01", "upd": "2026-11-23T08:00:00-05:00"}
    dk = {"name": "DUKE ENERGY", "cik": 1326160, "acc": "0001104659-26-124699", "item": "1.01", "upd": "2026-11-23T07:50:00-05:00"}
    real = S.http.get

    async def fake(url, **k):
        if "getcurrent" in url:
            return feed(cw, dk) if "start=0" in url and "8-K" in url else feed()
        if url.endswith("-index.htm"):
            d = "crwd" if "1535527" in url else "duk"
            return f'Item 1.01: x Document Format Files <tr><td>1</td><td>8-K</td><td><a href="/Archives/edgar/data/1/2/{d}-8k.htm">x</a></td><td>8-K</td></tr>'
        return "<p>" + (fx["CRWD"] if "crwd" in url else fx["DUK"]) + "</p>"
    try:
        S.http.get = fake
        st = asyncio.run(S.refresh({"1535527": ["CRWD", "CrowdStrike"], "1326160": ["DUK", "杜克能源"]},
                                   now=S.parse_feed(feed(cw))[0]["ts"] + 600))
    finally:
        S.http.get = real
    assert [(a["sym"], a["item"]) for a in st["alerts"]] == [("CRWD", "1.01M")], st["alerts"]
    assert "Zscaler" in st["alerts"][0]["t"]


def test_13d_pct():
    """13D/A percent of class (11-29): cover-page XML, the holder's previous filing, what gets pinned.
    Shapes from two real 11-27 filings: Koch on Compass Minerals (16.6 %, routine) and a Xerox holder (7.34 % → 1.27 %)."""
    import asyncio
    from wsb.data import sec_officers as S

    def xml(pct, amend, issuer="1770450", person="2134293"):
        return (f"<edgarSubmission><formData><coverPageHeader><amendmentNo>{amend}</amendmentNo></coverPageHeader>"
                f"<issuerInfo><issuerCIK>{int(issuer):010d}</issuerCIK></issuerInfo><reportingPersons>"
                f"<reportingPersonInfo><reportingPersonCIK>{int(person):010d}</reportingPersonCIK><percentOfClass>{pct[0]}</percentOfClass></reportingPersonInfo>"
                + "".join(f"<reportingPersonInfo><reportingPersonCIK>0000000009</reportingPersonCIK><percentOfClass>{v}</percentOfClass></reportingPersonInfo>"
                          for v in pct[1:]) + "</reportingPersons></formData></edgarSubmission>")
    x = S.parse_13d_xml(xml(["1.05", "1.27"], 4))
    assert x == {"pct": 1.27, "amend": 4, "issuer": "1770450", "persons": ["2134293", "9"]}, x
    assert S.parse_13d_xml("<html>old SC 13D</html>")["pct"] is None
    assert S.fmt_pct(16.6) == "16.6" and S.fmt_pct(9.0) == "9" and S.fmt_pct(1.27) == "1.27"
    assert S.holder_move("13D/A", 1.27, 7.34) == {"moved": True, "sev13": 3}            # below 5 %: out
    assert S.holder_move("13D/A", 16.6, None) == {"moved": False}                         # no previous found: routine
    assert S.holder_move("13D/A", 8.0, 7.5) == {"moved": False}                           # < 1 point
    assert S.holder_move("13D/A", 8.6, 7.5) == {"moved": True, "sev13": 2}
    assert S.holder_move("13D/A", 10.2, 9.1) == {"moved": True, "sev13": 3}               # crosses 10 %
    assert S.holder_move("13D", 9.0, None) == {"moved": False}
    assert S.listed_only({"item": "13D/A"}) and not S.listed_only({"item": "13D/A", "moved": True}) and not S.listed_only({"item": "13D"})

    sub = {"filings": {"recent": {"form": ["4", "SCHEDULE 13D/A", "SCHEDULE 13D/A", "SCHEDULE 13D/A"],
                                  "accessionNumber": ["0-1", "0001493152-26-054525", "0001-26-other", "0001-26-prev"]}}}

    async def fake(url, **k):
        if "submissions" in url:
            return sub
        if "000126other" in url:
            return xml(["30"], 1, issuer="555")                                          # same holder, another company
        if "000126prev" in url:
            return xml(["7.34"], 3)
        return xml(["1.05", "1.27"], 4)
    real = S.http.get
    try:
        S.http.get = fake
        got = asyncio.run(S.read_13d("https://www.sec.gov/Archives/edgar/data/1770450/000149315226054525/x-index.htm", "0001493152-26-054525"))
    finally:
        S.http.get = real
    assert got == {"pct": 1.27, "amend": 4, "prev": 7.34}, got
    k = {"filer": "STARTEEPO", **got, **S.holder_move("13D/A", got["pct"], got["prev"])}
    assert S.title_of("XRX", "全錄", k, "13D/A") == "SEC 申報：STARTEEPO 對 全錄（XRX）的持股降到 1.27%，上次 7.34%（低於 5%，之後不必再申報；Schedule 13D/A）"
    assert S.severity({"item": "13D/A", "t": "", **k}) == 3
    up = {"filer": "A", "pct": 9.1, "prev": 6.2}
    assert S.title_of("X", "某", up, "13D/A") == "SEC 申報：A 把 某（X）持股從 6.2% 提高到 9.1%（Schedule 13D/A）"
    assert S.title_of("X", "某", {"filer": "A", "pct": 16.6}, "13D/A") == "SEC 申報：A 更新對 某（X）的大股東持股申報（持股 16.6%；Schedule 13D/A）"
    assert S.title_of("X", "某", {"filer": "A", "pct": 6.5}, "13D") == "SEC 申報：A 申報持有 某（X）6.5% 股權，不排除介入經營（Schedule 13D）"
    pub = S.public({"alerts": [{"acc": "a", "ts": 1, "sym": "XRX", "zh": "全錄", "url": "u", "item": "13D/A", "t": "t", **k}]})["items"][0]
    assert pub["alert"] is True and pub["sev"] == 3 and pub["pct"] == 1.27


def test_item_missing_in_feed():
    """12-30: the SEC feed prints no line for item 1.05 (real Alphabet entry, 12-29 09:24 ET): no alert went out.  The index page is
    read for a watched company; when it cannot be read the 'last seen' mark stays and the next run asks again."""
    import json
    from wsb.data import sec_officers as S
    acc = "0001652044-26-000091"
    e = ENTRY.format(name="Alphabet Inc.", cik=1652044, acc=acc, item="1.05", upd="2026-12-29T09:24:27-05:00")
    e = "\n".join(ln for ln in e.splitlines() if "&lt;br&gt;Item" not in ln)
    ts = S.parse_feed(e)[0]["ts"]
    assert S.parse_feed(e)[0]["items"] == []
    page = "<p>Item 1.05:</p><p>Document Format Files</p><p>Item 9.99: an exhibit name</p>"
    assert S.index_items(page) == ["1.05"]
    up, asked, real = [False], [], S.http.get

    async def fake(url, **k):
        if "getcurrent" in url:
            return "<feed>" + e + "</feed>" if "start=0" in url and "type=8-K" in url else "<feed></feed>"
        if url.endswith("-index.htm"):
            asked.append(url)
            if not up[0]:
                raise TimeoutError()
            return page
        return {}
    w = {"1652044": ["GOOGL", "Alphabet"]}
    try:
        S.http.get = fake
        S.FILE = pathlib.Path(tempfile.mkdtemp()) / "i.json"
        S.FILE.write_text(json.dumps({"last_ts": ts - 60, "items_v": S.ITEMS_V}), encoding="utf-8")
        st = asyncio.run(S.refresh(w, now=ts + 120))
        assert st["alerts"] == [] and st["last_ts"] == ts - 60                    # unread: not marked as seen
        up[0] = True
        st = asyncio.run(S.refresh(w, now=ts + 300))
        assert [a["item"] for a in st["alerts"]] == ["1.05"] and S.severity(st["alerts"][0]) == 4 and st["last_ts"] == ts
        assert st["alerts"][0]["t"] == "SEC 申報：Alphabet（GOOGL）重大資安事件（8-K 第 1.05 項）"
        n = len(asked)
        asyncio.run(S.refresh(w, now=ts + 480))
        assert len(asked) == n                                                    # each filing's index page is read once
        # written before the item reading changed: the last two days are paged again once
        S.FILE.write_text(json.dumps({"last_ts": ts + 3600}), encoding="utf-8")
        st = asyncio.run(S.refresh(w, now=ts + 7200))
        assert len(st["alerts"]) == 1 and st["items_v"] == S.ITEMS_V
    finally:
        S.http.get = real


if __name__ == "__main__":
    main()
