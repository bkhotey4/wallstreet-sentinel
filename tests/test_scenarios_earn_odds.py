"""多空情境劇本（B）、財報前預判（C 的新列與 D）：機率加總、收縮、到期對答案、成績總表新列、卡片無禁用詞（2026-12-17）。
Run: PYTHONPATH=. python tests/test_scenarios_earn_odds.py"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import types
from datetime import date, datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wsb.analytics import earn_odds as EO  # noqa: E402
from wsb.analytics import implied_dist as I  # noqa: E402
from wsb.analytics import implied_log as IL  # noqa: E402
from wsb.analytics import scenarios as SC  # noqa: E402

FX = ROOT / "tests" / "fixtures" / "samples_1217" / "cboe_trim.json"
BANNED = ["目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區", "精選池"]
TMP = pathlib.Path(tempfile.mkdtemp())
I.FILE, I.LOG_FILE = TMP / "impl.json", TMP / "impl_log.json"
SC.LOG_FILE, EO.LOG_FILE, IL.FILE = TMP / "scn.json", TMP / "eo.json", TMP / "il.json"


def _eng(end: str = "2026-12-16"):
    idx = pd.bdate_range("2001-01-02", end)
    rng = np.random.default_rng(11)
    vol = np.where(np.arange(len(idx)) % 700 < 120, 0.022, 0.009)            # calm and stormy stretches
    spx = pd.Series(1200 * np.exp(np.cumsum(rng.normal(0.0003, vol))), index=idx)
    tw = pd.Series(6000 * np.exp(np.cumsum(rng.normal(0.0003, vol * 1.2))), index=idx)
    ssi = pd.Series(np.clip(30 + 2000 * pd.Series(vol).rolling(20, min_periods=1).mean().values + rng.normal(0, 5, len(idx)), 0, 100), index=idx)
    m = types.SimpleNamespace(series=lambda s: {"^GSPC": spx, "^TWII": tw}.get(s, pd.Series(dtype=float)))
    st = types.SimpleNamespace(history=ssi, live_history=None, score=float(ssi.iloc[-1]))
    return types.SimpleNamespace(market=m, stress=st, outlook={"horizons": [{"months": 12, "prob": 23.0}]}), spx


def test_scenarios_build_and_flips():
    fx = json.loads(FX.read_text(encoding="utf-8"))
    one = I.build_one("_SPX", fx["_SPX"], datetime(2026, 12, 17, 12, 25, tzinfo=timezone.utc))
    one["curves"]["2027-03-19"] = one["curves"]["2027-01-15"]      # trimmed fixture has no 3-month expiry; reuse a real curve
    I.FILE.write_text(json.dumps({"u": {"_SPX": one}, "ts": 1.0}), encoding="utf-8")
    eng, _spx = _eng()
    v = SC.build(eng, date(2026, 12, 17))
    keys = {(r["sym"], r["h"]) for r in v["rows"]}
    assert keys == {("^GSPC", 91), ("^GSPC", 365), ("^TWII", 91), ("^TWII", 365)}, keys
    for r in v["rows"]:
        assert abs(sum(r["blend"].values()) - 1) < 1e-9 and all(0 <= x <= 1 for x in r["blend"].values())
        assert r["legs"]["hist"] and r["med"]["bear"] < r["lo"] and r["med"]["bull"] > r["hi"]
        assert r["flips"], r["name"]
    spx3 = next(r for r in v["rows"] if r["sym"] == "^GSPC" and r["h"] == 91)
    tw3 = next(r for r in v["rows"] if r["sym"] == "^TWII" and r["h"] == 91)
    assert spx3["legs"]["mkt"] and spx3["mkt_day"] == "2027-03-19" and tw3["legs"]["mkt"] is None
    assert v["rec"] == 23.0


def test_scenarios_ledger_scoring():
    eng, spx = _eng()
    lg = {"rows": [{"d": "2026-06-01", "sym": "^GSPC", "h": 91, "ref": float(spx.loc["2026-06-01"]), "lo": -0.1, "hi": 0.1,
                    "due": "2026-08-31", "p": {"blend": {"bear": 0.2, "base": 0.7, "bull": 0.1}, "base": {"bear": 0.1, "base": 0.8, "bull": 0.1},
                                               "mkt": None, "hist": None, "model": None}}]}
    sc = SC.score(lg, {"^GSPC": spx}, date(2026, 12, 17))
    o = sc["^GSPC:91"]
    ret = float(spx[spx.index <= "2026-08-31"].iloc[-1]) / float(spx.loc["2026-06-01"]) - 1
    cls = "bear" if ret <= -0.1 else "bull" if ret >= 0.1 else "base"
    assert o["n"] == 1 and o["cls"][cls] == 1 and o["top_hits"] == int(cls == "base")
    assert abs(o["brier"]["blend"] - SC.brier({"bear": 0.2, "base": 0.7, "bull": 0.1}, cls)) < 1e-6
    v = SC.view(eng, date(2026, 12, 17))
    assert v["days_logged"] >= 1 and SC._load(SC.LOG_FILE)["rows"]


def test_earn_odds_shrinkage_and_ledger():
    prior = {"over": 0.4, "k": 0.85, "n": 30, "src": "site"}
    row = {"sym": "NVDA", "name": "輝達", "date": "2026-12-20", "time": "after", "mv": 6.0, "reacts": [8.0, -9.0, 7.5, 2.0], "asof": "x"}
    ilog = {"NVDA|2026-08-27": {"sym": "NVDA", "date": "2026-08-27", "mv": 6.5, "act": -9.0},      # same move as a react → once
            "NVDA|2026-05-28": {"sym": "NVDA", "date": "2026-05-28", "mv": 7.0, "act": 1.0}}
    past = EO.past_moves(row, ilog)
    assert sorted(past) == sorted([8.0, -9.0, 7.5, 2.0, 1.0]), past
    p = EO.predict(row, past, prior)
    assert p["n"] == 5 and p["over_n"] == 3 and p["ups"] == 4
    assert abs(p["p_over"] - (3 + 6 * 0.4) / 11) < 1e-3 and abs(p["p_up"] - (4 + 2) / 9) < 1e-3
    assert 0.85 < p["k"] < 1.1 and abs(p["e"] - 6.0 * p["k"]) < 0.02
    assert EO.predict({**row, "mv": None}, past, prior) is None
    lg: dict = {}
    EO.record(lg, [p, {**p, "sym": "AMD", "date": "2026-12-10"}], "2026-12-17")              # past report: not recorded
    assert list(lg) == ["NVDA|2026-12-20"]
    EO.resolve(lg, {"NVDA|2026-12-20": {"act": -11.0}}, None, "2026-12-22")
    st = EO.stats(lg)
    assert st["n"] == 1 and st["hits_over"] == int(p["p_over"] >= 0.5) and st["base_over"] == 0
    fair = EO.site_prior({"n": 3})
    assert fair["src"] == "fair" and abs(fair["over"] - IL.FAIR_OVER / 100) < 1e-9


def test_cards_and_track_rows():
    import tools.site_earn_odds as SEO
    import tools.site_scenarios as SSCN
    import tools.site_track as STK
    eng, _spx = _eng()
    eng.sx = {"asof": "2026-12-17", "earn": [{"sym": "MU", "name": "美光", "date": "2026-12-18", "time": "after", "mv": 9.2,
                                              "reacts": [12.0, -7.0, 5.0], "asof": "2026-12-17 20:00"}], "earn_log": {"n": 0}}
    h1 = SSCN.sec_scenarios(eng)
    h2 = SEO.sec_earn_odds(eng)
    assert "多空情境劇本" in h1 and "台股加權指數" in h1 and "什麼會翻轉看法" in h1, h1[:400]
    assert "財報前預判" in h2 and "美光" in h2 and "±9.2%" in h2, h2[:400]
    for w in BANNED:
        assert w not in h1 and w not in h2, w
    rows = STK.rows_all(eng)
    zh = [r["zh"] for r in rows]
    for want in ("選擇權隱含分布：到期收盤落在市場 90% 區間", "多空情境劇本：最高機率的情境", "財報前預判：會不會跳得比選擇權預期大"):
        assert want in zh, zh
    assert "全站預測成績單" in STK.sec_track_record(eng)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
    print("all scenario / earn-odds tests passed")
