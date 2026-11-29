"""月營收廣度（2026-11-29）：全市場與 AI 供應鏈年增為正的比例、中位數、3 個月平均，和指數跌幅一起判斷假設第⑤條。"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from wsb.data import tw_desk as D  # noqa: E402
from tools import site_twbubble as S  # noqa: E402


def main():
    yms = [f"2026-{m:02d}" for m in range(1, 11)]
    months = {}
    for i, ym in enumerate(yms):
        rows = {f"9{k:03d}": [100.0, 90.0 if k < 60 + i else 110.0, 11.1 if k < 60 + i else -9.1, "x"] for k in range(150)}
        rows["9998"] = [5.0, 0.0, None, "new"]                              # no base year: left out
        months[ym] = rows
    b = D.rev_breadth(months)
    assert [r["n"] for r in b] == [150] * 10 and b[0]["pos"] == 40.0 and b[-1]["pos"] == 46.0, b[:2]
    assert "pos3" not in b[1] and b[2]["pos3"] == round((40 + 40.7 + 41.3) / 3, 1), b[2]
    assert D.rev_breadth(months, {"9001"})[-1:] == []                       # fewer than 10 companies: nothing
    bv = {"all": [{"ym": "2026-07", "n": 1858, "pos": 73.4, "med": 15.9}, {"ym": "2026-08", "n": 1860, "pos": 71.9, "med": 14.9},
                  {"ym": "2026-09", "n": 1858, "pos": 71.0, "med": 13.7}, {"ym": "2026-10", "n": 1980, "pos": 70.3, "med": 14.4}],
          "ai": [{"ym": y, "n": 47, "pos": 98.0, "med": m, "med3": m} for y, m in (("07", 50), ("08", 53), ("09", 58), ("10", 62))],
          "tsmc": [("2026-05", 30.1), ("2026-06", 67.9), ("2026-07", 44.7), ("2026-08", 53.3), ("2026-09", 54.6), ("2026-10", 59.7)]}
    h = S.breadth_line(bv, -21.1)
    assert "⑤目前不成立" in h and "跌了 21%" in h and "1,980 家有 70% 正成長" in h and "近 3 個月平均 +55.9%，前 3 個月 +47.6%" in h, h
    slow = {**bv, "tsmc": [("a", 60.0), ("b", 60.0), ("c", 60.0), ("d", 40.0), ("e", 40.0), ("f", 40.0)]}
    assert "⑤成立" in S.breadth_line(slow, -3.0)
    assert "一起轉弱" in S.breadth_line(slow, -15.0)
    assert S.breadth_line({"all": bv["all"][:2]}, -5) == ""
    print("test_rev_breadth ok")


if __name__ == "__main__":
    main()
