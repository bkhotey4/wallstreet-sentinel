"""追蹤池 10-Q／10-K 深度體檢（12-10）：掃描、抽重點、排隊、卡片。Run: python -m tests.test_tenq"""
import asyncio
import json
import tempfile
from pathlib import Path

from wsb.data import tenq as Q

BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區")

DOC = """<html><body><ix:header><div>hidden context 123</div></ix:header>
<p>Table of Contents</p><p>Item 2. Management’s Discussion and Analysis of Financial Condition 25</p><p>Item 4. Controls and Procedures 40</p>
<p>PART I</p><p>Item 1. Financial Statements</p>
<p>Note 9 Commitments. We have non-cancelable purchase obligations of $12.0 billion, mostly capacity agreements with foundry suppliers over three years.</p>
<p>We guarantee the lease payments of a customer data center up to $2.0 billion, which would be paid if the customer defaults on its lease.</p>
<p>Customer A accounted for 22% of total revenue in the quarter, compared with 14% a year earlier, through its direct purchases.</p>
<p>Item 2. Management’s Discussion and Analysis of Financial Condition and Results of Operations</p>
<p>Revenue grew 12% driven by data center demand, while gross margin fell 3 points because of inventory provisions for older products.</p>
<p>Liquidity and Capital Resources</p><p>We had $5.1 billion in cash. Our credit agreement contains financial covenants that require a leverage ratio below 3.5 times, and we were in compliance.</p>
<p>Item 3. Quantitative and Qualitative Disclosures About Market Risk</p><p>No material change.</p>
<p>Item 4.</p><p>Controls and Procedures</p><p>Based on that evaluation, our CEO and CFO concluded that our disclosure controls and procedures were not effective because of the material weakness described below.</p>
<p>PART II</p><p>Item 1. Legal Proceedings</p><p>We received a subpoena from the Department of Justice requesting documents about export sales; we are cooperating.</p>
<p>Item&#8201;1A. Risk Factors</p><p>Other than the risk factor below, there have been no material changes from the risk factors in our Annual Report.</p>
<p>New export controls could require a license for shipments to certain customers and reduce our revenue materially in the coming quarters.</p>
<p>Item 5. Other Information</p><p>None.</p>
</body></html>"""


def sub_js(filings):
    keys = ("accessionNumber", "filingDate", "form", "primaryDocument", "reportDate")
    return {"filings": {"recent": {k: [f[i] for f in filings] for i, k in enumerate(keys)}}}


def test_extract():
    t = Q.to_text(DOC)
    assert "hidden context" not in t and "Item 1A. Risk Factors" in t                # thin space normalised
    ex = Q.extract(t, "10-Q")
    s = ex["sections"]
    assert "Revenue grew 12%" in s["mdna"] and "Liquidity" in s["liquidity"], s.keys()
    assert "were not effective" in s["controls"] and "subpoena" in s["legal"]
    assert ex["rf_changed"] is True and "export controls" in s["risk"]               # "other than the risk factor below"
    assert {"mw", "probe", "rf_changed"} <= set(ex["flags"]), ex["flags"]
    h = ex["hits"]
    assert "commit" in h and "guarantee" in h and "concentration" in h, h.keys()
    # unchanged risk factors in a 10-Q are a short pointer, not a change
    t2 = t.replace("Other than the risk factor below, there", "There").replace("New export controls could require a license for shipments to certain customers and reduce our revenue materially in the coming quarters.", "")
    assert Q.extract(t2, "10-Q")["rf_changed"] is False
    # boilerplate "no assurance … material weaknesses … in the future" is not a weakness (JPMorgan)
    t3 = t.replace("were not effective because of the material weakness described below", "were effective. There can be no assurance that deficiencies will not result in material weaknesses in the future")
    assert "mw" not in Q.extract(t3, "10-Q")["flags"]


def test_periodic_and_auditor():
    js = sub_js([("0001-26-000003", "2026-12-09", "10-Q", "q3.htm", "2026-10-25"),
                 ("0001-26-000002", "2026-12-04", "NT 10-Q", "nt.htm", ""),
                 ("0001-26-000001", "2026-03-01", "10-K", "k.htm", "2026-01-25"),
                 ("0001-24-000001", "2024-03-01", "10-K", "old.htm", "2024-01-25")])
    fl, nt = Q.periodic(js, "2025-11-01")
    assert [f["form"] for f in fl] == ["10-Q", "10-K"] and nt == ["2026-12-04"], (fl, nt)
    assert Q.auditor("Report of Independent Registered Public Accounting Firm … /s/ PricewaterhouseCoopers LLP\nSan Jose") == "PwC"
    assert Q.auditor("/s/ Deloitte & Touche\nTaipei, Taiwan") == "Deloitte"


AIPROJ_REAL = Q.AIPROJ_FILE


def test_aiproj_check_line():
    from tools import site_ai_projects as P
    assert "沒有留下紀錄" in P.check_line({"updated": "2026-12-16 10:50 台北"})
    s = P.check_line({"checks": [{"at": "2026-12-21 10:50 台北", "queries": ["q"] * 9, "opened": ["https://a"], "added": 0, "progressed": 0,
                                  "missed": ["某園區 2 GW（只有媒體報導）"], "why_none": "這週只有媒體轉述"}]})
    assert "搜了 9 組" in s and "讀了 1 份" in s and "新增 0 個" in s and "這週只有媒體轉述" in s and "某園區" in s, s


def test_aiproj_due():
    """12-16: the AI data-center list (stopped 11-28 with Gemini) is refreshed by the same routine once a week."""
    tmp = Path(tempfile.mkdtemp()) / "ai.json"
    now = 1796900000.0                                       # 2026-12-10 ~12:53 Taipei
    assert Q.aiproj_due(now, tmp) == 999                     # missing → due
    tmp.write_text(json.dumps({"updated": "2026-11-28 19:53", "items": []}), encoding="utf-8")
    assert Q.aiproj_due(now, tmp) == 11
    tmp.write_text(json.dumps({"updated": "2026-12-05 09:00 台北", "items": []}), encoding="utf-8")
    assert Q.aiproj_due(now, tmp) is None


def _patch(tmp: Path, docs: dict, subs: dict, feed: dict):
    Q.FILE, Q.FEED = tmp / "earn_tenq.json", tmp / "tenq_deep.json"
    Q.FEED.write_text(json.dumps(feed), encoding="utf-8")
    Q.AIPROJ_FILE = tmp / "ai_projects.json"                     # 12-16: a fresh AI-projects list, so only filings decide `run`
    Q.AIPROJ_FILE.write_text(json.dumps({"updated": "2026-12-09 12:00 台北", "items": []}), encoding="utf-8")
    Q.pool = lambda: {"AAA": "甲公司", "BBB": "乙公司", "NVDA": "輝達"}

    async def get(url, kind="json", **_k):
        if "submissions" in url:
            cik = int(url.split("CIK")[1].split(".")[0])
            return subs[cik]
        return docs[url.rsplit("/", 1)[1]]

    async def tmap():
        return {"AAA": {"cik": 1}, "BBB": {"cik": 2}, "NVDA": {"cik": 1045810}}
    import wsb.data.edgar_holdings as EH
    Q.http.get, EH.ticker_map = get, tmap


def test_refresh_queue_and_outputs():
    real = (Q.FILE, Q.FEED, Q.pool, Q.http.get)
    import wsb.data.edgar_holdings as EH
    real_tm = EH.ticker_map
    try:
        tmp = Path(tempfile.mkdtemp())
        subs = {1: sub_js([("0001-26-000010", "2026-12-08", "10-Q", "a.htm", "2026-10-31"),
                           ("0001-26-000009", "2026-12-01", "NT 10-Q", "nt.htm", "")]),
                2: sub_js([("0002-26-000010", "2026-11-05", "10-Q", "b.htm", "2026-09-30")]),
                1045810: sub_js([("0003-26-000010", "2026-12-09", "10-Q", "n.htm", "2026-10-25")])}
        quiet = DOC.replace("were not effective because of the material weakness described below", "were effective") \
                   .replace("We received a subpoena from the Department of Justice requesting documents about export sales; we are cooperating.", "None.") \
                   .replace("Other than the risk factor below, there", "There") \
                   .replace("New export controls could require a license for shipments to certain customers and reduce our revenue materially in the coming quarters.", "")
        docs = {"a.htm": DOC, "b.htm": quiet, "n.htm": DOC}
        # NVDA's filing was already read by the routine → never queued, its text not even downloaded
        _patch(tmp, docs, subs, {"items": [{"acc": "0003-26-000010", "sym": "NVDA"}]})
        now = 1796900000.0                                                          # 2026-12-10 (Thu) ~04:53Z
        d = asyncio.run(Q.refresh(force=True, now=now))
        assert set(d["dos"]) == {"0001-26-000010", "0002-26-000010"}, list(d["dos"])
        assert "nt" in d["dos"]["0001-26-000010"]["flags"]                          # NT 10-Q a week before the filing
        q = Q.queue(d, Q.feed(), now)
        assert q["run"] and q["n_pending"] == 2 and q["pending"][0]["sym"] == "AAA", q
        assert q["pending"][0]["urgent"] and not q["pending"][1]["urgent"]
        assert q["pending"][0]["dossier"].endswith("/tenq/0001-26-000010.json")
        out = tmp / "site"
        out.mkdir()
        Q.write_out(out, d)
        ds = json.loads((out / "tenq" / "0001-26-000010.json").read_text(encoding="utf-8"))
        assert "擔保" in ds["hits"] and "內控寫明無效或有重大缺失" in ds["flags"], ds["flags"]
        assert json.loads((out / "tenq_queue.json").read_text(encoding="utf-8"))["n_pending"] == 2
        # the routine reads AAA and sets BBB aside → nothing left, no run (Thursday), text of read filings dropped
        Q.FEED.write_text(json.dumps({"items": [{"acc": "0003-26-000010", "sym": "NVDA"}, {"acc": "0001-26-000010", "sym": "AAA", "analyzed": "2026-12-10"}],
                                      "skipped": [{"acc": "0002-26-000010", "sym": "BBB", "why": "x"}]}), encoding="utf-8")
        d = asyncio.run(Q.refresh(force=True, now=now + 60))
        assert "sections" not in d["dos"]["0001-26-000010"]
        q = Q.queue(d, Q.feed(), now + 60)
        assert not q["run"] and q["n_pending"] == 0, q
        # Monday with reads in the last 7 days and no summary → run for the weekly summary
        mon = now + 4 * 86400
        assert Q.queue(d, Q.feed(), mon)["run"] and Q.queue(d, Q.feed(), mon)["week_due"]
        Q.FEED.write_text(json.dumps({**Q.feed(), "week": {"date": "2026-12-14", "one": "x"}}), encoding="utf-8")
        assert not Q.queue(d, Q.feed(), mon)["run"]
        # card + routine light
        from tools import site_tenq as S
        from tools import site_routines as R
        Q.FEED.write_text(json.dumps({"updated": "2026-12-10 11:20 台北", "week": {"date": "2026-12-14", "one": "本週兩家內控出問題。", "themes": [{"name": "內控", "read": "兩家", "who": ["AAA"]}]},
                                      "items": [{"acc": "0001-26-000010", "sym": "AAA", "name": "甲公司", "form": "10-Q", "filed": "2026-12-08", "period": "2026-10-31",
                                                 "url": "https://www.sec.gov/x", "verdict": "警訊", "one": "內控無效、司法部傳票。", "analyzed": "2026-12-10",
                                                 "findings": [{"area": "內控與會計師", "text": "揭露控制無效", "quote": "were not effective", "where": "Item 4"}],
                                                 "changes": ["新增出口管制風險"], "research": [{"text": "路透報導", "src": "Reuters", "url": "https://x"}],
                                                 "flags_check": [{"flag": "內控", "read": "確認"}], "watch": "補救進度"}]}), encoding="utf-8")
        h = S.sec_tenq()
        assert "財報深度體檢" in h and "🔴" in h and "本週彙整" in h and "甲公司" in h, h[:300]
        assert not any(b in h for b in BANNED)
        assert R.tenq_idle() is True
    finally:
        Q.FILE, Q.FEED, Q.pool, Q.http.get = real
        Q.AIPROJ_FILE = AIPROJ_REAL
        EH.ticker_map = real_tm


IDX = """Form Type   Company Name                                                  CIK         Date Filed  File Name
---------------------------------------------------------------------------------------------------------------------------------------------
10-Q             BIG RISK CORP                                                 777         20261208    edgar/data/777/0000777-26-000001.txt
10-Q             SMALL CO                                                      888         20261208    edgar/data/888/0000888-26-000001.txt
10-Q             SOME FUND TRUST 2                                             999         20261208    edgar/data/999/0000999-26-000001.txt
NT 10-Q          BIG RISK CORP                                                 777         20261201    edgar/data/777/0000777-26-000000.txt
10-Q             AAA PARENT                                                    1           20261208    edgar/data/1/0001-26-000010.txt
"""


def test_market():
    """12-10 「且我希望10-Q是掃描全部美股」: EDGAR daily index → every listed filer; big + serious flag → AI queue."""
    rows = Q.parse_index(IDX)
    assert [(r["form"], r["cik"], r["date"]) for r in rows][:2] == [("10-Q", 777, "2026-12-08"), ("10-Q", 888, "2026-12-08")], rows
    assert Q.pick_primary({"directory": {"item": [{"name": "x-index.html", "size": ""}, {"name": "big-20261031.htm", "size": "900000"},
                                                   {"name": "ex991.htm", "size": "990000"}, {"name": "R2.htm", "size": "999999"}]}}) == "big-20261031.htm"
    real = (Q.FILE, Q.FEED, Q.pool, Q.http.get)
    import wsb.data.edgar_holdings as EH
    real_tm = EH.ticker_map
    try:
        tmp = Path(tempfile.mkdtemp())
        _patch(tmp, {}, {1: sub_js([("0001-26-000010", "2026-12-08", "10-Q", "a.htm", "2026-10-31")])}, {})
        Q.pool = lambda: {"AAA": "甲公司"}
        quiet = DOC.replace("were not effective because of the material weakness described below", "were effective")

        async def get(url, kind="json", **_k):
            if "submissions" in url:
                return sub_js([("0001-26-000010", "2026-12-08", "10-Q", "a.htm", "2026-10-31")])
            if "EntityPublicFloat" in url:
                return {"data": [{"cik": 777, "val": 5e9}, {"cik": 888, "val": 1e8}]}
            if "form.20261208.idx" in url:
                return IDX
            if "form.20261204.idx" in url:
                return IDX.split("\n")[0]
            if url.endswith("/QTR4/"):                                          # 12-10: only days SEC lists are read
                return '<a href="form.20261204.idx">form.20261204.idx</a><a href="form.20261208.idx">form.20261208.idx</a>'
            if "daily-index" in url:
                raise RuntimeError("404, message='Not Found'")
            if url.endswith("index.json"):
                return {"directory": {"item": [{"name": "main.htm", "size": "5000"}]}}
            return quiet if "/888/" in url else DOC

        async def tmap():
            return {"AAA": {"cik": 1, "title": "AAA"}, "BIG": {"cik": 777, "title": "Big Risk Corp"}, "SML": {"cik": 888, "title": "Small Co"}}
        Q.http.get, EH.ticker_map = get, tmap
        now = 1796900000.0                                                          # Thu 2026-12-10
        d = asyncio.run(Q.refresh(force=True, now=now))
        f = d["mkt"]["f"]
        assert set(f) == {"777", "888"}, f.keys()                                   # fund without ticker and the 追蹤池 company left out
        assert f["777"]["st"] == "done" and "nt" in f["777"]["flags"] and "mw" in f["777"]["flags"], f["777"]
        assert "內控" in f["777"]["snip"]
        assert d["mkt"]["avail"] == ["2026-12-04", "2026-12-08"] and "2026-12-04" in d["mkt"]["days"], (d["mkt"].get("avail"), d["mkt"]["days"])
        # a v1 cache marked late (403) days as read: those marks are dropped once, listed days kept
        d2 = json.loads(Q.FILE.read_text(encoding="utf-8"))
        d2["mkt"].pop("v")
        d2["mkt"]["days"]["2026-12-09"] = now
        d2["mkt"]["avail_ts"] = 0
        Q.FILE.write_text(json.dumps(d2), encoding="utf-8")
        d3 = asyncio.run(Q.refresh(force=True, now=now + 60))
        assert "2026-12-09" not in d3["mkt"]["days"] and "2026-12-08" in d3["mkt"]["days"], d3["mkt"]["days"]
        assert Q.listed_days('x <a href="form.20261209.idx">f</a> company.20261209.idx') == ["2026-12-09"]
        q = Q.queue(d, Q.feed(), now)
        srcs = [(r["sym"], r["src"]) for r in q["pending"]]
        assert srcs[0] == ("AAA", "pool") and ("BIG", "market") in srcs and not any(s == "SML" for s, _ in srcs), srcs
        mp = Q.market_public(d)
        assert mp["read"] == 2 and mp["flagged"][0]["sym"] == "BIG" and mp["count"], mp
        from tools import site_tenq as S
        h = S.sec_tenq()
        assert "全市場掃描" in h and "BIG" in h, h[-800:]
        assert not any(b in h for b in BANNED)
    finally:
        Q.FILE, Q.FEED, Q.pool, Q.http.get = real
        Q.AIPROJ_FILE = AIPROJ_REAL
        EH.ticker_map = real_tm


def main() -> None:
    test_extract()
    test_periodic_and_auditor()
    test_refresh_queue_and_outputs()
    test_market()
    test_aiproj_due()
    test_aiproj_check_line()
    print("test_tenq OK")


if __name__ == "__main__":
    main()
