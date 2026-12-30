"""排程健康表 (風險模型): is each cloud-AI card on the site still being written?

Every research_feed/*.json a cloud routine commits carries its own `updated` time.  The card compares that time with the
routine's schedule (EXPECT, copied from the routine's cron — configuration, not market data) and lights:
  🟢 準時   age ≤ 2 × the usual gap
  🟡 晚了   age ≤ 4 × the usual gap
  🔴 停了   older than that, or the file was never written
For US-session routines the weekend hours (Taipei Sat 08:00 → Mon 08:00) are not counted.  Backfill routines that skip the
commit when nothing is new are left out on purpose: an unchanged file there means "nothing to add", not "stopped"."""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from tools.sitekit import T, card, esc

TPE = ZoneInfo("Asia/Taipei")
FEED_DIR = Path(__file__).resolve().parents[1] / "research_feed"
# file, card name (zh, en), usual gap in hours, trading calendar (True / "us" = NYSE days, "tw" = TWSE days, False = every hour)
EXPECT = (
    ("sessions.json", "美股今天怎麼了", "US session notes", 8, True),        # 12-11: 21:00/23:00/01:00/03:00 + the 06:15 merged morning run; longest gap 14 h 45 min
    ("macro_voice.json", "每日總經情勢（口播）", "Daily macro voice", 12, False),
    ("deep.json", "每日深度研判", "Daily deep read", 24, True),        # written by the merged 06:15 morning run on US trading days
    ("learn.json", "每日學習筆記", "Daily learning notes", 24, False),
    ("ai_view.json", "獨立 AI 觀察員", "AI observer", 24, True),        # trading days 07:00, once a day since 12-11 (11-22: weekends were flagged late)
    ("earn_preview.json", "財報前瞻", "Earnings previews", 24, False),
    ("earn_after.json", "財報後解讀", "Post-earnings reads", 24, True),  # 07:07, once a day since 12-11; no reports on weekends, nothing to write (11-22)
    # 11-25 audit P3-16: these three stopped for 7–15 days with no light (earn_after_rest since 11-10)
    ("earn_after_more.json", "財報後解讀（更多公司）", "Post-earnings reads (more)", 48, True),
    ("earn_after_asia.json", "財報後解讀（亞洲）", "Post-earnings reads (Asia)", 48, True),
    ("earn_after_rest.json", "財報後解讀（其他市場）", "Post-earnings reads (rest)", 48, True),
    # event_board.json removed 12-03: no routine writes it (hand-written in sessions; the next 3 days now fill from
    # upcoming.json in tools/site_event_board.auto_events), so its age is not a routine failure.
    ("forecast.json", "一個月預判", "One-month calls", 96, False),
    ("bonds.json", "債市深度判讀", "Bond deep read", 24, True),        # runs Mon–Fri (US)
    ("feed.json", "學術動態", "Research feed", 168, False),
    ("industry_note.json", "產業筆記", "Industry note", 168, False),
    ("tw_forecast.json", "台灣總經展望", "Taiwan macro outlook", 24, "tw"),   # 11-27: Taiwan calendar (US Thanksgiving hid a missed run)  # Mon–Fri 15:40 (added 11-21: the 11-20 run
                                                                                 # stopped at a permission prompt and nothing flagged it)
    ("tw_note.json", "台灣每月分析筆記", "Taiwan monthly note", 31 * 24, False),
    # 12-10: daily 10:47 Taipei, writes only when tools' tenq_queue.json has filings left to read (or the Monday summary)
    ("tenq_deep.json", "10-Q／10-K 深度體檢", "10-Q / 10-K deep read", 48, False),
    # 12-10: daily 11:17 Taipei, writes only when the PC scan (wsb/data/twq.py → tw_qdeep_seed.json) left reports to read
    ("twq_deep.json", "台股季報深度體檢", "Taiwan quarterly deep read", 48, False),
)
LIGHT = {"ok": ("🟢", "準時", "On time"), "late": ("🟡", "晚了", "Late"), "stop": ("🔴", "停了", "Stopped"),
         "never": ("🔴", "從未產出", "Never written"), "wait": ("⚪", "等第一次排程", "Waiting for first run"),
         "done": ("⚪", "補寫完成", "Backfill done"), "paused": ("⚪", "暫停中", "Paused"),
         "idle": ("🟢", "準時（沒有新財報可寫）", "On time (nothing new)")}
# Post-earnings routine commits only when it writes (12-05: 12-04 had no US reports; the run log said every release in
# earn_releases.json was already written, yet the light went 🟡 at 25 h).  When every release on file is already in
# earn_after.json, an old `updated` means "nothing new", not "late".
CAUGHT_UP = {"earn_after.json"}
# 12-10: the 10-Q deep read commits only when the scan (wsb/data/tenq.py) left filings to read.  An empty queue = nothing to write.
def tenq_idle() -> Optional[bool]:
    try:
        from wsb.data import tenq as TQ
        d = TQ.load()
        if not d.get("scan"):                         # no scan on file may be a failed fetch: keep the honest light
            return None
        q = TQ.queue(d)
        return q["n_pending"] == 0 and not q.get("n_radar")
    except Exception:  # noqa: BLE001
        return None


def twq_idle() -> Optional[bool]:
    try:
        from wsb.data import twq as TW
        sd = TW.seed()
        if not sd.get("rows"):                        # no scan relayed yet: keep the honest light
            return None
        return TW.queue(sd)["n_pending"] == 0
    except Exception:  # noqa: BLE001
        return None


# 12-26: 財報前瞻 ran every day of the Christmas week and wrote nothing because nobody reports before 1/5 (run log 12-25), yet
# the light was 🟡 for three days.  Its prompt looks 3 days ahead at companies worth ≥ $20B or on the tracked list.
PREVIEW_AHEAD, PREVIEW_MIN_B = 3, 20


def preview_empty(cal: Dict, items: List[Dict]) -> Optional[bool]:
    """Pure: nothing to preview (earn_cal.json shape) and every written preview already has its outcome; None = cannot tell."""
    from datetime import date
    if cal.get("stale") is not False or not cal.get("days"):      # an old or empty calendar proves nothing
        return None
    lo = date.fromisoformat(cal["today_et"])
    hi = (lo + timedelta(days=PREVIEW_AHEAD)).isoformat()
    due = any(lo.isoformat() <= d <= hi and any(r.get("curated") or (r.get("mcap_b") or 0) >= PREVIEW_MIN_B for r in rs)
              for d, rs in cal["days"].items())
    return not due and all("outcome" in x for x in items)


def preview_idle() -> Optional[bool]:
    try:
        from tools import site_earn_cal as EC
        from wsb.config import DATA_DIR
        from wsb.data.econcal import us_today
        from wsb.data.stocks import universe
        days = json.loads((DATA_DIR / "earn_days.json").read_text(encoding="utf-8"))
        cur = list((universe().get("us") or {}).get("symbols") or {})
        feed = FEED_DIR if (FEED_DIR / "earn_preview.json").exists() else Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed"
        return preview_empty(EC.build(days, us_today(), None, cur), (_load(feed / "earn_preview.json") or {}).get("items") or [])
    except Exception:  # noqa: BLE001
        return None


IDLE_IF = {"tenq_deep.json": tenq_idle, "twq_deep.json": twq_idle, "earn_preview.json": preview_idle}


def uncovered(feed_dir: Path, releases: Optional[List[Dict]] = None) -> Optional[List[str]]:
    """'SYM MM-DD' for SEC results releases on file (earn_releases) with no read in earn_after.json; None = cannot tell.
    12-07: CIBC (12-03) never got a read (its 6-K exhibit was fixed only on 12-06), the routine's run log claimed it was
    covered, and the routine only looks at yesterday/today, so the 🟡 light would have stayed until the next report day."""
    if releases is None:
        try:
            from wsb.data import earn_releases as ERL
            releases = ERL.public().get("items") or []
        except Exception:  # noqa: BLE001
            return None
    if not releases:                                  # nothing on file may be a failed fetch: keep the honest light
        return None
    d = _load(feed_dir / "earn_after.json") or {}
    have = {(str(x.get("sym")), str(x.get("date"))) for x in d.get("items") or [] if isinstance(x, dict)}
    # the routine keys on (sym, date); a read dated the calendar day instead of the filing day still counts.
    # 12-22: HEI-A (HEICO class A) shares HEI's one release; a share class counts as read when its base symbol is.
    def _read(sym: str, r: Dict) -> bool:
        return (sym, str(r.get("date"))) in have or (sym, str(r.get("cal_date"))) in have
    return [f"{r.get('sym')} {str(r.get('date'))[5:]}" for r in releases
            if not _read(str(r.get("sym")), r) and not ("-" in str(r.get("sym")) and _read(str(r.get("sym")).split("-")[0], r))]


def caught_up(feed_dir: Path, releases: Optional[List[Dict]] = None) -> bool:
    """True when every SEC results release the site holds (earn_releases) already has a read in earn_after.json."""
    gap = uncovered(feed_dir, releases)
    return gap is not None and not gap
# 12-30: 🔴 「停了」 on the post-earnings reads (and a DM) although the routine ran every day of the holiday week: no company worth
# ≥ $20B or tracked had reported since its last write, so earn_releases.json was empty, which uncovered() rightly cannot read as
# "nothing new".  The earnings calendar can: it lists who reported each day.
CAL_FRESH_H = 36
QUIET_MAX_D = 21                                      # longer than any gap between reporting seasons: something else is wrong


def quiet_since(days: Dict, last: float, now: float, have: set, extra: Optional[List[str]] = None) -> Optional[bool]:
    """Pure: did nobody on the routine's list report (US calendar, earn_days.json shape) since the file was last written?
    None = the calendar is missing a day or is old, so it proves nothing."""
    from wsb.data import earn_releases as ERL
    us = ZoneInfo("America/New_York")
    d0, d1 = datetime.fromtimestamp(last, us).date(), datetime.fromtimestamp(now, us).date()
    if not 0 <= (d1 - d0).days <= QUIET_MAX_D:
        return None
    for i in range((d1 - d0).days + 1):
        d = d0 + timedelta(days=i)
        v = days.get(d.isoformat())
        if d.weekday() < 5 and (not isinstance(v, dict) or not (v.get("final") or now - float(v.get("ts") or 0) < CAL_FRESH_H * 3600)):
            return None
    # up to yesterday: today's reporters are read the next Taipei morning
    due = ERL.candidates(days, (d1 - timedelta(days=1)).isoformat(), back=(d1 - d0).days - 1, extra=extra) if d1 > d0 else []
    return all((c["sym"], c["date"]) in have for c in due)


def after_quiet(feed_dir: Optional[Path] = None, now: Optional[float] = None) -> Optional[bool]:
    try:
        from wsb.config import DATA_DIR
        from wsb.data.stocks import universe
        d = _load((feed_dir or FEED_DIR) / "earn_after.json") or {}
        ts = _stamp("earn_after.json", d)
        if not ts:
            return None
        have = {(str(x.get("sym")), str(x.get("date"))) for x in d.get("items") or [] if isinstance(x, dict)}
        days = json.loads((DATA_DIR / "earn_days.json").read_text(encoding="utf-8"))
        return quiet_since(days, ts, time.time() if now is None else now, have, list((universe().get("us") or {}).get("symbols") or {}))
    except Exception:  # noqa: BLE001
        return None


# Backfill routines: output file → its backlog.  When every backlog name is already written, skipped or waiting (`later`),
# an old `updated` means "nothing left to add", not "stopped" (11-26: three red lights were finished/paused backfills; the
# US run log said 補寫完成, 1,508 of 1,508).  Key is (mk, sym); US rows have no mk.  earn_after.json counts as written too.
BACKFILL = {"earn_after_more.json": "earn_backlog.json", "earn_after_asia.json": "earn_backlog_asia.json",
            "earn_after_rest.json": "earn_backlog_rest.json"}
# Routines switched off on purpose (configuration, checked with RemoteTrigger get on the date shown).  Shown ⚪ with the
# names still pending instead of 🔴 every day; remove the line when the routine is switched back on.
# Backfills the routine's own run log called finished (configuration, checked on the date shown).  12-12: the US list went
# 🔴 again with 2 of 1,508 "pending" (BAM, UI): they were written by the daily earn_after.json on 11-07, which since 12-11
# keeps only recent reads, so the check lost them.  Value = (backlog size when finished, note); a new backlog re-arms it.
DONE = {"earn_after_more.json": (1508, "2026-12-12 核對：雲端紀錄 11-26「補寫完成」1,508／1,508；BAM、UI 由 11-07 每日財報後解讀寫過")}
PAUSED = {"earn_after_rest.json": "2026-11-10 為省用量額度暫停；台股部分 11-27 起改由程式計算（台股財報頁「全部上市櫃財報速讀」），港股小型股仍暫停"}
# First scheduled run (Taipei) of routines that were (re)set up and have not written their file yet (configuration,
# from the routine's cron).  Before that run + 1 day of grace a missing file is ⚪ waiting, not 🔴.
FIRST_RUN = {"tw_note.json": "2026-11-28 12:05", "tenq_deep.json": "2026-12-11 10:47", "twq_deep.json": "2026-12-11 11:17"}
# Fixed daily runs (configuration, from the scheduled task's cron, Taipei): (calendar, weekdays, HH:MM, grace hours).  The
# gap rule alone tolerates a whole missed day (2 × 24 h); 11-26 the 15:50 Taiwan outlook stopped at a rejected command and
# the table stayed green.  A run due on a trading day that has not written its file `grace` hours later shows 🟡 晚了.
# 12-09: weekly / twice-weekly notes added.  Their flat gap rule stays 🟢 for 2 × 168 h, so the 12-05 Saturday industry note
# that never ran stayed green and the 12-08 full audit (which reads 🟡/🔴 rows) never saw it.  calendar None = every day.
SCHED = {"tw_forecast.json": ("tw", (0, 1, 2, 3, 4), "15:50", 2.0),
         "industry_note.json": (None, (5,), "10:10", 6.0),     # Sat 02:10Z
         "feed.json": (None, (0,), "09:00", 6.0),              # Mon 01:00Z
         "forecast.json": (None, (0, 3), "07:00", 6.0)}        # Mon/Thu 23:00Z the evening before
# Monthly notes (configuration, from the routine's cron, Taipei): file → (day of month, HH:MM, grace hours).
MONTHLY = {"tw_note.json": (28, "12:05", 24.0)}
STAMP_SLACK_S = 1800                                  # date-only stamps read as 12:00; a run at 12:05 that day still counts
GRACE_H = 24
# Routines with many fixed runs a week (configuration, from each routine's cron, Taipei; Mon = 0).  A flat gap cannot fit
# them: weekdays run every ~3 h, the weekend has one 30-hour gap (Sat 14:00 → Sun 20:00).  11-29: the flat 12-hour rule
# flagged 🟡 at 25 h on a Sunday morning when no edition was due.  Light = scheduled runs missed since the file's own time:
# ≤ 1 🟢 (one run can exit with nothing new), 2–3 🟡, ≥ 4 🔴.  Conditional runs are not listed: 數據班 21:45, 加班, and since
# 11-29 the 掃描班 (since 12-11 weekdays 21:30 and 01:30; writes only when tools/voice_scan.py finds a change, user: 「沒有變動，網頁內容不用動」).
WD, MON_SAT = (0, 1, 2, 3, 4), (0, 1, 2, 3, 4, 5)
RUNS = {"macro_voice.json": ((MON_SAT, "06:30"), (WD, "14:10"), (WD, "20:00"), ((5,), "14:00"), ((6,), "20:00"))}
RUN_GRACE_H = 1.5


def runs_missed(name: str, ts: Optional[float], now: float, days: int = 8) -> Optional[List[float]]:
    """Pure-ish: scheduled runs (epoch, oldest first) after the file's own time that are past their grace; None = not listed."""
    sched = RUNS.get(name)
    if not sched or ts is None:
        return None
    d0 = datetime.fromtimestamp(now, TPE).date()
    out = []
    for back in range(days, -1, -1):
        day = d0 - timedelta(days=back)
        for wds, hm in sched:
            if day.weekday() not in wds:
                continue
            hh, mm = (int(x) for x in hm.split(":"))
            run = datetime(day.year, day.month, day.day, hh, mm, tzinfo=TPE).timestamp()
            if ts + 1800 < run and run + RUN_GRACE_H * 3600 <= now:
                out.append(run)
    return sorted(out)


def parse_updated(raw) -> Optional[float]:
    """'YYYY-MM-DD HH:MM 台北', 'YYYY-MM-DDTHH:MM' or a bare date (read as 12:00 Taipei) → epoch."""
    s = str(raw or "").strip().replace("T", " ")
    for fmt, n in (("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            dt = datetime.strptime(s[:n], fmt)
            return (dt.replace(hour=12) if n == 10 else dt).replace(tzinfo=TPE).timestamp()
        except ValueError:
            continue
    return None


def _stamp(name: str, d: Dict) -> Optional[float]:
    if name == "tw_note.json":                        # the monthly note keeps its date on the newest note
        notes = [n for n in d.get("notes") or [] if isinstance(n, dict) and (n.get("date") or n.get("month"))]
        if not notes:                                 # same reading as the note card: newest by date, else month + "-28"
            return None
        n = max(notes, key=lambda n: str(n.get("date") or n.get("month")))
        return parse_updated(n.get("date") or f'{n.get("month")}-28')
    return parse_updated(d.get("updated"))


def _tw_open(d) -> bool:
    try:
        from wsb.data.exchange_cal import tw_closed
        closed = tw_closed()
    except Exception:  # noqa: BLE001
        closed = {}
    return d.weekday() < 5 and d.isoformat() not in closed


def tw_hours(t0: float, t1: float) -> float:
    """Hours between t0 and t1 not counting Taiwan market weekends and TWSE holidays (whole Taipei days)."""
    total, cur = 0.0, datetime.fromtimestamp(t0, TPE)
    end = datetime.fromtimestamp(t1, TPE)
    open_ = {}
    while cur < end:
        nxt = min(end, cur.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
        d = cur.date()
        if d not in open_:
            open_[d] = _tw_open(d)
        if open_[d]:
            total += (nxt - cur).total_seconds() / 3600
        cur = nxt
    return total


def missed_run(name: str, ts: Optional[float], now: float) -> Optional[float]:
    """Pure-ish: the latest scheduled run (epoch) that is past its grace and newer than the file's own time, else None."""
    sc = SCHED.get(name)
    if not sc or ts is None:
        return None
    cal, wds, hm, grace = sc
    hh, mm = (int(x) for x in hm.split(":"))
    d = datetime.fromtimestamp(now, TPE)
    for back in range(0, 8):
        day = (d - timedelta(days=back)).date()
        run = datetime(day.year, day.month, day.day, hh, mm, tzinfo=TPE).timestamp()
        if run + grace * 3600 > now or day.weekday() not in wds or (cal == "tw" and not _tw_open(day)):
            continue
        return run if ts + STAMP_SLACK_S < run else None
    return None


def monthly_missed(name: str, ts: Optional[float], now: float) -> Optional[float]:
    """Pure: the latest monthly run (epoch) past its grace and newer than the file's own time, else None."""
    sc = MONTHLY.get(name)
    if not sc or ts is None:
        return None
    dom, hm, grace = sc
    hh, mm = (int(x) for x in hm.split(":"))
    d = datetime.fromtimestamp(now, TPE)
    y, m = d.year, d.month
    for _ in range(2):                                # this month's run, else last month's
        run = datetime(y, m, dom, hh, mm, tzinfo=TPE).timestamp()
        if run + grace * 3600 <= now:
            return run if ts + STAMP_SLACK_S < run else None
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return None


def weekday_hours(t0: float, t1: float) -> float:
    """Hours between t0 and t1 not counting the US weekend or NYSE holidays as seen from Taipei (Sat 08:00 → Mon 08:00;
    a holiday likewise runs 08:00 → 08:00).  Holidays from the shared calendar (wsb/data/exchange_cal.py, 2026-11-16)."""
    from wsb.data.exchange_cal import us_holidays
    total, cur = 0.0, datetime.fromtimestamp(t0, TPE)
    end = datetime.fromtimestamp(t1, TPE)
    hol = us_holidays(cur.year - 1, end.year)
    while cur < end:
        nxt = min(end, cur.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
        shifted = cur - timedelta(hours=8)            # Sat 08:00 Taipei → Sat 00:00 on the shifted clock
        if shifted.weekday() < 5 and shifted.date().isoformat() not in hol:
            total += (nxt - cur).total_seconds() / 3600
        cur = nxt
    return total


def status(age_h: Optional[float], every_h: float) -> str:
    if age_h is None:
        return "never"
    return "ok" if age_h <= 2 * every_h else "late" if age_h <= 4 * every_h else "stop"


def _load(p: Path) -> Optional[Dict]:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except Exception:  # noqa: BLE001
        return None


def pending(name: str, feed_dir: Path = FEED_DIR) -> Optional[int]:
    """Backlog names a backfill routine has not written, skipped or parked in `later` yet; None = not a backfill or unreadable."""
    bl = BACKFILL.get(name)
    b, o = (_load(feed_dir / bl) if bl else None), _load(feed_dir / name)
    if not isinstance(b, dict):
        return None
    done = DONE.get(name)
    if done and len(b.get("items") or []) == done[0]:   # same backlog the run log called finished; a new list re-arms the light
        return 0
    key = lambda x: (str(x.get("mk") or "us"), str(x.get("sym")))  # noqa: E731
    seen = set()
    for d in (o or {}, _load(feed_dir / "earn_after.json") or {}):
        for k in ("items", "skipped", "later"):
            seen |= {key(x) for x in d.get(k) or [] if isinstance(x, dict)}
    return sum(1 for x in b.get("items") or [] if isinstance(x, dict) and key(x) not in seen)


# 12-10: the quota manager (tools/quota_budget.py) switched 債市判讀 and four voice editions off on 12-09 21:26; the table, the audit
# and the hourly DM all reported 「停了，要看執行紀錄找原因」.  File → routine name; voice edition (first weekday, HH:MM) → its name.
# 12-27: only the bond note was listed, so the notes paused on 12-25 (學習筆記、產業筆記) were reported 「晚了，要看執行紀錄找原因」.
# Values are matched inside the routine's own name.
QUOTA_OF = {"bonds.json": "債市深度判讀", "learn.json": "每日學習筆記", "industry_note.json": "每週產業分析筆記",
            "forecast.json": "一個月總經預判", "feed.json": "每週學術研究動態", "tw_note.json": "台灣每月分析筆記"}
VOICE_OF = {(0, "14:10"): "（午班）", (5, "14:00"): "（週六班", (6, "20:00"): "（週日班"}


def quota_paused(feed_dir: Path = FEED_DIR) -> List[str]:
    """Names of the cloud routines the quota manager has paused right now."""
    q = _load(feed_dir / "quota_state_seed.json") or {}
    ids = set(q.get("paused") or [])
    return [r["name"] for r in q.get("rows") or [] if r.get("id") in ids or r.get("paused_by_quota")]


def rows(now: Optional[float] = None, feed_dir: Path = FEED_DIR) -> List[Dict]:
    now = time.time() if now is None else now
    out = []
    qp = quota_paused(feed_dir)
    for name, zh, en, every, us_days in EXPECT:
        d = _load(feed_dir / name)
        ts = _stamp(name, d) if isinstance(d, dict) else None
        real = None if ts is None else max(0.0, (now - ts) / 3600)
        age = None if ts is None else (tw_hours(ts, now) if us_days == "tw" else weekday_hours(ts, now) if us_days else real)
        st, first, left = status(age, every), None, None
        miss = missed_run(name, ts, now) or monthly_missed(name, ts, now)
        sched = runs_missed(name, ts, now)
        if sched and qp and name == "macro_voice.json":          # editions the quota manager switched off are not missed
            off = {k for k, z in VOICE_OF.items() if any(z in n for n in qp)}
            keep = lambda t: not any(t.strftime("%H:%M") == hm and (t.weekday() == wd or wd == 0) for wd, hm in off)  # noqa: E731
            sched = [x for x in sched if keep(datetime.fromtimestamp(x, TPE))]
        if sched is not None:
            st = "ok" if len(sched) <= 1 else "late" if len(sched) <= 3 else "stop"
            miss = sched[-1] if len(sched) >= 2 else None
        if miss and st == "ok":
            st = "late"
        if st == "never" and name in FIRST_RUN:
            first = parse_updated(FIRST_RUN[name])
            if first and now < first + GRACE_H * 3600:
                st = "wait"
        gap = None
        if st in ("late", "stop") and name in CAUGHT_UP:
            gap = uncovered(feed_dir)
            if st == "late" and gap is not None and not gap:
                st = "idle"
        if st in ("late", "stop") and name in CAUGHT_UP and not gap and after_quiet(feed_dir, now):
            st = "idle"
        if st in ("late", "stop") and name in IDLE_IF and IDLE_IF[name]():
            st = "idle"
        if st != "ok" and name in BACKFILL:
            left = pending(name, feed_dir)
            if left == 0:
                st = "done"
            elif left and name in PAUSED:            # backlog unreadable → keep the red light
                st = "paused"
        why = PAUSED.get(name) if st == "paused" else None
        if st in ("late", "stop") and name in QUOTA_OF and any(QUOTA_OF[name] in n for n in qp):
            st, why = "paused", "額度管家為了不讓本週用量額度用完而暫停；額度回到安全範圍會自動恢復，在那之前卡片是舊的"
        out.append({"file": name, "zh": zh, "en": en, "every": every, "us_days": us_days, "ts": ts, "age": age, "real": real, "missed": miss,
                    "st": st, "first": first, "left": left, "why": why,
                    "n_missed": None if sched is None else len(sched), "gap": gap or None})
    return out


def newest(rs: List[Dict]) -> Optional[float]:
    ts = [r["ts"] for r in rs if r["ts"]]
    return max(ts) if ts else None


def _gap(h: float) -> str:
    return f"{h / 24:.0f} 天" if h >= 48 else f"{h:.0f} 小時"


def _age(h: Optional[float]) -> str:
    if h is None:
        return "—"
    return f"{h / 24:.1f} 天前" if h >= 48 else f"{h:.0f} 小時前" if h >= 1 else "1 小時內"


def _ago(r: Dict) -> str:
    """Real elapsed time first (11-27: 「2 小時前」 next to an 18-hour-old stamp read as a bug); the hours the light uses come
    after it when closed-market hours were left out, and a missed fixed run is named."""
    s = _age(r.get("real", r["age"]))
    if r.get("real") is not None and r["age"] is not None and r["real"] - r["age"] >= 2:
        s += f"（休市不算：{_age(r['age']).replace('前', '')}）"
    if r.get("missed"):
        s += "；錯過 " + datetime.fromtimestamp(r["missed"], TPE).strftime("%m/%d %H:%M") + " 那次"
    return s


def sec_routine_health(eng=None) -> str:
    rs = rows()
    bad = [r for r in rs if r["st"] in ("stop", "never")]
    late = [r for r in rs if r["st"] == "late"]
    if bad:
        lz = f"有 {len(bad)} 張 AI 卡片停了：{'、'.join(r['zh'] for r in bad)}。這些卡片上的內容可能已經過時，看的時候要注意日期。"
        le = f"{len(bad)} AI card(s) stopped updating: " + ", ".join(r["en"] for r in bad) + "."
    elif late:
        lz = f"AI 卡片大致正常，{'、'.join(r['zh'] for r in late)} 比平常晚。"
        le = "AI cards mostly on time; late: " + ", ".join(r["en"] for r in late) + "."
    else:
        n = len([r for r in rs if r["st"] in ("ok", "idle")])
        lz, le = f"{n} 張 AI 卡片都照排程更新。", f"All {n} AI cards are on schedule."
    off = [r for r in rs if r["st"] in ("done", "paused")]
    if off:
        def _off(r: Dict) -> str:
            return "全部寫完" if r["st"] == "done" else "為省額度暫停" if r["left"] is None else f"暫停，還剩 {r['left'] or 0:,} 家"
        lz += "補寫型的" + "、".join(f"{r['zh']}（{_off(r)}）" for r in off) + "沒有新東西要寫，不算停了。"
        le += " Backfills not expected to update: " + ", ".join(r["en"] for r in off) + "."
    wait = [r for r in rs if r["st"] == "wait"]
    if wait:
        lz += f"{'、'.join(r['zh'] for r in wait)}還沒到第一次排程。"
        le += " Not yet due: " + ", ".join(r["en"] for r in wait) + "."
    trs = []
    for r in rs:
        ic, sz, se = LIGHT[r["st"]]
        when = datetime.fromtimestamp(r["ts"], TPE).strftime("%m/%d %H:%M") if r["ts"] else "—"
        if r["st"] == "wait" and r.get("first"):
            when = "第一次排程 " + datetime.fromtimestamp(r["first"], TPE).strftime("%m/%d %H:%M")
        if r["st"] == "paused" and r.get("why"):
            when += f"（{r['why']}）"
        trs.append(f'<tr><td>{T(r["zh"], r["en"])}</td><td>{ic} {T(sz, se)}</td><td class="r">{esc(when)}</td>'
                   f'<td class="r">{esc(_ago(r))}</td><td class="r">{esc(_gap(r["every"]))}'
                   f'{T(("（台股交易日）" if r["us_days"] == "tw" else "（美股交易日）"), " (trading days)") if r["us_days"] else ""}</td></tr>')
    note = T("每張 AI 卡片都由雲端排程定時寫好再上傳，這張表看它們最後一次更新是多久以前，和平常的更新間隔比："
             "不超過 2 倍是準時，2～4 倍是晚了，超過 4 倍或從來沒寫過就是停了；每天固定時間的排程（例如台灣總經展望平日 15:50）錯過一次就顯示晚了；每月一次的排程在第一次執行日之前顯示 ⚪ 等第一次排程。美股卡片不算美股休市時間，台股卡片不算台股休市時間；「距今」是真實經過的時間，括號內是扣掉休市後用來判斷燈號的時間。"
             "補寫型的排程（把一份待補清單一家一家寫完）清單都寫完、或刻意暫停時顯示 ⚪，並寫還剩幾家，不算停了。排程停了常見的原因是帳號用量額度用完，或排程的雲端環境連不到資料來源。",
             "Each AI card is written by a scheduled cloud job. Compared with its usual gap: ≤2× on time, 2–4× late, more or never = stopped. "
             "US cards skip weekends. Backfill jobs that only commit when there is something new are not listed.")
    body = (f'<p class="rimp big2"><b>{T(lz, le)}</b></p>'
            f'<div class="scroll"><table class="mini"><thead><tr><th>{T("卡片", "Card")}</th><th>{T("狀態", "Status")}</th>'
            f'<th class="r">{T("最後更新（台北）", "Last update (Taipei)")}</th><th class="r">{T("距今", "Age")}</th>'
            f'<th class="r">{T("平常間隔", "Usual gap")}</th></tr></thead><tbody>{"".join(trs)}</tbody></table></div>'
            f'<p class="note">{note}</p>')
    body += quota_block(_load(FEED_DIR / "quota_state_seed.json"))
    return card("排程健康表：AI 卡片有沒有照時間更新", "Routine health: are the AI cards on schedule", body, "wide")


QLIGHT = {"normal": ("🟢", "正常"), "save": ("🟡", "省電：已暫停可暫停的排程"), "tight": ("🔴", "緊急：只留核心排程"), "unknown": ("⚪", "還沒有預算")}


def quota_block(q: Optional[Dict]) -> str:
    """額度預算（tools/quota_budget.py，本機「額度管家」排程寫，電腦端接力帶到 research_feed/quota_state_seed.json；2026-12-08 使用者選的第 1 項）。"""
    if not q or not q.get("rows"):
        return ""
    ic, zh = QLIGHT.get(q.get("level"), QLIGHT["unknown"])
    pct = q.get("pct")
    lead = (f"{ic} Claude 額度（估算）：排程一週約用 {q.get('est_min_week', 0):,.0f} 分鐘，"
            + (f"是每週預算的 {pct:.0f}%（預算 {q['budget_min_week']:,.0f} 分鐘，{q.get('budget_src', '')}）。" if pct is not None else "還沒有預算可以比。")
            + f"狀態：{zh}。")
    if q.get("tight_until"):
        lead += f"最近 24 小時有 {q.get('quota_fails_24h', 0)} 個排程因額度失敗，緊急模式到 {q['tight_until'][:16].replace('T', ' ')} UTC（每週重置）。"
    paused = [r for r in q["rows"] if r.get("paused_by_quota") or r["id"] in (q.get("paused") or [])]
    if paused:
        lead += "因額度暫停中：" + "、".join(r["name"] for r in paused[:8]) + "。"
    top = [r for r in q["rows"] if r.get("want")][:6]
    trs = "".join(f'<tr><td>{esc(r["name"][:40])}</td><td class="r">{r["fires_week"]:g}</td><td class="r">{r["run_min"]:g}</td>'
                  f'<td class="r">{r["week_min"]:,.0f}</td><td>{esc({"core": "核心", "pausable": "可暫停", "normal": "一般", "other": "其他專案"}.get(r["tier"], ""))}</td></tr>'
                  for r in top)
    return (f'<p class="rimp"><b>{esc(lead)}</b></p><div class="scroll"><table class="mini"><thead><tr><th>最花額度的排程</th>'
            f'<th class="r">一週幾次</th><th class="r">每次分鐘</th><th class="r">一週分鐘</th><th>層級</th></tr></thead><tbody>{trs}</tbody></table></div>'
            f'<p class="note">{esc(q.get("note", ""))} 更新 {esc(q.get("updated", ""))}。</p>')
