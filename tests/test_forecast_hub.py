"""預測中心第一批（2026-12-21）：歷史相似期、本站總預測、泰勒法則、10 年期美債合理殖利率。
檢查：不偷看未來（月資料延後公布、逐月重算只用當時的資料）、權重加總為 1 且偏向準的一方、規則公式、卡片能畫且無禁用詞。
Run: PYTHONPATH=. python tests/test_forecast_hub.py"""
from __future__ import annotations

import pathlib
import sys
import tempfile
import types
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wsb.analytics import analog_fc as AF  # noqa: E402
from wsb.analytics import ensemble_fc as EF  # noqa: E402
from wsb.analytics import scenarios as SC  # noqa: E402
from wsb.analytics import taylor as TY  # noqa: E402
from wsb.analytics import ust_fair as UF  # noqa: E402

BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]
TMP = pathlib.Path(tempfile.mkdtemp())
EF.LOG_FILE, EF.W_FILE, SC.LOG_FILE = TMP / "ens.json", TMP / "ens_w.json", TMP / "scn.json"
END = "2026-12-18"


def _fake():
    rng = np.random.default_rng(7)
    d = pd.bdate_range("1995-01-02", END)
    m = pd.date_range("1990-01-01", END, freq="MS")
    vol = np.where(np.arange(len(d)) % 900 < 150, 0.02, 0.009)
    spx = pd.Series(500 * np.exp(np.cumsum(rng.normal(0.0003, vol))), index=d)
    tw = pd.Series(6000 * np.exp(np.cumsum(rng.normal(0.0002, vol * 1.2))), index=d)
    vix = pd.Series(np.clip(12 + 900 * pd.Series(vol).rolling(20, min_periods=1).mean().values + rng.normal(0, 1, len(d)), 9, 80), index=d)
    usd = pd.Series(90 * np.exp(np.cumsum(rng.normal(0, 0.004, len(d)))), index=d)
    walk = lambda n, s, lo, hi, x0: pd.Series(np.clip(x0 + np.cumsum(rng.normal(0, s, n)), lo, hi))  # noqa: E731
    y10 = pd.Series(walk(len(d), 0.04, 0.5, 8, 6).values, index=d)
    fred = {
        "DGS10": y10, "T10Y3M": pd.Series(walk(len(d), 0.03, -2, 4, 1).values, index=d),
        "EFFR": pd.Series(walk(len(d), 0.02, 0.05, 7, 5).values, index=d),
        "FEDFUNDS": pd.Series(walk(len(m), 0.15, 0.05, 7, 5).values, index=m),
        "CPILFESL": pd.Series(150 * np.exp(np.cumsum(rng.normal(0.002, 0.001, len(m)))), index=m),
        "PCEPILFE": pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0018, 0.001, len(m)))), index=m),
        "UNRATE": pd.Series(walk(len(m), 0.15, 3, 10, 5).values, index=m),
        "NROU": pd.Series(4.5, index=pd.date_range("1990-01-01", "2030-01-01", freq="QS")),
        "BAA10Y": pd.Series(walk(len(d), 0.02, 1, 6, 2).values, index=d),
        "NFCI": pd.Series(walk(len(d), 0.02, -1, 3, -0.3).values, index=d),
        "DFEDTARL": pd.Series(4.0, index=d[-300:]), "DFEDTARU": pd.Series(4.25, index=d[-300:]),
        "IRLTLT01DEM156N": pd.Series(walk(len(m), 0.1, -0.8, 7, 5).values, index=m),
        "GFDEBTN": pd.Series(np.linspace(5e6, 38e6, len(m[::3])), index=m[::3]),
        "GDP": pd.Series(np.linspace(7e3, 31e3, len(m[::3])), index=m[::3]),
    }
    px = {"^GSPC": spx, "^TWII": tw, "^VIX": vix, "DX-Y.NYB": usd}
    fr = types.SimpleNamespace(series=fred, get=lambda s: fred.get(s, pd.Series(dtype=float)))
    mk = types.SimpleNamespace(series=lambda s: px.get(s, pd.Series(dtype=float)))
    fw = types.SimpleNamespace(quotes={"ZQF27.CBT": [95.9, END], "ZQM27.CBT": [95.5, END]})
    eng = types.SimpleNamespace(fred=fr, market=mk, fedwatch=fw, stress=None, outlook={"horizons": [{"months": 12, "prob": 20.0}]})
    return eng, fred, px


def test_known_lag_and_asof():
    s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-10-01", "2026-11-01"]))
    k = AF.known(s, 40)
    v = AF.asof(k, pd.DatetimeIndex(["2026-11-30", "2026-12-15"]))
    assert v.iloc[0] == 1.0, "November's figure is not known on Nov 30"
    assert v.iloc[1] == 2.0


def test_pick_keeps_gap():
    idx = pd.date_range("2000-01-31", periods=24, freq="ME")
    d = pd.Series(np.arange(24, dtype=float), index=idx)
    got = AF.pick(d, k=5, gap_m=3)
    months = sorted((t.year * 12 + t.month) for t in got)
    assert all(b - a >= 3 for a, b in zip(months, months[1:])) and len(got) == 5


def test_analog_build_and_no_future():
    eng, fred, px = _fake()
    v = AF.build(eng, today=date(2026, 12, 18), wf=True)
    assert v and v["k"] == AF.K and v["n_feat"] == 11
    for k, s in v["stats"].items():
        assert 0 <= s["up"] <= 1
        if "cls" in s:
            assert abs(sum(s["cls"].values()) - 1) < 1e-9
    last = max(pd.Timestamp(a["date"] + "-28") for a in v["analogs"])
    assert last <= pd.Timestamp("2026-12-18") - pd.DateOffset(months=AF.RECENT_M - 1)
    # walk-forward: every row at t only used outcomes finished by t → changing prices after t leaves the row unchanged
    rows = v["_wf_rows"]["spx:91"]
    t0 = rows[len(rows) // 2]["t"]
    p0 = rows[len(rows) // 2]["p"]
    spx2 = px["^GSPC"].copy()
    spx2[spx2.index > t0] *= 3.0
    px2 = {**px, "^GSPC": spx2}
    eng2 = types.SimpleNamespace(**{**eng.__dict__, "market": types.SimpleNamespace(series=lambda s: px2.get(s, pd.Series(dtype=float)))})
    v2 = AF.build(eng2, today=date(2026, 12, 18), wf=True)
    r2 = next(r for r in v2["_wf_rows"]["spx:91"] if r["t"] == t0)
    assert abs(r2["p"] - p0) < 1e-12, "the walk-forward row used prices after its own date"


def test_stack_prefers_better_leg():
    rng = np.random.default_rng(3)
    rows = []
    for _ in range(200):
        y = rng.choice(SC.CLS, p=[0.2, 0.5, 0.3])
        good = {c: (0.7 if c == y else 0.15) for c in SC.CLS}
        bad = {"bear": 1 / 3, "base": 1 / 3, "bull": 1 / 3}
        rows.append({"good": good, "bad": bad, "y": y})
    st = EF.stack(rows, ["good", "bad"], "3")
    assert abs(sum(st["w"].values()) - 1) < 1e-9
    assert st["w"]["good"] > 0.7 and st["fitted"]
    assert st["mix"] < st["own"]["bad"]
    w = EF.with_mkt(st["w"], True)
    assert abs(sum(w.values()) - 1) < 1e-9 and abs(w["mkt"] - 1 / 3) < 1e-9


def test_taylor_formula():
    r = TY.rules(pi=3.0, gap=0.4, gap_4q=0.0, i_prev=4.0, r_star=1.0)
    assert abs(r["t93"] - (1 + 3 + 0.5 + 0.2)) < 1e-9
    assert abs(r["bal"] - (1 + 3 + 0.5 + 0.4)) < 1e-9
    assert abs(r["inert"] - (0.85 * 4 + 0.15 * 4.9)) < 1e-9
    assert abs(r["fdiff"] - (4 + 0.5 + 0.2)) < 1e-9
    eng, *_ = _fake()
    v = TY.build(eng, today=date(2026, 12, 18))
    assert v and v["pi_src"] == "PCE" and v["ustar_src"] == "NROU" and abs(v["i_now"] - 4.125) < 1e-9
    assert v["path"][0]["ym"] == "2027-01" and abs(v["path"][0]["rate"] - 4.1) < 1e-9
    assert sum(b["n"] for b in v["stats"]["buckets"]) == v["stats"]["n"]


def test_ust_fair_walk_is_out_of_sample():
    eng, fred, _px = _fake()
    v = UF.build(eng, today=date(2026, 12, 18))
    assert v and len(v["contrib"]) == len(UF.FACT)
    w = v["hist"]
    t0 = w.index[len(w) // 2]
    f0 = float(w.loc[t0, "fair"])
    y2 = fred["DGS10"].copy()
    y2[y2.index > t0 + pd.offsets.MonthEnd(0)] += 3.0
    fred2 = {**fred, "DGS10": y2}
    eng.fred = types.SimpleNamespace(series=fred2, get=lambda s: fred2.get(s, pd.Series(dtype=float)))
    v2 = UF.build(eng, today=date(2026, 12, 18))
    assert abs(float(v2["hist"].loc[t0, "fair"]) - f0) < 1e-9, "fair value at t used yields after t"


def test_ensemble_and_cards():
    eng, *_ = _fake()
    v = EF.build(eng, date(2026, 12, 18))
    assert v and v["targets"]
    for t in v["targets"]:
        assert abs(sum(t["w"].values()) - 1) < 1e-6 or t["wsrc"] == "equal"
        if t["kind"] == "3":
            assert abs(sum(t["ens"].values()) - 1) < 1e-9
        else:
            assert 0 <= t["ens"] <= 1
    assert EF.LOG_FILE.exists() and EF.W_FILE.exists()
    # a matured ledger row is scored
    lg = {"rows": [{"d": "2026-01-02", "k": "^GSPC:91", "ref": 100.0, "h": 91, "due": "2026-04-03", "lo": -0.1, "hi": 0.1, "kind": "3",
                    "p": {"ens": {"bear": 0.1, "base": 0.6, "bull": 0.3}, "base": {"bear": 0.1, "base": 0.7, "bull": 0.2}}}]}
    s = pd.Series([100.0, 115.0], index=pd.to_datetime(["2026-01-02", "2026-04-02"]))
    sc = EF.score(lg, {"^GSPC": s}, date(2026, 12, 18))
    assert sc["^GSPC:91"]["n"] == 1 and sc["^GSPC:91"]["hits"] == 0
    assert abs(sc["^GSPC:91"]["brier"]["ens"] - (0.01 + 0.36 + 0.49)) < 1e-9
    from tools import site_fchub as S
    eng._fc_memo = None
    html = S.sec_fc_ensemble(eng) + S.sec_fc_analog(eng) + S.sec_fc_taylor(eng) + S.sec_fc_ust_fair(eng)
    for title in ("本站總預測", "歷史相似期", "泰勒法則", "合理殖利率"):
        assert title in html, title
    for w in BANNED:
        assert w not in html, w


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:  # noqa: BLE001
                fails += 1
                print("FAIL", name, type(e).__name__, e)
    sys.exit(1 if fails else 0)
