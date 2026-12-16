"""總經情蒐、判斷與預測補強（2026-12-08，「1～10 都做」）：程式對答案、機率校準、三方對照、預測市場、經濟驚奇指數、
高頻景氣、褐皮書用詞、CPI／台灣出口估算、首次公布值誤差、象限轉換機率。全部離線、用合成資料。
Run: python -m tests.test_macro_intel"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import date

os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp(prefix="wsb_mi_"))
os.environ.setdefault("WSB_OFFLINE", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from wsb.analytics import forecast_score as FS  # noqa: E402
from wsb.analytics import macro_intel as MI  # noqa: E402
from wsb.data import macro_intel as MID  # noqa: E402

BANNED = ("買進", "賣出", "目標價", "上漲空間", "低估", "高估", "買點", "何時買", "加碼參考區", "進場參考區", "精選池")
D = pd.bdate_range("2014-01-01", "2026-12-07")


class Mk:
    def __init__(self, ser):
        self.s = ser
        self.history = pd.DataFrame(ser)

    def series(self, t):
        return self.s.get(t, pd.Series(dtype=float))


class Fr:
    def __init__(self, ser):
        self.s = ser

    def get(self, t):
        return self.s.get(t, pd.Series(dtype=float))

    def net_liquidity(self):
        return pd.Series(dtype=float)


def _walk(start, vol, seed, n=len(D), log=True):
    rng = np.random.default_rng(seed)
    x = rng.normal(0, vol, n).cumsum()
    return pd.Series(start * np.exp(x) if log else start + x, index=D[:n])


def _mk():
    px = {"^GSPC": _walk(7300, 0.01, 1), "^VIX": _walk(18, 0.05, 2), "CL=F": _walk(83, 0.02, 3), "GC=F": _walk(3700, 0.01, 4),
          "DX-Y.NYB": _walk(104, 0.004, 5), "^OVX": _walk(35, 0.03, 6), "^MOVE": _walk(100, 0.03, 7), "^SOX": _walk(5000, 0.015, 8),
          "HG=F": _walk(4, 0.01, 9), "XLY": _walk(200, 0.01, 10), "XLP": _walk(80, 0.006, 11), "IWM": _walk(220, 0.012, 12),
          "SPY": _walk(600, 0.01, 13), "^TNX": _walk(4.5, 0.03, 14, log=False), "BZ=F": _walk(85, 0.02, 15), "DBC": _walk(25, 0.01, 16),
          "AUDJPY=X": _walk(100, 0.006, 17), "HYG": _walk(80, 0.003, 18), "IEF": _walk(95, 0.003, 19), "MTUM": _walk(200, 0.01, 20),
          "USMV": _walk(90, 0.006, 21)}
    fr = {"DGS10": _walk(5.0, 0.04, 30, log=False), "DGS2": _walk(4.8, 0.04, 31, log=False),
          "BAMLH0A0HYM2": _walk(3.4, 0.03, 32, log=False), "T10YIE": _walk(2.3, 0.02, 33, log=False)}
    return Mk(px), Fr(fr)


CALLS = [
    {"name": "10 年期殖利率", "call": "10 年期殖利率會在 4.65% 到 5.05% 之間。", "prob": 70, "by": "2026-12-07"},
    {"name": "信用", "call": "利差會維持在 4% 以下。", "prob": 80, "by": "2026-12-07"},
    {"name": "標普 500", "call": "標普 500 會在 6,950 到 7,800 之間。", "prob": 70, "by": "2026-12-04"},
    {"name": "原油", "call": "WTI 原油（Yahoo CL=F）會在 74 到 93 美元之間。", "prob": 65, "by": "2027-01-05"},
    {"name": "黃金", "call": "黃金期貨（Yahoo GC=F）會在 3,350 到 3,950 美元之間。", "prob": 70, "by": "2026-12-30"},
    {"name": "11 月 CPI", "call": "11 月整體 CPI 月增率會在 0.1% 到 0.5% 之間。", "prob": 65, "by": "2026-12-20"},
    {"name": "聯準會", "call": "12/9 聯準會不會一次升 2 碼（0.50 個百分點）。", "prob": 85, "by": "2026-12-09"},
    {"name": "聯準會", "call": "聯準會 12/9 會升息 1 碼，上限到 4.25%。", "prob": 70, "by": "2026-12-09"},
    {"name": "聯準會", "call": "12/9 聯準會會維持利率不變（不升息）。", "prob": 10, "by": "2026-12-09"},
    {"name": "VIX", "call": "VIX 會回到 17 到 24 之間。", "prob": 60, "by": "2026-12-07", "result": "對", "note": "routine"},
]


def test_parse_calls():
    p = [FS.parse(c) for c in CALLS]
    assert p[0]["id"] == "DGS10" and p[0]["lo"] == 4.65 and p[0]["hi"] == 5.05 and p[0]["kind"] == "between"
    assert p[1]["id"] == "BAMLH0A0HYM2" and p[1]["kind"] == "below" and p[1]["hi"] == 4.0
    assert p[2]["id"] == "^GSPC" and p[2]["lo"] == 6950 and p[2]["hi"] == 7800
    assert p[3]["id"] == "CL=F" and (p[3]["lo"], p[3]["hi"]) == (74, 93)
    assert p[4]["id"] == "GC=F" and p[4]["lo"] == 3350
    assert p[5] is None and p[6] is None                          # data release / Fed call: not a level
    a = FS.parse({"call": "x", "by": "2027-01-05", "auto": {"src": "fred", "id": "DGS2", "lo": 4.55, "hi": 5.15}})
    assert a["kind"] == "between" and a["unit"] == "bp" and a["date"] == "2027-01-05"


def test_auto_score_never_overwrites():
    mk, fr = _mk()
    fr.s["DGS10"] = pd.Series([4.9, 4.95], index=pd.to_datetime(["2026-12-04", "2026-12-07"]))
    fr.s["BAMLH0A0HYM2"] = pd.Series([4.4], index=pd.to_datetime(["2026-12-04"]))      # FRED still behind the 12-07 date
    out = FS.auto_score(CALLS, mk, fr, date(2026, 12, 8))
    assert out[0]["result"] == "對" and out[0]["auto_scored"] and "4.95%" in out[0]["note"]
    assert not out[1].get("result")                                                     # source has no row on/after the date
    assert out[9]["result"] == "對" and out[9]["note"] == "routine"                     # the routine's own result stays
    assert not out[3].get("result")                                                     # not due


def test_calibration_and_lessons():
    calls = [{"call": f"標普 500 會在 1 到 2 之間。", "name": "標普 500", "prob": 70, "by": "2026-01-01", "result": "錯" if i < 6 else "對"} for i in range(10)]
    cal = FS.calibration(calls)
    assert cal["n"] == 10 and cal["hit_rate"] == 0.4 and cal["bins"][0]["n"] == 10
    les = FS.lessons(cal)
    assert any("太有自信" in x for x in les)
    assert "樣本太少" in FS.lessons(FS.calibration(calls[:3]))[0]
    mk, fr = _mk()
    mk.s["^GSPC"] = pd.Series([3.0], index=pd.to_datetime(["2026-01-01"]))             # every miss landed above the range
    cal = FS.calibration(calls, mk, fr)
    assert cal["by_asset"]["標普 500"]["above"] == 6
    assert any("上方" in x for x in FS.lessons(cal))


def test_probabilities():
    spec = {"unit": "pct", "lo": 90.0, "hi": 110.0}
    p = FS.prob_implied(spec, 100.0, 20.0, 21)                 # ±10% over a month at 20 vol ≈ 1.7 sd → about 90%
    assert 0.85 < p < 0.95
    assert FS.prob_implied({"unit": "bp", "lo": None, "hi": 5.0}, 4.5, 100.0, 21) > 0.9
    s = _walk(100, 0.01, 40)
    ph = FS.prob_hist(spec, s / float(s.iloc[-1]) * 100, 21)
    assert 0.9 < ph <= 1.0
    fw = {"available": True, "meetings": [{"date": "2026-12-09", "probs": {"0": 0.01, "25": 0.97, "50": 0.02}}]}
    assert FS.fed_outcome(CALLS[6]) == ("2026-12-09", 50, True)
    assert abs(FS.prob_fed(CALLS[6], fw) - 0.98) < 1e-9
    assert abs(FS.prob_fed(CALLS[7], fw) - 0.97) < 1e-9
    assert abs(FS.prob_fed(CALLS[8], fw) - 0.01) < 1e-9


def test_three_way_log_and_scoreboard():
    mk, fr = _mk()
    fw = {"available": True, "meetings": [{"date": "2026-12-09", "probs": {"25": 0.97, "50": 0.03}}]}
    tw = FS.three_way(CALLS[3], mk, fr, fw, date(2026, 12, 8))
    assert tw["model"] is not None and tw["mkt"] is not None and tw["mkt_src"].startswith("OVX")
    log = FS.update_log(CALLS, mk, fr, fw, date(2026, 12, 8))
    k = FS._key(CALLS[3])
    assert log[k]["ai"] == 0.65 and log[k]["seen"] == "2026-12-08"
    done = [dict(c, result="對") for c in CALLS]
    log = FS.update_log(done, mk, fr, fw, date(2026, 12, 9))
    assert log[k]["hit"] is True and log[k]["seen"] == "2026-12-08"                     # first sighting kept
    sb = FS.scoreboard(log)
    assert sb["ai"]["n"] >= 3 and sb["head"]["n"] >= 1
    fb = FS.feedback(CALLS, mk, fr, fw, date(2026, 12, 8))
    assert fb["live"] and "lessons" in fb
    json.dumps(fb, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o))


def test_data_parsers():
    rows = [{"date": "2026-09-01", "realtime_start": "2026-10-03", "realtime_end": "2026-11-06", "value": "1000"},
            {"date": "2026-09-01", "realtime_start": "2026-11-07", "realtime_end": "9999-12-31", "value": "1010"},
            {"date": "2026-10-01", "realtime_start": "2026-11-07", "realtime_end": "9999-12-31", "value": "1030"},
            {"date": "2026-08-01", "realtime_start": "2026-09-05", "realtime_end": "9999-12-31", "value": "990"}]
    fp = MID.first_prints(rows, "diff")
    assert fp == {"2026-09": 10.0, "2026-10": 20.0}                     # Oct vs Sep as it stood on 11-07 (1010), not 1000
    assert MID.first_prints(rows, "pct")["2026-10"] == round((1030 / 1010 - 1) * 100, 3)
    page = "<table><tr><th>Date</th><th>Numbers</th></tr><tr><td>12/7/2026</td><td>2,512,345</td></tr><tr><td>12/6/2026</td><td>2,101,000</td></tr></table>"
    assert MID.parse_tsa(page) == {"2026-12-07": 2512345, "2026-12-06": 2101000}
    k = MID.parse_kalshi({"markets": [{"ticker": "A", "event_ticker": "E", "title": "Fed", "yes_sub_title": "Hike 25bps", "yes_bid": 95, "yes_ask": 97, "close_time": "2026-12-10T00:00Z"},
                                      {"ticker": "B", "event_ticker": "E", "yes_bid_dollars": "0.0100", "yes_ask_dollars": "0.0300", "last_price": 5},
                                      {"ticker": "C", "event_ticker": "E"}]}, "聯準會決議")
    assert [x["p"] for x in k] == [0.96, 0.02] and k[0]["close"] == "2026-12-10"
    pm = MID.parse_poly([{"title": "Fed decision in December?", "markets": [{"question": "Fed hikes 25 bps?", "outcomes": '["Yes","No"]', "outcomePrices": '["0.9","0.1"]', "volumeNum": 1e6}]},
                         {"title": "How many Fed rate cuts in 2026?", "markets": [{"question": "3 cuts?", "outcomes": '["Yes","No"]', "outcomePrices": '["0.0005","0.9995"]'}]},
                         {"title": "Who wins the Super Bowl?", "markets": [{"question": "x", "outcomes": '["Yes","No"]', "outcomePrices": '["0.5","0.5"]'}]}])
    assert len(pm) == 1 and pm[0]["p"] == 0.9
    t = "Activity slowed in most districts. Hiring softened and demand declined; tariffs raised uncertainty. " * 30 + "AI " * 3
    c = MID.count_words(t, MID.BEIGE_WORDS)
    assert c["weak"] == 90 and c["tariff"] == 30 and c["uncertain"] == 30
    assert MID.beige_months('<a href="/monetarypolicy/beigebook202510.htm">') == ["202510"]
    toc = ('<a href="/monetarypolicy/beigebook202611-boston.htm">Boston</a><a href="/monetarypolicy/beigebook202611-summary.htm">Summary</a>'
           '<a href="/monetarypolicy/beigebook202611-new-york.htm">NY</a><a href="/monetarypolicy/beigebook202611-boston.htm">again</a>')
    assert MID.beige_parts(toc, "202611") == ["summary", "boston", "new-york"]        # the contents page is never counted as text
    assert MID.beige_parts(toc, "202610") == []
    assert MID.minutes_days('href="/monetarypolicy/fomcminutes20251029.htm"') == ["20251029"]


def _ev(day, key, diff, label="x"):
    return {"date": day, "key": key, "rows": [{"label": label, "diff": diff, "a": 1.0 + diff, "c": 1.0}]}


def test_surprise_index():
    evs = []
    days = pd.date_range("2025-01-05", "2026-12-01", freq="7D")
    rng = np.random.default_rng(5)
    for i, d in enumerate(days):
        evs.append(_ev(d.strftime("%Y-%m-%d"), "nfp", float(rng.normal(0, 50)) - (80 if d >= pd.Timestamp("2026-10-01") else 0)))
        evs.append(_ev(d.strftime("%Y-%m-%d"), "cpi", float(rng.normal(0, 0.1)) + (0.2 if d >= pd.Timestamp("2026-10-01") else 0)))
        evs.append(_ev(d.strftime("%Y-%m-%d"), "claims", float(rng.normal(0, 10))))
    s = MI.surprise(evs, date(2026, 12, 2))
    assert s["growth"]["now"] < -0.3 and s["infl"]["now"] > 0.3
    txt = " ".join(MI.surprise_read(s))
    assert "差於預期" in txt and "熱於預期" in txt and "為難" in txt
    # claims: a higher print is weaker growth (hawk −1)
    z = [r for r in MI.surprises([_ev("2026-01-0%d" % (i + 1), "claims", 10.0 if i == 0 else float(i % 3 - 1)) for i in range(8)]) if r["date"] == "2026-01-01"]
    assert z[0]["z"] < 0


def _monthly(start, mm, seed=0, base=100.0):
    idx = pd.date_range(start, periods=len(mm), freq="MS")
    return {d.strftime("%Y-%m-%d"): float(v) for d, v in zip(idx, base * np.cumprod(1 + np.asarray(mm) / 100))}


def test_cpi_and_first_print():
    n = 190                                                      # 2011-01 … 2026-10
    rng = np.random.default_rng(9)
    shelter = 0.3 + rng.normal(0, 0.05, n)
    core = 0.05 + 0.6 * np.r_[0.3, shelter[:-1]] + rng.normal(0, 0.05, n)
    gasm = rng.normal(0, 3, n + 1)
    head = core + 0.04 * gasm[:n] + rng.normal(0, 0.03, n)
    nc = {"CPILFESL": _monthly("2011-01-01", core), "CPIAUCSL": _monthly("2011-01-01", head)}
    wk = pd.date_range("2011-01-01", "2026-11-28", freq="W-MON")
    gas = pd.Series(3 * np.cumprod(1 + np.repeat(gasm, 5)[:len(wk)] / 100 / 4.3), index=wk)
    intel = {"fred": {"CUSR0000SAH1": _monthly("2011-01-01", shelter), "GASREGW": {d.strftime("%Y-%m-%d"): float(v) for d, v in gas.items()}}}
    c = MI.cpi(nc, intel)
    assert c["core"]["month"] == "2026-11" and c["core"]["rmse"] < 0.1 and c["head"]["gas_weeks"] >= 3
    lv = pd.Series(nc["CPILFESL"])
    vint = {"CPILFESL": {k[:7]: round(v, 3) for k, v in ((lv.pct_change() * 100 + 0.05).dropna()).items()}}
    rows = MI.first_print(nc, {**intel, "vint": vint})
    r = next(x for x in rows if x["key"] == "cpi_core")
    assert r["first"] > r["rev"] and r["n"] >= 12


def test_tw_exports():
    idx = pd.date_range("2008-01-01", "2026-10-01", freq="MS")
    rng = np.random.default_rng(2)
    sox = pd.Series(1000 * np.exp(np.cumsum(rng.normal(0.005, 0.02, len(pd.bdate_range("2007-01-01", "2026-11-28"))))), index=pd.bdate_range("2007-01-01", "2026-11-28"))
    sm = sox.groupby(sox.index.to_period("M")).mean()
    sy = (sm / sm.shift(12) - 1).reindex(idx.to_period("M")).values * 100
    yy = np.nan_to_num(0.5 * np.nan_to_num(sy) + rng.normal(0, 3, len(idx)))
    lv = {}
    for i, d in enumerate(idx):
        prev = lv.get(d - pd.DateOffset(years=1), 300.0)
        lv[d] = prev * (1 + yy[i] / 100)
    ex = [[d.strftime("%Y-%m"), round(v, 2)] for d, v in lv.items()]
    oi = [[d.strftime("%Y-%m"), 50.0 + float(rng.normal(0, 3))] for d in idx]
    x = MI.tw_exports({"ndc": {"exports": ex, "orders_idx": oi}}, sox, [{"key": "2026-11-20", "yoy": 8.2, "chip_yoy": 30.1}])
    assert x["month"] == "2026-11" and x["rmse"] < 10 and x["korea"]["yoy"] == 8.2


def test_transitions_and_regime():
    seq = (["金髮女孩 Goldilocks"] * 6 + ["再通膨 Reflation"] * 4 + ["停滯性通膨 Stagflation"] * 3 + ["通縮衰退 Deflationary Bust"] * 2) * 4
    hist = [{"quadrant": q, "growth_z": 0.1, "inflation_z": -0.1, "date": None} for q in seq]
    t = MI.transitions(hist)
    g = t["m1"]["通縮衰退 Deflationary Bust"]
    assert t["current"] == "通縮衰退 Deflationary Bust" and abs(g["p"]["金髮女孩 Goldilocks"] - 3 / 7) < 1e-9 and t["run"] == 2
    mk, fr = _mk()
    from wsb.analytics import regime as RG
    out = RG.classify(mk, fr)
    q0 = RG.quad_at(RG.raw_inputs(mk, fr), 0)
    assert out["quadrant"] == q0["quadrant"] and abs(out["growth_z"] - q0["growth_z"]) < 1e-12 and "risk_mode" in out
    h = MI.quad_history(mk, fr, max_n=40)
    assert len(h) == 40 and h[-1]["lag"] == 0 and h[0]["date"] < h[-1]["date"]
    assert MI.transitions(h, mk)["fwd"]


def test_fed_text_and_predmkt():
    eds = {f"2026{m:02d}": {"words": 10000, **{f"{w}_per10k": float(v) for w, v in (("weak", 20 + m), ("strong", 30 - m), ("uncertain", 5), ("tariff", 1 if m < 10 else 6),
                                                                                       ("layoff", 2), ("prices", 3), ("recession", 0))}} for m in (3, 5, 7, 9, 10)}
    ft = MI.fed_text({"beige": eds})
    lines = " ".join(MI.fed_text_read(ft))
    assert "偏弱" in lines and "關稅" in lines
    pm = MI.predmkt({"kalshi": [{"series": "聯準會決議", "event": "E1", "title": "Dec", "sub": "Hike", "p": 0.9, "close": "2026-12-10"},
                                {"series": "聯準會決議", "event": "E2", "title": "Jan", "sub": "Hold", "p": 0.5, "close": "2027-01-28"}],
                     "poly": [{"q": "Recession 2027?", "p": 0.3, "end": "2027-12-31", "vol": 1e6}]}, date(2026, 12, 8))
    assert pm["kalshi"][0]["event"] == "E1" and pm["poly"][0]["p"] == 0.3


def test_cards_render_and_wording():
    from tools import site_macro_intel as SMI
    from wsb.data import macro_intel as MD
    mk, fr = _mk()
    MD._save({"kalshi": [{"series": "聯準會決議", "event": "E1", "title": "Fed Dec", "sub": "Hike 25bps", "p": 0.96, "close": "2099-12-10"}],
              "beige": {f"2026{m:02d}": {"words": 9000, "weak_per10k": 20.0 + m, "strong_per10k": 25.0} for m in (3, 5, 7, 9)},
              "fred": {"WEI": {d.strftime("%Y-%m-%d"): 2.0 + i * 0.01 for i, d in enumerate(pd.date_range("2019-01-05", "2026-11-28", freq="W-SAT"))}}})

    class Eng:
        market, fred = mk, fr
        fedwatch_view = {"available": True, "meetings": [{"date": "2026-12-09", "probs": {"25": 0.97, "50": 0.03}}]}
        econ = None
    SMI.LAST.clear()
    from tools import site_forecast as SF
    SF.load = lambda: {"calls": CALLS}                      # noqa: E731
    html = "".join(f(Eng()) for f in (SMI.sec_forecast_trust, SMI.sec_predmkt, SMI.sec_fed_text, SMI.sec_highfreq, SMI.sec_quad_trans,
                                       SMI.sec_surprise, SMI.sec_nowcast_plus, SMI.sec_tw_exports))
    assert "三方對照" in html and "預測市場" in html and "褐皮書" in html and "象限" in html and "WEI" in html
    assert not any(b in html for b in BANNED), [b for b in BANNED if b in html]
    out = tempfile.mkdtemp(prefix="wsb_mi_out_")
    from pathlib import Path
    SMI.write_json(Path(out), Eng())
    fb = json.loads((Path(out) / "forecast_feedback.json").read_text(encoding="utf-8"))
    assert fb["lessons"] and fb["live"]


def test_trust_card_calls_without_name():
    """12-16: calls written after 12-08 have only 'call' (no 'name'); esc(None) failed the whole 預判可信度 card in the build."""
    from tools import site_macro_intel as SMI
    SMI.LAST.clear()
    SMI.LAST["feedback"] = {"calibration": {},
                            "auto_scored": [{"call": "VIX 會在 15 到 28 之間", "result": "對", "note": None}],
                            "live": [{"call": "VIX 會在 15 到 28 之間", "ai": 0.7, "mkt": 0.6, "model": 0.65, "by": "2026-12-31"},
                                     {"name": "原油", "call": "WTI 55–75", "ai": 0.6, "mkt": 0.5}]}
    try:
        html = SMI.sec_forecast_trust(None)
    finally:
        SMI.LAST.clear()
    assert "VIX 會在 15 到 28 之間" in html and "原油" in html and "WTI 55–75" in html, html[:500]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
