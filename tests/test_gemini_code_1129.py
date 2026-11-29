"""Gemini CODE audit 11-29 (hour 19 slice): four edge cases checked and fixed."""
import types

import pandas as pd


def test_rsi_without_down_days_is_100():
    from wsb.analytics.patterns import _rsi
    r = _rsi(pd.Series([float(x) for x in range(1, 40)]))
    assert r.iloc[-1] == 100.0                                  # straight rally: 100, not NaN


def test_etf_flows_skips_zero_rows():
    from wsb.analytics.etf_flows import flows
    rows = [("2026-11-24", 0.0, 10.0), ("2026-11-25", 100.0, 10.0), ("2026-11-26", 110.0, 10.0)]
    out = flows(rows)                                           # no ZeroDivisionError
    assert len(out) == 1 and out[0]["date"] == "2026-11-26"


def test_ipo_offer_above_esb_says_above():
    from tools import site_ipo as S
    b = {"us": {"pending": [], "other": 0, "recent": [], "t_first": {}, "t_last": {}, "stats": {}, "lock_soon": []},
         "tw": {"upcoming": [{"code": "1", "name": "甲", "mk": "初上櫃", "list": "2026-12-05", "price": 110.0, "final": True, "esb_avg": 100.0, "disc": 10.0},
                             {"code": "2", "name": "乙", "mk": "初上櫃", "list": "2026-12-06", "price": 90.0, "final": True, "esb_avg": 100.0, "disc": -10.0}],
                "applying": [], "past": [], "stats": {}}}
    out = S.sec_ipo(types.SimpleNamespace(ipo=b))
    assert "承銷價高</span> 10%" in out and "承銷價低</span> 10%" in out
    assert "</span> -10%" not in out


def test_bot_quote_label_has_no_banned_word():
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[1].joinpath("wsb", "bot", "present.py").read_text(encoding="utf-8")
    assert "目標價" not in src


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("ok", k)
