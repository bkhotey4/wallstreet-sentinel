"""SEC 申報通知的時間（12-09）：8-K 項目白話標題、EDGAR 盤後申報隔天 06:00 ET 才公開（不算機器人慢）、設定是立即送。"""
from __future__ import annotations

from datetime import datetime, timezone


def ts(s: str) -> float:
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()


def main() -> None:
    from wsb.data import sec as S
    from wsb.bot.app import _sec_title, _sec_ts
    from wsb.config import SETTINGS

    assert S.items_zh("7.01,9.01") == "公平揭露資訊"
    assert S.items_zh("5.02,8.01,9.01") == "董事或高層異動、其他事件"
    assert S.items_zh("") == "" and S.items_zh("9.99") == ""
    f = {"ticker": "APO", "form": "8-K", "label": "重大事件", "items": "7.01,9.01", "accepted": "2026-12-09 12:30:22 UTC"}
    assert _sec_title(f) == "SEC：APO 提交 8-K（重大事件：公平揭露資訊）", _sec_title(f)
    assert _sec_title({**f, "items": ""}) == "SEC：APO 提交 8-K（重大事件）"
    assert _sec_title({**f, "form": "S-3", "label": "儲架增資"}) == "SEC：APO 提交 S-3（儲架增資）"

    # 12-09 12:30 UTC = 07:30 ET, a Wednesday: public right away
    assert _sec_ts(f) == ts("2026-12-09 12:30") + 22
    # NU 6-K accepted 12-09 01:15 UTC = 12-08 20:15 ET → public 12-09 06:00 ET = 11:00 UTC (first seen 11:05)
    nu = {"form": "6-K", "accepted": "2026-12-09 01:15:00 UTC"}
    assert _sec_ts(nu) == ts("2026-12-09 11:00"), _sec_ts(nu)
    # Form 4 at 20:15 ET is public the same evening
    assert _sec_ts({**nu, "form": "4"}) == ts("2026-12-09 01:15")
    # Friday 18:00 ET (23:00 UTC) 8-K → Monday 06:00 ET (11:00 UTC)
    assert S.public_ts(ts("2026-12-11 23:00"), "8-K") == ts("2026-12-14 11:00")
    # Saturday → Monday; 03:00 ET on a Tuesday → 06:00 ET the same day
    assert S.public_ts(ts("2026-12-12 15:00"), "8-K") == ts("2026-12-14 11:00")
    assert S.public_ts(ts("2026-12-15 08:00"), "8-K") == ts("2026-12-15 11:00")
    assert _sec_ts({"form": "8-K", "accepted": ""}) is None

    # settings: SEC goes out immediately, polled every 5 minutes
    tc = SETTINGS["alerts"]["tiering"]
    assert "sec:" in tc["immediate_prefixes"]
    assert SETTINGS["refresh"]["sec"] <= 300
    print("test_sec_lag ok")


if __name__ == "__main__":
    main()
