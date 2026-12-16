"""港股・日股分頁（2026-12-16）：港交所南向、JPX 投資部門別、日銀日程用 12-16 家裡電腦抓的真實檔測，不連網。
Run: PYTHONPATH=. python tests/test_hkjp.py"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wsb.data import hkjp as H  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "samples_1216"
BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]


def hk_store():
    files = {k: (FX / f"hkex_daily_{k.replace('-', '')}e.js").read_text(encoding="utf-8") for k in ("2026-12-11", "2026-12-14", "2026-12-15")}
    d = {}
    n = H.refresh_hk(d, date(2026, 12, 16), fetch=lambda x: files.get(x.isoformat(), ""))
    return d, n


def test_hk():
    p = H.parse_hk((FX / "hkex_daily_20261215e.js").read_text(encoding="utf-8"))
    assert p["day"] == "2026-12-15" and p["sse"][:2] == [27015.09, 19701.86] and p["szse"][:2] == [13285.14, 10321.17], p
    assert abs(H.hk_net(p) - (27015.09 - 19701.86 + 13285.14 - 10321.17)) < 0.01
    assert p["top"][0][0] == "00100"                                  # same stock on both sides is summed
    assert H.parse_hk("") is None and H.parse_hk("tabData = [{\"market\": \"SSE Northbound\"}]") is None
    d, n = hk_store()
    assert n == 3 and sorted(d["hk"]) == ["2026-12-11", "2026-12-14", "2026-12-15"], d["hk"].keys()
    assert "2026-12-12" not in d["hk_miss"]                          # a Saturday is never asked for
    v = H.hk_view(d)
    assert v["day"] == "2026-12-15" and v["streak"] == 3 and v["n5"] == 3 and v["pct"] is None, v
    again = H.refresh_hk(d, date(2026, 12, 16), fetch=lambda x: "")   # nothing new: nothing lost
    assert again == 0 and len(d["hk"]) == 3


def test_jp():
    p = H.parse_jpx((FX / "jpx_stock_1_w_20261130_20261204.xlsx").read_bytes())
    g = H.jp_groups(p["markets"]["Prime"])
    assert g["foreign"] == -5731.9 and g["individual"] == -2726.0 and g["trust"] == 7079.5 and g["biz"] == 2430.4, g
    links = H.jpx_links((FX / "jpx_investor_type.html").read_text(encoding="utf-8"))
    assert len(links) == 5 and links[0]["start"] == "2026-11-30" and links[0]["end"] == "2026-12-04", links[0]
    raw = (FX / "jpx_stock_1_w_20261130_20261204.xlsx").read_bytes()
    d = {}
    n = H.refresh_jp(d, fetch_index=lambda: (FX / "jpx_investor_type.html").read_text(encoding="utf-8"),
                     fetch_file=lambda u: raw if "20261130" in u else b"")
    assert n == 1 and list(d["jp"]) == ["2026-11-30"], d
    v = H.jp_view(d)
    assert v["last"]["foreign"] == -5731.9 and v["streak"] == 1, v


def test_boj():
    b = H.parse_boj((FX / "boj_mpm_schedule.html").read_text(encoding="utf-8"))
    assert {"start": "2026-12-17", "end": "2026-12-18", "outlook": False} in b
    assert {"start": "2027-01-21", "end": "2027-01-22", "outlook": True} in b
    assert len([m for m in b if m["start"].startswith("2027")]) == 8
    assert H.next_boj({"boj": b}, date(2026, 12, 18))["end"] == "2026-12-18"
    assert H.next_boj({"boj": b}, date(2026, 12, 19))["start"] == "2027-01-21"


def test_cards_and_merge():
    from tools import site_hkjp as S
    tmp = pathlib.Path(tempfile.mkdtemp())
    old_f, old_s = H.FILE, H.SEED
    H.FILE, H.SEED = tmp / "econ_hkjp.json", tmp / "seed.json"
    try:
        d, _n = hk_store()
        raw = (FX / "jpx_stock_1_w_20261130_20261204.xlsx").read_bytes()
        H.refresh_jp(d, fetch_index=lambda: (FX / "jpx_investor_type.html").read_text(encoding="utf-8"), fetch_file=lambda u: raw if "20261130" in u else b"")
        d["boj"] = H.parse_boj((FX / "boj_mpm_schedule.html").read_text(encoding="utf-8"))
        import json
        H.SEED.write_text(json.dumps(d), encoding="utf-8")            # only the PC seed exists (cloud blocked)
        hk = S.sec_hk_southbound()
        jp = S.sec_jp_investors()
        assert "南向資金淨買入 102.8 億港元" in hk and "MINIMAX-W" in hk, hk[:400]
        assert "海外投資家在東證 Prime 市場淨賣超 5,732 億日圓" in jp, jp[:400]
        for h in (hk, jp, S.NOTE_BOJ):
            assert not any(w in h for w in BANNED), [w for w in BANNED if w in h]
        sp = S.spread_view([("2026-12-10", 3.70), ("2026-12-11", 3.60)], [("2026-12-10", 1.20), ("2026-12-11", 1.25)])
        assert sp["spread"] == 2.35 and sp["chg"] == -0.15, sp
        lead = S.boj_lead(H.next_boj(d, date(2026, 12, 16)), sp, date(2026, 12, 16))
        assert "12/17～12/18，2 天後公布決定" in lead and "2.35 個百分點" in lead, lead
        up = S.upcoming(d, date(2026, 12, 16), 3)
        assert len(up) == 1 and up[0]["tpe"].startswith("2026-12-18") and up[0]["key"] == "boj", up
        m = H.merge({"hk": {"2026-12-15": 1}}, {"hk": {"2026-12-14": 2, "2026-12-15": 9}})
        assert m["hk"] == {"2026-12-14": 2, "2026-12-15": 1}, m        # own fetch wins on the same day
    finally:
        H.FILE, H.SEED = old_f, old_s


if __name__ == "__main__":
    for f in (test_hk, test_jp, test_boj, test_cards_and_merge):
        f()
        print("ok", f.__name__)
