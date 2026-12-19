"""EIA 每週原油／汽油／餾分油庫存（2026-11-30，Gemini SITE-3）：週變化、5 年同週比較、口播用的 macro_dash.json 區塊。"""
from __future__ import annotations

import pathlib
import sys
import types

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from wsb.data import eia as E  # noqa: E402


def main():
    idx = pd.date_range("2020-11-20", "2026-11-20", freq="W-FRI")
    s = pd.Series(400000.0, index=idx)
    s.iloc[-1], s.iloc[-2] = 418906.0, 417797.0
    v = E.weekly_view({"crude": s, "distillate": None})
    c = v["crude"]
    assert c["week"] == "2026-11-20" and c["chg_mb"] == 1.1 and c["level_mb"] == 418.9 and c["zh"].startswith("原油"), c
    assert abs(c["vs5y_pct"] - 4.7) < 0.1, c                       # 418.9 vs a flat 400 base
    assert "distillate" not in v
    assert E.weekly_view({"gasoline": s.iloc[-30:]})["gasoline"]["vs5y_pct"] is None      # under 3 past years: no 5-year line
    from tools import site_macro_dash as M
    eng = types.SimpleNamespace(eia=types.SimpleNamespace(view=lambda: v))
    b = M.eia_block(eng)
    assert b["crude"]["chg_mb"] == 1.1 and "週三 10:30" in b["note"] and "沒有市場預期值" in b["note"]
    assert M.eia_block(types.SimpleNamespace()) == {}
    print("test_eia_weekly ok")


def test_eia_says_what_client_it_is():
    """12-19: api.eia.gov answers 403 to the shared browser-style UA (key fine); every EIA request sends aiohttp's own UA."""
    import asyncio
    import os
    seen = []

    async def fake_get(url, **kw):
        seen.append((kw.get("headers") or {}).get("User-Agent", ""))
        raise ConnectionError("stop")
    real, os.environ["EIA_API_KEY"] = E.http.get, "x"
    E.http.get = fake_get
    try:
        asyncio.run(E.EIAData().refresh(force=True))
    finally:
        E.http.get = real
    assert len(seen) == 3 and all(u and "Mozilla" not in u for u in seen), seen


if __name__ == "__main__":
    main()
    test_eia_says_what_client_it_is()
    print("test_eia_says_what_client_it_is ok")
