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


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
