"""三大法人台指選擇權買賣權分計（2026-11-30）：CSV 解析、結束日沒資料時往前退、摘要與籌碼頁那段話（規模換算，不誇大）。"""
from __future__ import annotations

import pathlib
import sys
import tempfile
from datetime import date

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from wsb.data import tw_opt_inst as O  # noqa: E402

HEAD = "日期,商品名稱,買賣權別,身份別,a,b,c,d,e,f,買方未平倉口數,g,賣方未平倉口數,h,i,j\n"


def row(day, cp, who, l, s):
    return f"{day},臺指選擇權,{cp},{who},0,0,0,0,0,0,{l},0,{s},0,0,0\n"


def main():
    t = HEAD + row("2026/11/27", "CALL", "投信", 13, 28198) + row("2026/11/27", "CALL", "外資及陸資", 32668, 19652) + row("2026/11/27", "PUT", "外資及陸資", 13210, 9549)
    p = O.parse(t)
    assert p["2026-11-27"]["trust"]["call"] == {"l": 13.0, "s": 28198.0} and p["2026-11-27"]["foreign"]["put"]["l"] == 13210.0, p
    # an end date with no data yet returns an error page: step back a day
    calls = []

    def post(a, b):
        calls.append(b)
        return "<html>" if b >= date(2026, 11, 28) else t
    real = O.FILE, O.SEED
    tmp = pathlib.Path(tempfile.mkdtemp())
    O.FILE, O.SEED = tmp / "x.json", tmp / "s.json"
    try:
        O.FIRST = date(2026, 11, 1)
        d = O.refresh(force=True, today=date(2026, 11, 30), post=post, pause=0)
        assert calls == [date(2026, 11, 30), date(2026, 11, 29), date(2026, 11, 28), date(2026, 11, 27)] and "2026-11-27" in d["days"], calls
    finally:
        O.FILE, O.SEED = real
        O.FIRST = date(2025, 1, 1)
    days = {}
    for i in range(1, 25):
        k = f"2026-10-{i:02d}"
        days[k] = {"trust": {"call": {"l": 0, "s": 290.0 if i == 1 else 17681.0}}, "foreign": {"call": {"l": 1000.0, "s": 815.0}, "put": {"l": 0, "s": 0}}}
    days["2026-11-27"] = p["2026-11-27"]
    v = O.view({"days": days}, back=21)
    assert v["trust_cs"] == 28198 and v["trust_cs0"] == 17681 and v["for_cn"] == 13016 and v["trust_cs_first"] == 290, v
    t2 = O.line(v, 85100, -107503)
    assert "台指買權賣方未平倉有 28,198 口" in t2 and "賣出" not in t2
    assert "約占全市場買權未平倉的 33%" in t2 and "約 3,254 口台指期" in t2 and "3%" in t2 and "推論" not in t2, t2
    assert "不是市場一面倒看漲" in t2
    assert "一面倒" not in O.line(v, 200000, None) and "台指期（每口" not in O.line(v, 200000, None)
    print("test_tw_opt_inst ok")


if __name__ == "__main__":
    main()
