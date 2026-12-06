"""台股現金流體檢（12-06）：觀測站現金流量表彙總解析、賺錢但現金流出的計數、產業表、卡片。Run: python -m tests.test_tw_cashflow"""
import json
import tempfile
from pathlib import Path

from tools import site_tw_cashflow as F
from wsb.data import tw_chips as C

BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區")

PAGE = ("<table class='hasBorder'><tr><th>公司代號</th><th>公司名稱</th><th>營業活動之淨現金流入（流出）</th>"
        "<th>投資活動之淨現金流入（流出）</th><th>籌資活動之淨現金流入（流出）</th><th>期末現金及約當現金餘額</th></tr>"
        "<tr class='even'><td>2317</td><td>鴻海</td><td>-125,723,025</td><td>-80,104,047</td><td>43,538,884</td><td>888,099,656</td></tr>"
        "<tr class='odd'><td>2330</td><td>台積電</td><td>2,402,116,725</td><td>-1,116,449,910</td><td>-464,874,066</td><td>3,621,893,991</td></tr>"
        "<tr class='odd'><td>合計</td><td></td><td>1</td><td>1</td><td>1</td><td>1</td></tr></table>")


def test_parse_cf():
    got = C.parse_t163_cf(PAGE)
    assert set(got) == {"2317", "2330"}
    assert got["2317"]["ocf"] == -125723025 and got["2330"]["cash_end"] == 3621893991


def _snaps(n=300):
    cur, ly = {}, {}
    for i in range(n):
        code = str(3000 + i)
        neg = i < 60                                            # 60 companies: profitable but cash out this year
        cur[code] = {"name": f"公司{i}", "rev": 1e6, "ni": 5e4, "ocf": -2e5 if neg else 6e4, "fcf_fin": 2e5 if neg else 0, "cash_end": 1e5}
        ly[code] = {"name": f"公司{i}", "rev": 9e5, "ni": 4e4, "ocf": 5e4 if i >= 20 else -1e4}
    cur["2330"] = {"name": "台積電", "rev": 1e9, "ni": 5e8, "ocf": 6e8}
    ly["2330"] = {"name": "台積電", "rev": 8e8, "ni": 4e8, "ocf": 5e8}
    cur["2881"] = {"name": "富邦金", "rev": 1e8, "ni": 1e7, "ocf": -5e7}     # finance: left out
    return {"115Q3": cur, "114Q3": ly, "115Q2": {"9999": {"rev": 1}}}


def _ind():
    return {**{str(3000 + i): ("電腦及週邊" if i < 100 else "食品") for i in range(300)}, "2330": "半導體", "2881": "金融保險"}


def test_rows_market_industry():
    v = F.rows_of(_snaps(), _ind())
    assert v["q"] == "115Q3" and v["ly"] == "114Q3" and len(v["rows"]) == 301
    m = F.market(v["rows"])
    assert m["gap"] == 60 and m["gap_ly"] == 20                # last year 20 profitable companies had small cash outflows
    it = F.industry_table(v["rows"])
    assert it[0]["ind"] == "電腦及週邊" and it[0]["gap"] == 60 and it[0]["chg"] < 0, it[0]
    ld = F.lead(m, F.market(v["rows"], skip=("2330",)), it, v["q"])
    assert "2026 年前 3 季" in ld and "60 家" in ld and "電腦及週邊" in ld, ld


def test_card_offline():
    real = C.FIN_SEED
    try:
        C.FIN_SEED = Path(tempfile.mkdtemp()) / "s.json"
        C.FIN_SEED.write_text(json.dumps({"fetched": "2026-12-06 10:51", "snaps": _snaps()}), encoding="utf-8")
        real_load = F._load
        F._load = lambda: (json.loads(C.FIN_SEED.read_text(encoding="utf-8")), _ind())
        h = F.sec_tw_cashflow()
        assert "台股現金流體檢" in h and "一句話看懂" in h and "賺錢但現金流出" in h and "2026-12-06 10:51" in h
        assert not any(b in h for b in BANNED)
        F._load = lambda: ({"snaps": {}}, {})
        assert F.sec_tw_cashflow() == ""
    finally:
        C.FIN_SEED, F._load = real, real_load


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("tw cashflow tests passed")
