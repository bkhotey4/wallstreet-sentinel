"""台積電占上市總市值、外資持股市值比（12-04）。Run: python -m tests.test_tw_mktcap"""
import tempfile
from datetime import date
from pathlib import Path

from wsb.data import tw_mktcap as M


def _tables(px2330="1,000.00"):
    q = {"stat": "OK", "fields": ["證券代號", "證券名稱", "國際證券編碼", "發行股數", "外資及陸資尚可投資股數", "全體外資及陸資持有股數"],
         "data": [["2330", "台積電", "x", "100", "0", "70"], ["0050", "元大台灣50", "x", "999", "0", "999"],      # ETF: skipped
                  ["2303", "聯電", "x", "200", "0", "40"], ["2881A", "富邦特", "x", "50", "0", "0"]]                    # preferred: skipped
         + [[str(3000 + i), "小股", "x", "10", "0", "1"] for i in range(600)]}
    mi = {"tables": [{"title": "價格指數"}, {"title": "115年12月03日 每日收盤行情(全部)", "fields": ["證券代號", "證券名稱", "成交股數", "成交筆數",
          "成交金額", "開盤價", "最高價", "最低價", "收盤價"],
          "data": [["2330", "", "", "", "", "", "", "", px2330], ["2303", "", "", "", "", "", "", "", "50.00"]]
          + [[str(3000 + i), "", "", "", "", "", "", "", "10.00"] for i in range(600)]}]}
    return q, mi


def test_compute():
    v = M.compute(*_tables())
    cap = 100 * 1000 + 200 * 50 + 600 * 10 * 10                 # 100,000 + 10,000 + 60,000
    assert v["n"] == 602 and abs(v["tsmc_pct"] - 100000 / cap * 100) < 0.01
    assert abs(v["foreign_pct"] - (70 * 1000 + 40 * 50 + 600 * 10) / cap * 100) < 0.01
    assert M.compute({"data": []}, _tables()[1]) is None
    q, mi = _tables("--")                                        # no TSMC close → None rather than a wrong share
    assert M.compute(q, mi) is None


def test_todo_and_view():
    have = {"2026-10-30": {"tsmc_pct": 40, "foreign_pct": 46}}
    t = M.todo(have, {}, date(2026, 12, 3), start=date(2026, 9, 1))
    assert t[0] == date(2026, 12, 3) and date(2026, 11, 30) in t and date(2026, 9, 30) in t and not any(x.month == 10 for x in t)
    t2 = M.todo(have, {"2026-11-30": 1.0}, date(2026, 12, 3), start=date(2026, 11, 1))
    assert date(2026, 11, 27) in t2                               # 11-30 tried and empty → the weekday before
    days = {f"{y}-{m:02d}-28": {"tsmc_pct": 20 + i * 0.5, "foreign_pct": 45.0, "cap_bn": 1, "n": 900}
            for i, (y, m) in enumerate((y, m) for y in range(2020, 2027) for m in range(1, 13)) if (y, m) <= (2026, 11)}
    v = M.view({"days": days})
    assert v["date"] == "2026-11-28" and v["tsmc_p"] == 100 and v["tsmc_1y"] == days["2025-11-28"]["tsmc_pct"]
    assert v["since"] == "2020" and len(v["tsmc"]) == len(days)


def test_refresh_fake_get_and_card():
    real = M.FILE
    try:
        M.FILE = Path(tempfile.mkdtemp()) / "c.json"
        d = M.refresh(force=True, max_n=3, pause=0, today=date(2026, 12, 3), get=lambda day: M.compute(*_tables()))
        assert len([k for k in d["days"] if k >= "2026-10"]) >= 1
        from tools import site_twbubble as S
        line, det = S.concentration(M.view(d))
        assert "台積電占上市總市值" in line and "集中度與外資持股" in det
        assert S.concentration({}) == ("", "")
    finally:
        M.FILE = real


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
