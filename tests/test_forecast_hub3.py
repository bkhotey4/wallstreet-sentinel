"""預測中心第三批（2026-12-21）：併購套利、S&P 500 納入預測、財報品質分、內部人集體自掏腰包＋庫藏股窗口、情境壓力測試。
檢查：併購條件解析（現金／換股／SPAC 不算）、宣布前價格、隱含談成機率只算全現金案、F／M 分數、單季淨利（Q4＝全年−前三季）、
同公司的特別股不重複、過舊財報不算、S&P 條件篩選與季度調整日、內部人集體買與庫藏股禁止期、壓力測試迴歸方向、卡片能畫且無禁用詞。
Run: PYTHONPATH=. python tests/test_forecast_hub3.py"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import types
from datetime import date, datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp())

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wsb.analytics import insider_bb as IB  # noqa: E402
from wsb.analytics import merger_arb as MA  # noqa: E402
from wsb.analytics import quality as Q  # noqa: E402
from wsb.analytics import spx_add as SA  # noqa: E402
from wsb.analytics import whatif as WI  # noqa: E402
from wsb.data import fundamentals as FU  # noqa: E402

BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]
TODAY = date(2026, 12, 21)

CASH_DOC = ("<html><body><p>Acme Corp (NYSE: ACME) agreed to be acquired. Each share will be converted into the right to receive "
            "$25.50 in cash, without interest. Holders will receive $25.50 in cash per share. The merger is expected to close "
            "in the second quarter of 2027, subject to approval.</p></body></html>")
STOCK_DOC = ("<p>Each share of Target common stock will be converted into 0.7463 shares of Buyer common stock. "
             "Buyer common stock trades under the trading symbol “BUYR.” The exchange ratio of 0.7463 shares of Buyer common stock "
             "is fixed. The merger is anticipated to be completed in the first quarter of 2027.</p>")
SPAC_DOC = "<p>" + "The trust account will fund the business combination. " * 10 + "$10.00 in cash per share.</p>"


def test_parse_terms_cash_stock_spac():
    c = MA.parse_terms(CASH_DOC, "ACME")
    assert c and c["cash"] == 25.5 and c["kind"] == "cash" and c["ratio"] is None
    assert c["close"] == "2027-06-30", c
    s = MA.parse_terms(STOCK_DOC, "TGT")
    assert s and s["ratio"] == 0.7463 and s["acq"] == "BUYR" and s["kind"] == "stock" and s["close"] == "2027-03-31", s
    assert MA.parse_terms(SPAC_DOC) is None, "SPAC deals have no fixed price to arbitrage"
    assert MA.parse_terms("<p>No terms here.</p>") is None


def test_pre_price_and_prob_cash_only():
    day = 86400
    t0 = int(datetime(2026, 9, 1, tzinfo=timezone.utc).timestamp())
    ts = [t0 + i * day for i in range(60)]
    px = [20.0] * 30 + [24.8] * 30                       # +24% jump on day 30 = the announcement
    pre = MA.pre_price(ts, px, ts[35])
    assert pre and pre[0] == 20.0, pre
    assert MA.pre_price(ts, [20.0] * 60, ts[35]) is None, "no jump → no announcement found"
    d = {"px": 24.8, "pre": 20.0, "terms": {"cash": 25.5, "ratio": None, "close": "2027-06-30", "kind": "cash"}}
    m = MA.metrics(d, TODAY)
    assert abs(m["spread"] - (25.5 / 24.8 - 1)) < 1e-9 and m["days"] == (date(2027, 6, 30) - TODAY).days
    assert abs(m["prob"] - (4.8 / 5.5)) < 1e-9 and m["ann"] > m["spread"]
    d2 = {"px": 30.0, "pre": 25.0, "acq_px": 50.0, "terms": {"cash": None, "ratio": 0.7, "close": None, "kind": "stock"}}
    m2 = MA.metrics(d2, TODAY)
    assert abs(m2["value"] - 35.0) < 1e-9 and m2["prob"] is None and m2["ann"] is None, "stock deals: spread only"
    assert MA.metrics({"px": 30.0, "terms": {"cash": None, "ratio": 0.7, "kind": "stock"}}, TODAY) is None, "no buyer price"


def _p(**kw):
    """A parsed fundamentals record: each key → {"v": this year, "prev": a year ago}."""
    return {k: {"v": a, "prev": b} for k, (a, b) in kw.items()}


def test_piotroski_and_beneish():
    good = _p(ni=(120, 100), ocf=(150, 110), assets=(1000, 1000), debt_nc=(200, 250), cur_a=(400, 350), cur_l=(200, 200),
              shares=(100, 101), rev=(1100, 1000), gp=(450, 400), ar=(100, 95), ppe_net=(300, 300), dep=(30, 30), sga=(200, 190))
    f = Q.piotroski(good)
    assert f["f"] == 9 and f["n"] == 9, f
    b = Q.beneish(good)
    assert b and not b["flag"] and b["m"] < Q.M_CUT
    bad = _p(ni=(50, 100), ocf=(-10, 110), assets=(1000, 900), debt_nc=(400, 250), cur_a=(300, 350), cur_l=(250, 200),
             shares=(120, 100), rev=(1500, 1000), gp=(400, 400), ar=(400, 100), ppe_net=(200, 300), dep=(20, 30), sga=(150, 190))
    fb = Q.piotroski(bad)
    assert fb["f"] <= 2, fb
    bb = Q.beneish(bad)
    assert bb and bb["flag"] and ("dsri" in bb["drivers"] or "tata" in bb["drivers"]), bb
    assert Q.piotroski(_p(ni=(1, 0)))["f"] is None, "fewer than 7 tests with data → no score"


def test_score_all_dedupes_and_skips_stale():
    good = _p(ni=(120, 100), ocf=(150, 110), assets=(1000, 1000), debt_nc=(200, 250), cur_a=(400, 350), cur_l=(200, 200),
              shares=(100, 101), rev=(1100, 1000), gp=(450, 400))
    cache = {"MSTR": {"pv": 3, "p": dict(good, end="2026-09-30")},                  # old record without a CIK
             "STRC": {"pv": 3, "cik": 1050446, "p": dict(good, end="2026-09-30")},
             "STRF": {"pv": 3, "cik": 1050446, "p": dict(good, end="2026-09-30")},
             "BTSGU": {"pv": 3, "cik": 1865782, "p": dict(good, end="2026-09-30")},
             "HMC": {"pv": 3, "cik": 715153, "p": dict(good, end="2014-03-31")},     # stopped filing US-GAAP years ago
             "OLD": {"pv": 2, "cik": 1, "p": dict(good, end="2026-09-30")}}
    tmap = {"MSTR": {"cik": 1050446}, "STRC": {"cik": 1050446}, "STRF": {"cik": 1050446}, "BTSG": {"cik": 1865782}, "BTSGU": {"cik": 1865782}}
    syms = [r["sym"] for r in Q.score_all(cache, TODAY, tmap=tmap)]
    assert sorted(syms) == ["BTSG", "MSTR"], syms


def test_last_quarter_q4_from_year():
    def fact(s, e, v, filed="2026-02-01"):
        return {"start": s, "end": e, "val": v, "filed": filed}
    cf = {"facts": {"us-gaap": {"NetIncomeLoss": {"units": {"USD": [
        fact("2025-01-01", "2025-12-31", 400), fact("2025-01-01", "2025-09-30", 300, "2025-11-01"),
        fact("2025-07-01", "2025-09-30", 90, "2025-11-01")]}}}}}
    assert FU.last_quarter(cf, ["NetIncomeLoss"], "2025-12-31") == 100, "Q4 = year − nine months"
    assert FU.last_quarter(cf, ["NetIncomeLoss"], "2025-09-30") == 90
    assert FU.last_quarter(cf, ["NetIncomeLoss"], None) is None


def test_spx_rules():
    assert SA._sibling("AGNCN", {"AGNC"}, {"AGNC": 5, "AGNCN": 5}), "preferred line of a member"
    assert SA._sibling("BRKRP", set(), {"BRKR": 7, "BRKRP": 7}), "preferred next to its own common"
    assert not SA._sibling("ZM", {"ZTS"}, {"ZM": 1, "ZTS": 2})
    assert SA.NOT_COMMON.search("Acme 6.5% Series A Preferred") and not SA.NOT_COMMON.search("Acme Inc.")
    nr = SA.next_rebalance(TODAY)
    assert nr["third_friday"] == "2027-03-19" and nr["days"] == 88, nr
    assert SA.next_rebalance(date(2027, 3, 1))["third_friday"] == "2027-03-19"
    sub = {"name": "Acme Inc", "addresses": {"business": {"stateOrCountry": "CA"}},
           "filings": {"recent": {"form": ["10-Q", "10-K", "8-K"], "filingDate": ["2026-11-01", "2026-02-01", "2026-01-01"]}}}
    assert SA.parse_sub(sub)["ok"]
    sub2 = json.loads(json.dumps(sub))
    sub2["addresses"]["business"]["stateOrCountry"] = "D8"
    assert not SA.parse_sub(sub2)["ok"], "headquartered abroad"
    sub3 = json.loads(json.dumps(sub))
    sub3["name"] = "Pipeline Partners L.P."
    assert not SA.parse_sub(sub3)["ok"], "partnership"
    lg = {"changes": [{"day": "2026-12-22", "added": ["AAA", "BBB"], "removed": ["ZZZ"]}],
          "tops": {"2026-12-01": ["AAA", "CCC"], "2026-10-01": ["BBB"]}}
    sc = SA.score(lg)
    assert [h["sym"] for h in sc["hits"]] == ["AAA"] and [m["sym"] for m in sc["miss"]] == ["BBB"], sc


def test_insider_clusters_and_blackout():
    def row(cik, sym, owner, buy=0, sell=0, title="Director", d="2026-12-15", plan=False):
        return {"cik": cik, "sym": sym, "name": sym + " Inc", "owner": owner, "buy": buy, "sell": sell, "title": title, "date": d, "plan": plan}
    ins = {}
    for i, r in enumerate([row(1, "AAA", "a", 60_000), row(1, "AAA", "b", 50_000), row(1, "AAA", "c", 20_000),      # 3 buyers
                           row(2, "BBB", "d", 80_000, title="Chief Executive Officer"), row(2, "BBB", "e", 40_000),  # CEO + 1
                           row(3, "CCC", "f", 10_000), row(3, "CCC", "g", 10_000), row(3, "CCC", "h", 10_000),     # too small
                           row(4, "DDD", "i", 900_000, plan=True), row(4, "DDD", "j", 900_000), row(4, "DDD", "k", 9e5, d="2026-10-01"),
                           row(5, "EEE", "x", sell=1e6)]):
        ins[str(i)] = r
    cl = IB.clusters(ins, TODAY)
    assert [r["sym"] for r in cl["rows"]] == ["AAA", "BBB"], cl["rows"]
    assert cl["rows"][1]["top"] and not cl["rows"][0]["top"] and cl["sellers"] == 1
    # 12-26: a Form 4 date with an offset (2026-12-18-05:00) stopped the whole log at every build
    import asyncio
    import tempfile
    from pathlib import Path
    tz = IB.clusters({k: {**r, "date": r["date"] + "-05:00"} for k, r in ins.items()}, TODAY)
    assert [r["last"] for r in tz["rows"]] == [r["last"] for r in cl["rows"]], tz["rows"]
    from wsb.data.edgar_holdings import parse_form4
    f4 = parse_form4("<ownershipDocument><nonDerivativeTransaction><transactionDate><value>2026-12-18-05:00</value></transactionDate>"
                     "<transactionCoding><transactionCode>P</transactionCode></transactionCoding></nonDerivativeTransaction></ownershipDocument>")
    assert f4["tx"][0]["date"] == "2026-12-18", f4
    keep = IB.LOG_FILE
    try:
        IB.LOG_FILE = Path(tempfile.mkdtemp()) / "log.json"
        IB.LOG_FILE.write_text('{"ev": {"X|2026-12": {"sym": "X", "day": "%s-05:00", "n": 3, "usd": 1, "top": false, "done": {}}}}' % TODAY.isoformat(), encoding="utf-8")
        lg = asyncio.run(IB.refresh({"ins": ins}, TODAY))
        assert lg["ev"]["X|2026-12"]["day"] == TODAY.isoformat() and "AAA|2026-12" in lg["ev"], lg["ev"]
    finally:
        IB.LOG_FILE = keep
    ed = {"2026-10-30": {"rows": [{"sym": "AAPL"}]}, "2027-01-29": {"rows": [{"sym": "AAPL"}]},
          "2026-10-15": {"rows": [{"sym": "JPM"}]}}
    rep = IB.next_reports(ed, TODAY)
    assert rep["AAPL"]["next"] == date(2027, 1, 29) and not rep["AAPL"]["est"]
    assert rep["JPM"]["est"] and rep["JPM"]["next"] == date(2027, 1, 14), rep["JPM"]
    assert IB.in_blackout(date(2027, 1, 1), rep["AAPL"]) and not IB.in_blackout(TODAY, rep["AAPL"])
    bo = IB.blackout({"AAPL": 30, "JPM": 30}, ed, TODAY, weeks=6)
    assert bo and 0 <= bo["now"] <= 1 and bo["peak"][1] == 1.0, bo["peak"]


def _prices():
    rng = np.random.default_rng(7)
    d = pd.bdate_range("2009-01-01", "2026-12-18")
    n = len(d)
    tnx = 3 + np.cumsum(rng.normal(0, 0.05, n))
    oil = np.cumsum(rng.normal(0, 0.02, n))
    vix = np.clip(18 + np.cumsum(rng.normal(0, 0.6, n)) * 0.2, 9, 80)
    usd = np.cumsum(rng.normal(0, 0.004, n))
    spx = np.cumsum(-0.004 * np.r_[0, np.diff(vix)] + rng.normal(0.0003, 0.004, n))
    tlt = np.cumsum(-0.08 * np.r_[0, np.diff(tnx)] + rng.normal(0, 0.002, n))
    s = {"^TNX": tnx, "CL=F": 70 * np.exp(oil), "^VIX": vix, "DX-Y.NYB": 100 * np.exp(usd), "^GSPC": 1000 * np.exp(spx),
         "TLT": 100 * np.exp(tlt)}
    return {k: pd.Series(v, index=d) for k, v in s.items()}


def test_whatif_directions():
    px = _prices()
    v = WI.build(lambda s: px.get(s))
    assert v and {r["sym"] for r in v["rows"]} == {"^GSPC", "TLT"}
    r = {x["sym"]: x for x in v["rows"]}
    assert r["^GSPC"]["single"]["vix"]["mid"] < 0, "stocks fall when VIX jumps"
    assert r["TLT"]["single"]["rate"]["mid"] < -0.05, "long bonds fall when yields rise"
    assert r["^GSPC"]["combo"]["recess"]["lo"] < r["^GSPC"]["combo"]["recess"]["mid"] < r["^GSPC"]["combo"]["recess"]["hi"]
    assert len(v["eps"]) == 5 and "^GSPC" in v["eps"][0]["mv"]


def _eng(px):
    e = types.SimpleNamespace()
    e.market = types.SimpleNamespace(series=lambda s: px.get(s), history=lambda s: px.get(s))
    e.stockprices = types.SimpleNamespace(close=pd.DataFrame({"ACME": [24.0, 24.8], "BUYR": [50.0, 50.0]}))
    return e


def test_cards_render_clean():
    from tools import site_fchub as S
    good = _p(ni=(120, 100), ocf=(150, 110), assets=(1000, 1000), debt_nc=(200, 250), cur_a=(400, 350), cur_l=(200, 200),
              shares=(100, 101), rev=(1100, 1000), gp=(450, 400), ar=(100, 95))
    pathlib.Path(FU.CACHE).write_text(json.dumps({f"S{i}": {"pv": 3, "cik": 100 + i, "p": dict(good, end="2026-09-30")} for i in range(25)}),
                                     encoding="utf-8")
    deal = {"cik": 9, "sym": "ACME", "name": "Acme Corp", "first": 1796860800.0,
            "filings": [{"acc": "x", "form": "DEFM14A", "date": "2026-12-10", "url": "https://www.sec.gov/"}],
            "terms": MA.parse_terms(CASH_DOC, "ACME"), "px": 24.8, "px_day": "2026-12-18", "pre": 20.0}
    deal["m"] = MA.metrics(deal, TODAY)
    MA._save({"deals": {"9": deal}, "skipped": {}, "seen": {}})
    e = _eng(_prices())
    for fn in (S.sec_fc_merger, S.sec_fc_quality, S.sec_fc_whatif):
        h = fn(e)
        assert h and "統計描述，不是買賣建議" in h, fn.__name__
        for w in BANNED:
            assert w not in h, (fn.__name__, w)
    for fn in (S.sec_fc_spx_add, S.sec_fc_insider):         # no SPY weights / radar here: hide quietly, never crash
        h = fn(e)
        for w in BANNED:
            assert w not in h, (fn.__name__, w)


if __name__ == "__main__":
    fails = 0
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            try:
                f()
                print("ok  ", k)
            except Exception as ex:  # noqa: BLE001
                fails += 1
                import traceback
                traceback.print_exc()
                print("FAIL", k, ex)
    sys.exit(1 if fails else 0)
