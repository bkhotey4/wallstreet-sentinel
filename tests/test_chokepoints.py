"""航道監測：燈號、偏低起始日、繞道判斷、卡片輸出（合成資料，不連網）。"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd


def _rows(days: int, level, drop_at=None, after=None):
    d0 = date(2020, 1, 1)
    out = {}
    for i in range(days):
        n = level if drop_at is None or i < drop_at else after
        out[(d0 + timedelta(days=i)).isoformat()] = [int(n), int(n // 3), int(n // 4)]
    return out


def main() -> None:
    from wsb.data import chokepoints as CP
    flat = CP.one(_rows(1500, 80))
    assert flat["st"] == "green" and flat["since"] is None, flat
    closed = CP.one(_rows(1500, 80, drop_at=1300, after=3))
    assert closed["st"] == "red", closed
    assert closed["since"] == (date(2020, 1, 1) + timedelta(days=1301)).isoformat(), closed["since"]
    assert abs(closed["base"] - 80) < 1e-6 and closed["ratio"] < 0.1
    thin = CP.one(_rows(1500, 80, drop_at=1450, after=55))
    assert thin["st"] == "yellow", thin
    assert CP.one(_rows(100, 80)) is None                       # too little history
    data = {"ts": 1.0, "ports": {"chokepoint6": _rows(1500, 80, 1300, 3), "chokepoint4": _rows(1500, 60, 1300, 20),
                                 "chokepoint7": _rows(1500, 50, 1300, 80)}}
    data["gscpi"] = {f"{1998 + i // 12}-{i % 12 + 1:02d}": (4.4 if i == 287 else 0.0) for i in range(345)}
    data["gscpi"]["2026-10"] = 1.26
    v = CP.view(data)
    g = v["gscpi"]
    assert g["month"] == "2026-10" and g["st"] == "yellow" and g["peak_m"] == "2021-12", g
    assert v["detour"]["on"] is True, v["detour"]
    assert [r["id"] for r in v["rows"]] == ["chokepoint6", "chokepoint4", "chokepoint7"]

    import tools.site_chokepoints as S
    CP.view, real = (lambda d=None: v), CP.view

    class M:
        def series(self, sym):
            idx = pd.date_range("2023-01-01", "2024-02-10", freq="B")
            return pd.Series(range(70, 70 + len(idx)), index=idx, dtype=float)

    class E:
        market = M()
    try:
        html = S.sec_chokepoints(E())
    finally:
        CP.view = real
    assert "荷姆茲海峽最近 7 天平均每天 3 艘" in html and "平常約 80 艘" in html, html[:400]
    assert "好望角是平常的 160%" in html
    assert "布蘭特原油" in html
    assert "整體供應鏈壓力" in html and "+1.26，偏高" in html and "2021-12" in html                                 # price since the closure started
    for w in ("買進", "賣出", "目標價", "低估", "高估"):
        assert w not in html
    print("test_chokepoints ok")


if __name__ == "__main__":
    main()


def test_soft_error_retried():
    """11-17: PortWatch answers HTTP 200 + {"error": "Invalid URL"} now and then; one retry later it works."""
    import asyncio
    from wsb.data import chokepoints as C
    from wsb.data import http as Hh
    calls = []

    async def fake_get(url, params=None, **kw):
        calls.append(1)
        if len(calls) == 1:
            return {"error": {"message": "Invalid URL"}}
        return {"features": [{"attributes": {"date": "2026-11-16", "n_total": 40, "n_tanker": 10, "n_container": 5}}]}
    real, sl = Hh.get, C.asyncio.sleep

    async def no_sleep(_):
        return None
    Hh.get, C.asyncio.sleep = fake_get, no_sleep
    try:
        out = asyncio.run(C._fetch("chokepoint6", "2026-11-01"))
    finally:
        Hh.get, C.asyncio.sleep = real, sl
    assert out == {"2026-11-16": [40, 10, 5]} and len(calls) == 2, (out, calls)


if __name__ == "__main__":
    test_soft_error_retried()
    print("ok test_soft_error_retried")


def test_spill_per_route():
    """11-29: the spill-over list follows the routes that are actually off (Panama ≠ Hormuz)."""
    from tools import site_chokepoints as C
    a = C.spill_html(["chokepoint2"])
    assert "巴拿馬" in a and "油價：航空" not in a and a.index("巴拿馬") < a.index("通膨與利率")
    b = C.spill_html(["chokepoint4", "chokepoint6"])
    assert "油價：航空" in b and "運費與航程" in b and b.count("通膨與利率") == 1 and b.index("運費與航程") < b.index("通膨與利率")
    assert C.spill_html([]) == "" and "紅海恢復" in C.spill_html(["chokepoint7"]) and "通膨" not in C.spill_html(["chokepoint7"])
    print("ok spill per route")



def test_freight_line():
    from tools import site_chokepoints as C
    d = {"scfi": [["2026-11-20", 3503.7828], ["2026-11-27", 3569.5377]]}           # real SSE numbers
    t = C.freight_line(True, d)
    assert "3,570 點" in t and "+1.9%" in t and "沒有把航道偏低當成新的衝擊" in t, t
    assert "跳升" in C.freight_line(True, {"scfi": [["a", 100.0], ["b", 106.0]]})
    assert "明顯下跌" in C.freight_line(False, {"scfi": [["a", 100.0], ["b", 94.0]]})
    assert C.freight_line(True, {"scfi": [["a", 100.0]]}) == ""
    print("ok freight line")


if __name__ == "__main__":
    test_spill_per_route()
    test_freight_line()
