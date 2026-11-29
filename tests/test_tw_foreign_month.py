"""外資每月買賣超（11-29）：BFI82U 月報解析、種子＋快取合併、進場環境卡的外資歷史段。Run: python -m tests.test_tw_foreign_month"""
import json
import tempfile
from pathlib import Path


def main():
    from wsb.data import tw_foreign_month as F
    js = {"stat": "OK", "data": [["自營商(自行買賣)", "1", "2", "-1,000,000,000"], ["投信", "1", "2", "500,000,000"],
                                  ["外資及陸資(不含外資自營商)", "1", "2", "-25,000,000,000"], ["外資自營商", "1", "2", "100,000,000"],
                                  ["合計", "1", "2", "-25,400,000,000"]]}
    assert F.parse(js) == -249.0
    assert F.parse({"stat": "OK", "data": [["外資", "1", "2", "3,000,000,000"]]}) == 30.0        # early years: one 外資 row
    assert F.parse({"stat": "很抱歉，沒有符合條件的資料!"}) is None and F.parse({"stat": "OK", "data": [["投信", "1", "2", "5"]]}) is None
    d = Path(tempfile.mkdtemp())
    keep = (F.SEED, F.FILE)
    F.SEED, F.FILE = d / "seed.json", d / "cache.json"
    try:
        F.SEED.write_text(json.dumps({"m": {"2026-09": -100.0, "2026-10": -50.0}}), encoding="utf-8")
        F.FILE.write_text(json.dumps({"m": {"2026-10": -60.0, "2026-11": 10.0}, "ts": 1}), encoding="utf-8")
        assert F.load() == {"2026-09": -100.0, "2026-10": -60.0, "2026-11": 10.0}          # the build's newer value wins
    finally:
        F.SEED, F.FILE = keep
    from tools import site_twregime as R
    fs = {"h": 12, "since": "2004-06", "until": "2025-10", "all": {"n": 250, "med": 8.0, "up": 68},
          "buy": {"n": 140, "med": 8.5, "up": 72}, "sell": {"n": 110, "med": 8.0, "up": 63},
          "up_buy": {"n": 120, "med": 9.2, "up": 73}, "up_sell": {"n": 50, "med": -0.7, "up": 49},
          "dn_buy": {"n": 20, "med": 11.0, "up": 80}, "dn_sell": {"n": 60, "med": 12.0, "up": 72}}
    t = R.foreign_text(fs, {"months": ["2026-09", "2026-10", "2026-11"], "sum": -2500.0}, False)
    assert "合計賣超 2,500 億元" in t and "不放進上面的回測條件" in t and "外資卻連三個月賣超" in t
    assert "指數在長期均線之下、外資賣超" in t and "不是訊號" in t
    assert R.foreign_text(None, None, None) == ""
    S = {"taiex": {f"{y}-{m:02d}": 100 + y - 2000 + m / 12 for y in range(2003, 2011) for m in range(1, 13)}}
    fm = {k: (1.0 if int(k[5:]) % 2 else -2.0) for k in S["taiex"]}
    out = R.foreign_split(S, fm)
    assert out and out["all"]["n"] == out["buy"]["n"] + out["sell"]["n"] and out["h"] == 12
    print("ok tw foreign month")


if __name__ == "__main__":
    main()
