"""總覽頁：重大事件倒數與歷史震幅（FOMC、CPI、非農就業、四巫日）。倒數在瀏覽器裡每分鐘更新；震幅是 1995 年以來與近 3 年
標普 500 在這些日子的收盤對收盤平均漲跌幅（不分方向），和平常的日子比。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from tools.sitekit import T, card

TPE = ZoneInfo("Asia/Taipei")
ET = ZoneInfo("America/New_York")
LINKS = {"fomc": (("聯準會會議日程與聲明", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"),
                  ("記者會直播（聯準會 YouTube）", "https://www.youtube.com/@federalreserve")),
         "cpi": (("BLS CPI 發布時間表", "https://www.bls.gov/schedule/news_release/cpi.htm"),),
         "nfp": (("BLS 就業報告發布時間表", "https://www.bls.gov/schedule/news_release/empsit.htm"),),
         "opex": (("Cboe 交易日曆", "https://www.cboe.com/about/hours/"),)}


def _ev(eng) -> dict:
    try:
        from wsb.analytics import event_clock as EC
        return EC.build(eng)
    except Exception:  # noqa: BLE001
        return {"available": False}


def _cmp(s) -> str:
    if not s:
        return "—"
    r = s["mean"] / s["base_mean"] if s["base_mean"] else 1
    word = "通常比平常晃" if r >= 1.2 else "比平常安靜" if r <= 0.85 else "和平常差不多"
    return f"平均 ±{s['mean']:.2f}%（平常 ±{s['base_mean']:.2f}%），≥1% 的機率 {s['big']:.0f}%（平常 {s['base_big']:.0f}%）・{word}"


EARN_FLOOR, EARN_DAYS = 5e11, 10
POLICY_DAYS = 14                          # licences and pauses are known long ahead: two weeks' notice (12-29)
# 11-18 (user: 「這幾天很重要」): every AI-supply-chain company counts whatever its size — Dell / HP / Marvell report the
# AI-server and custom-chip demand behind NVIDIA's numbers; HP and Marvell were below every floor
AI_EXTRA = ("DELL", "HPQ", "HPE", "MRVL", "SMCI", "ANET", "MU", "AVGO", "AMD", "TSM", "ORCL", "CRWV", "NBIS", "VRT", "ASML",
            "AMAT", "LRCX", "KLAC", "CEG", "VST", "GEV", "ETN")


def ai_syms() -> set:
    try:
        from wsb.analytics.ai_chain import CHAIN
        return {s for _zh, _en, ss in CHAIN for s in ss if "." not in s} | set(AI_EXTRA)
    except Exception:  # noqa: BLE001
        return set(AI_EXTRA)
EARN_TIME = {"after": ((16, 5), "盤後", "after the close"), "pre": ((8, 0), "盤前", "before the open")}


def released_today(et_day: str, rel: dict = None) -> set:
    """Companies whose results filing (8-K item 2.02 / 6-K) is already at the SEC with today's New York date.  The calendar
    only says 盤前 / 盤後, timed as 08:00 / 16:05; Walmart filed at 07:00 on 2026-11-19 and the countdown, the 72-hour list
    and upcoming.json went on saying 「21:00 才公布」 for an hour while another card already showed the release."""
    if rel is None:
        rel = {}
        try:                                    # release text for the analysis routines: {sym, date (filed), cal_date}
            from wsb.data import earn_releases as ERL
            rel.update(ERL.load().get("rel") or {})
        except Exception:  # noqa: BLE001
            pass
        try:                                    # numbers read from the release (各公司最新財報重點): {sym, date (calendar), filed}
            from wsb.data import earn_release as ER1
            rel.update({"n|" + k: {**v, "cal_date": v.get("date"), "date": v.get("filed")} for k, v in ER1.load().items()
                        if isinstance(v, dict)})
        except Exception:  # noqa: BLE001
            pass
    return {str(v.get("sym") or "").upper() for v in rel.values()
            if isinstance(v, dict) and v.get("date") == et_day and v.get("cal_date") == et_day}


PRE_DONE = (9, 30)      # New York cash open: a 「盤前」 report is out by definition once the market has opened


def split_reported(cal: dict, now: datetime, released: set = None) -> dict:
    """美股財報日曆: move today's (New York date) rows out of 「即將公布」 once the company has reported — its results filing
    is at the SEC (released_today), or it was a 盤前 report and the market is already open.  2026-11-19: the 11-19 fix only
    reached the countdown card; at 11:31 New York this table still listed WMT / BABA / PDD / NTES / WSM as upcoming while
    another card showed Walmart's numbers (Gemini SITE-1).  Foreign filers (6-K) are often not in the release cache, hence
    the clock rule.  Moved rows keep an empty EPS (the calendar source fills it later) and carry `just`."""
    et_now = now.astimezone(ET)
    day = et_now.date().isoformat()
    if released is None:
        released = released_today(day)
    opened = (et_now.hour, et_now.minute) >= PRE_DONE
    up, moved = [], []
    for x in cal.get("up") or []:
        if x.get("date") == day and (str(x.get("sym") or "").upper() in released or (x.get("time") == "pre" and opened)):
            moved.append({**x, "just": True})
        else:
            up.append(x)
    return {**cal, "up": up, "past": moved + list(cal.get("past") or [])}


def earn_events(eng, now: datetime, floor: float = EARN_FLOOR, days: int = EARN_DAYS) -> list:
    """Reports of companies worth ≥ $500B in the next 10 days (2026-11-16: NVIDIA, ~6 % of the S&P 500, moves the index
    like a CPI print, so it belongs on this card).  Time: 'after' → 16:05 New York, 'pre' → 08:00, unknown → 16:05 marked 時間未定.
    Implied move and the last four reactions come from the 財報前隱含波動 card's data when it has the company."""
    import json
    from datetime import timedelta
    from wsb.config import DATA_DIR
    try:
        cal = json.loads((DATA_DIR / "earn_days.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    et_now = now.astimezone(ET)
    end = (et_now + timedelta(days=days)).date().isoformat()
    sx = {r.get("sym"): r for r in ((getattr(eng, "sx", None) or {}).get("earn") or []) if isinstance(r, dict)}
    try:
        from wsb.data.stocks import universe
        zh = {k: v[0] for k, v in ((universe().get("us") or {}).get("symbols") or {}).items()}
    except Exception:  # noqa: BLE001
        zh = {}
    out = []
    ai = ai_syms()
    out_today = released_today(et_now.date().isoformat())
    for day, v in sorted(cal.items()):
        if not (et_now.date().isoformat() <= day <= end):
            continue
        for r in (v.get("rows") if isinstance(v, dict) else None) or []:
            if float(r.get("mcap") or 0) < floor and r.get("sym") not in ai:
                continue
            (hh, mm), tz, ten = EARN_TIME.get(r.get("time") or "", ((16, 5), "時間未定", "time n/a"))
            t = datetime.fromisoformat(day).replace(hour=hh, minute=mm, tzinfo=ET)
            if t <= et_now or r.get("sym") in out_today:
                continue
            x = sx.get(r["sym"]) or {}
            # 11-28: BHP sat on 12/1 with no session and no analyst EPS — it reports half-yearly (Feb/Aug), so the vendor row
            # looks like a guessed or non-earnings date.  No time and no estimate → say 日期未確認 instead of a firm countdown.
            unconf = not r.get("time") and not r.get("eps_f")
            if unconf:
                tz, ten = "日期未確認", "date unconfirmed"
            out.append({"key": "earn", "sym": r["sym"], "zh": f"{zh.get(r['sym'], r.get('name') or r['sym'])}財報（{tz}）",
                        "en": f"{r.get('name') or r['sym']} earnings ({ten})", "next": t.isoformat(), "ts": int(t.timestamp()),
                        "days": (t.date() - et_now.date()).days, "mcap": float(r.get("mcap") or 0), "eps_f": r.get("eps_f"),
                        "mv": x.get("mv"), "reacts": x.get("reacts") or [], "avg": x.get("avg"), "exact": bool(r.get("time")),
                        "ai": r["sym"] in ai, "unconf": unconf})
    return out


def ipo_events(now: datetime, days: int = 7) -> list:
    """IPOs about to list (the company's own timetable, or the exchange-registration estimate) — 11-18: Anthropic's
    11/19 listing was in no shared calendar.  Listing trades from the New York open (09:30)."""
    try:
        from datetime import date as _date, timedelta
        from wsb.analytics import ipo as IP
        from wsb.data import ipo_data as I
        v = IP.us_view(I.load(), I.load_px(), None, now.astimezone(ET).date())
    except Exception:  # noqa: BLE001
        return []
    return ipo_rows(v, now, days)


def ipo_rows(v: dict, now: datetime, days: int = 7) -> list:
    """Pending IPOs with a listing day, plus IPOs whose final prospectus (424B4) carries today's New York date while the
    market has not opened yet.  The final prospectus is filed on the first trading day or later, never before it, so before
    09:30 that listing is still ahead.  11-19: Anthropic's 424B4 arrived in the morning, the company moved from 申請中 to
    已定價, and its listing dropped off the 72-hour list an hour before it started trading."""
    from datetime import timedelta
    out = []
    for r in v.get("pending") or []:
        d = r.get("listing") or (r.get("near") if r.get("stage") else None)
        if not d:
            continue
        t = datetime.fromisoformat(d).replace(hour=9, minute=30, tzinfo=ET)
        if not (now < t <= now + timedelta(days=days)):
            continue
        out.append({"sym": r.get("symbol") or "", "zh": f"{r['name']} 上市（{'公司時間表' if r.get('listing') else '估計'}）",
                    "next": t.isoformat(), "exact": bool(r.get("listing"))})
    today = now.astimezone(ET).date().isoformat()
    for r in v.get("recent") or []:
        if r.get("priced") != today:
            continue
        t = datetime.fromisoformat(today).replace(hour=9, minute=30, tzinfo=ET)
        if now < t:
            out.append({"sym": r.get("sym") or "", "zh": f"{r['name']} 上市（已定價，今天開盤掛牌）", "next": t.isoformat(), "exact": True})
    return out


def index_events(now: datetime, days: int = 14) -> list:
    """Index rebalance days from 被迫進出的錢 (rule-derived, checked against past closing volume) in the next `days` days.
    MSCI / Taiwan 50 trade at the Taiwan close (13:30 Taipei); S&P / Russell at the New York close.  The S&P rebalance shares
    its day with quad witching, which this card already shows, so it is folded into that tile instead of a second one."""
    try:
        from wsb.data import forced_flows as FF
        v = FF.view()
    except Exception:  # noqa: BLE001
        return []
    med = v.get("past_med") or {}
    out = []
    for e in v.get("events") or []:
        if e["kind"] == "sp":
            continue
        if e["kind"] in ("msci", "tw50"):
            d = e.get("tw_date") or e["date"]
            t = datetime.fromisoformat(d).replace(hour=13, minute=30, tzinfo=TPE)
        else:
            t = datetime.fromisoformat(e["date"]).replace(hour=16, minute=0, tzinfo=ET)
        if not (now < t <= now + timedelta(days=days)):
            continue
        zh = FF.KIND[e["kind"]][0] + ("（台股收盤調整）" if e["kind"] in ("msci", "tw50") else "（美股收盤調整）")
        out.append({"key": "index", "kind": e["kind"], "zh": zh, "en": FF.KIND[e["kind"]][1], "next": t.isoformat(), "ts": int(t.timestamp()),
                    "days": (t.astimezone(TPE).date() - now.astimezone(TPE).date()).days, "med": med.get(e["kind"])})
    return out


def _index_tile(r: dict) -> str:
    t = datetime.fromisoformat(r["next"])
    tp = t.astimezone(TPE)
    return (f'<div class="ect"><div class="ecn">{T(r["zh"], r["en"])}</div>'
            f'<div class="ecc" data-ts="{r["ts"]}">{r["days"]} {T("天", "d")}</div>'
            f'<div class="small muted">{T("台北", "Taipei")} {tp:%m-%d %H:%M}</div>'
            + (f'<div class="small">過去同一種日子，收盤成交量是平常的 {r["med"]:.1f} 倍（指數基金被迫在收盤買賣）</div>' if r.get("med") else "")
            + '<div class="small"><a href="#forced">被迫進出的錢</a></div></div>')


def cap_txt(v: float) -> str:
    """Market value in words: ≥ $1T in 兆, below in 億 (11-18: HP showed 「市值約 0.0 兆美元」 once small AI-chain names joined)."""
    return f"{v / 1e12:.1f} 兆美元" if v >= 1e12 else f"{v / 1e8:,.0f} 億美元"


def _why(r: dict) -> str:
    """Only the very large reports move the whole index; a small AI-chain name matters for the supply chain."""
    if r.get("mcap", 0) >= EARN_FLOOR:
        return "公布後常牽動整個大盤與台股供應鏈"
    return "AI 供應鏈公司：公布的訂單與財測常牽動同一條鏈上的台股供應商" if r.get("ai") else "公布後可能牽動同類股"


def _earn_tile(r: dict) -> str:
    et = datetime.fromisoformat(r["next"])
    tp = et.astimezone(TPE)
    when = (f'{T("美東", "ET")} {et:%m-%d}{" 收盤後" if "盤後" in r["zh"] else " 開盤前" if "盤前" in r["zh"] else ""}'
            f'・{T("台北", "Taipei")} {tp:%m-%d} {"清晨 " if 0 <= tp.hour < 8 else ""}{tp:%H:%M} 起')
    bits = []
    if r.get("mv") is not None:
        bits.append(f"選擇權預估公布後兩天 ±{r['mv']:.1f}%")
    if r.get("reacts"):
        bits.append("過去 4 次 " + "、".join(f"{v:+.1f}%" for v in r["reacts"]))
    if r.get("eps_f"):
        bits.append(f"每股盈餘預期 {r['eps_f']} 美元")
    return (f'<div class="ect"><div class="ecn">{T(r["zh"], r["en"])}</div>'
            f'<div class="ecc" data-ts="{r["ts"]}">{r["days"]} {T("天", "d")}</div>'
            f'<div class="small muted">{when}</div>'
            + (f'<div class="small">{"；".join(bits)}</div>' if bits else "")
            + ('<div class="small muted">日曆上沒有公布時段，也沒有分析師每股盈餘預估，這天可能是日曆商推估的，以公司公告為準</div>' if r.get("unconf") else "")
            + f'<div class="small muted">{("市值約 " + cap_txt(r["mcap"]) + "，") if r.get("mcap") else ""}{_why(r)}</div></div>')


def _deadline_tile(r: dict) -> str:
    et = datetime.fromisoformat(r["et"])
    return (f'<div class="ect"><div class="ecn">{T(r["zh"], r["sym"] + " extended " + r["form"][3:] + " deadline (approx.)")}</div>'
            f'<div class="ecc" data-ts="{r["ts"]}">{r["days"]} {T("天", "d")}</div>'
            f'<div class="small muted">{T("美東", "ET")} {et:%m-%d}・{T("台北", "Taipei")} {et.replace(tzinfo=ET).astimezone(TPE):%m-%d %H:%M}</div>'
            f'<div class="small">{T(r["filed"] + " 申請延期（" + r["form"] + "）；SEC 規則：延期後 " + str(NT_GRACE_DAYS[r["form"]]) + " 個日曆天內交出算準時。可能提早交；逾期沒交通常代表問題比延期時說的大。", "")}</div>'
            f'<div class="small"><a href="{r["src"]}" target="_blank" rel="noopener">{T("SEC 規則 12b-25 原文", "Rule 12b-25")}</a></div></div>')


def bill_items(now: datetime, days: int) -> list:
    """12-24: a bill on the president's desk has a constitutional deadline (S.6088, chip exports: 1/1) and no list showed it."""
    try:
        from wsb.data import bill_watch as BW
        return BW.items(now, days)
    except Exception:  # noqa: BLE001
        return []


def _bill_tile(r: dict) -> str:
    from wsb.data import bill_watch as BW
    et = datetime.fromisoformat(r["et"])
    return (f'<div class="ect"><div class="ecn">{T(r["zh"], "Deadline for the president to sign or veto")}</div>'
            f'<div class="ecc" data-ts="{r["ts"]}">{r["days"]} {T("天", "d")}</div>'
            f'<div class="small muted">{T("美東", "ET")} {et:%m-%d %H:%M}・{T("台北", "Taipei")} {r["tpe"][5:]}</div>'
            f'<div class="small">{T(r["presented"][5:].replace("-", "/") + " 送交總統。" + BW.RULE_ZH + "。可能提早簽或否決。", "")}</div>'
            + (f'<div class="small"><b>{T(r["said"], "")}</b> <a href="{r["said_url"]}" target="_blank" rel="noopener">{T("報導", "report")}</a></div>' if r.get("said") else "")
            + f'<div class="small"><a href="{r["src"]}" target="_blank" rel="noopener">{T("國會官方紀錄", "congress.gov")}</a></div></div>')


def policy_date_items(now: datetime, days: int) -> list:
    """12-26: one-year licences that run out (Samsung / SK hynix China fabs, 12/31) — dates no official calendar carries."""
    try:
        from wsb.data import policy_dates as PD
        rows = PD.items(now.astimezone(TPE), days)
    except Exception:  # noqa: BLE001
        return []
    try:                                                    # 12-29: a result several outlets already report
        from wsb.analytics import threads as TH
        from wsb.data import policy_watch as PW
        news, by = TH.load_archive(), {"date:" + r["key"]: r for r in PD.load()}
        for x in rows:
            f = PW.found(by.get(x["key"]) or {}, news, now.timestamp())
            if f:
                x["said"], x["said_url"] = PW.line_zh(f), f.get("url")
    except Exception:  # noqa: BLE001
        pass
    return rows


def policy_date_tiles(now: datetime) -> list:
    out = []
    for x in policy_date_items(now, POLICY_DAYS):
        end = datetime.fromisoformat(x["tpe"]).replace(tzinfo=TPE)
        out.append({**x, "pkey": x["key"], "key": "policy_date", "ts": int(end.timestamp()), "days": (end.date() - now.astimezone(TPE).date()).days})
    return out


def _policy_date_tile(r: dict) -> str:
    from html import escape
    return (f'<div class="ect"><div class="ecn">{T(escape(r["zh"]), "Licence or policy deadline")}</div>'
            f'<div class="ecc" data-ts="{r["ts"]}">{r["days"]} {T("天", "d")}</div>'
            f'<div class="small muted">{T(r["tpe"][5:10] + " 到期（" + ("官方日期" if r["official"] else "日期來自報導") + "）・" + r["checked"][5:] + " 核對", "")}</div>'
            + (f'<div class="small"><b>{T(escape(r["said"]), "")}</b> <a href="{escape(r.get("said_url") or r["src"])}" target="_blank" rel="noopener">{T("報導", "report")}</a></div>' if r.get("said") else "")
            + f'<div class="small">{T(escape(r["why"]), "")}</div>'
            f'<div class="small"><a href="{escape(r["src"])}" target="_blank" rel="noopener">{T(escape(r["src_zh"]), "source")}</a></div></div>')


def minutes_tiles(eng, now: datetime) -> list:
    """12-26: the FOMC minutes of the December hike (12/30 14:00 New York) were in no countdown."""
    out = []
    for x in econ_items(eng, now, EARN_DAYS, set()):
        if x.get("key") == "minutes":
            et = datetime.fromisoformat(x["et"]).replace(tzinfo=ET)
            out.append({**x, "ts": int(et.timestamp()), "days": (et.astimezone(TPE).date() - now.astimezone(TPE).date()).days})
    return out


CN_WHY = {"cn_pmi": "問工廠採購人員這個月比上個月好還是差：50 以上＝擴張，50 以下＝收縮。中國是台灣很大的出口市場，數字轉弱時，原物料與港股常先反應。",
          "cn_activity": "工廠產量、民眾消費和投資一次公布，看中國景氣是靠工廠還是靠內需撐著。",
          "cn_cpi": "物價年增率接近或低於 0，代表需求弱、廠商只能降價搶單。"}


def cn_tiles(now: datetime, d: dict = None) -> list:
    """12-27: China's official PMI (12/31 09:30) was in no countdown (wsb/data/cn_relcal, the statistics office's own table)."""
    try:
        from wsb.data import cn_relcal as CN
        rows = [x for x in CN.items(now, EARN_DAYS, d) if not x.get("date_only")]
    except Exception:  # noqa: BLE001
        return []
    out = []
    for x in rows:
        tp = datetime.fromisoformat(x["tpe"]).replace(tzinfo=TPE)
        out.append({**x, "stat": x["key"], "key": "cn_stat", "ts": int(tp.timestamp()), "days": (tp.date() - now.astimezone(TPE).date()).days})
    return out


def _cn_tile(r: dict) -> str:
    from html import escape
    last = ""
    if r["stat"] == "cn_pmi":
        try:
            from wsb.data import cn_pmi as CP
            pv = CP.view()
            last = f'<div class="small">{T("上次", "Last")}（{int(pv["ym"][5:])} 月）：{pv["cur"]["mfg"]:.1f}</div>' if pv else ""
        except Exception:  # noqa: BLE001
            last = ""
    return (f'<div class="ect"><div class="ecn">{T(escape(r["zh"]), "China data")}</div>'
            f'<div class="ecc" data-ts="{r["ts"]}">{r["days"]} {T("天", "d")}</div>'
            f'<div class="small muted">{T("台北", "Taipei")} {r["tpe"][5:]}</div>'
            f'{last}<div class="small">{T(CN_WHY.get(r["stat"], ""), "")}</div>'
            f'<div class="small"><a href="{escape(r["src"])}" target="_blank" rel="noopener">{T("中國國家統計局發布日程（預定，可能調整）", "NBS calendar")}</a></div></div>')


def _minutes_tile(r: dict) -> str:
    et = datetime.fromisoformat(r["et"])
    return (f'<div class="ect"><div class="ecn">{T("聯準會會議紀錄公布", "FOMC minutes")}</div>'
            f'<div class="ecc" data-ts="{r["ts"]}">{r["days"]} {T("天", "d")}</div>'
            f'<div class="small muted">{T("美東", "ET")} {et:%m-%d %H:%M}・{T("台北", "Taipei")} {r["tpe"][5:]}</div>'
            f'<div class="small">{T("上一次利率會議的討論細節：看有多少委員擔心通膨、委員之間的分歧有多大。沒有新的利率決定，影響通常比決議日小。", "Detail of the last meeting’s debate.")}</div>'
            f'<div class="small"><a href="https://www.federalreserve.gov/newsevents/calendar.htm" target="_blank" rel="noopener">{T("聯準會官方行事曆", "Fed calendar")}</a></div></div>')


def sec_event_clock(eng) -> str:
    ev = _ev(eng)
    earn = earn_events(eng, datetime.now(TPE))
    idx = index_events(datetime.now(TPE))
    now = datetime.now(TPE)
    dl = [{**d, "key": "sec_deadline", "ts": int(datetime.fromisoformat(d["et"]).replace(tzinfo=ET).timestamp()),
           "days": (datetime.fromisoformat(d["et"]).replace(tzinfo=ET).astimezone(TPE).date() - now.date()).days}
          for d in deadline_items(now, EARN_DAYS)]
    dl += [{**d, "key": "bill", "ts": int(datetime.fromisoformat(d["et"]).replace(tzinfo=ET).timestamp()),
            "days": (datetime.fromisoformat(d["et"]).replace(tzinfo=ET).astimezone(TPE).date() - now.date()).days}
           for d in bill_items(now, EARN_DAYS)]
    dl += minutes_tiles(eng, now) + policy_date_tiles(now) + cn_tiles(now)
    if not ev.get("available") and not earn and not idx and not dl:
        return ""
    tiles = ""
    for r in sorted([x for x in ev.get("events") or [] if x.get("ts")] + earn + idx + dl, key=lambda x: x["ts"]):
        if r.get("key") == "sec_deadline":
            tiles += _deadline_tile(r)
            continue
        if r.get("key") == "bill":
            tiles += _bill_tile(r)
            continue
        if r.get("key") == "minutes":
            tiles += _minutes_tile(r)
            continue
        if r.get("key") == "cn_stat":
            tiles += _cn_tile(r)
            continue
        if r.get("key") == "policy_date":
            tiles += _policy_date_tile(r)
            continue
        if r.get("key") == "earn":
            tiles += _earn_tile(r)
            continue
        if r.get("key") == "index":
            tiles += _index_tile(r)
            continue
        et = datetime.fromisoformat(r["next"])
        tp = et.astimezone(TPE)
        a, rc = r.get("all"), r.get("recent")
        tiles += (f'<div class="ect"><div class="ecn">{T(r["zh"], r["en"])}</div>'
                  f'<div class="ecc" data-ts="{r["ts"]}">{r["days"]} {T("天", "d")}</div>'
                  f'<div class="small muted">{T("美東", "ET")} {et:%m-%d %H:%M}・{T("台北", "Taipei")} {tp:%m-%d %H:%M}</div>'
                  + (f'<div class="small">{T(str(a.get("since") or "1995") + " 年以來（" + str(a["n"]) + " 次）", "Since " + str(a.get("since") or "1995"))}：{T(_cmp(a), "")}</div>' if a else "")
                  + (f'<div class="small muted">{T("近 3 年（" + str(rc["n"]) + " 次）", "Last 3 years")}：{T(_cmp(rc), "")}</div>' if rc else "")
                  + '<div class="small">' + "・".join(f'<a href="{u}" target="_blank" rel="noopener">{T(z, "")}</a>' for z, u in LINKS.get(r["key"], ())) + "</div>"
                  + "</div>")
    if not tiles:
        return ""
    note = T("震幅＝標普 500 在事件當天收盤對前一天收盤的漲跌幅絕對值，不分方向；CPI、非農在美東 8:30 開盤前公布，FOMC 在 14:00 公布，所以都看當天。"
             f"日期：聯準會會議日、FRED 官方發布日（含已排定日期）、四巫日按交易所規則推算；市值 {EARN_FLOOR / 1e8:,.0f} 億美元以上的公司財報讀網站的財報日曆（盤後以美東 16:05 計，實際以公司公告為準）。這是歷史上波動有多大的統計，不預測方向，也不是投資建議。",
             "Absolute S&P 500 close-to-close move on the event day vs all days. Historical, not a forecast.")
    body = f'<div class="ecg">{tiles}</div><p class="note">{note}</p>'
    return card("重大事件倒數：下一個會讓市場晃的日子", "Countdown to the next market-moving events", body, "wide",
                sub=f"聯準會、CPI、非農、四巫日、指數調整日，以及市值 {EARN_FLOOR / 1e8:,.0f} 億美元以上的公司財報")


CSS = (".ecg{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}"
       ".ect{padding:10px 12px;border:1px solid var(--bd);border-radius:10px;background:var(--wash);display:flex;flex-direction:column;gap:3px;min-width:0}"
       ".ecn{font-weight:700;font-size:13.5px}.ecc{font-size:22px;font-weight:800;line-height:1.2}")
JS = r"""
(function(){function tick(){var now=Date.now()/1000;document.querySelectorAll('.ecc[data-ts]').forEach(function(e){var s=+e.dataset.ts-now,en=document.documentElement.lang==='en';
 if(s<-43200){e.textContent=en?'passed (page not rebuilt yet)':'已過（頁面尚未重建）';return;}
 if(s<=0){e.textContent=en?'now / just out':'進行中／剛公布';return;}var d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);
 e.textContent=en?(d+'d '+h+'h '+m+'m'):(d+' 天 '+h+' 小時 '+m+' 分');});}tick();setInterval(tick,60000);})();
"""


ECON_MIN_IMP = 2      # ★★ and up from the econ calendar (本週重要經濟數據): PCE, GDP, PPI, retail, ISM, JOLTS, FOMC minutes …


def released_list(eng, now: datetime, rel: set = None) -> list:
    """11-19 evening: macro_voice wrote 「今晚九點公布」 at 20:01 for reports already filed.  What is already out today (New York
    date): results filings at the SEC (released_today) and econ-calendar rows marked released, each with its time when known."""
    et_now = now.astimezone(ET)
    day = et_now.strftime("%Y-%m-%d")
    syms = released_today(day) if rel is None else rel
    out = []
    try:
        from wsb.data.stocks import universe
        names = {k: v[0] for k, v in ((universe().get("us") or {}).get("symbols") or {}).items()}
    except Exception:  # noqa: BLE001
        names = {}
    try:                                        # names the tracked list lacks (RY, CM, KR…): the earnings calendar's own row name
        import json
        import re
        from wsb.config import DATA_DIR
        cal = json.loads((DATA_DIR / "earn_days.json").read_text(encoding="utf-8"))
        en = {r.get("sym"): re.sub(r"\s*\(The\)$", "", str(r.get("name") or "")) for r in ((cal.get(day) or {}).get("rows") or [])}
    except Exception:  # noqa: BLE001
        en = {}
    for s in sorted(syms):
        out.append({"kind": "earnings", "sym": s, "zh": names.get(s) or en.get(s) or s})
    for e in (getattr(eng, "econ_view", None) or {}).get("events") or []:
        if not e.get("released") or not e.get("utc"):
            continue
        try:
            t = datetime.fromisoformat(str(e["utc"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if t.astimezone(ET).strftime("%Y-%m-%d") == day and t <= now:
            out.append({"kind": "macro", "key": e.get("key"), "zh": e.get("zh"), "tpe": t.astimezone(TPE).strftime("%Y-%m-%d %H:%M"),
                        **({"actual": e.get("actual")} if e.get("actual") is not None else {})})
    return out


def econ_items(eng, now: datetime, days: int, have: set) -> list:
    """11-23: upcoming.json carried only the countdown's FOMC/CPI/NFP/witching, so in Thanksgiving week it showed no macro event
    while 總經 already had PCE and GDP (11-25 21:30 Taipei) with previews — the voice routines read this file.  Add the econ
    calendar's unreleased ★★+ releases inside the window, skipping ones the countdown already gave."""
    ev = getattr(eng, "econ_view", None) or {}
    if not ev.get("available"):
        return []
    lo, hi = now.astimezone(TPE), now.astimezone(TPE) + timedelta(days=days)
    out = []
    for e in ev.get("events") or []:
        if e.get("released") or (e.get("imp") or 0) < ECON_MIN_IMP or not e.get("utc"):
            continue
        try:
            t = datetime.fromisoformat(str(e["utc"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        et = t.astimezone(ET)
        if not (lo <= t <= hi) or (e.get("key"), et.strftime("%Y-%m-%d")) in have:
            continue
        have.add((e.get("key"), et.strftime("%Y-%m-%d")))
        out.append({"kind": "macro", "key": e.get("key"), "zh": e.get("zh"), "et": et.strftime("%Y-%m-%dT%H:%M"),
                    "tpe": t.astimezone(TPE).strftime("%Y-%m-%d %H:%M"), "imp": e.get("imp")})
    return out


def jp_items(now: datetime, days: int, boj: dict = None) -> list:
    """12-16: the BOJ's 12/18 rate decision (a possible hike; yen carry trades and Japanese chip stocks react) was in neither
    the countdown nor upcoming.json.  Dates come from the BOJ's own schedule table (wsb/data/boj_meetings); the decision time
    is not fixed, so the row carries the date only."""
    from datetime import date as _date
    try:
        if boj is None:
            from wsb.data import boj_meetings as BM
            boj = BM.refresh()
        from wsb.data import boj_meetings as BM
        nd = BM.next_decision(boj, now.date())
        if nd and _date.fromisoformat(nd["date"]) <= (now + timedelta(days=days)).date():
            return [{"kind": "jp_macro", "key": "boj", "zh": "日本央行利率決策（會議最後一天公布，時間不固定）", "et": "",
                     "tpe": nd["date"] + " 23:58", "date_only": True, "src": nd["url"]}]
    except Exception:  # noqa: BLE001
        pass
    return []


def tw_items(now: datetime, days: int, irs: dict = None, cbc: dict = None, tw50: set = None) -> list:
    """11-29: upcoming.json had no Taiwan event.  The central bank's meeting (its own published schedule, wsb/data/cbc_meetings)
    and every 自辦法說 of a 台灣 50 company in the window (公開資訊觀測站法人說明會一覽表, PC relay seed in the cloud).
    The bank's decision time is not in the notice, so its row carries the date only."""
    from datetime import date as _date
    out, end = [], (now + timedelta(days=days)).date()
    try:
        if cbc is None:
            from wsb.data import cbc_meetings as CM
            cbc = CM.refresh()
        from wsb.data import cbc_meetings as CM
        nm = CM.next_meeting(cbc, now.date())
        if nm and _date.fromisoformat(nm["date"]) <= end:
            out.append({"kind": "tw_macro", "key": "cbc", "zh": "台灣央行理監事會（利率決策）", "et": "", "tpe": nm["date"] + " 23:59",   # sorts last that day, stays listed all day
                        "date_only": True, "src": nm["url"]})
    except Exception:  # noqa: BLE001
        pass
    try:
        if irs is None:
            from wsb.data import tw_irs as I
            irs = I.refresh()
        if tw50 is None:
            from wsb.data import tw_desk as D
            tw50 = set(D.universe(D.load()).get("tw50") or [])
        for r in irs.get("rows") or []:
            if r.get("kind") != "自辦法說" or r.get("code") not in tw50:
                continue
            if not (now.date().isoformat() <= r["date"] <= end.isoformat()):
                continue
            hm = r.get("time") if len(str(r.get("time") or "")) == 5 else "00:00"
            tp = datetime.fromisoformat(f"{r['date']} {hm}").replace(tzinfo=TPE)
            out.append({"kind": "tw_conf", "sym": r["code"], "zh": f"{r['name']} 法說會", "et": tp.astimezone(ET).strftime("%Y-%m-%d %H:%M"),
                        "tpe": tp.strftime("%Y-%m-%d %H:%M"), "place": r.get("place") or ""})
    except Exception:  # noqa: BLE001
        pass
    return out


# 12-21 (Gemini Q116): the 12/21–12/25 list showed only BHP, PCE and GDP although the Taiwan official release calendar
# (wsb/data/tw_relcal, 主計總處預告發布時間表) had 11 月外銷訂單 12/22 16:00 and the exchange calendar had the US 12/24 early
# close and the 12/25 closures.  Market-moving Taiwan releases, matched by a phrase in the calendar's own item name.
TW_STAT_KEYS = (("外銷訂單", "tw_orders", "台灣{m}外銷訂單（經濟部）"), ("海關進出口", "tw_trade", "台灣{m}進出口貿易（財政部）"),
                ("進出口貿易", "tw_trade", "台灣{m}進出口貿易（財政部）"), ("工業生產統計", "tw_ip", "台灣{m}工業生產（經濟部）"),
                ("景氣對策信號", "tw_signal", "台灣{m}景氣對策信號（國發會）"), ("消費者物價", "tw_cpi", "台灣{m}消費者物價（主計總處）"))


def tw_stat_items(now: datetime, days: int, rel: dict = None) -> list:
    from datetime import date as _date
    try:
        if rel is None:
            from wsb.data import tw_relcal as R
            rel = R.refresh()
        items = (rel or {}).get("items") or {}
    except Exception:  # noqa: BLE001
        return []
    lo, hi = now.astimezone(TPE), now.astimezone(TPE) + timedelta(days=days)
    out, seen = [], set()
    for name, v in sorted(items.items()):
        hit = next((k for k in TW_STAT_KEYS if k[0] in name), None)
        if not hit:
            continue
        for day, info in sorted((v.get("dates") or {}).items()):
            hm = info.get("time") if re.fullmatch(r"\d{2}:\d{2}", str(info.get("time") or "")) else "16:00"
            try:
                tp = datetime.fromisoformat(f"{day} {hm}").replace(tzinfo=TPE)
            except ValueError:
                continue
            if not (lo <= tp <= hi) or (hit[1], day) in seen:
                continue
            seen.add((hit[1], day))
            per = info.get("period")
            out.append({"kind": "tw_stat", "key": hit[1], "zh": hit[2].format(m=f" {int(per[5:])} 月" if per else ""),
                        "et": tp.astimezone(ET).strftime("%Y-%m-%dT%H:%M"), "tpe": tp.strftime("%Y-%m-%d %H:%M"),
                        **({"by": True} if info.get("by") else {}), "src": "https://www.stat.gov.tw/News_NoticeCalendar.aspx?n=3717"})
    return out


def market_items(now: datetime, days: int, tw_closed: dict = None) -> list:
    """US full closures and 13:00 New York early closes (exchange rules), and Taiwan closures (TWSE's own holiday table)."""
    from wsb.data import exchange_cal as X
    t0 = now.astimezone(TPE)
    d0, d1 = t0.date(), (t0 + timedelta(days=days)).date()
    out = []
    try:
        hol = X.us_holidays(d0.year, d1.year)
        for day, why in sorted(X.us_early(d0.year, d1.year, hol).items()):
            if d0.isoformat() <= day <= d1.isoformat():
                y, m, dd = map(int, day.split("-"))
                t = datetime(y, m, dd, *X.US_EARLY, tzinfo=ET)
                out.append({"kind": "market", "key": "us_early", "zh": f"美股提早收盤（{why}，紐約 13:00）",
                            "et": t.strftime("%Y-%m-%dT%H:%M"), "tpe": t.astimezone(TPE).strftime("%Y-%m-%d %H:%M")})
        for day, why in sorted(hol.items()):
            if d0.isoformat() <= day <= d1.isoformat():
                out.append({"kind": "market", "key": "us_closed", "zh": f"美股休市（{X.BOND_ZH.get(why.replace(' (observed)', ''), why)}）", "et": day + "T00:00",
                            "tpe": day + " 21:30", "date_only": True})
    except Exception:  # noqa: BLE001
        pass
    try:
        twc = X.tw_closed() if tw_closed is None else tw_closed
        for day, why in sorted((twc or {}).items()):
            if d0.isoformat() <= day <= d1.isoformat() and _date_wd(day) < 5:
                out.append({"kind": "market", "key": "tw_closed", "zh": f"台股休市（{why}）", "et": "", "tpe": day + " 09:00",
                            "date_only": True})
    except Exception:  # noqa: BLE001
        pass
    return out


def _date_wd(day: str) -> int:
    from datetime import date as _date
    return _date.fromisoformat(day).weekday()


# 12-08: NVIDIA's NT 10-Q (12-04) promised the 10-Q "within the extension period", and the 72-hour list never showed when
# that runs out.  SEC Rule 12b-25(b) (17 CFR 240.12b-25, checked 2026-12-08): the late report counts as on time if filed
# within 5 calendar days (10-Q) / 15 calendar days (10-K) after its due date; the notice itself is due one business day after.
# The original due date is not in the notice, so the deadline is counted from the notice's filing date and labelled 約.
NT_GRACE_DAYS = {"NT 10-Q": 5, "NT 10-K": 15}
NT_RULE_URL = "https://www.law.cornell.edu/cfr/text/17/240.12b-25"


def _filed_since(cik, form: str, day: str) -> bool:
    """Has the late report (10-Q / 10-K) reached EDGAR since the notice?  12-10: NVIDIA filed 12-09 16:41 ET and the tile still
    counted down.  Unreadable = not filed, so the tile stays."""
    import os
    if not cik or os.environ.get("WSB_OFFLINE"):
        return False
    try:
        import requests
        from wsb.data.earnings_data import SEC_HDR
        r = requests.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=SEC_HDR, timeout=15)
        rec = (r.json().get("filings") or {}).get("recent") or {}
        return any(f == form and d >= day for f, d in zip(rec.get("form") or [], rec.get("filingDate") or []))
    except Exception:  # noqa: BLE001
        return False


def deadline_items(now: datetime, days: int, scan: dict = None, tracked: set = None, filed=_filed_since) -> list:
    """Extended-deadline dates of tracked companies' late-filing notices (SEC full-text scan, distress radar cache)."""
    from datetime import date as _date
    try:
        if scan is None:
            from wsb.data import distress_data as DD
            scan = DD._jload(DD.F_SCAN, {})
        if tracked is None:
            from wsb.data.stocks import universe
            tracked = set(((universe().get("us") or {}).get("symbols") or {}).keys())
    except Exception:  # noqa: BLE001
        return []
    out, seen = [], set()
    today, end = now.astimezone(ET).date(), (now + timedelta(days=days)).astimezone(ET).date()
    for h in (scan or {}).get("hits") or []:
        form, sym = h.get("form"), h.get("ticker")
        if form not in NT_GRACE_DAYS or sym not in tracked or (sym, form) in seen:
            continue
        try:
            due = _date.fromisoformat(str(h.get("date"))[:10]) + timedelta(days=NT_GRACE_DAYS[form])
        except ValueError:
            continue
        if not (today <= due <= end):
            continue
        seen.add((sym, form))
        if filed(h.get("cik"), form[3:], str(h.get("date"))[:10]):
            continue
        et = datetime(due.year, due.month, due.day, 17, 30, tzinfo=ET)        # EDGAR's filing day ends 17:30 ET
        what = "季報（10-Q）" if form == "NT 10-Q" else "年報（10-K）"
        out.append({"kind": "sec_deadline", "sym": sym, "zh": f"{sym} 延期{what}最晚約這天要交",
                    "et": et.strftime("%Y-%m-%dT%H:%M"), "tpe": et.astimezone(TPE).strftime("%Y-%m-%d %H:%M"),
                    "filed": str(h.get("date"))[:10], "form": form, "approx": True,
                    "src": NT_RULE_URL})
    return out


def upcoming(eng, now=None, days: int = 7) -> dict:
    """upcoming.json (2026-11-16): one shared list of what is coming in the next `days` days — every report of a company worth
    ≥ $100B (with the 財報前瞻 call when there is one) and the macro events of the countdown card — with New York and Taipei
    times.  The voice routines read it, so none of them has to say "I don't have the exact date" for a scheduled report again."""
    import json
    from pathlib import Path
    now = now or datetime.now(TPE)
    out = []
    for r in earn_events(eng, now, floor=1e11, days=days):
        tp = datetime.fromisoformat(r["next"]).astimezone(TPE)
        out.append({"kind": "earnings", "sym": r["sym"], "zh": r["zh"], "et": r["next"][:16], "tpe": tp.strftime("%Y-%m-%d %H:%M"),
                    "mcap_t": round(r["mcap"] / 1e12, 2), "eps_f": r.get("eps_f"), "implied": r.get("mv"),
                    **({"unconfirmed": True} if r.get("unconf") else {})})
    pv = Path(__file__).resolve().parents[1] / "research_feed" / "earn_preview.json"
    try:
        calls = {(x.get("sym"), x.get("date")): x.get("call") for x in json.loads(pv.read_text(encoding="utf-8")).get("items") or []}
    except (OSError, ValueError):
        calls = {}
    for x in out:
        x["preview"] = calls.get((x["sym"], x["et"][:10]))
    for r in (_ev(eng).get("events") or []):
        if r.get("ts") and r.get("days") is not None and r["days"] <= days:
            tp = datetime.fromisoformat(r["next"]).astimezone(TPE)
            out.append({"kind": "macro", "key": r["key"], "zh": r["zh"], "et": r["next"][:16], "tpe": tp.strftime("%Y-%m-%d %H:%M")})
    out += econ_items(eng, now, days, {(x["key"], x["et"][:10]) for x in out if x["kind"] == "macro"})
    for r in ipo_events(now, days):
        tp = datetime.fromisoformat(r["next"]).astimezone(TPE)
        out.append({"kind": "ipo", "sym": r["sym"], "zh": r["zh"], "et": r["next"][:16], "tpe": tp.strftime("%Y-%m-%d %H:%M"),
                    "exact": r["exact"]})
    for r in index_events(now, days):
        tp = datetime.fromisoformat(r["next"]).astimezone(TPE)
        out.append({"kind": "index", "key": r["kind"], "zh": r["zh"], "et": r["next"][:16], "tpe": tp.strftime("%Y-%m-%d %H:%M"),
                    "volume_x": r.get("med")})
    out += tw_items(now, days)
    out += jp_items(now, days)
    out += tw_stat_items(now, days)
    try:
        from wsb.data import cn_relcal as CN
        out += CN.items(now, days)
    except Exception:  # noqa: BLE001
        pass
    out += market_items(now, days)
    out += deadline_items(now, days)
    out += bill_items(now, max(days, EARN_DAYS))             # listed as early as the countdown card shows it
    out += policy_date_items(now, max(days, POLICY_DAYS))
    out.sort(key=lambda x: x["tpe"])
    return {"asof": now.strftime("%Y-%m-%d %H:%M"), "days": days, "items": out, "released": released_list(eng, now),
            "note": "財報時間：盤後以美東 16:05、盤前以 08:00 估，實際以公司公告為準。unconfirmed＝日曆沒有時段也沒有分析師預估，日子可能是推估的，不要寫成確定日期。"
                    "released＝今天（紐約日期）已經公布的財報與總經數據：寫「已公布」，不要寫「今晚幾點公布」。"
                    "tw_macro＝台灣央行理監事會（央行公告的日期；date_only＝公告沒寫決議時間，不要寫幾點）；tw_conf＝台灣 50 成分股自辦法說會（公開資訊觀測站）。"
                    "tw_stat＝台灣官方統計發布（主計總處預告發布時間表；by＝只公布「…以前」）；market＝休市與美股提早收盤（date_only＝整天，不要寫幾點）。"
                    "cn_stat＝中國國家統計局的官方統計（預定日程，可能調整）。"
                    "jp_macro＝日本央行利率決策（日銀官方會議表；date_only＝公布時間不固定，不要寫幾點）。"
                    "sec_deadline＝追蹤公司申請延期（NT 10-Q／NT 10-K）後，依 SEC 規則 12b-25 最晚要交財報的日子（從延期申請日起算，approx＝約，可能提早交；寫「最晚約」，不要寫成確定公布日）。"
                    "policy＝已送交美國總統的法案，憲法給的最後期限（可能提早簽署或否決；presented＝官方紀錄的送交日，read＝官方檔版本時間；期限前沒有動作時，結果要看國會是否休會，不要寫成一定生效）；"
                    "key 以 date: 開頭的 policy＝報導寫明的許可或政策到期日（official=false＝日期來自報導；checked＝上次核對日；到期不等於停止，不要寫成一定中斷）。"}
