"""上櫃熱度（12-04）。Run: python -m tests.test_tw_bubble_otc"""
import tempfile
from datetime import date, timedelta
from pathlib import Path

from wsb.data import tw_bubble_otc as O


def test_parsers_on_real_layouts():
    fm = {"stat": "ok", "tables": [{"fields": ["日期", "成交張數", "金額（仟元）", "筆數", "櫃買指數", "漲/跌"],
                                    "data": [["115/11/02", "687,422", "154,820,241", "685,524", 369.24, -1.02]]}]}
    assert O.parse_fm(fm) == [["2026-11-02", 1548.2, 369.24]]
    dt = {"stat": "ok", "tables": [{"fields": ["當日沖銷交易總成交股數", "當日沖銷交易總成交股數占市場比重", "當日沖銷交易總買進成交金額",
                                               "當日沖銷交易總買進成交金額占市場比重"], "data": [["464,966,000", "28.40%", "100,744,008,160", "53.20%"]]}]}
    assert O.parse_dt(dt) == 53.2
    mg = {"stat": "ok", "tables": [{"fields": ["代號", "名稱", "前資餘額(張)", "資買", "資賣", "現償", "資餘額"], "data": [],
                                    "summary": [["", "合計(張)", "1,878,769", "65,794", "48,854", "1,676", "1,894,033"],
                                                ["", "融資金(仟元)", "131,245,793", "8,382,483", "5,667,281", "107,009", "133,853,986"]]}]}
    assert O.parse_mg(mg) == 1338.5
    val = {"stat": "ok", "tables": [{"fields": ["股票代號", "公司名稱", "本益比", "每股股利", "股利年度", "殖利率(%)", "股價淨值比"],
                                     "data": [[str(1000 + i), "x", str(10 + i % 40), "1", 114, "2", "1.5"] for i in range(300)]
                                     + [["00679B", "債", "", "", "", "", ""]]}]}
    v = O.parse_val(val)
    assert v["n"] == 300 and v["pb_med"] == 1.5 and 0 < v["pe30"] < 50
    assert O.parse_fm({"stat": "參數輸入錯誤"}) == [] and O.parse_dt({}) is None and O.parse_mg({"stat": "ok", "tables": []}) is None


def test_refresh_view_and_card():
    real = (O.FILE, O.SEED)
    try:
        tmp = Path(tempfile.mkdtemp())
        O.FILE, O.SEED = tmp / "c.json", tmp / "seed.json"
        start = date(2023, 11, 1)
        days = [start + timedelta(days=i) for i in range(1200) if (start + timedelta(days=i)).weekday() < 5]
        fm = {}
        for i, d in enumerate(days):
            fm.setdefault(d.strftime("%Y-%m"), []).append([d.isoformat(), 1000.0 + i, 200.0 + i * 0.1])
        dt = {d.isoformat(): 40.0 + (i % 7) for i, d in enumerate(days[::5])}
        dt[days[-1].isoformat()] = 60.0                                           # far above its own history → 🔴
        O.FILE.write_text(__import__("json").dumps({"fm": fm, "dt": dt, "mg": {}, "val": {}}), encoding="utf-8")
        v = O.view()
        keys = {x["key"]: x for x in v["inds"]}
        assert {"otc_ext", "otc_turn", "otc_dt"} <= set(keys) and keys["otc_dt"]["light"] == "🔴"
        from tools import site_twbubble as S
        line, det = S.otc_section(v)
        assert "上櫃（中小型股）" in line and "最先被迫賣出" in line and "櫃買中心" in det
        assert S.otc_section({}) == ("", "")
        assert O.write_seed() >= 400 and O.SEED.exists()
        calls = []
        O.refresh(budget=2, pause=0, get=lambda u: calls.append(u) or {"stat": "ok", "tables": [{"fields": [], "data": []}]})
        assert len(calls) == 2 and all(u.startswith("https://www.tpex.org.tw/www/zh-tw/") for u in calls)
    finally:
        O.FILE, O.SEED = real


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
