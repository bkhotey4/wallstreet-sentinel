"""台指選擇權 Put/Call 未平倉比歷史（2026-11-30）：期交所頁面解析、補資料的查詢區間、百分位，以及台股頁燈號不再用寫死的 80／100／120%。"""
from __future__ import annotations

import pathlib
import re
import sys
import types
from datetime import date

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from wsb.data import tw_pcr as P  # noqa: E402

PAGE = ("<table><tr><th>日期</th><th>賣權成交量</th><th>買權成交量</th><th>比率%</th><th>賣權未平倉</th><th>買權未平倉</th><th>比率%</th></tr>"
        "<tr><td>2026/11/27</td><td>237,611</td><td>289,506</td><td>82.07</td><td>39,714</td><td>85,100</td><td>46.67</td></tr>"
        "<tr><td>2026/3/6</td><td>1</td><td>1</td><td>50.00</td><td>1</td><td>1</td><td>120.50</td></tr>"
        "<tr><td>2026/11/26</td><td>151,782</td><td>176,676</td><td>85.91</td><td>73,367</td><td>139,680</td><td>52.53</td></tr></table>")


def main():
    assert P.parse(PAGE) == {"2026-11-27": {"oi": 46.67, "vol": 82.07, "p": 39714.0, "c": 85100.0},
                             "2026-11-26": {"oi": 52.53, "vol": 85.91, "p": 73367.0, "c": 139680.0},
                             "2026-03-06": {"oi": 120.5, "vol": 50.0, "p": 1.0, "c": 1.0}}   # 2026/3/6: no zero padding on the page
    w = P.windows({}, date(2018, 3, 10))
    assert w[0] == (date(2018, 1, 1), date(2018, 1, 31)) and w[-1] == (date(2018, 3, 1), date(2018, 3, 10)), w
    have = {"2018-01-05": {"oi": 1.0}, "2018-02-05": {"oi": 1.0}}
    assert [a.month for a, _ in P.windows(have, date(2018, 3, 10))] == [2, 3]      # Feb is within 31 days: re-read
    calls = []
    import tempfile
    real_file, real_seed = P.FILE, P.SEED
    tmp = pathlib.Path(tempfile.mkdtemp())
    P.FILE, P.SEED = tmp / "pcr.json", tmp / "seed.json"               # never touch the real cache
    d = P.refresh(force=True, today=date(2018, 1, 20), post=lambda a, b: calls.append((a, b)) or PAGE, pause=0)
    assert len(calls) == 1 and "2026-11-27" in d["days"]
    P.FILE, P.SEED = real_file, real_seed
    days = {f"2025-{m:02d}-{dd:02d}": {"oi": float(40 + (m * 31 + dd) % 100)} for m in range(1, 13) for dd in range(1, 29)}
    pp = P.pctile(46.67, "2026-11-27", {"days": days})
    assert pp and 0 <= pp["p"] <= 10 and pp["since"] == "2025" and pp["n"] == 336, pp
    assert P.pctile(46.67, "2026-11-27", {"days": dict(list(days.items())[:100])}) is None
    # 台股頁 badge: percentile words, never the typed 「空方重壓 (<80%)」
    from tools import build_site as B
    real = P.load
    try:
        P.load = lambda: {"days": days}
        e = types.SimpleNamespace(taiwan=types.SimpleNamespace(
            futures={"oi_foreign": None, "pcr": [{"date": "20261127", "oi": 46.67}]}, margin={"bal_bn": 1.0, "chg_pct": 0.1}, flows=[],
            summary_lines=lambda: []))
        h = re.sub(r"<[^>]+>|\s+", " ", B.sec_taiwan(e))
        assert "賣權相對少（歷史最低 10%）" in h and "2025 年以來第" in h and "空方重壓" not in h, h[:600]
        # the 總覽 line extracts the badge word; it must stop at the badge's own （…）
        from tools import site_layout as L
        got = " ".join(sum(L.picks({"taiwan": B.sec_taiwan(e)}).values(), []))
        assert "台指選擇權 P/C 46.7%（賣權相對少）" in got, got
        P.load = lambda: {"days": {}}
        assert "歷史資料不足" in re.sub(r"<[^>]+>", " ", B.sec_taiwan(e))
    finally:
        P.load = real
    # which side moved it: calls up 40 %, puts flat
    dd = {f"2026-11-{i:02d}": {"oi": 50.0, "p": 57000.0, "c": 92000.0} for i in range(1, 23)}
    dd["2026-11-23"] = {"oi": 44.0, "p": 57000.0, "c": 128800.0}
    dv = P.driver("2026-11-23", {"days": dd}, back=21)
    assert dv["from"] == "2026-11-02" and round(dv["dc"]) == 40 and round(dv["dp"]) == 0, dv
    assert P.driver("2026-11-23", {"days": dd}, back=30) is None
    print("test_tw_pcr ok")


if __name__ == "__main__":
    main()
