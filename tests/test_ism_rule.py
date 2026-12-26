"""ISM release days by rule (11-29): the cloud countdown missed ISM manufacturing 12/1 because Nasdaq is blocked and
ISM is not in FRED. Manufacturing = 1st business day, services = 3rd, 10:00 New York."""
from datetime import date

from wsb.data import econ_official as EO
from wsb.analytics import macro_events as ME


def main():
    d = EO.ism_days(date(2026, 11, 29), date(2027, 1, 31))
    assert "ISM Manufacturing PMI" in d["2026-12-01"], d          # Tue 12/1
    assert "ISM Non-Manufacturing PMI" in d["2026-12-03"], d      # Thu 12/3
    # January comes one business day later (real days in our own calendar cache: 2025-01-03 / 01-07, 2026-01-05 / 01-07)
    assert "ISM Manufacturing PMI" in d["2027-01-05"] and "ISM Non-Manufacturing PMI" in d["2027-01-07"], d
    for lo, mfg, svc in ((date(2025, 1, 1), "2025-01-03", "2025-01-07"), (date(2026, 1, 1), "2026-01-05", "2026-01-07")):
        j = EO.ism_days(lo, date(lo.year, 1, 31))
        assert "ISM Manufacturing PMI" in j[mfg] and "ISM Non-Manufacturing PMI" in j[svc], j
    # 12-26: a wrong rule day (1/4) next to the source's own rows (1/5, 1/6) is removed and not added back
    row = lambda n, day, src=None: {"name": n, "utc": day + "T15:00:00Z", "actual": "", "cons": "", "prev": "55.4", **({"src": src} if src else {})}  # noqa: E731
    dd = {"2027-01-04": {"ts": 0, "rows": [row("ISM Manufacturing PMI", "2027-01-04", "rule")], "final": False},
          "2027-01-05": {"ts": 0, "rows": [row("ISM Manufacturing PMI", "2027-01-05"), row("ISM Manufacturing New Orders Index", "2027-01-05"), row("ISM Manufacturing Prices", "2027-01-05")], "final": False},
          "2027-01-06": {"ts": 0, "rows": [row("ISM Non-Manufacturing PMI", "2027-01-06"), row("ISM Non-Manufacturing Prices", "2027-01-06")], "final": False}}
    EO.add_ism(dd, date(2026, 12, 26), 14)
    assert sorted(dd) == ["2027-01-05", "2027-01-06"], sorted(dd)
    # the Fed's own calendar gives the minutes days (real rows, 12-26)
    cal = {"events": [{"title": "FOMC Minutes", "time": "2:00 p.m.", "month": "2026-12", "days": "30", "type": "FOMC"},
                      {"title": " FOMC Minutes", "time": "2:00 p.m.", "month": "2026-07", "days": "8", "type": "FOMC"},
                      {"title": "FOMC Minutes", "time": "2:00 p.m.", "month": "", "days": "3", "type": "events"},
                      {"title": "FOMC Meeting", "time": "2:00 p.m.", "month": "2026-12", "days": "9", "type": "FOMC"}]}
    mins = EO.parse_minutes(cal)
    assert mins == {"2026-12-30": "2026-12-30T19:00:00Z", "2026-07-08": "2026-07-08T18:00:00Z"}, mins
    dm = {}
    assert EO.add_minutes(dm, mins, date(2026, 12, 26), 45) == 1 and EO.add_minutes(dm, mins, date(2026, 12, 26), 45) == 0
    em = {e["key"]: e for e in ME.events_for_day("2026-12-30", dm["2026-12-30"]["rows"])}
    assert em["minutes"]["utc"] == "2026-12-30T19:00:00Z" and em["minutes"]["imp"] >= 2, em
    from types import SimpleNamespace
    from tools import site_events as SE
    from datetime import datetime as _dt
    eng = SimpleNamespace(econ_view={"available": True, "events": [dict(em["minutes"], released=False)]})
    t = SE.minutes_tiles(eng, _dt(2026, 12, 26, 11, 0, tzinfo=SE.TPE))
    assert t and t[0]["tpe"] == "2026-12-31 03:00" and "12-31 03:00" in SE._minutes_tile(t[0]), t
    from tools import daily_audit as DA
    assert DA.missing_rule_releases([{"kind": "x"}], date(2026, 12, 26), 7, mins) == ["聯準會會議紀錄 2026-12-30"]
    assert DA.twin_releases([{"kind": "macro", "key": "ism_mfg", "et": "2027-01-04T10:00"}, {"kind": "macro", "key": "ism_mfg", "et": "2027-01-05T10:00"},
                             {"kind": "macro", "key": "claims", "et": "2027-01-07T08:30"}]) == ["ism_mfg 2027-01-04／2027-01-05"]
    d9 = EO.ism_days(date(2026, 9, 1), date(2026, 9, 30))
    assert "ISM Manufacturing PMI" in d9["2026-09-01"], d9        # Labor Day is 9/7 in 2026, so 9/1 Tue is the 1st
    # fills an empty day with time-only rows; macro_events sees an unreleased ism_mfg at 15:00 UTC
    days = {}
    n = EO.add_ism(days, date(2026, 11, 29), 7)
    assert n == 2, n
    ev = {e["key"]: e for e in ME.events_for_day("2026-12-01", days["2026-12-01"]["rows"])}
    # a time-only row counts as released once its time has passed on the wall clock (12-04: this test failed from 12/1 on)
    from datetime import datetime, timezone
    passed = datetime.now(timezone.utc) >= datetime(2026, 12, 1, 15, tzinfo=timezone.utc)
    assert ev["ism_mfg"]["utc"] == "2026-12-01T15:00:00Z" and ev["ism_mfg"]["released"] == passed, ev
    # a day that already has Nasdaq's ISM rows is left alone
    days2 = {"2026-12-01": {"ts": 0, "rows": [{"name": "ISM Manufacturing PMI", "utc": "2026-12-01T15:00:00Z",
                                                "actual": "", "cons": "48.6", "prev": "48.7"}], "final": False}}
    EO.add_ism(days2, date(2026, 11, 29), 7)
    assert len(days2["2026-12-01"]["rows"]) == 1 and days2["2026-12-01"]["rows"][0]["cons"] == "48.6"
    # running twice adds nothing
    assert EO.add_ism(days, date(2026, 11, 29), 7) == 0
    # daily_audit flags a rule day the live list lacks (the 11-29 upcoming.json had only ISM services)
    from tools import daily_audit as A
    live = [{"kind": "macro", "key": "ism_svc", "et": "2026-12-03T10:00"}, {"kind": "macro", "key": "nfp", "et": "2026-12-04T08:30"}]
    assert A.missing_rule_releases(live, date(2026, 11, 29)) == ["ISM 製造業 2026-12-01"]
    assert A.missing_rule_releases(live + [{"kind": "macro", "key": "ism_mfg", "et": "2026-12-01T10:00"}], date(2026, 11, 29)) == []
    print("ok")


if __name__ == "__main__":
    main()
