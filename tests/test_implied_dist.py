"""選擇權隱含機率（2026-12-17）：合成報價對得回理論值、真實 Cboe 報價（12-17 節錄）對得上直接從賣權價差讀的機率、
到期對答案、月預判三方對照改用整條曲線、卡片不用禁用詞。
Run: PYTHONPATH=. python tests/test_implied_dist.py"""
from __future__ import annotations

import json
import math
import pathlib
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wsb.analytics import implied_dist as I  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "samples_1217" / "cboe_trim.json"
NOW = datetime(2026, 12, 17, 12, 25, tzinfo=timezone.utc)          # Cboe file time 07:24 New York (SPX in its night session)
BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]


def _chain(F: float, D: float, T: float, vol, strikes, root: str = "SPXW", exp: str = "270115", spot: float = None) -> dict:
    """A Cboe-shaped JSON priced with Black-76 from a vol function of log-moneyness, 0.05-wide quotes around each price."""
    opts = []
    for k in strikes:
        for cp in "CP":
            px = I.black(F, k, T, vol(math.log(k / F)), D, cp)
            if px < 0.05:
                continue
            opts.append({"option": f"{root}{exp}{cp}{int(round(k * 1000)):08d}", "bid": round(px - 0.025, 4),
                         "ask": round(px + 0.025, 4), "iv": vol(math.log(k / F)), "open_interest": 10, "volume": 1, "theo": px})
    return {"timestamp": "2026-12-17 07:24:17", "data": {"current_price": spot or F * D, "options": opts}}


def _T(exp_iso: str, root: str = "SPXW") -> float:
    e = I.expiry_utc(root, exp_iso[2:].replace("-", ""))
    return (e - NOW).total_seconds() / 86400 / 365


def test_flat_smile_matches_lognormal():
    T = _T("2027-01-15")
    F, D = 7000.0, math.exp(-0.045 * T)
    js = _chain(F, D, T, lambda k: 0.20, range(4000, 10001, 25))
    d = I.distributions(js, NOW)
    f = d["exps"]["2027-01-15"]
    assert f["mode"] == "mid" and abs(f["F"] / F - 1) < 2e-4 and abs(f["D"] - D) < 2e-3, (f["F"], f["D"])
    sd = 0.20 * math.sqrt(T)
    for K in (6000, 6500, 7000, 7500, 8000):
        want = I._n1((math.log(K / F) + 0.5 * sd * sd) / sd)
        got = I.prob_below(f, K)
        assert abs(got - want) < 0.004, (K, got, want)
    assert abs(I.quantile(f, 0.5) / (F * math.exp(-0.5 * sd * sd)) - 1) < 0.002
    assert f["wobble"] < 0.005 and abs(f["rr"]) < 0.002


def test_skewed_smile_matches_put_spread():
    """Steep index-like put skew: the CDF must equal the slope of the put price curve (what a put spread costs)."""
    T = _T("2027-03-19")
    F, D = 7000.0, 0.988
    vol = lambda k: min(0.90, 0.19 - 0.35 * k + 0.5 * k * k)   # noqa: E731   (no kinks: a kinked smile is itself arbitrage)
    js = _chain(F, D, T, vol, range(3500, 10001, 25), exp="270319")
    f = I.distributions(js, NOW)["exps"]["2027-03-19"]
    for K in (5000, 5600, 6300, 7000, 7600):
        h = 5.0
        true = (I.black(F, K + h, T, vol(math.log((K + h) / F)), D, "P") - I.black(F, K - h, T, vol(math.log((K - h) / F)), D, "P")) / (2 * h * D)
        got = I.prob_below(f, K)
        assert abs(got - true) < 0.006, (K, got, true)
    kk = I.RR_X * f["atm"] * math.sqrt(T)
    assert abs(f["rr"] - (vol(-kk) - vol(kk))) < 0.004 and f["rr"] > 0, f["rr"]     # puts pricier than calls


def test_real_spx_fixture():
    js = json.loads(FX.read_text(encoding="utf-8"))["_SPX"]
    d = I.distributions(js, NOW)
    assert {"2026-12-24", "2027-01-15"} <= set(d["exps"]), list(d["exps"])
    ref, how = I.ref_level(d)
    # cash close 6974 (12-16) vs the night session: parity of the 12/24 SPXW says the index is ~7060
    assert how == "parity" and 7040 < ref < 7080 and abs(d["spot"] - 6974.08) < 0.01, (ref, how, d["spot"])
    f = d["exps"]["2027-01-15"]
    # read straight off the 12-17 put mids: (P(K+25) − P(K−25)) ÷ 50 ÷ D
    q = I.parse(js, NOW)["exps"]["2027-01-15"]["q"]
    for K, tol in ((5650, 0.006), (6350, 0.008), (7000, 0.01)):
        fd = (q[(K + 25, "P")]["mid"] - q[(K - 25, "P")]["mid"]) / 50 / f["D"]
        assert abs(I.prob_below(f, K) - fd) < tol, (K, I.prob_below(f, K), fd)
    one = I.build_one("_SPX", js, NOW)
    s = one["hz"]["30"]
    assert s["day"] == "2027-01-15" and s["mode"] == "mid" and not s["ext"]
    assert s["p"]["-0.10"] < s["p"]["-0.05"] < 0.5 and s["p"]["+0.10"] < s["p"]["+0.05"]
    assert 2 < s["skew"] < 12, s["skew"]                         # SPX 25-delta risk reversal, vol points
    assert one["curves"]["2027-01-15"][0][1] == 0.005 and one["rates"]


def test_real_vix_and_cboe_mode():
    fx = json.loads(FX.read_text(encoding="utf-8"))
    v = I.build_one("_VIX", fx["_VIX"], NOW)
    s = v["hz"]["91"]
    assert s["day"] == "2027-03-17" and 15 < s["q"]["0.50"] < 25 and s["lv"][">=30"] > s["lv"][">=40"], s
    n = I.build_one("NVDA", fx["NVDA"], NOW, {30: 0.996})
    s = n["hz"]["30"]
    assert n["ref_how"] == "spot" and s["mode"] == "cboe", (n["ref_how"], s["mode"])   # equities: no night session
    assert 0.1 < s["p"]["-0.10"] < 0.5 and abs(s["q"]["0.50"] / n["ref"] - 1) < 0.05


def test_stale_etf_quotes_fall_back():
    """12-17 07:24 NY: SMH's last two-sided quotes implied 432 while its price was 445.5 → use Cboe's vols, not the stale mids."""
    T = _T("2027-01-15", "SMH")
    js = _chain(432.0, 0.996, T, lambda k: 0.5, [x / 2 for x in range(500, 1300)], root="SMH", spot=445.51)
    d = I.distributions(js, NOW, {30: 0.996}, index=False)
    f = d["exps"]["2027-01-15"]
    assert f["mode"] == "cboe" and abs(f["F"] * f["D"] - 445.51) < 0.01, (f["mode"], f["F"])


def test_hist_odds():
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2005-01-03", periods=5200)
    px = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx)))), index=idx)
    h = I.hist_odds(px, 21)
    sd = 0.01 * math.sqrt(21)
    assert abs(h["all"]["-0.10"] - I._n1(math.log(0.9) / sd)) < 0.03, h
    assert h["eff"] > 150 and h["same"] is not None


def test_log_and_calibration():
    tmp = pathlib.Path(tempfile.mkdtemp())
    old = I.LOG_FILE
    I.LOG_FILE = tmp / "log.json"
    try:
        q = {f"{p:.2f}": 100 * (1 + (p - 0.5) * 0.2) for p in I.QS}            # 0.05 → 91, 0.50 → 100, 0.95 → 109
        got = {"_SPX": {"asof": "2026-12-01 21:00 UTC", "ref": 100.0, "hz": {"7": {"day": "2026-12-08", "q": q, "p": {"-0.10": 0.1}}}}}
        I.update_log(got, datetime(2026, 12, 1, 21, tzinfo=timezone.utc))
        got["_SPX"]["asof"] = "2026-12-01 22:00 UTC"                       # same NY day: overwritten, not added
        I.update_log(got, datetime(2026, 12, 1, 22, tzinfo=timezone.utc))
        for i, day in enumerate(("2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07")):
            got["_SPX"]["asof"] = f"{day} 21:00 UTC"
            got["_SPX"]["hz"]["7"]["day"] = (date.fromisoformat(day) + timedelta(days=7)).isoformat()
            I.update_log(got, datetime.fromisoformat(day + "T21:00:00+00:00"))
        lg = I.load_log()
        assert len(lg["rows"]) == 5, lg
        idx = pd.bdate_range("2026-11-20", "2026-12-16")
        close = pd.Series(105.0, index=idx)
        close[pd.Timestamp("2026-12-08")] = 120.0                           # far above the market's 95 % point
        cal = I.calibration(lg, {"_SPX": close}, date(2026, 12, 17))
        c = cal["_SPX:7"]
        assert c["n"] == 5 and c["in90"] == 4 and c["below_med"] == 0 and c["in50"] == 4, c
        assert I.pit({"q": q}, 120.0) == (1 + 0.95) / 2 and abs(I.pit({"q": q}, 100.0) - 0.5) < 1e-9
    finally:
        I.LOG_FILE = old


def test_forecast_three_way_uses_curve():
    tmp = pathlib.Path(tempfile.mkdtemp())
    old = I.FILE
    I.FILE = tmp / "d.json"
    try:
        js = json.loads(FX.read_text(encoding="utf-8"))["_SPX"]
        one = I.build_one("_SPX", js, NOW)
        I.FILE.write_text(json.dumps({"u": {"_SPX": one}, "ts": 1.0}), encoding="utf-8")
        p, day = I.prob_range("_SPX", 6800, 7400, date(2027, 1, 16))
        assert day == "2027-01-15" and 0.4 < p < 0.8, (p, day)
        assert I.prob_range("_SPX", 6800, 7400, date(2027, 2, 2)) is None            # no expiry within 3 days
        from wsb.analytics import forecast_score as FS
        idx = pd.bdate_range("2016-01-04", "2026-12-16")
        mk = type("M", (), {"series": lambda self, s: pd.Series(np.linspace(2000, 7000, len(idx)), index=idx)})()
        c = {"call": "標普 500 在 1/15 收在 6800 到 7400 點之間", "by": "2027-01-15", "prob": 60}
        tw = FS.three_way(c, mk, None, None, date(2026, 12, 17))
        assert tw["mkt_src"] and tw["mkt_src"].startswith("標普選擇權整條曲線"), tw
        assert abs(tw["mkt"] - I.prob_range("_SPX", 6800, 7400, date(2027, 1, 15))[0]) < 1e-3
    finally:
        I.FILE = old


def test_card():
    import tools.site_implied as SIMP
    tmp = pathlib.Path(tempfile.mkdtemp())
    oldf, oldl = I.FILE, I.LOG_FILE
    I.FILE, I.LOG_FILE = tmp / "d.json", tmp / "l.json"
    try:
        assert SIMP.sec_implied(None) == ""                                       # no data yet: no card
        fx = json.loads(FX.read_text(encoding="utf-8"))
        u = {s: I.build_one(s, fx[s], NOW, {30: 0.996}) for s in ("_SPX", "_VIX", "NVDA")}
        I.FILE.write_text(json.dumps({"u": u, "ts": 1.0, "fetched": "2026-12-17 12:25 UTC"}), encoding="utf-8")
        idx = pd.bdate_range("2005-01-03", "2026-12-16")
        rng = np.random.default_rng(3)
        px = pd.Series(1000 * np.exp(np.cumsum(rng.normal(0.0003, 0.011, len(idx)))), index=idx)
        eng = type("E", (), {"market": type("M", (), {"series": lambda self, s: px})()})()
        html = SIMP.sec_implied(eng)
        assert "市場用錢押的機率" in html and "標普 500" in html and "VIX 到期時會在哪裡" in html and "輝達" in html, html[:500]
        assert "歷史頻率" in html and "對答案" in html
        import re as _re
        assert not _re.search(r"500\d+ ?個月", html), _re.search(r".{20}500\d+ ?個月.{20}", html)   # 12-18 「標普 5001 個月」
        if "差最多的是" in html:
            assert "的「" in html.split("差最多的是", 1)[1][:40], html.split("差最多的是", 1)[1][:60]
        for w in BANNED:
            assert w not in html, w
    finally:
        I.FILE, I.LOG_FILE = oldf, oldl


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
    print("all implied_dist tests passed")
