"""12-20 美股IPO速報 faster: SEC latest-filings feed every 5 minutes (wsb/data/ipo_data.refresh_fast), the delay measured
from the filing's EDGAR public time (ipo_radar.event_time), and ipo: alerts sent immediately (not in the hourly digest)."""
from __future__ import annotations

import asyncio
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch


def ts(s: str) -> float:
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()


def main() -> None:
    from wsb.data import ipo_data as I
    from wsb.analytics import ipo_radar as IR

    # timeline keeps EDGAR's acceptance time of the newest S-1 and of the 424B4
    sub = {"name": "Co", "filings": {"recent": {
        "form": ["424B4", "S-1/A", "S-1"], "filingDate": ["2026-12-17", "2026-12-08", "2026-11-20"],
        "accessionNumber": ["a3", "a2", "a1"], "primaryDocument": ["p.htm", "s1a.htm", "s1.htm"],
        "acceptanceDateTime": ["2026-12-17T21:10:00.000Z", "2026-12-08T13:00:00.000Z", "2026-11-20T15:00:00.000Z"]}}}
    tl = I.timeline(sub)
    assert tl["doc"]["at"] == "2026-12-08T13:00:00.000Z" and tl["doc"]["form"] == "S-1/A", tl["doc"]
    assert tl["p_doc"]["at"] == "2026-12-17T21:10:00.000Z" and tl["p_doc"]["form"] == "424B4", tl["p_doc"]
    # older submissions without acceptanceDateTime still parse
    sub2 = json.loads(json.dumps(sub))
    del sub2["filings"]["recent"]["acceptanceDateTime"]
    assert I.timeline(sub2)["doc"]["at"] is None

    # event_time: 424B4 accepted 16:10 ET (before 17:30) → public right away; an S-1/A at 08:00 ET → as accepted
    assert IR.event_time(tl, "STAGE_2_PRICED") == ts("2026-12-17 21:10")
    assert IR.event_time(tl, "STAGE_1_PRICE_RANGE") == ts("2026-12-08 13:00")
    # accepted 19:00 ET Friday → EDGAR shows it Monday 06:00 ET
    assert IR.event_time({"doc": {"at": "2026-12-19T00:00:00Z", "form": "S-1"}}, "STAGE_0_DISCOVERY") == ts("2026-12-21 11:00")
    assert IR.event_time({"doc": {"acc": "x"}}, "STAGE_0_DISCOVERY") is None

    # refresh_fast with a temp cache and stubbed SEC
    tmp = Path(tempfile.mkdtemp())
    with patch.object(I, "FILE", tmp / "earn_ipo.json"), patch.object(I, "DOCS", tmp / "earn_ipo_docs.json"):
        # not seeded → does nothing (the site build back-fills two years)
        assert asyncio.run(I.refresh_fast()) == {}
        I._save({"pv": I.PV, "us": {"filers": {"1": {"name": "Old", "kind": "ipo", "seen": "2026-11-01"}}}}, I.FILE)

        feed = {"S-1": [{"form": "S-1/A", "name": "NewCo", "cik": 7, "role": "Filer", "ts": 2000, "date": "2026-12-21", "acc": "n1"}],
                "F-1": [],
                "424B4": [{"form": "424B4", "name": "PriceCo", "cik": 8, "role": "Filer", "ts": 2100, "date": "2026-12-21", "acc": "p1"}]}
        calls = []

        async def page(t, last, pages, deadline, forms=None):
            calls.append((t, last))
            if not last:
                return [], 1000, True              # first run: one window, only sets the mark
            return feed[t], max([r["ts"] for r in feed[t]] or [last]), True

        seen_only = []

        async def fake_us(d, docs, deadline, only=None):
            seen_only.append(set(only))
            for c in only:
                d["us"]["filers"][c].update({"kind": "ipo", "sts": 1.0})

        with patch("wsb.data.tenq.page_current", page), patch.object(I, "refresh_us", fake_us):
            r1 = asyncio.run(I.refresh_fast())
            assert r1 == {"seen": 0, "read": 0}, r1
            d = I.load(I.FILE)
            assert d["us"]["cur"] == {"S-1": 1000, "F-1": 1000, "424B4": 1000} and not seen_only
            r2 = asyncio.run(I.refresh_fast())
            assert r2 == {"seen": 2, "read": 2}, r2
            assert seen_only == [{"7", "8"}]
            d = I.load(I.FILE)
            f = d["us"]["filers"]
            assert f["7"]["seen"] == "2026-12-21" and f["8"]["b4"] and f["8"]["kind"] == "ipo" and f["1"]["name"] == "Old"
            assert d["us"]["cur"] == {"S-1": 2000, "F-1": 1000, "424B4": 2100}
            assert calls[-3:] == [("S-1", 1000), ("F-1", 1000), ("424B4", 1000)]

    # refresh_us(only=…) reads just those companies' submissions and never the whole-prospectus financials
    d = {"us": {"disc_to": "2026-12-21", "filers": {
        "7": {"name": "NewCo", "seen": "2026-12-21", "sub_seen": "2026-12-21", "sts": 9e12},
        "9": {"name": "Other", "seen": "2026-12-21", "sub_seen": "2026-12-01"}}}}
    got = []

    async def fake_get(url, **kw):
        got.append(url)
        return sub

    async def no_head(*a, **k):
        raise AssertionError("no document reads in this test")

    with patch.object(I.http, "get", fake_get), patch.object(I, "_head", no_head), patch.object(I, "parse_cover", lambda t: {}):
        f7 = d["us"]["filers"]["7"]
        f7["cover_acc"], f7["cover_v"] = "a2", I.COVER_V           # cover already read → no head read
        f7["offer"] = 30.0
        f7["fwp_seen"] = []
        asyncio.run(I.refresh_us(d, {}, __import__("time").time() + 60, only={"7"}))
    assert got == [I.SUB.format(7)], got                              # not CIK 9, no EFTS discovery
    assert d["us"]["filers"]["7"]["doc"]["at"] == "2026-12-08T13:00:00.000Z"
    assert "fin" not in d["us"]["filers"]["7"]

    # tiering + settings: ipo: goes out now; the radar polls every 5 minutes
    from wsb.bot.app import Alert
    from wsb.bot import tiering as T
    from wsb.config import SETTINGS
    a = Alert("ipo:7:STAGE_1_PRICE_RANGE:2026-12-21", "ℹ️ INFO", "t", "d")
    assert T.split([a], SETTINGS["alerts"]["tiering"]) == ([a], [])
    assert SETTINGS["refresh"]["ipo_radar"] <= 300
    print("test_ipo_fast ok")


if __name__ == "__main__":
    main()
