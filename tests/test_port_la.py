"""洛杉磯港每月貨櫃量（2026-11-30）：年度表解析、新聞稿原因、摘要與航道卡那一行。"""
from __future__ import annotations

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from wsb.data import port_la as P  # noqa: E402

YEAR = ("<table><tr><th></th><th>Loaded Imports</th><th>Empty Imports</th><th>Total Imports</th><th>Loaded Exports</th>"
        "<th>Empty Exports</th><th>Total Exports</th><th>Total TEUs</th><th>Prior Year Change</th></tr>"
        "<tr><td>September</td><td>545,695.60</td><td>1</td><td>1</td><td>125,750.75</td><td>1</td><td>1</td><td>1,042,652.30</td><td>18%</td></tr>"
        "<tr><td>October</td><td>538,619.65</td><td>366.00</td><td>1</td><td>114,980.75</td><td>1</td><td>1</td><td>1,026,871.65</td><td>21.03%</td></tr>"
        "<tr><td>November</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr>"
        "<tr><td>Total Calendar Year 2026</td><td>4,760,059.75</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>9,108,497.20</td><td>5%</td></tr></table>")
REL = ("<p>Nov. 12, 2026 – The Port of Los Angeles handled 1,026,872 Twenty-Foot Equivalent Units (TEUs) in October, setting a record."
       " Seroka attributed the historic cargo activity to continued consumer spending, retailers replenishing inventories, changes in"
       " trade policy and ongoing challenges along other global shipping routes. More text.</p>")


def main():
    y = P.parse_year(YEAR, 2026)
    assert y == {"2026-09": {"li": 545695.6, "le": 125750.75, "tot": 1042652.3},
                 "2026-10": {"li": 538619.65, "le": 114980.75, "tot": 1026871.65}}, y
    r = P.parse_release(REL)
    assert r["date"] == "2026-11-12" and r["month"] == "October" and r["why"].startswith("continued consumer spending"), r
    assert P.parse_release(REL.replace("Nov. 12", "Sept. 9"))["date"] == "2026-09-09"
    lst = P.parse_news_list('<a href="/references/2026-news-releases/news_100926_sept_cargo">x</a>'
                            '<a href="/references/2026-news-releases/news_111226_oct_cargo">y</a>')
    assert lst[0].endswith("news_111226_oct_cargo"), lst
    m = {f"{yr}-10": {"li": v, "le": 100.0, "tot": 2 * v} for yr, v in ((2019, 392768.6), (2020, 506613.2), (2025, 429279.75))}
    m.update({"2026-10": {"li": 538619.65, "le": 92.9, "tot": 1.0}})
    v = P.view({"m": m, "rel": {**r, "url": "u"}})
    assert v["rank"] == 1 and abs(v["li_yoy"] - 25.47) < 0.01 and v["s3_yoy"] is None and v["why"], v
    from tools import site_chokepoints as C
    t = re.sub(r"<[^>]+>", "", C.port_line(v))
    assert "53.9 萬 TEU" in t and "+25.5%" in t and "2019 年以來 10 月最多" in t and "零售商補庫存" in t and "要看下個月" in t, t
    assert "「strong demand for autos」" in C.why_zh("strong demand for autos and continued consumer spending")
    v2 = P.view({"m": m, "rel": {**r, "month": "September"}})                  # a release about another month: no reason shown
    assert v2["why"] == ""
    from datetime import date
    assert P.due_month(date(2026, 12, 31)) == "2026-11" and P.due_month(date(2026, 12, 20)) == "2026-10" and P.due_month(date(2027, 1, 4)) == "2026-11"
    assert "11 月的數字" in C.port_line(v, date(2026, 12, 31)) and "還沒讀到" not in C.port_line(v, date(2026, 12, 20))
    print("test_port_la ok")


if __name__ == "__main__":
    main()
