"""全市場申報雷達（12-10「把上述都列進去吧~」「加入排成任務吧」）：SEC 最新申報清單 → 8-K、Form 4、13D/G、增資、委託書。
Fixture: real getcurrent entries and documents of 2026-12-10 (tests/fixtures/radar_feeds.json).  Run: python -m tests.test_filings_radar"""
import asyncio
import json
import tempfile
from pathlib import Path

from wsb.data import filings_radar as R
from wsb.data import tenq as Q

FX = json.loads((Path(__file__).parent / "fixtures" / "radar_feeds.json").read_text(encoding="utf-8"))
BANNED = ("目標價", "上漲空間", "低估", "高估", "買進參考", "買點", "何時買", "加碼參考區", "進場參考區")


def feed(name: str, extra: str = "") -> str:
    return "<feed>" + "".join(FX[name]) + extra + "</feed>"


def entry(form: str, name: str, cik: int, role: str, acc: str, ts: str, items: str = "") -> str:
    it = f"&lt;br&gt;Item {items}: x" if items else ""
    return (f'<entry><title>{form} - {name} ({cik:010d}) ({role})</title>'
            f'<link rel="alternate" type="text/html" href="https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace("-", "")}/{acc}-index.htm"/>'
            f'<summary type="html"> &lt;b&gt;Filed:&lt;/b&gt; {ts[:10]} &lt;b&gt;AccNo:&lt;/b&gt; {acc}{it}</summary>'
            f'<updated>{ts}</updated><id>urn:tag:sec.gov,2008:accession-number={acc}</id></entry>')


def test_parse():
    rows = Q.parse_current(feed("4"))
    forms = {r["form"] for r in rows}
    assert forms == {"4", "424B2"}, forms                                       # the "4" feed is a prefix: 424B2 comes along
    iss = [r for r in rows if r["role"] == "Issuer"]
    assert iss[0]["cik"] == 855658 and iss[0]["acc"] == "0001437749-26-039314" and iss[0]["date"] == "2026-12-10", iss[0]
    k8 = Q.parse_current(feed("8-K"))
    assert k8[0]["items"] == ["5.02", "9.01"] and k8[0]["role"] == "Filer", k8[0]
    g = R.group13(Q.parse_current(feed("SCHEDULE_13D")))
    ev = g["0001140361-26-047594"]
    assert ev["cik"] == 2092592 and ev["filer"] == "SBI Holdings, Inc." and ev["form"] == "13D", ev
    x = R.x13(FX["x13"])
    assert x["pct"] == 39.9 and "XRP treasury" in x["purpose"], x
    dp = Q.parse_current(feed("DEF_14A"))
    assert dp[1]["name"] == "ACUITY INC. (DE)" and dp[2]["name"] == "Air Products & Chemicals, Inc.", dp[1:3]
    f4 = __import__("wsb.data.edgar_holdings", fromlist=["x"]).parse_form4(R.form4_xml(FX["f4"]))
    assert f4["sym"] == "LSCC" and f4["tx"] == [], f4                           # a gift (G) is neither a buy nor a sale


def test_cyber_item():
    """12-30: item 1.05 never appears in the latest-filings feed (Alphabet 12-29); full-text search supplies it."""
    from wsb.data import filings_radar as R
    src = lambda items, cik="0001652044": {"items": items, "ciks": [cik], "file_date": "2026-12-29", "form": "8-K"}  # noqa: E731
    js = {"hits": {"hits": [{"_id": "0001652044-26-000091:goog-20261224.htm", "_source": src(["1.05"])},
                            {"_id": "0000859765-26-000011:x.htm", "_source": src(["5.03", "5.07"])}]}}     # only mentions the phrase
    rows = R.cyber_rows(js)
    assert [r["acc"] for r in rows] == ["0001652044-26-000091"]
    st, ck = {}, {1652044: ("GOOGL", "Alphabet Inc.")}
    assert R.add_cyber(st, rows, ck) == 1 and R.add_cyber(st, rows, ck) == 0
    e = st["ev"]["0001652044-26-000091"]
    assert e["items"] == ["1.05"] and e["sev"] == 4 and e["sym"] == "GOOGL"
    st = {"ev": {"0001652044-26-000091": {"items": ["8.01"], "sev": 1}}}
    R.add_cyber(st, rows, ck)
    assert st["ev"]["0001652044-26-000091"] == {"items": ["1.05", "8.01"], "sev": 4}


def test_insider_flags():
    now = 1796920000.0
    ins = {}
    for i, (who, title, buy, sell, plan) in enumerate([("A", "Director", 1.5e6, 0, False), ("B", "CFO", 2e5, 0, False), ("C", "Director", 1e5, 0, False),
                                                        ("D", "Chief Executive Officer", 0, 8e6, True)]):
        ins[f"a{i}"] = {"acc": f"a{i}", "cik": 5, "sym": "XYZ", "name": "XYZ Corp", "owner": who, "title": title, "plan": plan,
                        "buy": buy, "sell": sell, "ts": int(now) - 86400, "date": "2026-12-09", "url": "u"}
    fl = R.insider_flags(ins, now)
    assert len(fl) == 1 and fl[0]["sev"] == 3, fl
    w = "；".join(fl[0]["why"])
    assert "A 1.5 百萬美元" in w and "3 位內部人" in w and "D（Chief Executive Officer）8.0 百萬美元，事先排定計畫" in w, w


def test_refresh_candidates_card():
    real = (R.FILE, Q.FILE, Q.FEED, Q.http.get, R.http.get)
    import wsb.data.edgar_holdings as EH
    real_tm = EH.ticker_map
    try:
        tmp = Path(tempfile.mkdtemp())
        R.FILE, Q.FILE, Q.FEED = tmp / "earn_radar.json", tmp / "earn_tenq.json", tmp / "tenq_deep.json"
        Q.FEED.write_text("{}", encoding="utf-8")
        # tenq cache: BIG is large (float), LSCC is in the 追蹤池
        Q.FILE.write_text(json.dumps({"scan": {"LSCC": {"cik": 855658}}, "mkt": {"float": {"777": 5e9, "2092592": 3e9}}}), encoding="utf-8")
        f4p = FX["f4"].replace("<transactionCode>G</transactionCode>", "<transactionCode>P</transactionCode>") \
                      .replace("<value>95</value>", "<value>20000</value>").replace("<transactionPricePerShare>\n                    <value>0</value>",
                                                                                     "<transactionPricePerShare>\n                    <value>60.5</value>")
        extra8 = (entry("8-K", "BIG RISK CORP", 777, "Filer", "0000777-26-000009", "2026-12-10T09:00:00-05:00", "4.02")
                  + entry("8-K", "SMALL CO", 888, "Filer", "0000888-26-000009", "2026-12-10T08:00:00-05:00", "1.03"))
        extra_p = entry("PREC14A", "BIG RISK CORP", 777, "Filer", "0000777-26-000010", "2026-12-10T07:00:00-05:00")
        calls = []

        async def get(url, kind="json", **_k):
            calls.append(url)
            if "getcurrent" in url:
                if "start=0" not in url:
                    return "<feed></feed>"
                t = url.split("type=")[1].split("&")[0]
                return {"8-K": feed("8-K", extra8), "4": feed("4"), "SCHEDULE+13": feed("SCHEDULE_13D") + feed("SCHEDULE_13G"),
                        "S-1": feed("S-1"), "6-K": feed("6-K"), "DEF": feed("DEF_14A"), "PREC14A": "<feed>" + extra_p + "</feed>"}.get(t, "<feed></feed>")
            if url.endswith("primary_doc.xml"):
                return FX["x13"]
            if url.endswith(".txt"):
                return f4p
            raise RuntimeError("404")

        async def tmap():
            return {"LSCC": {"cik": 855658, "title": "Lattice"}, "DIBS": {"cik": 1600641, "title": "1stdibs"}, "EVER": {"cik": 2092592, "title": "Evernorth"},
                    "SHBI": {"cik": 1035092, "title": "Shore"}, "BIG": {"cik": 777, "title": "Big Risk Corp"}, "SML": {"cik": 888, "title": "Small Co"},
                    "AIR": {"cik": 2969, "title": "Air Products"}, "TEM": {"cik": 1544227, "title": "Tempest"}, "AYA": {"cik": 1826836, "title": "Aya"},
                    "LB": {"cik": 1995807, "title": "LandBridge"}}
        Q.http.get, EH.ticker_map = get, tmap
        now = 1796920000.0                                                        # 2026-12-10 ~10:26Z
        st = asyncio.run(R.refresh(now=now))
        assert "0000777-26-000009" in st["ev"] and st["ev"]["0000777-26-000009"]["sev"] == 5
        assert st["ev"]["0000888-26-000009"]["sev"] == 5
        assert any(r["sym"] == "SHBI" for r in st["ev"].values())                 # 5.02 kept (sev 1)
        assert st["hold"]["0001140361-26-047594"]["pct"] == 39.9                  # 13D cover read
        assert any(r["form"] == "13D/A" and r["sym"] == "LB" for r in st["hold"].values())
        assert {r["sym"] for r in st["off"].values()} == {"TEM"}                  # S-1; JPMorgan 424B2 notes never kept
        assert {r["sym"] for r in st["prx"].values()} >= {"AIR", "BIG"} and {r["sym"] for r in st["fk"].values()} == {"AYA"}
        assert len(st["ins"]) == 2 and all(r["buy"] == 20000 * 60.5 for r in st["ins"].values()), st["ins"]   # LSCC + 1stdibs issuer rows
        assert not st["f4todo"] and len(st["seen4"]) == 2
        assert st["last"]["8-K"] > 0
        # second build: nothing newer in the feed → nothing re-read
        n = len(calls)
        asyncio.run(R.refresh(now=now + 3600))
        assert not any(c.endswith(".txt") or c.endswith("primary_doc.xml") for c in calls[n:]), calls[n:]
        # AI candidates: BIG's 4.02 (float $5B) and its proxy fight, EVER's new 13D ($3B); SML (no float) not; done ones dropped
        c = R.candidates(now=now)
        got = [(x["sym"], x["kind"]) for x in c]
        assert ("BIG", "8-K") in got and ("BIG", "委託書爭奪") in got and ("EVER", "13D") in got and not any(s == "SML" for s, _ in got), got
        assert got[0] == ("BIG", "8-K"), got
        c2 = R.candidates(now=now, done={"0000777-26-000009"})
        assert ("BIG", "8-K") not in [(x["sym"], x["kind"]) for x in c2]
        # the 10-Q queue carries them and runs for them
        q = Q.queue(Q.load(), Q.feed(), now)
        assert q["run"] and q["n_radar"] == len(c) and q["per_run_radar"] == Q.PER_RUN_RADAR and "重大申報" in q["why"], q["why"]
        # site output and card
        out = tmp / "site"
        out.mkdir()
        p = R.write_out(out, now=now)                                             # 12-19: fixed clock (the 7-day count expired)
        assert json.loads((out / "filings_radar.json").read_text(encoding="utf-8"))["events"][0]["sev"] == 5
        assert p["count7"]["4"] == 2 and p["count7"]["8-K"] == 3, p["count7"]
        assert {x["sym"] for x in p["insiders"]} == {"LSCC", "DIBS"} and "1.2 百萬美元" in p["insiders"][0]["why"][0], p["insiders"]
        from tools import site_radar as S
        Q.FEED.write_text(json.dumps({"items": [{"acc": "0000777-26-000009", "kind": "8-K", "sym": "BIG", "name": "Big Risk", "form": "8-K",
                                                 "filed": "2026-12-10", "url": "https://www.sec.gov/x", "verdict": "警訊", "one": "三季財報要重編。",
                                                 "analyzed": "2026-12-10", "findings": [{"area": "會計政策", "text": "營收認列錯誤"}]}]}), encoding="utf-8")
        h = S.sec_radar()
        assert "全市場申報雷達" in h and "三季財報要重編" in h and "過去財報不可再信賴" in h and "BIG" in h, h[:400]
        assert "SBI Holdings" in h and "XRP treasury" in h
        assert not any(b in h for b in BANNED)
        from tools import site_tenq as ST
        assert ST.latest_items(Q.feed()) == []                                    # radar reads stay out of the 10-Q card
    finally:
        R.FILE, Q.FILE, Q.FEED, Q.http.get, R.http.get = real
        EH.ticker_map = real_tm


def main() -> None:
    test_parse()
    test_insider_flags()
    test_cyber_item()
    test_refresh_candidates_card()
    print("test_filings_radar OK")


if __name__ == "__main__":
    main()
