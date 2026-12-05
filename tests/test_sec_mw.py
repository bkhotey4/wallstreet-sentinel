"""季報／年報新寫「揭露控制與程序沒有效」（12-05，待辦 #317 後半）。Run: python -m tests.test_sec_mw"""
import asyncio
from datetime import datetime, timezone

from wsb.data import sec_officers as S


def _hit(cik, acc, fn, form, date):
    return {"_id": f"{acc}:{fn}", "_source": {"ciks": [f"{cik:010d}"], "form": form, "file_date": date}}


NOW = datetime(2026, 11, 5, tzinfo=timezone.utc).timestamp()
RECENT = {"hits": {"hits": [_hit(1627223, "0001104659-26-122164", "tm2628899d1_10ka.htm", "10-K/A", "2026-11-03"),
                            _hit(1627223, "0001104659-26-122164", "ex31.htm", "10-K/A", "2026-11-03"),      # exhibit of the same filing
                            _hit(352955, "0001437749-26-036929", "ckx.htm", "10-Q", "2026-11-04"),
                            _hit(999, "0009-26-1", "x.htm", "10-Q", "2026-11-04"),                           # not watched
                            _hit(1627223, "0001-26-2", "s1.htm", "S-1", "2026-11-04")]}}                      # not a periodic report


def fake_get(params):
    async def f():
        if params.get("ciks") == f"{352955:010d}":
            return {"hits": {"hits": [_hit(352955, "0001437749-25-1", "old.htm", "10-K", "2026-03-01")]}}   # said so last year
        if params.get("ciks"):
            return {"hits": {"hits": []}}
        assert params["startdt"] == "2026-11-01" and params["enddt"] == "2026-11-05" and "were not effective" in params["q"]
        return RECENT
    return f()


def test_parse():
    rs = S.parse_mw(RECENT)
    assert [r["acc"] for r in rs] == ["0001104659-26-122164", "0001437749-26-036929", "0009-26-1"]
    assert rs[0]["url"] == "https://www.sec.gov/Archives/edgar/data/1627223/000110465926122164/tm2628899d1_10ka.htm"
    assert S.parse_mw({}) == [] and S.parse_mw(None) == []


def test_new_only():
    w = {"1627223": ["CC", "科慕"], "352955": ["CKX", "CKX Lands"]}
    r = asyncio.run(S.mw_new(w, NOW, get=fake_get))
    assert [(x["cik"], x["form"]) for x in r] == [("1627223", "10-K/A")], r      # CKX said it last year → not new


def test_title_and_severity():
    t = S.title_of("CC", "科慕", {"form": "10-K/A"}, "MW")
    assert t.startswith("SEC 申報：科慕（CC）年報修正版寫明「揭露控制與程序沒有效」") and "前一年的財報沒這樣寫" in t
    assert S.severity({"item": "MW", "t": t}) == 4
    pub = S.public({"ts": 1, "alerts": [{"t": t, "url": "https://www.sec.gov/x", "ts": 1, "sym": "CC", "item": "MW"}]})
    assert pub["items"][0]["alert"] and pub["items"][0]["sev"] == 4 and "重大申報" in pub["items"][0]["tags"]


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("sec material-weakness tests passed")
