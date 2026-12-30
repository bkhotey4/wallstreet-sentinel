"""排程健康表: status lights from each cloud-AI file's `updated` time.  Run: python -m tests.test_routines"""
from __future__ import annotations

import json
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from tools import site_routines as R

TPE = ZoneInfo("Asia/Taipei")


def ep(s: str) -> float:
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=TPE).timestamp()


def quota_pause() -> None:
    """12-10: 債市判讀 paused by the quota manager is ⚪ 暫停, not a fault; the paused 午班 is not a missed run."""
    import json
    import tempfile
    p = Path(tempfile.mkdtemp())
    t = lambda x: datetime.strptime(x, "%Y-%m-%d %H:%M").replace(tzinfo=R.TPE).timestamp()  # noqa: E731
    (p / "bonds.json").write_text(json.dumps({"updated": "2026-12-05 06:45 台北"}), encoding="utf-8")
    (p / "macro_voice.json").write_text(json.dumps({"updated": "2026-12-09 20:06 台北"}), encoding="utf-8")
    get = lambda now: {r["file"]: r for r in R.rows(now=t(now), feed_dir=p)}  # noqa: E731
    a = get("2026-12-10 17:00")
    assert a["bonds.json"]["st"] in ("late", "stop") and a["macro_voice.json"]["n_missed"] == 2, a["macro_voice.json"]
    (p / "quota_state_seed.json").write_text(json.dumps({"paused": ["t1", "t2"], "rows": [
        {"id": "t1", "name": "債市深度判讀"}, {"id": "t2", "name": "每日總經口播稿（午班）"}, {"id": "t3", "name": "每日總經口播稿（早班）"}]}), encoding="utf-8")
    b = get("2026-12-10 17:00")
    assert b["bonds.json"]["st"] == "paused" and "額度" in b["bonds.json"]["why"], b["bonds.json"]
    assert b["macro_voice.json"]["n_missed"] == 1, b["macro_voice.json"]          # the 06:30 edition still counts


def main() -> None:
    quota_pause()
    assert R.parse_updated("2026-11-10 22:34 台北") == ep("2026-11-10 22:34")
    assert R.parse_updated("2026-11-10T21:10") == ep("2026-11-10 21:10")
    assert R.parse_updated("2026-11-10") == ep("2026-11-10 12:00") and R.parse_updated("") is None
    assert R.status(None, 6) == "never" and R.status(12, 6) == "ok" and R.status(20, 6) == "late" and R.status(30, 6) == "stop"
    # Fri 23:00 → Mon 10:00 Taipei: only Fri 23–Sat 08 (9 h) and Mon 08–10 (2 h) count
    assert abs(R.weekday_hours(ep("2026-11-06 23:00"), ep("2026-11-09 10:00")) - 11) < 1e-6
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "sessions.json").write_text(json.dumps({"updated": "2026-11-06 23:00 台北"}), encoding="utf-8")
        (p / "deep.json").write_text(json.dumps({"updated": "2026-11-01 06:00 台北"}), encoding="utf-8")
        (p / "tw_note.json").write_text(json.dumps({"notes": [{"date": "2026-10-28", "month": "2026-09"}]}), encoding="utf-8")
        rs = {r["file"]: r for r in R.rows(now=ep("2026-11-09 10:00"), feed_dir=p)}
        assert rs["sessions.json"]["st"] == "ok"           # 11 trading hours, under 2 × 8
        assert rs["deep.json"]["st"] == "stop"             # 8 days, over 4 × 24 h
        assert rs["tw_note.json"]["st"] == "ok"
        assert rs["learn.json"]["st"] == "never"
        assert R.newest(list(rs.values())) == ep("2026-11-06 23:00")
        (p / "tw_note.json").unlink()
        rs = {r["file"]: r for r in R.rows(now=ep("2026-11-12 00:10"), feed_dir=p)}
        assert rs["tw_note.json"]["st"] == "wait" and rs["tw_note.json"]["first"] == ep("2026-11-28 12:05")
        rs = {r["file"]: r for r in R.rows(now=ep("2026-11-28 20:00"), feed_dir=p)}
        assert rs["tw_note.json"]["st"] == "wait"          # same day as the run: within the 1-day grace
        rs = {r["file"]: r for r in R.rows(now=ep("2026-11-30 09:00"), feed_dir=p)}
        assert rs["tw_note.json"]["st"] == "never"         # run passed over a day ago and still nothing → 🔴
        rs = {r["file"]: r for r in R.rows(now=ep("2027-01-05 09:00"), feed_dir=p)}
        assert rs["tw_note.json"]["st"] == "never"         # stays 🔴 in later months
        # 11-26 backfills: a finished backlog is ⚪ done, a paused one ⚪ paused with names left, otherwise still 🔴
        w = lambda n, d: (p / n).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")  # noqa: E731
        w("earn_backlog.json", {"items": [{"sym": "AAA"}, {"sym": "BBB"}]})
        w("earn_after_more.json", {"updated": "2026-11-01 06:00 台北", "items": [{"sym": "AAA"}], "skipped": []})
        w("earn_after.json", {"updated": "2026-11-01 06:00 台北", "items": []})
        w("earn_backlog_asia.json", {"items": [{"mk": "tw", "sym": "2330"}]})
        w("earn_after_asia.json", {"updated": "2026-11-01 06:00 台北", "items": [], "later": [{"mk": "tw", "sym": "2330"}]})
        w("earn_backlog_rest.json", {"items": [{"mk": "hk", "sym": "0002"}, {"mk": "tw", "sym": "1101"}]})
        w("earn_after_rest.json", {"updated": "2026-11-01 06:00 台北", "items": [{"mk": "hk", "sym": "0002"}]})
        rs = {r["file"]: r for r in R.rows(now=ep("2026-11-26 10:00"), feed_dir=p)}
        assert rs["earn_after_more.json"]["st"] == "stop" and rs["earn_after_more.json"]["left"] == 1
        assert rs["earn_after_asia.json"]["st"] == "done"  # parked in `later` counts as handled
        assert rs["earn_after_rest.json"]["st"] == "paused" and rs["earn_after_rest.json"]["left"] == 1
        w("earn_after_more.json", {"updated": "2026-11-01 06:00 台北", "items": [{"sym": "AAA"}], "skipped": [{"sym": "BBB"}]})
        rs = {r["file"]: r for r in R.rows(now=ep("2026-11-26 10:00"), feed_dir=p)}
        assert rs["earn_after_more.json"]["st"] == "done"
        assert rs["deep.json"]["st"] == "stop"             # a normal routine never turns ⚪
        # 12-12: a backfill its run log called finished stays ⚪ when the rolling earn_after.json drops old names,
        # but a new backlog (different size) re-arms the light
        w("earn_after_more.json", {"updated": "2026-11-01 06:00 台北", "items": [{"sym": "AAA"}], "skipped": []})
        old = R.DONE
        try:
            R.DONE = {"earn_after_more.json": (2, "test")}
            rs = {r["file"]: r for r in R.rows(now=ep("2026-11-26 10:00"), feed_dir=p)}
            assert rs["earn_after_more.json"]["st"] == "done"
            w("earn_backlog.json", {"items": [{"sym": "AAA"}, {"sym": "BBB"}, {"sym": "CCC"}]})
            rs = {r["file"]: r for r in R.rows(now=ep("2026-11-26 10:00"), feed_dir=p)}
            assert rs["earn_after_more.json"]["st"] == "stop" and rs["earn_after_more.json"]["left"] == 2
        finally:
            R.DONE = old
    html = R.sec_routine_health()
    assert "排程健康表" in html and "<table" in html
    print("test_routines: ok")


if __name__ == "__main__":
    main()


def test_tw_calendar_and_missed_run():
    """11-27: the Taiwan outlook (Mon–Fri 15:50) missed 11/26 while US Thanksgiving hid it; it must show 🟡 and name the run."""
    from datetime import datetime
    from tools import site_routines as R
    tpe = R.TPE
    ts = datetime(2026, 11, 25, 22, 55, tzinfo=tpe).timestamp()
    now = datetime(2026, 11, 27, 0, 40, tzinfo=tpe).timestamp()
    miss = R.missed_run("tw_forecast.json", ts, now)
    assert miss == datetime(2026, 11, 26, 15, 50, tzinfo=tpe).timestamp()
    assert R.missed_run("tw_forecast.json", datetime(2026, 11, 26, 16, 30, tzinfo=tpe).timestamp(), now) is None
    early = datetime(2026, 11, 26, 16, 30, tzinfo=tpe).timestamp()        # inside the 2 h grace: not missed yet
    assert R.missed_run("tw_forecast.json", ts, early) is None
    assert abs(R.tw_hours(ts, now) - (now - ts) / 3600) < 0.01            # 11/26 is a Taiwan trading day: every hour counts
    r = {"real": 19.0, "age": 2.0, "missed": None}
    assert R._ago(r) == "19 小時前（休市不算：2 小時）"


def test_voice_schedule():
    """11-29: Sat 06:30 edition, Sunday 07:35 — only 週六班 14:00 was due (and it was created after its slot): 🟢, not 🟡 at 25 h."""
    from datetime import datetime
    from tools import site_routines as R
    t = lambda *a: datetime(*a, tzinfo=R.TPE).timestamp()  # noqa: E731
    assert R.runs_missed("macro_voice.json", t(2026, 11, 28, 6, 35), t(2026, 11, 29, 7, 35)) == [t(2026, 11, 28, 14, 0)]
    assert R.runs_missed("macro_voice.json", t(2026, 11, 29, 20, 5), t(2026, 11, 30, 10, 0)) == [t(2026, 11, 30, 6, 30)]
    assert len(R.runs_missed("macro_voice.json", t(2026, 11, 27, 20, 5), t(2026, 11, 28, 10, 0))) == 1   # 06:30 only (scans are conditional)
    assert len(R.runs_missed("macro_voice.json", t(2026, 11, 27, 20, 5), t(2026, 11, 28, 22, 0))) == 2   # + Sat 14:00 → 🟡
    assert R.runs_missed("deep.json", t(2026, 11, 27, 20, 5), t(2026, 11, 28, 10, 0)) is None


def test_caught_up():
    """12-05: 財報後解讀 had nothing new (every SEC release already read) → 🟢 idle, not 🟡; one unread release keeps 🟡."""
    import json as _j
    import tempfile as _t
    from pathlib import Path as _P
    from tools import site_routines as R
    with _t.TemporaryDirectory() as tmp:
        p = _P(tmp)
        (p / "earn_after.json").write_text(_j.dumps({"items": [{"sym": "KR", "date": "2026-12-03"}, {"sym": "DG", "date": "2026-12-03"}]}), encoding="utf-8")
        rel = [{"sym": "KR", "date": "2026-12-03", "cal_date": "2026-12-03"}, {"sym": "DG", "date": "2026-12-04", "cal_date": "2026-12-03"}]
        assert R.caught_up(p, rel)
        assert not R.caught_up(p, rel + [{"sym": "CM", "date": "2026-12-03"}])
        assert not R.caught_up(p, [])                        # empty may be a failed fetch
        # 12-07: the yellow light names the unread release, so nobody has to open the run log
        assert R.uncovered(p, rel + [{"sym": "CM", "date": "2026-12-03"}]) == ["CM 12-03"]
        assert R.uncovered(p, []) is None
        # 12-22: a second share class (HEI-A) rides on its base symbol's read; an unread base still counts as missing
        assert R.caught_up(p, rel + [{"sym": "KR-A", "date": "2026-12-03"}])
        assert R.uncovered(p, rel + [{"sym": "BF-B", "date": "2026-12-03"}]) == ["BF-B 12-03"]
    # 12-26: 財報前瞻 has nothing to write when nobody reports in the next 3 days
    cal = {"stale": False, "today_et": "2026-12-26", "days": {"2027-01-05": [{"sym": "STZ", "mcap_b": 23.8, "curated": False}]}}
    assert R.preview_empty(cal, [{"outcome": "x"}]) is True
    assert R.preview_empty(cal, [{"sym": "MU"}]) is False                                  # a written preview still waits for its outcome
    assert R.preview_empty({**cal, "today_et": "2027-01-02"}, []) is False                  # STZ is 3 days away
    assert R.preview_empty({**cal, "stale": True}, []) is None and R.preview_empty({**cal, "days": {}}, []) is None
    test_quiet_since()
    test_stamp_idle()
    test_stamp_idle_date_only()
    test_quota_paused_notes()


def test_quiet_since():
    """12-30: nobody on the list reported between 12-22 and 12-29 → 🟢, not 🔴 「停了」; one unread reporter or an old calendar keeps 🔴."""
    from datetime import datetime
    from tools import site_routines as R
    t = lambda *a: datetime(*a, tzinfo=R.TPE).timestamp()  # noqa: E731
    last, now = t(2026, 12, 23, 7, 10), t(2026, 12, 30, 11, 0)
    days = {f"2026-12-{d}": {"ts": now - 3600, "final": d < 28, "rows": [{"sym": "TINY", "mcap": 1e9}]} for d in (22, 23, 24, 25, 28, 29)}
    assert R.quiet_since(days, last, now, set()) is True
    big = {**days, "2026-12-28": {"ts": now, "final": False, "rows": [{"sym": "BIG", "mcap": 5e10}]}}
    assert R.quiet_since(big, last, now, set()) is False
    assert R.quiet_since(big, last, now, {("BIG", "2026-12-28")}) is True                  # already read
    assert R.quiet_since(days, last, now, set(), ["TINY"]) is False                         # tracked companies count at any size
    assert R.quiet_since({k: v for k, v in days.items() if k != "2026-12-24"}, last, now, set()) is None
    assert R.quiet_since({**days, "2026-12-29": {"ts": now - 5 * 86400, "rows": []}}, last, now, set()) is None
    assert R.quiet_since(days, last - 40 * 86400, now, set()) is None


def test_stamp_idle():
    """12-22: 財報後解讀 ⚠ 偏舊 on a holiday Monday although the routine was caught up; idle is fine for up to 7 days only."""
    import time as _tm
    from tools import site_stamp as S
    k = "after"
    real_get, real_idle = S.SOURCES[k], S._idle_ok
    try:
        for age_h, idle, want_old in ((96, True, False), (96, False, True), (8 * 24, True, True), (10, False, False)):
            ts = _tm.time() - age_h * 3600
            S.SOURCES[k] = real_get[:2] + ((lambda e, ts=ts: (ts, None)),) + real_get[3:]
            S._idle_ok = lambda _k, idle=idle: idle
            html = S.stamp(None, "sec_earn_after", "")
            assert ("⚠" in html) == want_old, (age_h, idle, html)
    finally:
        S.SOURCES[k], S._idle_ok = real_get, real_idle


def test_stamp_idle_date_only():
    """12-27: 財報前瞻 has only a data date; idle excuses it for 7 days, not longer."""
    from datetime import timedelta as _td
    from tools import site_stamp as S
    from wsb.data.econcal import us_today
    k = "preview"
    real_get, real_idle = S.SOURCES[k], S._idle_ok
    try:
        for back, idle, want_old in ((4, True, False), (4, False, True), (9, True, True)):
            d = (us_today() - _td(days=back)).isoformat()
            S.SOURCES[k] = real_get[:2] + ((lambda e, d=d: (None, d)),) + real_get[3:]
            S._idle_ok = lambda _k, idle=idle: idle
            assert ("⚠" in S.stamp(None, "sec_earn_preview", "")) == want_old, (back, idle)
    finally:
        S.SOURCES[k], S._idle_ok = real_get, real_idle


def test_quota_paused_notes():
    """12-27: the notes the quota manager paused on 12-25 were reported 「晚了」 instead of 「暫停中」."""
    import tempfile as _t
    with _t.TemporaryDirectory() as tmp:
        p = Path(tmp)
        (p / "learn.json").write_text(json.dumps({"updated": "2026-12-24 07:50 台北"}), encoding="utf-8")
        st = lambda: {r["file"]: r["st"] for r in R.rows(now=ep("2026-12-27 11:00"), feed_dir=p)}["learn.json"]  # noqa: E731
        assert st() == "late"
        (p / "quota_state_seed.json").write_text(json.dumps({"paused": ["t1"], "rows": [
            {"id": "t1", "name": "WallStreet Sentinel 每日學習筆記（世界大事＋華爾街情資＋術語）"}]}), encoding="utf-8")
        assert st() == "paused"


def test_condensed_schedule():
    """12-11: fewer cloud runs (notes 21:00–03:00 + 06:15, observer and post-earnings once a day): a normal gap stays 🟢,
    a skipped day does not."""
    import tempfile as _t
    with _t.TemporaryDirectory() as tmp:
        p = Path(tmp)
        for f, at in (("sessions.json", "06:40"), ("ai_view.json", "07:10"), ("earn_after.json", "07:20"), ("deep.json", "06:40")):
            (p / f).write_text(json.dumps({"updated": f"2026-12-12 {at} 台北", "items": []}), encoding="utf-8")   # Sat morning
        st = lambda now: {r["file"]: r["st"] for r in R.rows(now=ep(now), feed_dir=p)}  # noqa: E731
        a = st("2026-12-14 21:00")                      # Monday, just before the first note
        assert a["sessions.json"] == a["ai_view.json"] == a["deep.json"] == "ok", a
        assert st("2026-12-15 07:05")["ai_view.json"] == "ok"
        b = st("2026-12-16 12:00")                      # Tuesday and Wednesday mornings both missed
        assert b["sessions.json"] != "ok" and b["ai_view.json"] != "ok", b


def test_weekly_and_monthly_missed():
    """12-09: the Sat 10:10 industry note last wrote 11-28 and the 12-05 run never came — the 168 h gap rule kept it 🟢 until
    12-12, so the 12-08 audit never saw it.  A missed fixed run must turn it 🟡 within hours."""
    import json as _j
    import tempfile as _t
    from pathlib import Path as _P
    from tools import site_routines as R
    t = lambda *a: datetime(*a, tzinfo=R.TPE).timestamp()  # noqa: E731
    ts = R.parse_updated("2026-11-28")                               # date-only stamp → 12:00
    assert R.missed_run("industry_note.json", ts, t(2026, 12, 9, 7, 0)) == t(2026, 12, 5, 10, 10)
    assert R.missed_run("industry_note.json", ts, t(2026, 12, 5, 12, 0)) is None          # inside 6 h grace
    assert R.missed_run("industry_note.json", R.parse_updated("2026-12-05"), t(2026, 12, 9, 7, 0)) is None
    assert R.missed_run("feed.json", R.parse_updated("2026-12-07"), t(2026, 12, 9, 7, 0)) is None
    assert R.missed_run("forecast.json", R.parse_updated("2026-12-07 07:05 台北"), t(2026, 12, 9, 7, 0)) is None
    assert R.missed_run("forecast.json", R.parse_updated("2026-12-07 07:05 台北"), t(2026, 12, 10, 14, 0)) == t(2026, 12, 10, 7, 0)
    # monthly: the 11-28 note counts for the 11-28 12:05 run (date-only 12:00 within slack); the 12-28 run is checked after 12-29 12:05
    nov = R.parse_updated("2026-11-28")
    assert R.monthly_missed("tw_note.json", nov, t(2026, 12, 9, 7, 0)) is None
    assert R.monthly_missed("tw_note.json", nov, t(2026, 12, 29, 13, 0)) == t(2026, 12, 28, 12, 5)
    assert R.monthly_missed("tw_note.json", R.parse_updated("2026-10-28"), t(2026, 12, 9, 7, 0)) == t(2026, 11, 28, 12, 5)
    with _t.TemporaryDirectory() as tmp:
        p = _P(tmp)
        (p / "industry_note.json").write_text(_j.dumps({"updated": "2026-11-28", "notes": []}), encoding="utf-8")
        row = next(r for r in R.rows(t(2026, 12, 9, 7, 0), p) if r["file"] == "industry_note.json")
        assert row["st"] == "late" and row["missed"] == t(2026, 12, 5, 10, 10)


if __name__ == "__main__":
    test_weekly_and_monthly_missed()
    test_tw_calendar_and_missed_run()
    test_voice_schedule()
    test_caught_up()
    print("ok test_tw_calendar_and_missed_run")
