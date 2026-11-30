"""台股頁外資台指期燈號（2026-11-29）：不用寫死的 4 萬／2 萬／1 萬口，改和 2018 年以來的每日歷史比（百分位）。"""
from __future__ import annotations

import pathlib
import re
import sys
import types

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools import build_site as B  # noqa: E402
from wsb.data import tw_futures as TF  # noqa: E402


def _badge(oi):
    e = types.SimpleNamespace(taiwan=types.SimpleNamespace(futures={"oi_foreign": oi, "oi_foreign_chg": 0, "inst_date": "20261127", "pcr": []},
                                                           margin={}, flows=[], summary_lines=lambda: []))
    h = B.sec_taiwan(e)
    i = h.find("外資台指期未平倉")
    return re.sub(r"<[^>]+>|\s+", " ", h[i:i + 300])


def main():
    real = TF.load
    try:
        import pandas as pd
        days = pd.bdate_range("2018-01-02", periods=300).strftime("%Y-%m-%d")
        TF.load = lambda: {"net": {d: float(-(i + 1) * 100) for i, d in enumerate(days)}}       # −100 … −30,000
        assert "🔴 極端空單" in _badge(-40000) and "第 0 百分位" in _badge(-40000)
        assert "🟢 常態" in _badge(-12000) and "2018 年以來第 60 百分位" in _badge(-12000)
        TF.load = lambda: {"net": {"2026-11-26": -1.0}}
        assert "⚪ 歷史資料不足" in _badge(-50000)
    finally:
        TF.load = real
    # 籌碼頁 11-29: the foreign record short is mostly offset by 投信's net long (real 11-27 numbers)
    from tools import site_tw_chips as C
    inst = {"自營商": {"net_oi": -3566.0}, "投信": {"net_oi": 104355.0}, "外資及陸資": {"net_oi": -107503.0}}
    ol = C.offset_line(inst)
    assert "投信同時淨多單 104,355 口" in ol and "合計只有 -6,714 口" in ol and "可能" in ol, ol
    assert C.offset_line({**inst, "投信": {"net_oi": 20000.0}}) == ""                       # small offset: say nothing
    assert C.offset_line({**inst, "外資及陸資": {"net_oi": 5000.0}}) == ""
    # 台股頁 badge 11-30: same clause, only for the same day and the same number as the badge
    dated = {k: {**v, "date": "20261127"} for k, v in inst.items()}
    assert C.offset_short(dated, -107503.0, "20261127") == "；但投信淨多 104,355 口，三大法人合計 -6,714 口"
    assert C.offset_short(dated, -107503.0, "2026-11-26") == "" and C.offset_short(dated, -90000.0, "20261127") == ""
    print("test_tw_oi_badge ok")


if __name__ == "__main__":
    main()
