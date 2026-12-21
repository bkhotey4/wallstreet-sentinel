"""12-21 (Gemini Q116): upcoming.json for 12/21–12/25 had only BHP, PCE and GDP.  It now carries Taiwan official releases
(主計總處預告發布時間表) and market closures / the US 12/24 early close."""
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("WSB_OFFLINE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import site_events as SE  # noqa: E402
from tools.site_event_board import auto_events  # noqa: E402

NOW = datetime(2026, 12, 21, 20, 30, tzinfo=SE.TPE)


def test_tw_stat():
    rel = {"items": {
        "外銷訂單統計": {"dept": "經濟部", "dates": {"2026-12-22": {"time": "16:00", "period": "2026-11", "by": False},
                                                    "2026-11-20": {"time": "16:00", "period": "2026-10"}}},
        "景氣指標－景氣對策信號": {"dept": "國發會", "dates": {"2026-12-28": {"time": "16:00", "period": "2026-11"}}},
        "觀光旅館住用率": {"dept": "交通部", "dates": {"2026-12-22": {"time": "16:20"}}},
    }}
    got = SE.tw_stat_items(NOW, 7, rel)
    assert [x["key"] for x in got] == ["tw_orders", "tw_signal"], got   # tourism is not market-moving; 11/20 is past
    assert got[0]["tpe"] == "2026-12-22 16:00" and got[0]["zh"] == "台灣 11 月外銷訂單（經濟部）", got
    assert [x["key"] for x in SE.tw_stat_items(NOW, 3, rel)] == ["tw_orders"]
    assert SE.tw_stat_items(NOW, 7, {}) == []


def test_market():
    got = SE.market_items(NOW, 7, tw_closed={"2026-12-25": "行憲紀念日", "2026-12-26": "週六不算"})
    keys = {(x["key"], x["tpe"][:10]) for x in got}
    assert ("us_early", "2026-12-25") in keys, got                  # 13:00 New York 12/24 = 02:00 Taipei 12/25
    assert ("us_closed", "2026-12-25") in keys and ("tw_closed", "2026-12-25") in keys, got
    assert not any(x["tpe"].startswith("2026-12-26") for x in got), got
    early = next(x for x in got if x["key"] == "us_early")
    assert early["tpe"] == "2026-12-25 02:00" and early["et"] == "2026-12-24T13:00", early


def test_board_date_only():
    ev = auto_events([{"kind": "market", "key": "tw_closed", "zh": "台股休市（行憲紀念日）", "tpe": "2026-12-25 09:00", "date_only": True}], [])
    assert ev and "09:00" not in ev[0]["one"] and "12/25" in ev[0]["one"], ev
    ev = auto_events([{"kind": "earnings", "sym": "X", "zh": "X 財報", "tpe": "2026-12-23 05:05", "mcap_t": 1, "unconfirmed": True}], [])
    assert "日期未經公司確認" in ev[0]["one"] and "12/23 05:05" in ev[0]["one"], ev


if __name__ == "__main__":
    test_tw_stat()
    test_market()
    test_board_date_only()
    print("ok")
