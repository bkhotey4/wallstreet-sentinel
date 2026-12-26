"""Licences and policies that run out on a reported day (12-26: Samsung / SK hynix China fab licences, 12/31, were in no countdown)."""
from datetime import date, datetime

from tools import site_events as SE
from wsb.data import policy_dates as PD

NOW = datetime(2026, 12, 26, 11, 0, tzinfo=SE.TPE)
ROW = {"key": "kr", "date": "2026-12-31", "zh": "許可到期", "why": "一年一簽", "src": "報導", "url": "https://example.com/a", "checked": "2026-12-26"}


def main():
    got = PD.items(NOW, 7, [ROW])
    assert len(got) == 1 and got[0]["tpe"] == "2026-12-31 23:58" and got[0]["date_only"] and got[0]["kind"] == "policy" and not got[0]["official"], got
    assert PD.items(NOW, 3, [ROW]) == []                                               # outside the window
    assert PD.items(datetime(2027, 1, 1, 9, 0, tzinfo=SE.TPE), 7, [ROW]) == []           # gone after its day
    assert PD.items(NOW, 7, [{**ROW, "done": "2026-12-30", "result": "核准"}]) == []      # has a result
    assert PD.stale(date(2026, 12, 28), [ROW]) == [] and len(PD.stale(date(2026, 12, 29), [ROW])) == 1
    assert PD.stale(date(2026, 12, 10), [{**ROW, "checked": "2026-12-01"}]) == []         # still far away
    real = PD.load
    try:
        PD.load = lambda: [ROW]
        t = SE.policy_date_tiles(NOW)
        h = SE._policy_date_tile(t[0])
    finally:
        PD.load = real
    assert t[0]["days"] == 5 and "日期來自報導" in h and "12-26 核對" in h, h
    rows = PD.load()                                                                    # the published file itself
    assert rows, "policy_dates.json: every row was rejected"
    for w in ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點"):
        assert w not in str(rows), w
    print("ok")


if __name__ == "__main__":
    main()
