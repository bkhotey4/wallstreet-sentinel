"""委託書要求提高可發行股數（12-31，美超微 12-14／12-23 的原文），以及全文搜尋類警報送得出去。Run: python -m tests.test_sec_auth_shares"""
import asyncio
from datetime import datetime, timezone

from wsb.data import sec_officers as S

SMCI = ("a further amendment of the Super Micro Computer, Inc. Certificate of Incorporation to increase the number of authorized shares of "
        "common stock from 1,000,000,000 shares to 1,750,000,000 shares. 6. To transact such other business")
LAM = "the Board may increase the number of authorized shares or take other action under the stock incentive plan"
W = {"1375365": ["SMCI", "美超微"], "707549": ["LRCX", "科林研發"]}


def _hit(cik, acc, form, date):
    return {"_id": f"{acc}:doc.htm", "_source": {"ciks": [f"{cik:010d}"], "form": form, "file_date": date}}


ALL = [_hit(1375365, "0001-26-28", "PRE 14A", "2026-12-14"), _hit(1375365, "0001-26-29", "DEF 14A", "2026-12-23"),
       _hit(707549, "0002-26-47", "DEF 14A", "2026-12-14"), _hit(999, "0003-26-1", "PRE 14A", "2026-12-14")]


async def _get(p):
    rows = [h for h in ALL if p["startdt"] <= h["_source"]["file_date"] <= p["enddt"] and p.get("ciks", h["_source"]["ciks"][0]) == h["_source"]["ciks"][0]]
    return {"hits": {"hits": rows}}


async def _text(url):
    return SMCI if "/1375365/" in url else LAM


def _run(day, get=_get):
    return asyncio.run(S.au_new(W, datetime.fromisoformat(day + "T20:00:00+00:00").timestamp(), get=get, text=_text))


def test_numbers():
    assert S.authorized_of(SMCI) == {"from": 1_000_000_000, "to": 1_750_000_000}
    assert S.authorized_of(LAM) is None
    assert S.authorized_of("reduce the authorized shares from 500,000,000 to 100,000,000 shares") is None      # a cut is not dilution
    assert S.shares_zh(1_750_000_000) == "17.5 億股" and S.shares_zh(50_000_000) == "5,000 萬股"


def test_first_time_only():
    r = _run("2026-12-15")
    assert [(x["cik"], x["form"], x["sh_to"]) for x in r] == [("1375365", "PRE 14A", 1_750_000_000)], r
    assert _run("2026-12-24") == []                         # the definitive version repeats the preliminary one


def test_error_answer_is_not_none_found():
    async def bad(p):
        return {"message": "Internal server error"}
    try:
        _run("2026-12-15", bad)
    except ValueError:
        return
    raise AssertionError("an SEC error answer was read as 'nothing found'")


def test_title_and_push_age():
    k = {"sh_from": 1_000_000_000, "sh_to": 1_750_000_000}
    t = S.title_of("SMCI", "美超微", k, "AUTH")
    assert "10 億股提高到 17.5 億股" in t and "不等於馬上發新股" in t, t
    assert S.severity({"item": "AUTH", "t": t}) == 2
    assert S.public({"alerts": [{"t": t, "url": "u", "ts": 1, "sym": "SMCI", "item": "AUTH"}]})["items"][0]["sev"] == 2
    now = datetime(2026, 12, 15, 20, tzinfo=timezone.utc).timestamp()
    a = {"ts": datetime(2026, 12, 14, tzinfo=timezone.utc).timestamp(), "found": now}      # filed 44 hours before by date, found now
    assert now - S.alert_ts(a) == 0 and S.alert_ts({"ts": 5}) == 5
    src = open(S.__file__, encoding="utf-8").read()
    assert src.count('"found": int(now)') == 2               # both search-based alerts (MW, AUTH) carry it


if __name__ == "__main__":
    for k_, f in list(globals().items()):
        if k_.startswith("test_"):
            f()
    print("authorized-shares tests passed")
