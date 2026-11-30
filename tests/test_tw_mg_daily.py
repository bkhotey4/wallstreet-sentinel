"""上市融資每日歷史：休市日判斷、百分位只用過去的日子、燈號文字、回補不打網路（2026-11-30）。"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("WSB_OFFLINE", "1")

from wsb.data import tw_mg_daily as M  # noqa: E402


def _days(n=400, start=date(2024, 1, 1)):
    out, d, bal = {}, start, 3000.0
    i = 0
    while len(out) < n:
        if d.weekday() < 5:
            nxt = bal * (1 + ((i % 21) - 10) / 1000)       # changes from −1.0% to +1.0%
            out[d.isoformat()] = [round(bal, 2), round(nxt, 2)]
            bal, i = nxt, i + 1
        d += timedelta(days=1)
    return {"days": out}


def test_todo_skips_weekends_and_old_holidays():
    today = date(2026, 11, 30)                        # Monday
    have = {"2026-11-27": [1, 1]}
    tried = {"2026-11-26": 0.0, "2026-11-30": 1e12}   # an old empty weekday = holiday; today tried just now
    t = M.todo(have, tried, today, now=1e12 + 10, start=date(2026, 11, 23))
    assert [x.isoformat() for x in t] == ["2026-11-25", "2026-11-24", "2026-11-23"], t


def test_pctile_uses_only_earlier_days_and_badge_words():
    d = _days()
    last = max(d["days"])
    q = M.pctile(-0.5, last, d)
    assert q and 20 < q["p"] < 40 and q["n"] == len(d["days"]) - 1 and q["since"] == "2024", q
    assert M.pctile(-0.5, "2024-02-01", d) is None            # under a year of history: no light
    b = M.badge(-3.0, last, d)
    assert b["emo"] == "🔴" and "歷史最低 1%" in b["zh"] and "2024 年以來第 0 百分位" in b["zh"], b
    assert M.badge(2.0, last, d)["emo"] == "🟡" and "歷史最高 1%" in M.badge(2.0, last, d)["zh"]
    assert M.badge(0.0, last, d)["emo"] == "🟢"
    assert M.badge(None, last, d) is None


def test_refresh_offline_with_fake_get_and_seed_merge():
    tmp = Path(tempfile.mkdtemp())
    M.FILE, M.SEED = tmp / "c.json", tmp / "s.json"
    M.SEED.write_text('{"days": {"2026-11-02": [10, 11]}}', encoding="utf-8")
    calls = []

    def get(day):
        calls.append(day)
        return None if day == date(2026, 11, 25) else [100.0, 101.0]

    r = M.refresh(force=True, max_n=50, pause=0, today=date(2026, 11, 27), get=get, start=date(2026, 11, 2))
    assert date(2026, 11, 2) not in calls                     # already in the seed
    assert "2026-11-25" not in r["days"] and "2026-11-02" in r["days"] and "2026-11-27" in r["days"]
    assert abs(M.chg(r["days"]["2026-11-27"]) - 1.0) < 1e-9


def test_taiwan_card_falls_back_to_relayed_days():
    """12-01: the cloud's direct MI_MARGN fetch failed and the 台股 card dropped its margin box; it now reads these days."""
    from wsb.data.taiwan import TaiwanData as TD
    d = {"days": {"2026-11-20": [100.0, 90.0], "2026-11-21": [90.0, 91.0], "2026-11-24": [91.0, 92.0],
                  "2026-11-25": [92.0, 93.0], "2026-11-26": [93.0, 94.0], "2026-11-27": [94.0, 99.0]}}
    m = TD.margin_from_daily("2026-11-30", d)
    assert m["date"] == "2026-11-27" and abs(m["chg_pct"] - (99 / 94 - 1) * 100) < 1e-9
    assert abs(m["chg_5d_pct"] - 10.0) < 1e-9                 # 99 vs 90 five sessions earlier
    assert TD.margin_from_daily("2026-11-26", d)["date"] == "2026-11-26"          # never a day after the flows date
    assert TD.margin_from_daily("2026-12-20", d) is None                          # more than 10 days stale


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
