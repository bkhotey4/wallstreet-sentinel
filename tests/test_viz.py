"""12-22 chart cards (SK: 改成圖表、少一點文字): the shared chart pieces escape what they are given and stay inside 0–100%,
the 今天的風險燈號 tiles keep every line (also one they do not recognise), the 今天 vs 昨天 chart shows on the card only what
the card lists and keeps every gauge in the fold, and the lead sentences the overview page reads are still there.
Run: python -m tests.test_viz"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp(prefix="wsb_viz_"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import site_layout as SLY  # noqa: E402
from tools import viz as VZ  # noqa: E402

BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "何時放棄", "加碼參考區", "進場參考區", "精選池")


def _widths(h: str):
    return [float(x) for x in re.findall(r"(?:width|left):(-?[\d.]+)%", h)]


def test_pieces_escape_and_stay_in_range():
    bad = '<img src=x onerror=1>"'
    h = (VZ.legend([("dn", "box", bad)]) + VZ.seg([(0.07, "dn", bad), (0.78, "mid", "基本"), (0.15, "up", "樂觀")], bad)
         + VZ.hbars([{"label": "a", "v": 250.0, "base": 400.0, "tip": bad}, {"label": "b", "v": None}], mx=100)
         + VZ.zbars([{"label": "a", "z": 9.0, "tip": bad}, {"label": "b", "z": -9.0}, {"label": "c", "z": None}])
         + VZ.strip([{"label": "a", "band": (-80.0, 90.0), "med": 300.0, "dots": [(-999.0, bad), (5.0, "x")]}], -50, 50, [(-50, "-50%"), (0, "0"), (50, "+50%")])
         + VZ.dumbbell([{"label": "a", "lo": 0, "hi": 100, "pts": [(150.0, "ac", bad), (-5.0, "a2", "x")]}])
         + VZ.ranges([{"title": "a", "now": 9e9, "lo": 0.0, "hi": 10.0, "rows": [("12/31", None, 5.0, 0.5, bad, ""), ("01/12", 2.0, None, 9.0, "x", "weak")]}])
         + VZ.heat(["x", "y"], [("r", [("+1%", 5.0, bad), None])], first="資產") + VZ.pos(140.0, bad, zones=True)
         + VZ.tiles([{"label": "a", "value": "1", "meter": 300.0, "base": -4.0, "pos": 50.0}]))
    assert "<img" not in h and 'onerror=1>"' not in h
    w = _widths(h)
    assert w and min(w) >= 0.0 and max(w) <= 100.0, (min(w), max(w))
    assert VZ.hbars([]) == "" or "vz-" in VZ.hbars([])          # empty input never raises
    for w_ in BANNED:
        assert w_ not in VZ.CSS + VZ.JS


def test_today_tiles_keep_every_line():
    rows = ["SSI 56 升溫（歷史百分位 76%）", "風險階段 🟡 留意", "21 日內跌 ≥5% 機率 26.5%（平常 17.4%）", "63 日內跌 ≥10% 機率 19.3%（平常 15.0%）",
            "下次 FOMC 01-27（還有 36 天）", "一行認不得的新格式 <b>x</b>"]
    h = SLY.today_tiles(rows)
    assert h.count('class="vz-tile"') == 6
    assert "26.5%" in h and "17.4%" in h and "1.52 倍" in h and "01-27" in h and "36 天" in h and "留意" in h and "比歷史上 76% 的日子高" in h
    assert "一行認不得的新格式" in h and "<b>x</b>" not in h          # an unknown line is shown as it is, escaped
    assert h.count("vz-tick") == 2 and h.count("vz-pos") == 1


def test_changes_chart_matches_the_card_rule():
    import tests.test_changes as TC
    C = TC.C
    orig = TC._tmp()
    try:
        assert C.record(TC._eng(asof="2026-11-03", fred_end="2026-11-02"))
        h = C.sec_changes(TC._eng(asof="2026-11-04", vix=23.0, label="升溫", score=41.0, light="watch", stage=2, hy=3.5, fred_end="2026-11-02"))
        head, fold = h.split("<details", 1)
        assert "vz-zb" in head and "VIX 恐慌指數" in head and "20.00 → <b>23.00</b>" in head
        assert "標普 500" not in head and "美元/台幣" not in head          # unchanged gauges are not on the card
        assert "全部指標" in fold and "標普 500" in fold and "<table" in fold    # every gauge and the table are in the fold
        quiet = C.sec_changes(TC._eng(asof="2026-11-04", fred_end="2026-11-02"))
        assert "vz-zb" not in quiet.split("<details")[0]
    finally:
        C.FILE = orig


def test_forecast_ranges_hide_licensed_levels():
    import types

    import pandas as pd

    from tools import site_forecast as F
    d = pd.bdate_range(end="2026-12-22", periods=30)
    mk = types.SimpleNamespace(series=lambda s: pd.Series(17.76, index=d) if s == "^VIX" else pd.Series(dtype=float), q=lambda s: None)
    fd = types.SimpleNamespace(get=lambda s: pd.Series(3.65, index=d))
    live = [{"name": "VIX", "call": "VIX 在 12/31 收在 18 到 26 之間。", "prob": 70, "by": "2026-12-31"},
            {"name": "高收益債利差", "call": "高收益債利差（ICE BofA）在 12/31 收在 3.9% 到 4.4% 之間。", "prob": 60, "by": "2026-12-31"},
            {"name": "聯準會", "call": "聯準會 1/27 會升息 1 碼。", "prob": 78, "by": "2027-01-28"}]
    groups, rest, outside = F.range_groups(live, types.SimpleNamespace(market=mk, fred=fd))
    by = {g["title"]: g for g in groups}
    assert by["VIX"]["now"] == 17.76 and by["VIX"]["lo"] < 17.76 < by["VIX"]["hi"]
    assert outside == [("VIX", "12/31", "下限", "18", "17.76")]
    hy = by["高收益債利差"]
    assert hy["now"] is None and "3.65" not in VZ.ranges([hy])     # licensed series: never the raw level
    assert len(rest) + sum(len(g["rows"]) for g in groups) == len(live)      # every call lands in the chart or the table


def test_lead_sentences_still_feed_the_overview():
    src = (Path(SLY.__file__).parent / "site_fchub.py").read_text(encoding="utf-8")
    assert "VZ.seg" in src and "VZ.strip" in src and "VZ.heat" in src and "VZ.dumbbell" in src
    b = (Path(SLY.__file__).parent / "build_site.py").read_text(encoding="utf-8")
    assert "{VZ.CSS}" in b and "{VZ.JS}" in b
    import tests.test_forecast_hub as H
    from tools import site_fchub as SFC
    eng = H._fake()[0]
    eng._fc_memo = None
    h = SFC.sec_fc_ensemble(eng)
    got = SLY.picks({"forecast": h})["home"]
    assert any(x.startswith("本站總預測 標普 3 個月：樂觀 ") for x in got), got
    assert "vz-seg" in h and "<table" in h                         # the chart on top, the full table still in the fold
    for w in BANNED:
        assert w not in h, w

def test_matrix_chips_and_strip_bars():
    bad = '<img src=x onerror=1>"'
    h = (VZ.matrix([("a", "甲"), ("b", "乙")], [{"label": "X", "cells": {"a": ("alert", bad), "b": ("nonsense", "t")}, "right": "5"},
                                               {"label": "Y", "cells": {}}] * 8, first="公司", last="分數", n=3)
         + VZ.chips([("正常 2", ["一", "二"]), ("空的", [])]) + VZ.sig_legend()
         + VZ.strip([{"label": "a", "bar": (-250.0, "dn", bad), "dots": [(5.0, "t", "ho")], "med": 60.0}], -100, 100, [(-100, "-100"), (0, "0"), (100, "+100")]))
    assert "<img" not in h and "空的" not in h and "v-nonsense" not in h and "vz-sg v-na" in h
    assert h.count("<tr>") >= 16 and "看其餘 13 家" in h            # every row kept: 3 shown, 13 in the fold
    w = _widths(h)
    assert min(w) >= 0.0 and max(w) <= 100.0


def test_canary_and_distress_keep_everything():
    import types

    from tools import site_sections as S2
    rows = [{"id": "ccc", "group": "信用品質", "zh": "CCC − BB", "en": "c", "why": "w<b>", "kind": "score", "state": "alert", "score": 99.0, "value": 1.0, "unit": "pp",
             "asof": "2026-12-22", "history": ["2023-03 提前亮燈"]},
            {"id": "rrp", "group": "資金市場", "zh": "逆回購緩衝", "en": "r", "why": "w", "kind": "rule", "state": "watch", "rule": "規則一", "value_txt": "逆回購 US$0B"},
            {"id": "ok1", "group": "市場內部", "zh": "等權重對市值加權", "en": "e", "why": "w", "kind": "score", "state": "ok", "score": 20.0, "value": 1.0, "unit": "", "asof": "2026-12-22"},
            {"id": "eps", "group": "景氣類股", "zh": "獲利預估", "en": "p", "why": "w", "kind": "rule", "state": "warmup", "rule": "r", "note": "累積中"}]
    h = S2.sec_canary(types.SimpleNamespace(canary={"available": True, "n_alert": 1, "n_watch": 1, "rows": rows}))
    head, fold = h.split("<details", 1)
    assert SLY.picks({"risk": h})["risk"] == ["金絲雀 紅燈 1・黃燈 1"]                    # the overview page still reads the counts
    assert "CCC − BB" in head and "逆回購 US$0B" in head and "等權重對市值加權" in head and "獲利預估" in head and "規則一" not in head
    assert fold.count('class="cncard"') == 4 and "規則一" in fold and "2023-03 提前亮燈" in fold and "<b>" not in h.split("w&lt;b")[0][-5:]
    sig = lambda i, z, st: {"id": i, "zh": z, "state": st, "txt": f"{z} 的數字"}  # noqa: E731
    co = lambda sym, st, pts, sigs: {"sym": sym, "zh": sym + " Inc", "kind": "corp", "state": st, "points": pts, "signals": sigs, "bs_end": "2026-09-30"}  # noqa: E731
    dz = {"available": True, "counts": {"alert": 1, "watch": 1}, "total": 3, "rows": [
        co("AAA", "alert", 6, [sig("altman", "Altman Z''", "alert"), sig("sec_1_03", "SEC 申報", "alert"), sig("sec_nt", "SEC 申報", "watch"), sig("newkind", "新指標", "watch")]),
        co("BBB", "watch", 3, [sig("coverage", "利息保障倍數", "watch"), sig("drawdown", "距 52 週高點", "ok")]),
        co("CCC", "ok", 0, [sig("altman", "Altman Z''", "ok")])]}
    d = S2.sec_distress(types.SimpleNamespace(distress=dz))
    grid = d.split("vz-mx")[1].split("</table>")[0]
    assert "AAA" in grid and "BBB" in grid and "CCC" not in grid and "Z 分數" in grid and "SEC 申報" in grid and "新指標" in grid    # an unknown check gets its own column
    assert grid.count("v-alert") == 2 and grid.count("v-watch") == 2
    table = d.split("vz-mx")[1].split("</table>", 1)[1]
    assert "利息保障倍數 的數字" in table and "新指標 的數字" in table and "<b>CCC</b>" in table      # every number, and the calm companies, are still in the tables below
    for w in BANNED:
        assert w not in h + d, w


def test_taiwan_cards_keep_their_tables():
    import types

    from tools import site_tw_chips as TC
    from tools import site_tw_etf_perf as EP
    from tools import site_twdesk as TD
    bands = [{"code": str(2300 + i), "name": f"股{i}", "metric": "本益比", "now": 12.0 + i, "pct": float(i * 10), "lo": 8.0, "med": 15.0, "hi": 30.0} for i in range(11)]
    v = {"bands": bands, "erp": [], "months": 60, "latest": "2026-12-19", "vh_ts": 1.8e9}
    h = TD.sec_tw_valband(v=v)
    assert h.count('class="vz-d') == 11 and h.count("<tr><td>23") == 11 and "看全部 11 檔的數字表" in h
    d = {"inst": {"自營商": {"net_oi": 3120, "net_trade": -420}, "投信": {"net_oi": 104355, "net_trade": 880}, "外資及陸資": {"net_oi": -107503, "net_trade": -2210}},
         "large": {"all": {"top5_net": -1200, "top10_net": -3400, "oi": 215000}},
         "sbl": {"total": 3.2e9, "prev": 3.18e9, "add": [{"name": "甲", "code": "2301", "bal": 5e7, "chg": 9e6}], "cut": [{"name": "乙", "code": "2302", "bal": 4e7, "chg": -7e6}]},
         "qfii": [{"cat": "半導體業", "n": 20, "pct": 45.0}, {"cat": "航運業", "n": 9, "pct": 12.5}], "hist": {}}
    orig = TC._d
    TC._d = lambda: d
    try:
        c = TC.sec_tw_chips()
    finally:
        TC._d = orig
    assert "三大法人合計" in c and "-107,503" in c and "+104,355" in c and c.count("vz-bar") >= 7 and "+9,000" in c and "-7,000" in c
    assert "<td class=\"r\"><b>45.00%</b>" in c and "當天淨買賣" in c                       # the number tables are still in the folds
    pay = [{"code": "00901", "name": "甲高股息", "kind": "高股息", "yld": 9.0, "yrs": 3, "price": -12.0, "paid": 8.0, "tr": -4.0, "base": 30.0, "cls": "short", "capital_share": 100.0},
           {"code": "00902", "name": "乙高股息", "kind": "高股息", "yld": 7.0, "yrs": 3, "price": -5.0, "paid": 20.0, "tr": 15.0, "base": 30.0, "cls": "capital", "capital_share": 25.0},
           {"code": "00903", "name": "丙高股息", "kind": "高股息", "yld": 6.0, "yrs": 1, "price": None, "paid": 6.0, "tr": None, "base": 30.0, "cls": "gain", "capital_share": 0.0}]
    act = [{"code": "00981A", "name": "主動甲", "since": "2026-03-01", "days": 300, "aum": 100, "tr": 22.0, "ref": "0050", "ref_tr": 16.0, "diff": 6.0, "mdd": -12.0, "ref_mdd": -10.0},
           {"code": "00982A", "name": "主動乙", "since": "2026-09-01", "days": 70, "aum": 50, "tr": 2.0, "ref": None, "diff": None, "mdd": -3.0}]
    e = types.SimpleNamespace(_tw_etf_perf={"available": True, "payout": pay, "active": act}, _tw_etf={"available": True})
    p, a = EP.sec_etf_payout(e), EP.sec_etf_active(e)
    assert p.count("vz-bar") == 2 and p.count("<tr><td><b>0090") == 3 and "vz-seg" in p          # no price → no bar, but its table row stays
    assert a.count("vz-bar") == 1 and a.count("<tr><td><b>0098") == 2 and "找不到相關性夠高的對照" in a
    for w in BANNED:
        assert w not in h + c + p + a, w


def test_divbars_use_the_width_they_need():
    bad = '<img src=x onerror=1>"'
    two = VZ.divbars([("a", 10.0, bad), ("b", -4.0, "t"), ("c", None, "t")], unit="%", mark=(5.0, "0050"))
    one = VZ.divbars([("a", 10.0, "t"), ("b", 4.0, "t", "<b>four</b>")], unit=" 張")
    near = VZ.divbars([("a", 46.0, "t"), ("b", -1.0, "t")], unit="%", mark=(45.0, "0050 +45%"))                 # 12-22 real data: the benchmark sat near the end
    assert "0050 +45%" in near and "+50%" not in near and "-50%" in near
    assert "<img" not in two and two.count("vz-bar") == 2 and "0050" in two and "-11%" in two        # the row with no number is left out
    assert "four" in one and "-" not in re.sub(r"<[^>]+>", "", one)                                   # all above zero: no empty left half
    assert VZ.divbars([("a", None, "")]) == "" and VZ.divbars([]) == "" and VZ.divbars([("a", 0.0, "")]) == ""
    w = _widths(two + one)
    assert min(w) >= 0.0 and max(w) <= 100.0


def test_batch4_cards_keep_their_tables():
    import types

    from tools import site_corpfund as CFS
    from tools import site_credit as CR
    from tools import site_fchub as FH
    from tools import site_short_interest as SIC
    from tools import site_tw_chips as TC
    from tools import site_tw_etf_perf as EP
    from tools import site_twdesk as TD
    from tools.site_tw_etf import KIND_ORDER
    from tools.sitekit import tpe_today

    # 全部台灣 ETF：一類一條，沒有中位數的類型不畫但仍在表裡
    kinds = {k: {"n": 9, "n1": 6, "n3": 4, "beat1": 2, "beat3": 1, "med1": (None if i == 1 else 30.0 - i * 20)} for i, k in enumerate(KIND_ORDER[:4])}
    rows = [{"kind": k, "code": "00" + str(700 + i), "name": "某某" + k, "since": "2021-05-01", "days": 2000, "aum": 120.0, "tr1y": 20.0, "tr3y": 12.0, "tr5y": None,
             "vol1y": 18.0, "mdd": -22.0, "vs1y": -10.0} for i, k in enumerate(KIND_ORDER[:4])]
    h = EP.sec_etf_rank(types.SimpleNamespace(_tw_etf_perf={"available": True, "base": {"tr1y": 36.0}, "kinds": kinds, "n_px": 300, "rows": rows}))
    assert h.count("vz-bar") == 3 and "vz-fold" in h and all(("00" + str(700 + i)) in h for i in range(4)) and "一句話看懂" in h

    # 財報品質分：分布、沒過的項目、M 警戒；每家公司都還在表裡
    tests = ["淨利為正", "營業現金流為正", "毛利率變高"]
    q = [{"sym": "Q" + str(i), "f": (None if i == 0 else i), "fn": 9, "tests": {t: (None if i == 0 else j < i % 3) for j, t in enumerate(tests)},
          "m": -2.5 + i * 0.2, "mflag": -2.5 + i * 0.2 > -1.78, "drivers": ["dsri", "zzz"], "end": "2026-09-30"} for i in range(10)]
    e = types.SimpleNamespace(_fc2_memo={"_day": tpe_today().isoformat(), "quality": {"rows": q, "led": [], "n_log": 0}})
    h = FH.sec_fc_quality(e)
    assert "vz-seg" in h and "最多公司沒過" in h and "超過警戒線最多" in h and all((">Q" + str(i) + "<") in h for i in range(10))
    assert "7 分以上 3 家、3 分以下 3 家" in h                                                      # the lead other pages read is unchanged

    # 借券放空集中度：前 12 檔畫圖，全部在表裡
    from wsb.data import tw_chips as C
    old = C.squeeze
    C.squeeze = lambda: {"rows": [{"name": "公司" + str(i), "code": str(2300 + i), "dtc": 30.0 - i, "value": 50.0, "pct": 10.0 if i % 2 else 3.0, "bal": 3e7, "chg": None}
                                  for i in range(20)], "date": "20261222", "fetched": "2026-12-22 18:10"}
    try:
        h = TC.sec_tw_squeeze()
    finally:
        C.squeeze = old
    assert h.count("vz-hb") >= 12 and all(str(2300 + i) in h for i in range(20)) and "v-warn" in h

    # 月營收：各層一條；沒有中位數的層不畫
    lay = [{"name": "層" + str(i), "n": 3, "yoy3_med": (None if i == 2 else 40.0 - i * 30), "acc_share": 50.0,
            "rows": [{"code": "31" + str(i) + "0", "name": "甲", "yoy": 1.0, "yoy3": 2.0, "prev3": 1.0, "accel": 1.0}], "missing": [], "now": {}} for i in range(4)]
    tr = [{"code": str(1100 + i), "name": "公司" + str(i), "yoy": 1.0, "yoy3": 2.0, "prev3": 1.0, "accel": float(i - 10)} for i in range(20)] + \
         [{"code": "1999", "name": "沒資料", "yoy": None, "yoy3": None, "prev3": None, "accel": None}]
    h = TD.sec_tw_revheat(v={"layers": lay, "trends": tr, "latest": "2026-11", "yoy_pos": 61.0, "n_yoy": 20, "breadth": 48.0, "n_months": 26, "ts": 1.8e9})
    assert h.count("vz-bar") == 3 + 12 and all(str(1100 + i) in h for i in range(20)) and "層2" in h

    # 美股放空餘額
    from wsb.data import short_interest as SI
    mk = lambda i: {"sym": "TK" + str(i), "name": "Co <b>" + str(i), "cur": 2e7, "chg": 5.0 + i, "pct": 40.0 - i, "dtc": 6.0}  # noqa: E731
    keep = (SI.load, SI.tracked_syms, SI.view)
    SI.load, SI.tracked_syms = (lambda: {}), (lambda: [])
    SI.view = lambda *a, **k: {"settle": "2026-12-15", "sq": [mk(i) for i in range(14)], "up": [mk(i) for i in range(11)], "watch": [mk(0)]}
    try:
        h = SIC.sec_short_interest()
    finally:
        SI.load, SI.tracked_syms, SI.view = keep
    assert h.count("vz-hb") >= 10 and h.count("vz-bar") == 8 and ">TK13<" in h and "Co <b>" not in h

    # 信用體檢：每個產業一條分段橫條，兩張表都收在下面
    G = ["強", "穩健", "普通", "偏弱", "危險"]
    bys = {"XLK": dict(zip(G, [5, 4, 3, 0, 0])), "XLE": dict(zip(G, [1, 1, 1, 2, 1]))}
    cnt = {g: sum(b[g] for b in bys.values()) for g in G}
    crow = [{"etf": "XLE", "sym": "XOM", "name": "Exxon", "grade": "強", "why": "x", "cov": 9.0, "lev": 1.2, "due_1y": 1, "due_cover": 2.2, "cov_shock": 6.0,
             "merton": 0.001, "bk": 0.002, "end": "2026-09-30"}]
    h = CR.sec_credit_health(types.SimpleNamespace(sector_brief={"credit": {"available": True, "counts": cnt, "by_sector": bys, "rows": crow, "shock_fall": [], "n": 19}}))
    assert h.count("vz-seg") == 3 and h.index("能源") < h.index("資訊科技") and "chsel" in h and ">XOM<" in h and "偏弱以下 3" in h

    # 股票供給
    sr = [{"sym": "S" + str(i), "zh": "公司" + str(i), "chg": (i - 10) / 100.0, "buyback": 1e9, "issue": 0.0, "net_yield": 0.01, "offers": [], "shares_end": "2026-09-30"}
          for i in range(21)]
    keep2 = (CFS._data, CFS._mcaps)
    CFS._data, CFS._mcaps = (lambda: (types.SimpleNamespace(supply=lambda c, n, m: sr), {}, {})), (lambda c, n: {})
    try:
        h = CFS.sec_share_supply(None)
    finally:
        CFS._data, CFS._mcaps = keep2
    assert h.count("vz-bar") == 16 and all((">S" + str(i) + "<") in h for i in range(21))

    # 全站預測成績單：樣本夠的才畫，樣本太少的只留在表裡
    from tools import site_track as TRK
    rw = [{"zh": "甲預測", "en": "a", "v": "win", "n": 40, "hits": 14, "base": None, "base_n": 6, "base_zh": "任何一個月", "base_en": "any", "false": 26, "read": ""},
          {"zh": "丙預測", "en": "c", "v": "tie", "n": 50, "hits": 10, "base": 17.0, "base_n": None, "base_zh": "任何時候 17%", "base_en": "any", "false": 26, "read": ""},
          {"zh": "乙預測", "en": "b", "v": "small", "n": 3, "hits": 2, "base": None, "base_n": None, "base_zh": "—", "base_en": "—", "false": None, "read": ""}]
    keep3 = TRK.rows_all
    TRK.rows_all = lambda eng: rw
    try:
        t = TRK.sec_track_record(None)
    finally:
        TRK.rows_all = keep3
    assert t.count("vz-hb\"") == 2 and "width:35.0%" in t and "left:15.0%" in t and "left:17.0%" in t and "乙預測" in t and "<table" in t   # baseline tick from either form
    for w_ in BANNED:
        assert w_ not in re.sub(r"<[^>]+>", "", h)


def test_batch5_cards_keep_their_tables():
    import types

    from tools import site_intel as SI2
    from tools import site_quant as Q
    from tools import site_tw_chips as TC

    # 董監質押：前 12 家畫圖，全部在表裡；三成以上換顏色
    keep = TC._d
    TC._d = lambda: {"pledge": [{"name": "公司" + str(i), "code": str(2300 + i), "held": 5e7, "pledged": 2e7, "pct": max(0.0, 60.0 - i * 4), "ym": "11511"} for i in range(18)]}
    try:
        h = TC.sec_tw_pledge()
    finally:
        TC._d = keep
    assert h.count('vz-hb"') == 12 and h.count("v-warn") >= 8 and all(str(2300 + i) in h for i in range(15)) and "2315" not in h.split("vz-fold")[0]

    # 營收曝險：沒有揭露的地區不當成 0 畫進「其他」以外的顏色；公司表還在
    from wsb.data import stocks as STK
    keep2 = STK.universe
    STK.universe = lambda: {"us": {"symbols": {"AAA": ("甲公司", "x"), "BBB": ("乙公司", "x"), "CCC": ("丙公司", "x")}}}
    seg = {"AAA": {"china": 0.4, "taiwan": 0.2, "us": 0.3, "cust": [("a", "Customer A", 0.21)], "form": "10-K", "period": "2026-01-25"},
           "BBB": {"china": 0.1, "taiwan": None, "us": None, "cust": [], "form": "10-K", "period": "2026-01-25"},
           "CCC": {"china": None, "taiwan": None, "us": 0.9, "cust": [], "form": "10-K", "period": "2026-01-25"},
           "ZZZ": {"china": 0.9, "taiwan": 0.0, "us": 0.0, "cust": [], "form": "10-K", "period": "2026-01-25"}}
    try:
        h = Q.sec_rev_exposure(types.SimpleNamespace(segments=seg))
    finally:
        STK.universe = keep2
    assert h.count("vz-seg") == 2 and "ZZZ" not in h and "丙公司" in h and "Customer A" in h and "其他地區或沒有單獨揭露" in h

    # 風格因子：利率單位不同，不畫進同一張圖，但留在表裡
    f = {"available": True, "keys": ["size", "semi", "rate"], "labels": {"size": ("小型股", "Size"), "semi": ("半導體", "Semis")},
         "today": {"size": 0.004, "semi": None, "rate": 0.03}, "week": {"size": -0.012, "semi": 0.048, "rate": -0.08}, "asof": "2026-12-21", "n_sym": 180}
    h = Q.sec_factor_returns(types.SimpleNamespace(factors=f))
    assert h.count("vz-bar") == 2 and "-8.0 bp" in h and "利率" in h

    # 分析師共識：每個市場一條分布；沒有評級的不算進去
    keep3 = SI2._sx
    rows = [{"code": "A" + str(i), "name": "公司" + str(i), "zh": "公司" + str(i), "theme": "", "px": 100.0, "n": 5, "rm": (None if i == 0 else 1.2 + i * 0.5)} for i in range(8)]
    SI2._sx = lambda eng: {"stocks": {"analyst": {"us": rows, "tw": [], "hk": []}}}
    try:
        h = SI2.sec_analyst(None)
    finally:
        SI2._sx = keep3
    assert h.count("vz-seg") == 1 and "7 檔" in h and "<table" in h
    for w_ in BANNED:
        assert w_ not in re.sub(r"<[^>]+>", "", h)


def test_stack_and_columns():
    # 堆疊橫條：整條長度＝合計，同一張圖的列可以互相比
    h = VZ.stack([{"label": "A", "parts": [(9, "ac", "買入"), (3, "a2", "賣掉")], "text": "6 位"},
                  {"label": "B", "parts": [(0, "ac", "買入"), (6, "a2", "賣掉")], "text": "2 位"}])
    assert 'style="width:100.0%"' in h and 'style="width:50.0%"' in h and h.count("vz-b v-ac") == 1 and h.count("vz-b v-a2") == 2
    assert "width:75.00%" in h and "買入 9、賣掉 3" in h
    # 直條：零線的位置跟著資料走；沒有資料的那一期留空，不當成 0
    c = VZ.cols([("1 月", 30.0), ("2 月", None), ("3 月", -10.0)], unit="%", fmt="+,.0f")
    assert 'class="vz-cz" style="top:75.00%"' in c and c.count('class="vz-col"') == 3 and c.count("vz-b v-") == 2 and "沒有資料" in c
    assert "top:0.00%;height:75.00%" in c and "v-neg" in c and "+30%" in c and "-10%" in c
    assert VZ.cols([("x", None)]) == ""
    assert "&lt;b&gt;" in VZ.stack([{"label": "A", "parts": [(1, "ac", "<b>")]}])


def test_batch7_cards_keep_their_tables():
    import datetime
    import types

    # 台股現金流：產業圖＋公司圖，產業表和公司表都還在
    from tools import site_tw_cashflow as CF
    rows = []
    for i in range(240):
        ni = 2e6 if i % 3 else -1e5
        ocf = -3e6 - i * 1e3 if i % 4 == 0 else 1e6
        rows.append({"code": str(1100 + i), "name": "公司" + str(i), "ind": ("半導體業", "航運業", "建材營造")[i % 3], "rev": 1e7, "ni": ni, "ocf": ocf,
                     "icf": 0, "fin": 5e5, "cash": 5e6, "ocf_ly": ocf + (2e6 if i % 3 == 0 else -1e5), "ni_ly": ni, "rev_ly": 9e6})
    k1, k2 = CF._load, CF.rows_of
    CF._load = lambda: ({"snaps": {}, "fetched": "x"}, {})
    CF.rows_of = lambda snaps, ind: {"q": "115Q3", "ly": "114Q3", "rows": rows}
    try:
        h = CF.sec_tw_cashflow()
    finally:
        CF._load, CF.rows_of = k1, k2
    assert h.count('vz-hb"') == 3 and "vz-bar" in h and h.count("vz-fold") == 1 and "<table" in h and "現金流出最多的 12 家" in h
    for w_ in BANNED:
        assert w_ not in re.sub(r"<[^>]+>", "", h), w_

    # 眾議員交易：買入、賣掉各一段；每一筆申報還在表裡
    from tools import site_daytrade as DT
    k = DT._congress
    DT._congress = lambda: {"rows": [{"filed": "2026-12-18", "name": "Rep. A", "district": "CA-11", "ticker": "NVDA", "asset": "NVIDIA", "type": "買進",
                                      "date": "2026-12-01", "amount": "$1,001 - $15,000", "owner": "配偶", "days": 17, "url": "https://x"}],
                            "top": [{"ticker": "NVDA", "buy": 9, "sell": 3, "who": 6}, {"ticker": "AAPL", "buy": 0, "sell": 4, "who": 2}], "days": 30, "n": 13, "ts": 1798000000}
    try:
        h = DT.sec_dt_congress()
    finally:
        DT._congress = k
    assert h.count("vz-stk") == 2 and "6 位議員" in h and "Rep. A" in h and "買入" in h
    for w_ in BANNED:
        assert w_ not in re.sub(r"<[^>]+>", "", h), w_

    # 港股南向：每天一根直條、成交最多的股票左右分開；兩張表都還在
    from tools import site_hkjp as HK
    from wsb.data import hkjp as H
    ser = [("2026-12-%02d" % (i + 1), (-1) ** i * 1000.0 * (i + 1)) for i in range(8)]
    k1, k2 = H.load, H.hk_view
    H.load = lambda: {}
    H.hk_view = lambda st: {"day": ser[-1][0], "net": ser[-1][1], "sse": 2100.0, "szse": -340.0, "streak": 1, "n5": 5, "s5": 1.0, "n20": 8, "s20": 2.0,
                            "first": ser[0][0], "n_hist": 8, "turn": 1.2e5, "etf": 9e3, "series": ser,
                            "top": [{"code": "00700", "name": "騰訊控股", "net": 1500.0, "turn": 9000.0}, {"code": "09988", "name": "阿里巴巴-W", "net": -800.0, "turn": 7000.0}]}
    try:
        h = HK.sec_hk_southbound()
    finally:
        H.load, H.hk_view = k1, k2
    assert h.count('class="vz-col"') == 8 and h.count("vz-bar") == 2 and h.count("<table") == 2 and "+15.0" in h and "-8.0" in h

    # 韓國出口：全月那幾期沒有晶片數字，圖上留空；每一期的表還在
    from tools import site_korea as KO
    from wsb.data import korea_exports as KE
    rs = [{"key": "2026-%02d-%s" % (12 - i // 2, "20" if i % 2 == 0 else "M"), "exp": 400.0, "yoy": 5.0 - i, "day_yoy": 4.0 - i,
           "chip": None if i % 2 else 90.0, "chip_yoy": None if i % 2 else 20.0 + i, "ctry": {"台灣": 40.0}} for i in range(8)]
    k = KE.view
    KE.view = lambda: {"rows": rs}
    try:
        h = KO.sec_korea_exports(None)
    finally:
        KE.view = k
    assert h.count("vz-cols") == 2 and h.count("沒有資料") == 4 and "<table" in h and "vz-fold" in h

    # 我們的判斷準不準：說的和實際的各一個點；三張表都還在
    from tools import site_twdesk as TD
    v = {"earn": {"n": 94, "skill": -0.05, "top_hit": 0.52, "brier": 0.61, "brier_ref": 0.58,
                  "bias": [{"k": "上修", "said": 0.28, "real": 0.47}, {"k": "下修", "said": 0.28, "real": 0.15}],
                  "buckets": [{"lo": 0.4, "hi": 0.5, "n": 31, "said": 0.46, "hit": 0.35}, {"lo": 0.5, "hi": 0.6, "n": 0, "said": 0.0, "hit": 0.0}]},
         "by_topic": {"總經預測": {"n": 14, "hit": 9, "said": 8.4, "np": 13, "brier": 2.9}, "深度研判": {"n": 5, "hit": 4, "said": 0, "np": 0, "brier": 0}},
         "binary": [{"by": "2026-12-10", "claim": "聯準會 12 月降息 1 碼", "hit": True, "p": 0.8}], "pending": 11, "updated": "2026-12-22"}
    h = TD.sec_calib(None, v)
    assert h.count("vz-d v-lg") == 6 and h.count('vz-hb"') == 2 and h.count("vz-tick") == 1 and h.count("vz-fold") == 3 and "聯準會 12 月降息 1 碼" in h

    # MSCI：集中度一條、前 10 大各一條；全部成分股還在表裡
    from tools import site_tw_msci as MS
    from wsb.data import tw_msci as M
    stk = {"2330": ("台積電", 56.3), "2317": ("鴻海", 4.1), "2454": ("聯發科", 3.9), "2308": ("台達電", 2.8), "2382": ("廣達", 1.9)}
    for i in range(20):
        stk[str(3000 + i)] = ("公司" + str(i), 1.55)
    k1, k2 = M.refresh, M.changes
    M.refresh = lambda: {"snaps": {"2026-12-19": {"stocks": stk}}, "fetched": "x"}
    M.changes = lambda snaps, around=None: {}
    try:
        h = MS.sec_tw_msci(None, datetime.date(2026, 12, 22))
    finally:
        M.refresh, M.changes = k1, k2
    assert h.count("vz-seg") == 1 and h.count('vz-hb"') == 10 and "公司19" in h and "其他 20 檔" in h

    # 股息雷達：每個市場殖利率最高的 10 檔；不到 3 檔的市場只留表
    from tools import site_intel as SI2
    def dv(n):
        return [{"code": "D" + str(i), "name": "公司" + str(i), "zh": "公司" + str(i), "theme": "", "yld": (None if i == 0 else 1.0 + i), "net": 2.1, "tax": 30, "rate": 2.4,
                 "ex": "2026-12-28", "ex_soon": False, "paid": 12, "grow": 3, "payout": 40.0 + i} for i in range(n)]
    k = SI2._sx
    SI2._sx = lambda eng: {"stocks": {"div": {"us": dv(15), "tw": dv(2), "hk": []}}}
    try:
        h = SI2.sec_dividends(None)
    finally:
        SI2._sx = k
    assert h.count('vz-hb"') == 10 and h.count("vz-fold") == 1 and h.count("<table") == 2 and "15.00%" in h

    # 13F：每位經理人前幾大持股一條一檔；選擇權（pc）不畫
    from tools import site_sections as SS
    tops = [{"name": "HOLDING %d INC" % i, "value": 9e9 / (i + 1), "w": 38 / (i + 1), "pc": ("Put" if i == 1 else None)} for i in range(6)]
    m = {"name": "波克夏", "name_en": "Berkshire", "style": "價值", "age_days": 40, "stale": False, "top": tops, "options": [], "period": "2026-09-30", "filed": "2026-11-14",
         "total": 2.6e11, "n": 41, "url": "https://x", "chg": {"new": [], "add": [], "exit": [], "cut": []}}
    h = SS.sec_gurus(types.SimpleNamespace(gurus=types.SimpleNamespace(result={"available": True, "managers": [m]})))
    assert h.count('vz-hb"') == 5 and "<table" in h and "持股的市值與占比" in h and "&lt;span" not in h

    # 訊號成績單：區間和平均畫在同一條軸上，表還在
    from tools import site_quant as Q
    from wsb.analytics.signals import PATTERNS
    ks = list(PATTERNS) + ["_all"]
    rp = {hh: {kk: {"n": 140, "n_eff": 22, "mean": 1.2, "lo": 0.3, "hi": 2.1, "verdict": "works"} for kk in ks} for hh in ("5", "20", "60")}
    rp["20"][ks[0]] = {"n": 0}
    h = Q.sec_signal_scorecard(types.SimpleNamespace(signals={"available": True, "markets": {"us": {"replay": rp, "ledger": {}}}}))
    assert h.count('class="vz-band"') == len(ks) - 1 and h.count("vz-fold") == 1 and "<table" in h and "訊號出現後 20 個交易日" in h


def test_batch7_valuation_and_prediction_markets():
    import types

    # 個股估值體檢：本益比位置一條一家、隱含成長對過去成長兩個點；沒有隱含成長的（銀行）不畫點，表都還在
    from tools import site_stockcheck as SC

    def row(i, s):
        return {"sym": s, "g_grade": "", "s_grade": "", "p_grade": "", "rev_yoy": 20.0, "fcf": 5e10, "roe": 30.0, "gm": 60.0, "end": "2026Q3", "bank": s == "JPM",
                "pe": 20 + i * 3.0, "pe_pct": 96 - i * 20, "ig": None if s == "JPM" else 8 + i * 1.5, "ig8": 7.0, "ig10": 12.0, "cagr": 30 - i * 2.2, "cagr_yrs": 5,
                "scen": None, "price": 160.0, "fcf_thin": False}
    k = SC._b
    SC._b = lambda: {"rows": [row(i, s) for i, s in enumerate(["NVDA", "MSFT", "JPM", "COST"])], "skipped": []}
    try:
        h = SC.sec_stock_check(None)
    finally:
        SC._b = k
    assert h.count('vz-hb"') == 4 and h.count("v-warn") >= 2 and h.count("vz-d v-lg") == 6 and h.count("<table") == 2 and "vz-fold" in h
    for w_ in BANNED:
        assert w_ not in re.sub(r"<[^>]+>", "", h), w_

    # 預測市場：每個選項一條，機率照 0 到 100 畫；Polymarket 的結算日與成交額還在表裡
    from tools import site_macro_intel as MI2
    from wsb.analytics import macro_intel as MI
    k1, k2 = MI.predmkt, MI2._intel
    MI.predmkt = lambda intel, today: {"kalshi": [{"label": "聯準會 1 月會議", "close": "2027-01-27", "title": "Fed decision?",
                                                     "rows": [{"sub": "維持不變", "p": 0.71}, {"sub": "降 1 碼", "p": 0.26}]}],
                                          "poly": [{"q": "US recession in 2027?", "p": 0.22, "end": "2027-03-31", "vol": 4.1e6}]}
    MI2._intel = lambda: {}
    try:
        h = MI2.sec_predmkt(types.SimpleNamespace(fedwatch_view={}))
    finally:
        MI.predmkt, MI2._intel = k1, k2
    assert h.count('vz-hb"') == 3 and "width:71.0%" in h and "width:22.0%" in h and "2027-03-31" in h and "4.1M" in h


def test_batch7_rule_grid_mpd_and_quarter():
    import json
    import types

    # 規則的歷史成績單：每格三個數字都還在，底色跟著平均報酬；樣本不足的型態整列留空
    from tools import site_quant as Q
    from wsb.analytics import rule_sim as RS
    from wsb.analytics.signals import PATTERNS

    def one(a):
        return {"avg": a, "lo": a - 1.5, "hi": a + 1.5, "win": 54.0, "days": 14.0, "seq_med": 10.0, "seq_p5": -20.0, "worst5": -9.0, "seq_mdd": -12.0, "seq_loss": 30.0}
    pats = {k: {"n": 120, "from": "2025-01-02", "to": "2026-12-19", "rules": {"base": {"avg": 1.1}, **{r: one(2.0 if i % 2 else -2.0) for i, r in enumerate(RS.RULES)}}}
            for k in list(PATTERNS) + ["_all"]}
    pats[list(PATTERNS)[0]] = {"n": 4}
    h = Q.sec_rule_sim(types.SimpleNamespace(signals={"available": True, "markets": {"us": {"rulesim": {"patterns": pats}}}}))
    live = len(PATTERNS)                                   # every pattern but the thin one, plus 全部型態
    assert h.count("vz-h v-up") == live * (len(RS.RULES) // 2) and h.count("vz-h v-dn") == live * (len(RS.RULES) - len(RS.RULES) // 2)
    assert "樣本不足" in h and "連做 20 次虧" in h and "--h:0.36" in h and "vz-heat v-wrap" in h

    # 明尼亞波利斯大跌機率：報酬範圍一條色帶加中位數，漲跌機率各一條；原表還在
    from tools import site_slow as SL
    s6 = [["2026-%02d-%02d" % (1 + i // 4, 1 + 7 * (i % 4)), 10.0 + i * 0.1, 6.0, -0.19, 0.03, 0.17, -1.2] for i in range(24)]
    k = SL._fr
    SL._fr = lambda: {"mpd": {"sp6m": s6, "sp12m": [[r[0], 16.0, 11.0, -0.27, 0.05, 0.26, -1.0] for r in s6]}}
    try:
        h = SL.sec_mpd(None)
    finally:
        SL._fr = k
    assert h.count('class="vz-band"') == 2 and h.count('class="vz-m"') == 2 and h.count('vz-hb"') == 4 and "<table" in h and "-27%" in h

    # 台股單季財報：成長／衰退的家數、增加與減少最多的公司各自一條軸；全部公司還在表裡
    from tools import site_tw_chips as TC
    from wsb.data import tw_chips as C
    tmp = Path(tempfile.mkdtemp()) / "fin.json"
    tmp.write_text(json.dumps({"snaps": {"x": 1}, "fetched": "2026-12-20"}), encoding="utf-8")
    rows = [{"name": "公司" + str(i), "code": str(2300 + i), "rev": 5e7, "rev_qoq": (None if i == 0 else 300.0 if i == 1 else (i - 12) * 3.0),
             "gm": None if i % 6 == 0 else 31.0, "gm_prev": 30.0, "om": 12.0, "eps": 2.1, "eps_prev": 1.9} for i in range(24)]
    k1, k2 = C.FIN_SEED, C.fin_view
    C.FIN_SEED, C.fin_view = tmp, (lambda snaps, codes: {"q": "115Q3", "rows": rows})
    try:
        h = TC.sec_tw_quarter()
    finally:
        C.FIN_SEED, C.fin_view = k1, k2
    assert h.count("vz-seg") == 2 and h.count("vz-bar") == 16 and "公司23" in h and h.count("vz-fold") == 1 and "+300%" in h
    two = h.split("減少最多")[1].split("vz-fold")[0]
    assert "-30%" in two and "+300%" not in two               # the falls have their own axis, not the one a +300% company stretches


def test_batch7_orb_backtest_bars():
    from tools import site_daytrade as DT

    def a(n, w, r):
        return {"n": n, "win": w, "avg_r": r, "avg_win": 0.9, "avg_loss": -1.0, "total_r": n * r}
    b = {"days": 60, "from": "2026-09-25", "to": "2026-12-19", "syms": 30,
         "sides": {"buy": {"t1": a(820, 0.49, -0.08), "t2": a(820, 0.33, 0.04), "cost_r": 0.11, "best": [], "worst": [], "exits": [],
                           "by_time": [{"k": "09:15", "n": 300, "win": 0.52, "avg_r": 0.06}, {"k": "10:00", "n": 0}, {"k": "11:00", "n": 100, "win": 0.44, "avg_r": -0.21}]},
                   "sell": {"t1": a(610, 0.47, -0.12), "t2": {"n": 0}}}}
    h = DT._bt_pane(b)
    assert h.count("vz-bar") == 5 and "-0.21R" in h and h.count("<table") == 2 and "-65.6R" in h      # 3 rules + 2 time slots with trades
    assert DT._bt_pane({}).count("vz-") == 0


def _batch8_pieces():
    """Stand-in data for the 12-23 batch (also used to look at the charts by eye)."""
    from datetime import date, timedelta
    from tools import site_twbubble as TB, site_sections as SS, site_tw_earn as TE, site_ipo as IP, site_daytrade as DT, site_econ as EC, site_threads as TH
    out = {}
    inds = [{"name": n, "light": l, "now": v, "dg": dg, "unit": u, "z": z, "pct": p, "date": "2026-12-22"} for n, l, v, dg, u, z, p in (
        ("融資餘額占市值", "🔴", 1.42, 2, "%", 2.4, 97), ("當沖占成交比重", "🟡", 41.5, 1, "%", 1.3, 88), ("加權指數本益比", "🟢", 21.3, 1, "倍", 0.4, 61),
        ("成交值周轉率", "🟢", 0.52, 2, "%", -0.6, 30), ("新開戶數", "⚪", 91500, 0, "戶", None, None), ("外資期貨淨部位", "🟡", -3.9, 1, "萬口", 3.6, 99))]
    out["bubble"] = TB.heat_bars(inds)
    rows = [{"name": "公司" + str(i), "code": str(2300 + i), "score": 88 - i * 2.4, "tech": 70.0, "intel": 55.0, "r6": 12.0, "r1d": 0.8 - i * 0.1,
             "patterns": ([{"pattern": "breakout"}] if i % 3 == 0 else []) + ([{"pattern": "pullback"}] if i % 4 == 0 else [])} for i in range(24)]
    m = {"rows": rows, "breadth": {"above200": 62.0, "above50": 41.0, "new_high": 9, "new_low": 3, "n": 234},
         "backtest": {"breakout": {"n": 180, "win": 58.0, "base_win": 52.0, "avg": 2.1}, "pullback": {"n": 420, "win": 49.0, "base_win": 52.0, "avg": 0.4},
                      "vcp": {"n": 6, "win": 80.0, "base_win": 52.0, "avg": 5.0}, "macd": {"n": 90, "win": None, "base_win": 52.0}}}
    out["score"] = SS._score_charts(m)
    out["signal"] = SS._signal_charts(m)
    one = [{"name": "法說" + str(i), "code": ("2881" if i == 3 else str(3000 + i)), "date": "2026-12-%02d" % (23 + i % 7), "kind": "法說會", "tw50": i % 5 == 0,
            "prog": {"accel": (None if i == 1 else 900.0 if i == 2 else (i - 9) * 4.0), "yoy": 12.0}} for i in range(20)]
    out["accel"] = TE._accel_chart(one)

    def st(med, pos, n):
        return {"med": med, "pos": pos, "n": n}
    su = {"big": {"day1": st(14.2, 71, 48), "x60": st(-6.5, 38, 44), "x120": st(-11.0, 33, 40), "vs_offer": st(3.1, 54, 48), "lockx": st(-2.2, 41, 30)},
          "small": {"day1": st(-1.0, 44, 120), "x60": st(-22.4, 21, 110), "x120": None, "vs_offer": st(-48.0, 15, 120)}}
    out["ipo"] = IP._hist_chart(su, {"day1": st(38.0, 86, 61), "d20": st(21.5, 74, 58), "x60": st(4.4, 55, 50), "vs_offer": st(17.0, 69, 61)})
    hits = [{"sym": "%d.TW" % (2330 + i), "name": "標的" + str(i), "side": "buy" if i % 3 else "sell", "edge_pct": (None if i == 5 else 0.3 + i * 0.25),
             "rvol": (None if i == 2 else 1.5 + i), "time": "09:%02d" % (15 + i), "rule_ok": i % 4 == 0} for i in range(15)]
    out["scan"] = DT._scan_chart(hits)
    t0 = date(2026, 12, 23)
    by = {}
    for i, (z, imp) in enumerate((("PCE 物價", 3), ("GDP 修正值", 2), ("耐久財訂單", 2), ("消費者信心", 1), ("非農就業", 3), ("失業率", 3), ("ISM 製造業", 2), ("CPI", 3))):
        by.setdefault((t0 + timedelta(days=(0, 0, 1, 2, 9, 9, 12, 20)[i])).isoformat(), []).append({"zh": z, "imp": imp})
    by["2026-12-01"] = [{"zh": "過去的事", "imp": 3}]
    out["econ"] = EC._busy_chart(by, t0.isoformat())
    th = [{"id": "t%d" % i, "zh": "主線" + str(i), "state": s, "n48": n, "base": b} for i, (s, n, b) in enumerate(
        (("升溫", 27, 4.8), ("官方新文件", 3, 2.5), ("有消息", 6, 5.0), ("安靜", 0, 1.2), ("安靜", 1, 3.0), ("升溫", 9, 2.0)))]
    out["threads"] = TH._heat_chart(th)
    return out


def test_batch8_charts():
    from tools import site_sections as SS, site_tw_earn as TE, site_ipo as IP, site_daytrade as DT, site_econ as EC, site_threads as TH
    o = _batch8_pieces()
    for k, h in o.items():
        assert h and "vz-" in h, k
        for w in _widths(h):
            assert 0 <= w <= 100, (k, w)
    b = o["bubble"]                                     # every indicator keeps its value and date; no reading yet = grey, +2 = red
    assert b.count('class="vz-r"') == 6 and "1.42%" in b and "91,500 戶" in b and "歷史累積中" in b and b.count("2026-12-22") >= 6 and "v-dn" in b and "v-warn" in b
    s = o["score"]
    assert s.count("vz-bar") == 0 and s.count("vz-hb") == 10 and "公司0" in s and "公司10" not in s and "全部 24 檔" in s and "62%" in s and "9／3 檔" in s
    assert SS._score_charts({"rows": []}) == ""
    g = o["signal"]                                     # 2 patterns today; backtest bars only for n >= 10 with a hit rate (2 of 4)
    assert "帶量突破" in g and "<b>8</b> 檔" in g and "<b>6</b> 檔" in g and "<b>+6.0</b> 百分點" in g and "<b>-3.0</b> 百分點" in g and "收斂後突破" not in g
    a = o["accel"]                                      # 20 rows: one has no number, one is a 900-point outlier, one is a bank → 17, shown 7 + 7
    assert "共 17 家" in a and a.count("百分點<span") == 14 and "2881" not in a and "+900" not in a and "法說0" in a and "法說19" in a
    assert TE._accel_chart([]) == ""
    i = o["ipo"]
    assert i.count("<h4>") == 3 and "<b>+14%</b>" in i and "贏過標普 38%" in i and "<b>-48%</b>" in i and "120 個交易日後" in i.split("募資不到")[0] and "120 個交易日後" not in i.split("募資不到")[1] and "<b>+38%</b>" in i
    assert IP._hist_chart({}, {}) == ""
    c = o["scan"]                                       # at most 12 names, the one without a number is skipped; falls go left
    assert "量能最大的 11 檔" in c and "標的5<" not in c and "<b>-0.30%</b>" in c and "<b>+0.55%</b>" in c and "量能 —" in c and "標的12" not in c
    assert DT._scan_chart([]) == "" and DT._scan_chart([{"sym": "X", "side": "buy", "edge_pct": 1.0}]) == ""
    e = o["econ"]                                       # one column per day from today; ★ events are left out; past days never show
    assert e.count("vz-col") >= 21 and "PCE 物價、GDP 修正值" in e and "消費者信心" not in e and "過去的事" not in e and e.count('class="chip"') == 3
    assert EC._busy_chart({}, "2026-12-23") == "" and EC._busy_chart({"2026-12-24": [{"zh": "小數據", "imp": 1}]}, "2026-12-23") == ""
    t = o["threads"]                                    # threads with headlines are shown, the silent one is folded, nothing is dropped
    assert t.count("vz-fold") == 1 and "其餘 1 條主線（這 48 小時沒有新聞）" in t and "27 則" in t and "主線3" in t and t.index("主線0") < t.index("主線5") < t.index("主線1")
    assert TH._heat_chart([]) == ""


def test_text_diet_script_is_on_the_page():
    """12-23: long text starts short and opens on a tap.  The script must never remove anything, and 完整 must undo it all."""
    from tools import viz as VZ
    assert "dz-off" in VZ.CSS and "dietBtn" in VZ.JS and "wss_diet" in VZ.JS
    for cls in ("dz-c", "dz-h", "dz-t", "dz-s"):
        assert "." + cls in VZ.CSS and ".dz-off ." + cls in VZ.CSS, cls            # every hiding rule has its 完整 counterpart
    assert ".remove()" in VZ.JS and "innerHTML" not in VZ.JS.split("/* text diet:")[1]      # only its own buttons are removed, content is never rewritten
    src = (Path(__file__).resolve().parents[1] / "tools" / "build_site.py").read_text(encoding="utf-8")
    assert 'id="dietBtn"' in src


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
