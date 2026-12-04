"""三大法人每日買賣超（12-04，反彈體檢用）。Run: python -m tests.test_tw_inst_day"""
import tempfile
from pathlib import Path

from wsb.data import tw_inst_day as T


def _j(f="34,376,843,475", stat="OK"):
    return {"stat": stat, "fields": ["單位名稱", "買進金額", "賣出金額", "買賣差額"], "data": [
        ["自營商(自行買賣)", "1", "1", "4,222,435,592"], ["自營商(避險)", "1", "1", "3,007,713,200"], ["投信", "1", "1", "9,232,284,681"],
        ["外資及陸資(不含外資自營商)", "1", "1", f], ["外資自營商", "0", "0", "100,000,000"], ["合計", "1", "1", "0"]]}


def test_parse():
    v = T.parse(_j())
    assert v == {"f": 344.77, "t": 92.32, "d": 72.3}
    assert T.parse(_j(f="-1,000,000,000"))["f"] == -9.0
    assert T.parse({"stat": "很抱歉，沒有符合條件的資料!"}) is None and T.parse({}) is None


def test_refresh_only_wanted_days():
    real = (T.FILE, T.SEED)
    try:
        tmp = Path(tempfile.mkdtemp())
        T.FILE, T.SEED = tmp / "c.json", tmp / "s.json"
        calls = []

        def get(day):
            calls.append(day)
            return _j() if day != "2026-12-05" else {"stat": "很抱歉，沒有符合條件的資料!"}
        d = T.refresh(["2026-12-03", "2026-12-04", "2026-12-05"], pause=0, get=get)
        assert calls == ["2026-12-05", "2026-12-04", "2026-12-03"] and set(d["days"]) == {"2026-12-03", "2026-12-04"}
        calls.clear()
        T.refresh(["2026-12-03", "2026-12-05"], pause=0, get=get)
        assert calls == []                                             # have it, or tried and empty
        assert T.write_seed() == 2 and not T.SEED.exists()             # a stub never overwrites the relay seed
    finally:
        T.FILE, T.SEED = real


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
