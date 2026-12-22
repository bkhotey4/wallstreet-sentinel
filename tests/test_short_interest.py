"""美股放空餘額（2026-12-16）：FINRA 真實檔（11/30、11/13 兩期節錄）、自己算回補天數、軋空候選門檻、卡片不用禁用詞。
Run: PYTHONPATH=. python tests/test_short_interest.py"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wsb.data import short_interest as S  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "samples_1216"
BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]


def test_parse_and_ratios():
    rows = S.parse((FX / "finra_shrt20261130_trim.csv").read_text(encoding="utf-8"))
    assert rows["NVDA"]["cur"] == 333748482 and rows["NVDA"]["adv"] == 397322858, rows["NVDA"]
    assert all(r["cls"] != "OTC" for r in rows.values())
    full = {r["sym"]: r for r in S.enrich(rows, {"GME": 447e6, "NVDA": 24.3e9, "BAD": 1.0}, {"GME": {"mcap": 1.1e10, "name": "GameStop"}})}
    assert full["NVDA"]["dtc"] == 0.84, full["NVDA"]                 # FINRA shows 1.00; ours is the real ratio
    assert full["GME"]["dtc"] == 5.68 and full["GME"]["pct"] == 9.7 and full["GME"]["chg"] == 6.0 and full["GME"]["name"] == "GameStop"
    sq = S.squeeze([{"sym": "X", "pct": 30, "dtc": 8, "adv": 1e6, "mcap": 1e9}, {"sym": "Y", "pct": 30, "dtc": 2, "adv": 1e6, "mcap": 1e9},
                    {"sym": "Z", "pct": 30, "dtc": 8, "adv": 1e4, "mcap": 1e9}, {"sym": "W", "pct": 20, "dtc": 9, "adv": 1e6, "mcap": 5e9}])
    assert [r["sym"] for r in sq] == ["X", "W"], sq
    assert S.candidates("2026-11-30", date(2026, 12, 16))[0] == "2026-12-10"
    assert "2026-12-31" in S.candidates("2026-12-15", date(2027, 1, 2))


def test_common_and_sec_shares():
    """12-16 PC run: SOMN (Southern Co 2025 Series A Corporate Units) and METAM showed up as big-company risers."""
    ciks = {"SO": "92122", "META": "1326801", "NVDA": "1045810"}
    assert S.common("SO", "Southern Company (The)", ciks) and not S.common("SOMN", "Southern Company 2025 Series A Corporate Units", ciks)
    assert not S.common("METAM", "Meta Platforms Inc.", ciks)          # not an SEC ticker
    assert not S.common("XYZP", "XYZ Corp 6.5% Fixed-Rate Notes", {}) and S.common("XYZ", "XYZ Corp", {})
    # PC re-run: FINRA's 30-char name hides 'Units'; METAM/GOOGN ARE in SEC's map under META's/Alphabet's CIK
    ciks.update({"METAM": "1326801", "GOOGL": "1652044", "GOOG": "1652044", "GOOGN": "1652044", "SOMN": "92122"})
    mc = {"SOMN": {"mcap": 5.5e10, "name": "Southern Company (The) 2025 Series A Corporate Units"}, "SO": {"mcap": 1.08e11},
          "METAM": {"mcap": 1.34e11}, "META": {"mcap": 1.68e12}, "GOOGN": {"mcap": 4.91e11},
          "GOOGL": {"mcap": 3.28e12}, "GOOG": {"mcap": 3.23e12}}
    assert not S.common("SOMN", "Southern Company (The) 2025 Se", ciks, mc)
    assert not S.common("METAM", "Meta Platforms Inc.", ciks, mc) and not S.common("GOOGN", "Alphabet Inc.", ciks, mc)
    assert all(S.common(t, "x", ciks, mc) for t in ("META", "GOOGL", "GOOG", "SO"))
    tmp = pathlib.Path(tempfile.mkdtemp())
    old = S.SHARES_FILE
    S.SHARES_FILE = tmp / "sh.json"
    try:
        calls = []

        def fetch(y, q):
            calls.append((y, q))
            return {"data": [{"cik": 1045810, "val": 24.3e9}]} if (y, q) == ("2026", "4") else {"data": [{"cik": 1045810, "val": 1.0}, {"cik": 92122, "val": 1.1e9}]}
        v = S.sec_shares(date(2026, 12, 16), fetch=fetch)
        assert v == {"1045810": 24.3e9, "92122": 1.1e9} and calls[0] == ("2026", "4") and len(calls) == 4, (v, calls)
        assert S.sec_shares(date(2026, 12, 16), fetch=lambda y, q: 1 / 0) == v           # cached a week
        import wsb.data.edgar_holdings as EH
        old_m, EH._MAP_FILE = EH._MAP_FILE, tmp / "sec_tickers.json"
        try:                                                  # empty data folder: the SEC map is fetched and cached
            js = {"0": {"cik_str": 1045810, "ticker": "NVDA", "title": "NVIDIA CORP"}, "1": {"cik_str": 1018724, "ticker": "BRK.B", "title": "x"}}
            assert S.ticker_ciks(fetch=lambda: js) == {"NVDA": "1045810", "BRK-B": "1018724"} and EH._MAP_FILE.exists()
            assert S.ticker_ciks(fetch=lambda: 1 / 0) == {"NVDA": "1045810", "BRK-B": "1018724"}
        finally:
            EH._MAP_FILE = old_m
    finally:
        S.SHARES_FILE = old


def test_refresh_and_card():
    tmp = pathlib.Path(tempfile.mkdtemp())
    old = S.FILE, S.SEED, S.shares_out, S.mcaps, S.tracked_syms
    S.FILE, S.SEED = tmp / "si.json", tmp / "seed.json"
    S.shares_out = lambda *a: {"GME": 447e6, "NVDA": 24.3e9, "SMCI": 6e8}
    S.mcaps = lambda: {"GME": {"mcap": 1.1e10}, "NVDA": {"mcap": 4.4e12}, "SMCI": {"mcap": 2.5e10}}
    S.tracked_syms = lambda: ["NVDA", "SMCI"]
    old_c = S.ticker_ciks
    S.ticker_ciks = lambda: {}
    try:
        cur = (FX / "finra_shrt20261130_trim.csv").read_text(encoding="utf-8")
        d = S.refresh(force=True, today=date(2026, 12, 16), fetch=lambda day: cur if day == "2026-11-30" else None)
        assert d["settle"] == "2026-11-30" and "NVDA" in d["rows"] and d["n_all"] > 500, (d.get("settle"), len(d.get("rows") or {}))
        d2 = S.refresh(force=True, today=date(2026, 12, 16), fetch=lambda day: None)     # nothing newer yet: keeps the period
        assert d2["settle"] == "2026-11-30" and d2["tried"] == 7
        # 12-18: a clean "not yet" still counts as checked.  12-22: >= because the Windows clock ticks every ~15 ms, so the two
        # time.time() calls can return the same value (this line failed one publish run out of three on the PC)
        assert d2.get("checked") and d2["checked"] >= d2["ts"]
        from tools import site_stamp as ST
        assert ST._short_int()[0] == d2["checked"], ST._short_int()       # the card's check time follows it
        c0 = d2["checked"]

        def boom(day):
            raise OSError("down")
        d2b = S.refresh(force=True, today=date(2026, 12, 16), fetch=boom)  # a failing fetch must not look checked
        assert d2b["checked"] == c0, (d2b.get("checked"), c0)
        newer = cur.replace("2026-11-30", "2026-12-15").replace('"20261130"', '"20261215"')
        d3 = S.refresh(force=True, today=date(2026, 12, 24), fetch=lambda day: newer if day == "2026-12-15" else None)
        assert d3["settle"] == "2026-12-15" and "2026-12-15" in d3["dates"], d3.get("settle")
        S.SEED.write_text(json.dumps({**d3, "settle": "2026-12-31"}), encoding="utf-8")
        assert S.load()["settle"] == "2026-12-31"                    # a newer PC seed wins
        from tools import site_short_interest as C
        h = C.sec_short_interest()
        assert "FINRA 12/31 結算的空單餘額" in h and "NVDA" in h and "SMCI" in h, h[:500]
        assert not any(w in h for w in BANNED), [w for w in BANNED if w in h]
    finally:
        S.FILE, S.SEED, S.shares_out, S.mcaps, S.tracked_syms = old
        S.ticker_ciks = old_c


if __name__ == "__main__":
    for f in (test_parse_and_ratios, test_common_and_sec_shares, test_refresh_and_card):
        f()
        print("ok", f.__name__)
