"""今晚大事看板: past 'upcoming' events end by the clock; next-3-day calendar events fill in automatically (12-03)."""
from datetime import datetime

from tools import site_event_board as B

now = datetime(2026, 12, 3, 12, 0, tzinfo=B.TPE)
pce = {"name": "PCE", "when_tpe": "2026-11-25 21:30", "status": "upcoming"}
fomc = {"name": "FOMC", "when_tpe": "2026-12-10 03:00", "status": "upcoming"}
assert B.status_of(pce, now) == "stale"
assert B.status_of({"name": "x", "when_tpe": "2026-12-03 10:00", "status": "upcoming"}, now) == "live"
assert B.status_of(fomc, now) == "upcoming"
assert [e["name"] for e in B.pick([pce, fomc], now)] == ["FOMC"]          # 8-day-old PCE drops off, no longer leads

items = [{"kind": "macro", "zh": "非農就業（NFP）", "tpe": "2026-12-04 21:30"},
         {"kind": "macro", "zh": "FOMC 利率決議", "tpe": "2026-12-10 03:00"},              # hand-written one wins
         {"kind": "earnings", "sym": "AVGO", "zh": "博通", "tpe": "2026-12-05 05:05", "mcap_t": 1.6, "preview": "略優於預期"},
         {"kind": "earnings", "sym": "RY", "zh": "加拿大皇家銀行", "tpe": "2026-12-03 21:00", "mcap_t": 0.2},
         {"kind": "ipo", "sym": "RMX", "zh": "RMX", "tpe": "2026-12-03 22:30"},
         {"kind": "macro", "zh": "ISM 服務業 PMI", "tpe": "2026-12-03 23:00"}]           # same hour, different event: keep
jensen = {"name": "輝達執行長黃仁勳赴國會", "when_tpe": "2026-12-03 23:00", "status": "upcoming"}
fomc_hand = {"name": "聯準會利率決議（FOMC）", "when_tpe": "2026-12-10 03:00", "status": "upcoming"}
a = B.auto_events(items, [fomc_hand, jensen])
names = [e["name"] for e in a]
assert names == ["非農就業（NFP）", "博通", "ISM 服務業 PMI"], names
assert a[1]["symbols"][0]["s"] == "AVGO" and a[1]["before"]["odds"] == "略優於預期"
html = B.render({"events": [pce, fomc] + a}, now)
assert "非農就業" in html and "PCE" not in html and "自動帶入" in html
print("test_event_board ok")
