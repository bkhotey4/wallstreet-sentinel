"""ISM release days by rule (11-29): the cloud countdown missed ISM manufacturing 12/1 because Nasdaq is blocked and
ISM is not in FRED. Manufacturing = 1st business day, services = 3rd, 10:00 New York."""
from datetime import date

from wsb.data import econ_official as EO
from wsb.analytics import macro_events as ME


def main():
    d = EO.ism_days(date(2026, 11, 29), date(2027, 1, 31))
    assert "ISM Manufacturing PMI" in d["2026-12-01"], d          # Tue 12/1
    assert "ISM Non-Manufacturing PMI" in d["2026-12-03"], d      # Thu 12/3
    assert "ISM Manufacturing PMI" in d["2027-01-04"], d          # 1/1 holiday, 1/2-3 weekend → Mon 1/4
    assert "ISM Non-Manufacturing PMI" in d["2027-01-06"], d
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
