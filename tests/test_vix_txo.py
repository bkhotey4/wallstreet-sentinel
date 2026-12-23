"""VIX 期限結構訊號、台指選擇權隱含機率、持股壓力測試的公開資料（2026-12-19）。
Run: PYTHONPATH=. python tests/test_vix_txo.py"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile
import types
from datetime import date

os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp(prefix="wsb_vixtxo_"))
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wsb.analytics import txo_implied as TX  # noqa: E402
from wsb.analytics import vix_signal as VS  # noqa: E402

TMP = pathlib.Path(tempfile.mkdtemp())
VS.LOG_FILE = TMP / "vixsig.json"
TX.FILE, TX.LOG_FILE, TX.SEED = TMP / "txo.json", TMP / "txo_log.json", TMP / "txo_seed.json"
BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]
FX = ROOT / "tests" / "fixtures" / "samples_1219" / "txo_trim.json"


def _eng(series):
    return types.SimpleNamespace(market=types.SimpleNamespace(series=lambda t: series.get(t, pd.Series(dtype=float))))


def _vix_world(n_days=None, seed=5):
    """Synthetic history where inversion really precedes drawdowns: returns are scaled by VIX, and an inverted curve adds a
    negative drift — so the 'inverted' shape must come out as 'up in both halves'."""
    idx = pd.bdate_range("2007-01-01", "2026-12-18")
    rng = np.random.default_rng(seed)
    n = len(idx)
    lv = np.zeros(n)
    lv[0] = np.log(18)
    for i in range(1, n):
        lv[i] = lv[i - 1] + 0.04 * (np.log(18) - lv[i - 1]) + rng.normal(0, 0.08)
    v = pd.Series(np.exp(lv), index=idx)
    v3 = pd.Series(np.exp(0.6 * lv + 0.4 * np.log(24.0)), index=idx)
    r = (v / v3).values
    ret = rng.normal(0.0004, 1, n) * v.values / 100 / 15.9 - np.where(r >= 1.0, 0.003, 0.0)
    spx = pd.Series(np.cumprod(1 + ret) * 1000, index=idx)
    return {"^VIX": v, "^VIX3M": v3, "^VIX9D": v * 1.02, "^GSPC": spx}


def test_vix_signal():
    w = _vix_world()
    imp = {"u": {"_VIX": {"fwd": {"2026-12-21": 16.0, "2027-01-20": 18.4, "2027-02-17": 19.0}}}}
    v = VS.view(_eng(w), today=date(2026, 12, 19), implied=imp)
    rows = {r["k"]: r for r in v["rows"]}
    assert rows["inv"]["verdict"] == "up", rows["inv"]                  # the planted effect survives the out-of-sample split
    assert rows["inv"]["dd"] > v["base"]["dd"] * 1.3
    assert sum(r["n"] for r in v["rows"]) == v["base"]["n"]             # every day lands in exactly one shape
    assert v["path"][0]["day"] == "2027-01-20" and v["path"][0]["dte"] == 32   # expiries < 3 days out skipped
    assert v["match"]["day"] == "2027-01-20"                            # 21 sessions after 12-18 ≈ 01-19 → the 01-20 expiry
    assert VS.match([{"day": "2027-01-13", "dte": 25, "F": 1.0}, {"day": "2027-01-20", "dte": 32, "F": 2.0}], date(2026, 12, 17))["day"] == "2027-01-20"
    assert VS.match([{"day": "2027-03-17", "dte": 88, "F": 1.0}], date(2026, 12, 17)) is None
    base = {"dd": 18.0, "n": 3000}
    assert VS.verdict({"dd": 16.5, "n": 900}, {"dd": 19.7, "n": 500}, base, {"dd": 18.8, "n": 2000}) == "same"   # PC 12-19 'normal'
    assert VS.verdict({"dd": 25.7, "n": 900}, {"dd": 23.9, "n": 500}, base, {"dd": 18.8, "n": 2000}) == "mixed"
    from tools import site_vix_signal as SVS0
    assert "樣本少" in SVS0.verd({"verdict": "up", "n_a": 400, "n_b": 120}) and "樣本少" not in SVS0.verd({"verdict": "up", "n_a": 400, "n_b": 400})
    assert SVS0._tpe("2026-12-18 15:52 UTC") == "12/18 23:52 台北"
    assert not SVS0._after_close("2026-12-19 00:57 UTC", "2026-12-18")      # 19:57 New York the same evening: nothing traded since
    assert SVS0._after_close("2026-12-21 15:00 UTC", "2026-12-18")          # Monday 10:00 New York: a later session
    assert not SVS0._after_close("2026-12-18 18:00 UTC", "2026-12-18")
    assert v["now"]["b"] == VS.bucket(v["now"]["r"]) and v["hist_vix"] is not None
    assert v["short"] and v["short"]["n"] > 0                           # VIX9D > VIX on every day here
    # ledger: today's reading uses only outcomes known by then; resolves after 21 sessions
    lg = json.loads(VS.LOG_FILE.read_text(encoding="utf-8"))
    assert list(lg) == ["2026-12-18"] and lg["2026-12-18"]["b"] == v["now"]["b"] and "hit" not in lg["2026-12-18"]
    j = VS.frame(w["^VIX"], w["^VIX3M"], w["^VIX9D"], w["^GSPC"])
    i = len(j) - 100
    x = VS.p_asof(j, i)
    past = j.iloc[: i - VS.H]
    past = past[past["dd"].notna()]
    assert abs(x["p"] - past[past["b"] == x["b"]]["dd"].mean()) < 1e-4  # no look-ahead
    old = {j.index[i].strftime("%Y-%m-%d"): {**x, "r": 1.0, "spx": float(j["spx"].iloc[i])}}
    VS.resolve(old, j["spx"])
    row = next(iter(old.values()))
    low = float(j["spx"].iloc[i + 1: i + 1 + VS.H].min() / j["spx"].iloc[i] - 1) * 100
    assert abs(row["low"] - round(low, 2)) < 1e-9 and row["hit"] == int(low <= -5)
    st = VS.stats(old)
    assert st["n"] == 1 and "brier" in st and "brier_base" in st
    from tools import site_vix_signal as SVS
    h = SVS.sec_vix_signal(_eng(w))
    assert "VIX 期限結構訊號" in h and "← 今天" in h and "兩段一致" in h and "每個到期日的遠期值，等同 VIX 期貨" not in h  # no implied file in this temp dir
    assert not any(b in h for b in BANNED)
    assert VS.view(_eng({"^VIX": w["^VIX"].tail(200), "^VIX3M": w["^VIX3M"], "^GSPC": w["^GSPC"]})) is None   # too little history
    print("PASS vix signal")


def _rows():
    fx = json.loads(FX.read_text(encoding="utf-8"))
    return [dict(zip(fx["cols"], r)) for r in fx["rows"]]


def test_txo_real_fixture():
    assert TX.expiry("202701") == date(2027, 1, 20) and TX.expiry("202612W4") == date(2026, 12, 23)
    assert TX.expiry("202612F3") == date(2026, 12, 18) and TX.expiry("202612W5") == date(2026, 12, 30)
    assert TX.expiry("202602W5") is None and TX.expiry("abc") is None   # Feb 2026 has no 5th Wednesday
    ch = TX.chain(_rows())
    assert ch["day"] == "2026-12-17" and {"202701", "202612W4", "202612F3"} <= set(ch["c"])
    assert all(len(k) == 5 for c in ch["c"].values() for k in c["k"])
    v = TX.build(ch)
    codes = [r["code"] for r in v["rows"]]
    assert "202612F3" not in codes                                     # expires the next day: < MIN_DAYS
    assert v["ref_code"] == "202612W4" and 38300 < v["ref"] < 38450     # PC read ~38,380 from parity on 12-19
    jan = next(r for r in v["rows"] if r["code"] == "202701")
    assert 38450 < jan["F"] < 38650 and jan["sessions"] == 24           # PC: ~38,530
    assert 0.2 < jan["atm"] < 0.6 and jan["mode"] == "mid" and jan["wobble"] <= 0.03
    for r in v["rows"]:
        p = r["p"]
        assert p["-0.10"] <= p["-0.05"] and p["+0.10"] <= p["+0.05"] and r["q"]["0.05"] < v["ref"] < r["q"]["0.95"]
    assert [r["code"] for r in TX.pick(v)] == ["202612W4", "202701", "202702", "202703"]
    # TWSE holidays (12-19 PC: Lunar New Year 2027): sessions skip them, an expiry on a holiday rolls to the next trading day
    hol = ["2027-01-01", "2027-02-04", "2027-02-05", "2027-02-08", "2027-02-09", "2027-02-10", "2027-02-11", "2027-02-12"]
    assert TX.sessions(date(2026, 12, 17), date(2027, 2, 17), hol) == TX.sessions(date(2026, 12, 17), date(2027, 2, 17), []) - 8
    assert TX.roll(date(2027, 2, 10), hol) == date(2027, 2, 15)
    # card: seed from the PC relay, direct fetch blocked
    s = TX.write_seed(TX.SEED, fetch=_rows)
    assert s["day"] == "2026-12-17" and s.get("ts")
    TX._fetch = lambda: (_ for _ in ()).throw(RuntimeError("blocked"))
    idx = pd.bdate_range("2004-01-01", "2026-12-17")
    tw = pd.Series(np.cumprod(1 + np.random.default_rng(2).normal(0.0004, 0.012, len(idx))) * 6000, index=idx)
    from tools import site_txo as STX
    h = STX.sec_txo(_eng({"^TWII": tw}))
    assert "台指選擇權隱含機率" in h and "1/20（24）" in h and "台指期位置約" in h and " 台北）" in h and "波動相近" in h and not any(b in h for b in BANNED)
    lg = json.loads(TX.LOG_FILE.read_text(encoding="utf-8"))
    assert [r["h"] for r in lg["rows"]] == ["202612W4", "202701", "202702", "202703"] and all(r["u"] == "TXO" for r in lg["rows"])
    # scoring: pretend the W4 expiry has passed and TAIEX closed at the market's median → inside both ranges
    w4 = next(r for r in lg["rows"] if r["h"] == "202612W4")
    tw2 = pd.concat([tw, pd.Series([w4["q"]["0.50"]], index=[pd.Timestamp("2026-12-23")])])
    c = TX.calibration(tw2, date(2026, 12, 24))
    assert c["n"] == 1 and c["in90"] == 1 and c["in50"] == 1
    from tools import site_track as TR
    # 12-24: txo_row counts with the machine's date; from 12-24 on the W4 reading (expiry 12-23) is no longer "pending",
    # so this line failed and stopped a publish.  The sample data is dated 12-17, so the count is taken as of that day.
    from unittest.mock import patch
    real = TX.calibration
    with patch.object(TX, "calibration", lambda twii, today=None, lg=None: real(twii, today or date(2026, 12, 17), lg)):
        r = TR.txo_row(_eng({"^TWII": tw}))
    assert r["n"] == 0 and r["pending"] == 4
    print("PASS txo real fixture")


def test_portfolio_imp():
    """The 我的持股 page gets only public option quantiles: S&P 1-month and the first TXO monthly ≥ 14 days out."""
    from tools import site_portfolio as SP
    from wsb.analytics import implied_dist as ID
    ID.FILE = TMP / "impdist.json"
    ID.FILE.write_text(json.dumps({"u": {"_SPX": {"ref": 6000.0, "asof": "2026-12-19 00:57 UTC",
                                                  "hz": {"30": {"day": "2027-01-15", "dte": 28, "q": {"0.05": 5520.0, "0.10": 5700.0}}}}}}), encoding="utf-8")
    d = SP._imp(None)
    assert d["us"] == {"q05": -0.08, "q10": -0.05, "day": "2027-01-15", "dte": 28, "asof": "2026-12-18"}                                                                   # New York day, not the UTC Saturday
    assert d["tw"]["day"] == "2027-01-20" and -0.30 < d["tw"]["q05"] < d["tw"]["q10"] < 0
    print("PASS portfolio option quantiles")


if __name__ == "__main__":
    test_vix_signal()
    test_txo_real_fixture()
    test_portfolio_imp()
    print("ALL VIX / TXO TESTS PASSED")
