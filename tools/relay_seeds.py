"""PC → cloud relay of public Taiwan data the cloud build often cannot fetch (公開資訊觀測站 blocks datacenter addresses).
Writes research_feed/tw_rev_seed.json (monthly revenue, 24 months), tw_irs_seed.json (法說會 calendar), tw_corp_seed.json (庫藏股) and
tw_qdeep_seed.json (12-10: 台股季報附註掃描, wsb/data/twq.py) in
wallstreet-sentinel, each with its own fetch time.  Run daily by the wss-daily-maintain-expand and wss-tw-forecast-daily routines
(added 2026-11-22: the revenue seed had been written once by hand and would have stayed at October forever).
Run: python -m tools.relay_seeds"""
from __future__ import annotations

import json
from pathlib import Path

FEED = Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed"


def main(feed: Path = FEED) -> dict:
    FEED = feed  # noqa: N806  (11-26: tools.relay_push writes into its own clone of the public repo)
    from wsb.data import tw_desk as D
    from wsb.data import tw_irs as I
    out = {}
    try:
        from wsb.data import http as _H
        _H.run(D.refresh_rev(120))             # 12-08: closes its HTTP session (the last 'Event loop is closed' in relay_push.log)
        s = D.rev_seed(FEED / "tw_rev_seed.json")
        out["rev"] = {"fetched": s.get("fetched"), "months": sorted(s.get("months") or {})[-1:]}
    except Exception as e:  # noqa: BLE001
        out["rev"] = {"error": str(e)}
    try:
        s = I.write_seed(FEED / "tw_irs_seed.json")
        out["irs"] = {"fetched": s.get("fetched"), "rows": len(s.get("rows") or [])}
    except Exception as e:  # noqa: BLE001
        out["irs"] = {"error": str(e)}
    try:
        from wsb.data import tw_corp as C
        s = C.write_seed(FEED / "tw_corp_seed.json")
        out["corp"] = {"fetched": s.get("fetched"), "buybacks": len(s.get("buybacks") or [])}
    except Exception as e:  # noqa: BLE001
        out["corp"] = {"error": str(e)}
    try:
        from wsb.data import tw_chips as CH
        s = CH.write_seed(FEED / "tw_chips_seed.json")
        out["chips"] = {"fetched": s.get("fetched"), "large": bool(s.get("large"))}
    except Exception as e:  # noqa: BLE001
        out["chips"] = {"error": str(e)}
    try:
        from wsb.data import tw_macro2 as M2
        s = M2.write_seed(FEED / "tw_macro2_seed.json")
        out["macro2"] = {"fetched": s.get("fetched"), "pmi": (s.get("pmi") or [{}])[-1].get("ym"), "unemp": (s.get("unemp") or [{}])[-1].get("ym"), "wage": (s.get("wage") or [{}])[-1].get("ym"), "stat": (s.get("stat") or [{}])[-1].get("ym")}
    except Exception as e:  # noqa: BLE001
        out["macro2"] = {"error": str(e)}
    try:
        from wsb.data import tw_nsf as NS
        s = NS.write_seed(FEED / "tw_nsf_seed.json")
        out["nsf"] = {"fetched": s.get("fetched"), "latest": (s.get("news") or [{}])[0].get("date")}
    except Exception as e:  # noqa: BLE001
        out["nsf"] = {"error": str(e)}
    try:
        from wsb.data import tw_night as TN
        s = TN.write_seed(FEED / "tw_night_seed.json")
        out["night"] = {"fetched": s.get("fetched"), "session": s.get("session")}
    except Exception as e:  # noqa: BLE001
        out["night"] = {"error": str(e)}
    try:                                                   # 11-30: Put/Call history for the 台股頁 percentile light
        from wsb.data import tw_pcr as TPC
        s = TPC.write_seed(FEED / "tw_pcr_seed.json")
        out["pcr"] = {"days": len(s.get("days") or {}), "last": max(s.get("days") or {"": 0})}
    except Exception as e:  # noqa: BLE001
        out["pcr"] = {"error": str(e)}
    try:                                                   # 11-30: 三大法人選擇權買賣權分計 for the 籌碼頁「誰在賣買權」
        from wsb.data import tw_opt_inst as TOI
        s = TOI.write_seed(FEED / "tw_opt_inst_seed.json")
        out["opt_inst"] = {"days": len(s.get("days") or {}), "last": max(s.get("days") or {"": 0})}
    except Exception as e:  # noqa: BLE001
        out["opt_inst"] = {"error": str(e)}
    try:                                                   # 12-14: 台指選擇權各履約價未平倉＋最大痛點（期交所 OpenAPI）
        from wsb.data import tw_opt_strikes as TOS
        s = TOS.write_seed(FEED / "tw_opt_strikes_seed.json")
        out["opt_strikes"] = {"day": s.get("day"), "contract": s.get("contract"), "strikes": len(s.get("strikes") or [])}
    except Exception as e:  # noqa: BLE001
        out["opt_strikes"] = {"error": str(e)}
    try:                                                   # 12-19: 台指選擇權隱含機率（結算價精簡版，雲端連不到期交所）
        from wsb.analytics import txo_implied as TXI
        s = TXI.write_seed(FEED / "txo_seed.json")
        out["txo"] = {"day": s.get("day"), "contracts": len(s.get("c") or {})}
    except Exception as e:  # noqa: BLE001
        out["txo"] = {"error": str(e)}
    try:                                                   # 12-16: 南向資金、JPX 投資部門別、日銀日程（雲端可能連不到）
        from wsb.data import hkjp as HJ
        s = HJ.write_seed(FEED / "hkjp_seed.json")
        out["hkjp"] = {"hk": max(s.get("hk") or {"": 0}) or None, "jp": max(s.get("jp") or {"": 0}) or None, "boj": len(s.get("boj") or [])}
    except Exception as e:  # noqa: BLE001
        out["hkjp"] = {"error": str(e)}
    try:                                                   # 12-16: FINRA 空單餘額（PC 有 SEC 流通股數）
        from wsb.data import short_interest as SHI
        s = SHI.write_seed(FEED / "short_interest_seed.json")
        out["short_interest"] = {"settle": s.get("settle"), "rows": len(s.get("rows") or {})}
    except Exception as e:  # noqa: BLE001
        out["short_interest"] = {"error": str(e)}
    try:                                                   # 12-16: 眾議院表決
        from wsb.data import house_votes as HVS
        s = HVS.write_seed(FEED / "house_votes_seed.json")
        out["house_votes"] = {"votes": len(s.get("votes") or []), "last": (s.get("votes") or [{}])[0].get("roll")}
    except Exception as e:  # noqa: BLE001
        out["house_votes"] = {"error": str(e)}
    try:                                                   # 12-24: 已送交總統的法案（官方狀態檔）
        from wsb.data import bill_watch as BWS
        s = BWS.write_seed(FEED / "bill_watch_seed.json")
        out["bills"] = {k: b.get("latest") for k, b in (s.get("bills") or {}).items()}
    except Exception as e:  # noqa: BLE001
        out["bills"] = {"error": str(e)}
    try:
        from wsb.data import tw_msci as MS
        s = MS.write_seed(FEED / "tw_msci_seed.json")
        out["msci"] = {"fetched": s.get("fetched"), "days": len(s.get("snaps") or {})}
    except Exception as e:  # noqa: BLE001
        out["msci"] = {"error": str(e)}
    try:                                                   # quarterly statements: when stale (> 3 days) or a newer quarter is filed
        import time as _t
        from wsb.data import tw_chips as CH
        f = FEED / "tw_fin_seed.json"
        have = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        want = {f"{y}Q{q}" for y, q in CH.fin_quarters()}          # 11-27: includes the newest quarter a year earlier
        if _t.time() - (f.stat().st_mtime if f.exists() else 0) > 3 * 86400 or not want <= set(have.get("snaps") or {}):
            s = CH.write_fin_seed(f)
            out["fin"] = {"fetched": s.get("fetched"), "quarters": sorted(s.get("snaps") or {})}
        else:
            out["fin"] = {"kept": have.get("fetched")}
    except Exception as e:  # noqa: BLE001
        out["fin"] = {"error": str(e)}
    try:                                                   # 12-10: 台股季報深度體檢 — every listed/OTC company's latest report notes,
        from wsb.data import twq as TQ                     # a 5-minute batch per run (≈ 2 days for the whole market)
        TQ.refresh()
        out["twq"] = TQ.write_seed(FEED / "tw_qdeep_seed.json", FEED / "twq_deep.json")
    except Exception as e:  # noqa: BLE001
        out["twq"] = {"error": str(e)}
    try:                                                   # 12-10: 台股申報雷達 — 重大訊息分類存檔、10% 大股東、董監持股、股東會、
        from wsb.data import tw_filings as TF              # 裁罰、經營權異動、私募、每月資金貸與及背書保證
        TF.refresh()
        out["tw_filings"] = TF.write_seed(FEED / "tw_filings_seed.json")
    except Exception as e:  # noqa: BLE001
        out["tw_filings"] = {"error": str(e)}
    return out


if __name__ == "__main__":                # 11-26: writes and uploads by itself (tools.relay_push), so no seed waits for a hand commit
    from tools import relay_push as RP
    print(json.dumps(RP.run(), ensure_ascii=False, default=str))
