"""卡片時間戳（2026-11-30）：月資料顯示「資料月 YYYY-MM」，不再補一個捏造的日子（-01／-28）；過期判斷以月底計。"""
from __future__ import annotations

import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from tools import site_stamp as S  # noqa: E402


def main():
    assert S._ym("2026-10") == "2026-10" and S._ym("2026-10-28") == "2026-10" and S._ym("") is None and S._ym("abc") is None
    assert S._as_day("2026-10") == "2026-10-31" and S._as_day("2026-12") == "2026-12-31" and S._as_day("2026-11-20") == "2026-11-20"
    assert S._month_end("2026-09") == "2026-09"
    real = dict(S.SOURCES)
    try:
        S.SOURCES["_t_m"] = ("測試月資料", "test", lambda eng: (1796083200.0, "2026-10"), 60)
        S.SOURCES["_t_d"] = ("測試日資料", "test", lambda eng: (1796083200.0, "2026-10-15"), 60)
        real_for = S.sources_for
        S.sources_for = lambda f, t: ["_t_m"] if f == "m" else ["_t_m", "_t_d"]
        now = 1796083200.0                                       # 2026-12-01: "10 月資料" is on time then, late from January on
        h = S.stamp(None, "m", "x", now)
        assert "資料月 2026-10" in h and "2026-10-01" not in h and "資料偏舊" not in h, h
        h2 = S.stamp(None, "md", "x", now)
        assert "資料月 2026-10" in h2, h2                         # month end (10-31) is newer than 10-15
    finally:
        S.SOURCES.clear()
        S.SOURCES.update(real)
        S.sources_for = real_for
    # 12-02: FINRA margin carries its month, the IPO card the day SEC filings were scanned through
    import pandas as pd

    class _E:
        pass
    e = _E()
    e.margin_debt = _E()
    e.margin_debt.series, e.margin_debt.ts = pd.Series([1.0, 2.0], [pd.Timestamp("2026-09-30"), pd.Timestamp("2026-10-31")]), time.time()
    assert S.SOURCES["margin"][2](e)[1] == "2026-10" and S.SOURCES["margin"][3] > 0
    e.margin_debt.series = pd.Series(dtype=float)
    assert S.SOURCES["margin"][2](e)[1] is None
    print("test_stamp_month ok")


if __name__ == "__main__":
    main()
