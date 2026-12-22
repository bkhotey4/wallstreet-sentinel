"""預測中心第四批（2026-12-21）：中國信用脈衝、財報季成績單、分歧榜、每週最有把握（都不用 AI）。
檢查：信用脈衝公式與「公布後才用」、領先關係的穩定性判斷、財報歸季與超出比例、股價反應扣大盤、分歧計算、
VIX vs 信用利差百分位不偷看、每週一句只記一次並能自動對答案、卡片能畫且無禁用詞。
Run: PYTHONPATH=. python tests/test_forecast_hub4.py"""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import types
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp())

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wsb.analytics import china_credit as CC  # noqa: E402
from wsb.analytics import disagree as DG  # noqa: E402
from wsb.analytics import earn_season as ES  # noqa: E402
from wsb.analytics import weekly_call as WC  # noqa: E402

BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]
TODAY = date(2026, 12, 21)


def _china():
    q = pd.date_range("1990-01-01", "2026-04-01", freq="QS")
    rng = np.random.default_rng(5)
    gdp = 1000 * np.exp(np.arange(len(q)) * 0.025)
    flow = gdp * (0.30 + 0.05 * np.sin(np.arange(len(q)) / 3.0) + rng.normal(0, 0.005, len(q)))
    credit = 1000 + np.cumsum(flow)
    gdp4 = pd.Series(gdp, index=q).rolling(4).sum().bfill()
    ratio = pd.Series(credit, index=q) / gdp4 * 100
    return pd.Series(credit, index=q), ratio, q


def test_impulse_formula_and_release_lag():
    c, r, q = _china()
    imp = CC.impulse(c, r)
    gdp = c / (r / 100)
    i = 20
    d = q[i]
    want = ((c.iloc[i] - c.iloc[i - 4]) / gdp.iloc[i] - (c.iloc[i - 4] - c.iloc[i - 8]) / gdp.iloc[i - 4]) * 100
    assert abs(imp.loc[d] - want) < 1e-9
    k = CC.known_on(imp)
    assert k.index[0] == imp.index[0] + pd.DateOffset(months=3) - pd.Timedelta(days=1) + pd.Timedelta(days=CC.LAG_D)
    assert (k.index - imp.index).min() >= pd.Timedelta(days=CC.LAG_D + 80), "never used before it is published"


def test_link_finds_planted_lead():
    c, r, q = _china()
    imp = CC.impulse(c, r)
    k = CC.known_on(imp)
    days = pd.bdate_range("1995-01-01", "2026-12-18")
    # a target that rises in the year after the impulse turns up, and falls after it turns down
    drive = k.diff(2).reindex(days, method="ffill").fillna(0).values
    rng = np.random.default_rng(1)
    tgt = pd.Series(100 * np.exp(np.cumsum(drive * 0.002 + rng.normal(0, 0.004, len(days)))), index=days)
    lk = CC.link(k, tgt, 12, True)
    assert lk and lk["cd_post"] > 0.2 and lk["stable"] and lk["up_med"] > lk["dn_med"], lk
    noise = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(9).normal(0, 0.01, len(days)))), index=days)
    v = CC.build(lambda s: {"CRDQCNAPABIS": c, "QCNPAM770A": r}.get(s), lambda s: {"^TWII": tgt, "HG=F": noise}.get(s), TODAY)
    assert v and v["q"] in ("2026 年第 1 季", "2026 年第 2 季"), v["q"]
    assert {x["sym"] for x in v["rows"]} == {"^TWII", "HG=F"}


def test_season_buckets_and_summary():
    assert ES.season_of("2026-10-20") == "2026Q3" and ES.season_of("2027-01-25") == "2026Q4" and ES.season_of("2026-07-15") == "2026Q2"
    ed = {"2026-10-15": {"rows": [{"sym": "AAA", "eps": 1.1, "eps_f": 1.0, "surprise": 10.0, "time": "pre"},
                                  {"sym": "BBB", "eps": 0.9, "eps_f": 1.0, "surprise": -10.0, "time": "after"},
                                  {"sym": "ZZZ", "eps": 2.0, "eps_f": 1.0, "surprise": 100.0}]},       # not a member
          "2026-10-22": {"rows": [{"sym": "CCC", "eps": 1.01, "eps_f": 1.0, "surprise": 1.0, "time": ""}]},
          "2027-01-27": {"rows": [{"sym": "AAA", "eps": None, "eps_f": 1.2}]}}
    rows = ES.rows_for(ed, {"AAA": 5.0, "BBB": 3.0, "CCC": 2.0})
    assert len(rows) == 4
    days = pd.bdate_range("2026-10-01", "2026-11-10")
    px = {"AAA": pd.Series(100.0, index=days), "BBB": pd.Series(50.0, index=days), "CCC": pd.Series(20.0, index=days),
          "^GSPC": pd.Series(np.linspace(5000, 5100, len(days)), index=days)}
    px["AAA"].loc["2026-10-15":] = 106.0          # reported before the open on 10-15: +6 % that day
    px["BBB"].loc["2026-10-16":] = 47.0           # reported after the close on 10-15: −6 % next day
    s = ES.summarize(rows, "2026Q3", TODAY, lambda x: px.get(x), px["^GSPC"], {"AAA": "科技", "BBB": "科技", "CCC": "金融"})
    assert s["n"] == 3 and abs(s["beat"] - 2 / 3) < 1e-9 and abs(s["miss"] - 1 / 3) < 1e-9 and abs(s["inline"] - 1 / 3) < 1e-9
    assert abs(s["agg"] - (5 * 10 - 3 * 10 + 2 * 1) / 10) < 1e-9
    re = s["react"]
    assert re["n_b"] == 1 and 0.05 < re["beat_avg"] < 0.065 and re["miss_avg"] < -0.05, re
    lo, hi = ES.wilson(80, 100)
    assert lo < 0.8 < hi and hi - lo < 0.12
    up = ES.upcoming(rows, TODAY)
    assert up and up[0]["week"] == "2027-01-25" and up[0]["big"] == ["AAA"]
    assert ES.latest_season(rows, TODAY) == "2026Q3"


def test_legs_spread_and_fear_gap():
    t = {"kind": "3", "legs": {"mkt": {"bear": 0.1, "base": 0.6, "bull": 0.3}, "analog": {"bear": 0.35, "base": 0.5, "bull": 0.15},
                               "base": {"bear": 0.9, "base": 0.05, "bull": 0.05}}}
    sp = DG.legs_spread(t)
    assert sp["cls"] == "bear" and sp["hi"] == "analog" and abs(sp["spread"] - 0.25) < 1e-9, "the base-rate leg is not a side"
    assert DG.legs_spread({"kind": "2", "legs": {"fair": 0.7, "analog": 0.4, "base": 0.5}})["spread"] == 0.7 - 0.4
    d = pd.bdate_range("1990-01-01", "2026-12-18")
    rng = np.random.default_rng(2)
    vix = pd.Series(np.clip(18 + np.cumsum(rng.normal(0, 0.3, len(d))) * 0.1, 9, 80), index=d)
    baa = pd.Series(2 + np.cumsum(rng.normal(0, 0.01, len(d))) * 0.1, index=d)
    spx = pd.Series(1000 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, len(d)))), index=d)
    g = DG.fear_gap(vix, baa, spx)
    assert g and 0 <= g["pv"] <= 1 and 0 <= g["pb"] <= 1 and g["all"]["n"] > 100
    vix2 = vix.copy()
    vix2.iloc[-25:] = 200.0                       # a spike at the very end must not change any earlier percentile
    g2 = DG.fear_gap(vix2, baa, spx)
    assert g2["pv"] == 1.0 and g2["all"]["n"] == g["all"]["n"]


def _ens():
    return {"targets": [{"k": "^GSPC:91", "sym": "^GSPC", "name": "標普 500", "h": 91, "hz": "3 個月", "lo": -0.10, "hi": 0.10,
                         "ref": 5000.0, "ref_day": "2026-09-01", "kind": "3",
                         "legs": {"mkt": {"bear": 0.05, "base": 0.80, "bull": 0.15}, "hist": {"bear": 0.10, "base": 0.70, "bull": 0.20},
                                  "base": {"bear": 0.12, "base": 0.68, "bull": 0.20}},
                         "ens": {"bear": 0.04, "base": 0.82, "bull": 0.14}}]}


def test_weekly_call_records_once_and_scores():
    import json
    WC.LOG_FILE = pathlib.Path(tempfile.mkdtemp()) / "wc.json"
    cands = WC.candidates(_ens(), None, None, TODAY)
    call = WC.pick(cands)
    assert call and call["text"].endswith("漲跌在 ±10% 以內") and call["p"] == 0.82 and abs(call["edge"] - 0.14) < 1e-9, call
    days = pd.bdate_range("2026-08-01", "2026-12-18")
    spx = pd.Series(5000.0, index=days)
    spx.loc["2026-11-20":] = 5200.0
    px = lambda s: spx if s == "^GSPC" else None  # noqa: E731
    get = lambda s: None  # noqa: E731
    v = WC.run(_ens(), None, None, date(2026, 9, 1), px, get)
    assert v["this_week"]["p"] == 0.82 and v["stats"]["pending"] == 1
    other = _ens()
    other["targets"][0]["ens"] = {"bear": 0.3, "base": 0.4, "bull": 0.3}
    WC.run(other, None, None, date(2026, 9, 2), px, get)               # same week: the first call stays
    lg = json.loads(WC.LOG_FILE.read_text(encoding="utf-8"))
    assert len(lg) == 1 and lg["2026-08-31"]["p"] == 0.82
    v = WC.run(_ens(), None, None, TODAY, px, get)                   # due 12-01, SPX +4 %: inside ±10 % → hit
    lg_done = done = [e for e in v["log"].values() if e.get("hit") is not None]
    assert len(lg_done) == 1 and done[0]["hit"] == 1 and v["stats"]["hits"] == 1
    w = {"res": {"type": "widen", "sid": "BAA10Y", "ref": 1.6, "thr": 0.5, "yes": False, "due": "2027-12-01"}, "day": "2026-10-01", "hit": None}
    baa = pd.Series([1.6, 1.8, 2.2], index=pd.to_datetime(["2026-10-01", "2026-11-01", "2026-12-01"]))
    lg2 = WC.resolve({"x": w}, TODAY, px, lambda s: baa)
    assert lg2["x"]["hit"] == 0, "the widening happened early: a 'won't widen' call resolves as a miss right away"


def _eng():
    days = pd.bdate_range("1990-01-01", "2026-12-18")
    rng = np.random.default_rng(4)
    px = {"^GSPC": pd.Series(1000 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, len(days)))), index=days),
          "^VIX": pd.Series(np.clip(18 + np.cumsum(rng.normal(0, 0.3, len(days))) * 0.1, 9, 80), index=days),
          "HG=F": pd.Series(3 * np.exp(np.cumsum(rng.normal(0, 0.012, len(days)))), index=days)}
    c, r, _q = _china()
    fred = {"CRDQCNAPABIS": c, "QCNPAM770A": r, "BAA10Y": pd.Series(2 + np.cumsum(rng.normal(0, 0.01, len(days))) * 0.1, index=days)}
    e = types.SimpleNamespace()
    e.market = types.SimpleNamespace(series=lambda s: px.get(s, pd.Series(dtype=float)))
    e.fred = types.SimpleNamespace(get=lambda s: fred.get(s), series=fred, latest=lambda s: None)
    e.stockprices = types.SimpleNamespace(close=pd.DataFrame({"^GSPC": px["^GSPC"]}))
    return e


def test_cards_render_clean():
    import json
    from tools import site_fchub as S
    from wsb.analytics.news_impact import SPY_FILE
    from wsb.config import DATA_DIR
    SPY_FILE.write_text(json.dumps({"w": {"AAA": 5.0, "BBB": 3.0}}), encoding="utf-8")
    (DATA_DIR / "earn_days.json").write_text(json.dumps({"2026-10-15": {"rows": [
        {"sym": "AAA", "eps": 1.1, "eps_f": 1.0, "surprise": 10.0} for _ in range(1)] + [
        {"sym": "BBB", "eps": 0.9, "eps_f": 1.0, "surprise": -10.0}]}}), encoding="utf-8")
    e = _eng()
    for fn in (S.sec_fc_china, S.sec_fc_season, S.sec_fc_disagree, S.sec_fc_weekly):
        h = fn(e)
        if fn in (S.sec_fc_china, S.sec_fc_season, S.sec_fc_disagree):
            assert h and "統計描述，不是買賣建議" in h, fn.__name__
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
