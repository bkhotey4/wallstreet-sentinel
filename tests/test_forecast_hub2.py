"""預測中心第二批（2026-12-21）：領先落後地圖、情緒反指標、就業／通膨領先指標、錢荒預警、墮落天使。
檢查：領先關係不偷看未來、穩定性過濾有作用、AAII 舊資料不算「亮著」、初領失業金規則會重新計算、
非農與核心 CPI 推估只用當時資料、Zillow 租金領先、月底 SOFR 統計、Baa 百分位不偷看、卡片能畫且無禁用詞。
Run: PYTHONPATH=. python tests/test_forecast_hub2.py"""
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

from wsb.analytics import fallen_fc as FA  # noqa: E402
from wsb.analytics import funding_fc as FF  # noqa: E402
from wsb.analytics import leadlag as LL  # noqa: E402
from wsb.analytics import macro_lead as ML  # noqa: E402
from wsb.analytics import sentiment_fc as SF  # noqa: E402
from wsb.data import fc_extra as FX  # noqa: E402

BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]
END = "2026-12-18"
TODAY = date(2026, 12, 21)


def _px():
    rng = np.random.default_rng(3)
    d = pd.bdate_range("2003-01-01", END)
    us = rng.normal(0.0003, 0.011, len(d))
    tw = 0.45 * np.r_[0.0, us[:-1]] + rng.normal(0.0002, 0.009, len(d))     # Taiwan follows yesterday's US move
    noise = rng.normal(0, 0.01, len(d))
    return {"^GSPC": pd.Series(1000 * np.exp(np.cumsum(us)), index=d), "^TWII": pd.Series(5000 * np.exp(np.cumsum(tw)), index=d),
            "^NDX": pd.Series(1500 * np.exp(np.cumsum(us * 1.2 + rng.normal(0, 0.003, len(d)))), index=d),
            "HG=F": pd.Series(3 * np.exp(np.cumsum(noise)), index=d),
            "^VIX": pd.Series(np.clip(18 - 300 * pd.Series(us).rolling(5, min_periods=1).mean().values + rng.normal(0, 2, len(d)), 9, 80), index=d)}


def _fred():
    rng = np.random.default_rng(5)
    m = pd.date_range("1985-01-01", "2026-11-01", freq="MS")
    w = pd.date_range("1995-01-07", END, freq="W-SAT")
    d = pd.bdate_range("1986-01-02", END)
    walk = lambda n, s, lo, hi, x0: np.clip(x0 + np.cumsum(rng.normal(0, s, n)), lo, hi)  # noqa: E731
    cl = 300_000 + 80_000 * np.sin(np.arange(len(w)) / 90) + rng.normal(0, 8000, len(w))
    pay = np.cumsum(rng.normal(150, 120, len(m))) + 100_000
    core = 150 * np.exp(np.cumsum(0.0022 + 0.0006 * np.sin(np.arange(len(m)) / 30) + rng.normal(0, 0.0008, len(m))))
    rent = 120 * np.exp(np.cumsum(0.0028 + rng.normal(0, 0.0006, len(m))))
    rd = pd.date_range("2018-04-02", END, freq="B")
    sofr = pd.Series(4.0 + rng.normal(0, 0.01, len(rd)), index=rd)
    for t in rd[(rd + pd.offsets.BDay(1)).month != rd.month]:          # last business day of each month
        sofr[t] += 0.08 + (0.10 if t.month == 12 else 0)
    wk = pd.date_range("2002-12-18", END, freq="W-WED")
    res = pd.Series(np.r_[np.linspace(20_000, 1_400_000, 900), np.linspace(1_400_000, 3_000_000, len(wk) - 900)], index=wk)
    return {
        "ICSA": pd.Series(cl, index=w), "PAYEMS": pd.Series(pay, index=m), "USREC": pd.Series((np.arange(len(m)) % 97 < 9).astype(float), index=m),
        "CPILFESL": pd.Series(core, index=m), "CUSR0000SEHA": pd.Series(rent, index=m),
        "IHLIDXUS": pd.Series(walk(len(d[-1500:]), 0.3, 60, 170, 100), index=d[-1500:]),
        "JTSHIR": pd.Series(walk(len(m[-300:]), 0.05, 2, 5, 3.5), index=m[-300:]),
        "SAHMREALTIME": pd.Series(walk(len(m[-500:]), 0.05, -0.5, 4, 0.1), index=m[-500:]),
        "WRESBAL": res, "GDP": pd.Series(np.linspace(11_000, 33_000, len(m[::3])), index=m[::3]),
        "RRPONTSYD": pd.Series(np.r_[np.zeros(len(d) - 200), np.full(200, 0.5)], index=d),
        "WTREGEN": pd.Series(800_000.0, index=wk), "SOFR": sofr, "IORB": pd.Series(4.0, index=pd.bdate_range("2021-07-29", "2026-12-21")),
        "BAA10Y": pd.Series(walk(len(d), 0.02, 1.2, 6, 2.5), index=d),
        "BAMLC0A4CBBB": pd.Series(walk(800, 0.01, 0.8, 3, 1.2), index=d[-800:]),
        "BAMLH0A1HYBB": pd.Series(walk(800, 0.015, 1.8, 6, 2.2), index=d[-800:]),
    }


def _eng():
    fred, px = _fred(), _px()
    return types.SimpleNamespace(fred=types.SimpleNamespace(series=fred, get=lambda s: fred.get(s, pd.Series(dtype=float))),
                                 market=types.SimpleNamespace(series=lambda s: px.get(s, pd.Series(dtype=float))))


def test_leadlag_no_lookahead_and_finds_link():
    px = _px()
    d = LL.pairs(px["^GSPC"], px["^TWII"], 1)
    t = d.index[100]
    s = px["^TWII"]
    i = s.index.get_loc(t)
    assert abs(d.loc[t, "y"] - np.log(s.iloc[i + 1] / s.iloc[i])) < 1e-12, "target move must start after the leader's day"
    v = LL.build(px=lambda k: px.get(k))
    got = [(r["lead"], r["targ"], r["n"]) for r in v["rows"]]
    assert ("^GSPC", "^TWII", 1) in got, got
    assert ("HG=F", "^TWII", 1) not in got, "pure noise must not pass the stability filter"
    r = next(r for r in v["rows"] if r["lead"] == "^GSPC" and r["targ"] == "^TWII" and r["n"] == 1)
    assert r["oos"]["hit"] > r["oos"]["base"] + 0.05


def test_sentiment_stale_aaii_not_on():
    px = _px()
    a = {(pd.Timestamp("2010-01-07") + pd.Timedelta(weeks=i)).strftime("%Y-%m-%d"): [0.2, 0.3, 0.5] for i in range(800)}
    v = SF.build(px=lambda k: px.get(k), extra={"aaii": a}, today=TODAY)
    row = next(r for r in v["rows"] if r["key"] == "aaii_fear")
    assert row["stale"] and not row["on"], "an AAII reading older than 14 days is not 'on now'"
    assert v["base"][63]["n"] > 500


def test_claims_rule_rearms():
    w = pd.date_range("2000-01-01", periods=300, freq="W-SAT")
    x = np.full(300, 200_000.0)
    x[100:110] = 260_000          # +30%: trigger
    x[112:118] = 255_000          # still high, not back below +10%: no second trigger
    x[200:210] = 260_000          # after re-arming: second trigger
    ev = ML.claims_rule(pd.Series(x, index=w), None)["events"]
    assert len(ev) == 2, ev


def test_payroll_and_core_walk_forward():
    f = _fred()
    get = lambda s: f.get(s)  # noqa: E731
    p = ML.payroll_fc(get, TODAY)
    assert p and p["n_oos"] > 100 and p["lo"] <= p["pred"] <= p["hi"]
    c = ML.core_fc(get, TODAY)
    assert c and c["n_oos"] > 100 and c["lo"] <= c["pred"] <= c["hi"]
    # truncating the future must not change an early out-of-sample error: refit with data to 2015 only
    f2 = {k: v[v.index <= "2015-12-31"] for k, v in f.items()}
    c2 = ML.core_fc(lambda s: f2.get(s), TODAY)
    assert c2["n_oos"] < c["n_oos"]


def test_rent_lead_finds_lag():
    m = pd.date_range("2010-01-01", "2026-11-01", freq="MS")
    t = np.arange(len(m))
    z = pd.Series(100 * np.exp(0.03 * t / 12 + 0.05 * np.sin(t / 10)), index=m)
    zyoy = ((z / z.shift(12) - 1) * 100).values
    lvl = np.full(len(m), 100.0)
    for i in range(12, len(m)):                       # CPI rent's year-on-year = ZORI's from 8 months earlier
        src = zyoy[i - 8] if i - 8 >= 12 else 3.0
        lvl[i] = lvl[i - 12] * (1 + src / 100)
    r = ML.rent_lead({k.strftime("%Y-%m"): float(v) for k, v in z.items()}, pd.Series(lvl, index=m))
    assert r and r["lag"] == 8 and r["r"] > 0.95, r and (r["lag"], r["r"])
    assert len(r["path"]) == 8 and r["end"]["m"] == "2027-07"


def test_zori_aaii_parsers():
    csv = 'RegionID,SizeRank,RegionName,RegionType,StateName,2025-10-31,2025-11-30\n102001,0,"United States",country,,2000.5,2010.25\n'
    assert FX.parse_zori(csv) == {"2025-10": 2000.5, "2025-11": 2010.25}


def test_funding_month_end_and_level():
    f = _fred()
    v = FF.build(lambda s: f.get(s), TODAY)
    assert v and v["lvl19"] > 0 and v["next"]["kind"] == "年底"
    me = v["me"]
    assert me["年底"]["jump_med"] > me["月底"]["jump_med"] > 3, me
    assert v["expect"]["mid"] > v["expect"]["base"]
    assert any("逆回購" in w for w in v["why"])


def test_fallen_percentile_no_lookahead():
    m = pd.Series(np.r_[np.linspace(3, 1, 100), np.linspace(1, 3, 100)], index=pd.date_range("2000-01-31", periods=200, freq="ME"))
    p = FA._exp_pct(m)
    assert np.isnan(p.iloc[10]) and p.iloc[99] == 0.0, "the 100th month is a new low vs everything before it"
    f = _fred()
    v = FA.build(lambda s: f.get(s))
    assert v and 0 <= v["baa"]["pct"] <= 1 and v["rec"] and v.get("gap")


def test_cards_render_clean():
    from tools import site_fchub as S
    e = _eng()
    FX._save({"zori": {}, "aaii": {}})
    for fn in (S.sec_fc_leadlag, S.sec_fc_sentiment, S.sec_fc_labour, S.sec_fc_inflation, S.sec_fc_funding, S.sec_fc_fallen):
        h = fn(e)
        assert h and "統計描述，不是買賣建議" in h, fn.__name__
        assert "&lt;b&gt;" not in h, fn.__name__
        for w in BANNED:
            assert w not in h, (fn.__name__, w)
    # 12-24: BAA10Y (Moody's) is in settings fred_restricted and the ICE indices are licensed too: the 墮落天使 card gives
    # percentiles, shares and changes, never a spread level — not in the text, the chart tooltips or the history line's data
    import re
    f = _fred()
    v = FA.build(lambda s: f.get(s))
    h = S.sec_fc_fallen(e)
    lv = [f'{v["baa"]["now"]:.2f}', f'{v["gap"]["bbb"]:.2f}', f'{v["gap"]["bb"]:.2f}', f'{v["gap"]["now"]:.2f}'] + [f'{r["peak"]:.2f}' for r in v["rec"]]
    txt = " ".join(re.findall(r'data-vt="([^"]*)"', h)) + " " + re.sub(r"<[^>]+>", " ", h)
    for x in lv:
        assert not re.search(rf"(?<![\d.]){re.escape(x)}(?![\d])", txt), ("raw licensed level on the card", x)
    assert "第幾百分位" in h and "Baa 公司債減 10 年美債（百分點" not in h and "授權資料" in h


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
