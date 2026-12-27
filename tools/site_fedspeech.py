"""聯準會官員講話卡（美債分頁）：最近誰講了什麼（原文重點句＋字數統計）、同一天 2 年期殖利率怎麼動、接下來兩週誰要講。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from zoneinfo import ZoneInfo

import pandas as pd

from tools.sitekit import T, card, esc, fold_rows

NY, TPE = ZoneInfo("America/New_York"), ZoneInfo("Asia/Taipei")
ROLE = (("Vice Chair for Supervision", "監理副主席"), ("Vice Chair", "副主席"), ("Chair", "主席"), ("Governor", "理事"))
KIND = {"Speech": "演講", "Discussion": "座談", "Testimony": "國會作證", "Remarks": "致詞", "Panel": "座談"}


def _role(title: str) -> str:
    return next((zh for en, zh in ROLE if en in title), "")


def _who(s: Dict) -> str:
    """Board members by name; regional presidents get their bank so a beginner knows who they are."""
    return f'{s["who"]}（{s["role"]}）' if s.get("role") else s["who"]


def _ny_day(iso: str) -> Optional[pd.Timestamp]:
    try:
        dt = datetime.strptime(iso, "%Y-%m-%dT%H:%MZ").replace(tzinfo=ZoneInfo("UTC")).astimezone(NY)
        return pd.Timestamp(dt.date())
    except ValueError:
        return None


def _now() -> datetime:
    return datetime.now(NY)


def _today():
    return _now().date()


def speech_day(s: Dict) -> Optional[pd.Timestamp]:
    """The day the speech was GIVEN: the Board's URL carries it (…/waller20260928a.htm); the RSS pubDate is when the
    page was posted, often the next day. Regional banks store `day` (pubDate's local date). Falls back to the pubDate's New York date."""
    if s.get("day"):
        try:
            return pd.Timestamp(s["day"])
        except ValueError:
            pass
    m = re.search(r"(20\d{6})[a-z]?\.htm", s.get("url", ""))
    if m:
        try:
            return pd.Timestamp(datetime.strptime(m.group(1), "%Y%m%d").date())
        except ValueError:
            pass
    return _ny_day(s.get("time", ""))


def _dtxt(s: Dict) -> str:
    d = speech_day(s)
    return d.strftime("%m/%d") if d is not None else "—"


def yield_move(dgs2: pd.Series, day: Optional[pd.Timestamp]) -> Optional[Dict]:
    """2-year yield change on the speech day (bp) and how big that is next to a usual day (σ of the prior 60 daily changes)."""
    s = dgs2.dropna() if dgs2 is not None else pd.Series(dtype=float)
    if day is None or len(s) < 70 or day not in s.index:
        return None
    i = s.index.get_loc(day)
    if i < 61:
        return None
    ch = s.diff() * 100
    sig = float(ch.iloc[i - 60:i].std())
    bp = float(ch.iloc[i])
    return {"bp": bp, "sig": sig, "k": abs(bp) / sig if sig else None}


def with_treasury(dgs2: Optional[pd.Series], ust2: Optional[Dict]) -> tuple:
    """FRED DGS2 plus the Treasury days FRED has not posted yet (same number, published the same evening).
    Returns (series, set of days that came from Treasury)."""
    s = dgs2.dropna() if dgs2 is not None else pd.Series(dtype=float)
    last = s.index.max() if len(s) else None
    add = {pd.Timestamp(k): float(v) for k, v in (ust2 or {}).items() if last is None or pd.Timestamp(k) > last}
    if not add or not len(s):
        return s, set()
    return pd.concat([s, pd.Series(add)]).sort_index(), set(add)


def _move_txt(m: Optional[Dict]) -> str:
    if not m:
        return "—"
    size = "，比平常一天大很多" if (m["k"] or 0) >= 2 else "，比平常一天大一些" if (m["k"] or 0) >= 1 else "，在平常範圍內"
    return f'{m["bp"]:+.0f}bp{size}'


def _cal_dt(day: str, t: str) -> Optional[datetime]:
    """'10:00 a.m.' Eastern on `day` → the moment (New York time); None when the calendar gives no time."""
    m = re.match(r"(\d{1,2}):(\d{2})\s*([ap])", t or "")
    if not m:
        return None
    h = int(m.group(1)) % 12 + (12 if m.group(3) == "p" else 0)
    return datetime.fromisoformat(day).replace(hour=h, minute=int(m.group(2)), tzinfo=NY)


def _cal_time(day: str, t: str) -> str:
    """'10:00 a.m.' Eastern on `day` → Taipei 'MM/DD HH:MM'."""
    dt = _cal_dt(day, t)
    if dt is None:
        return day[5:].replace("-", "/") + "（美東日期，時間未公布）"
    return dt.astimezone(TPE).strftime("%m/%d %H:%M") + " 台北"


def upcoming_talks(up, now: datetime):
    """Talks still ahead of `now`, in the order they happen. The calendar sorts '12:00 p.m.' before '5:00 a.m.' (text order)
    and keeps today's talks after they are over; a talk with no time stays for its whole day, at the end of that day."""
    out = []
    for u in up or []:
        day = u.get("date", "")
        if not day:
            continue
        dt = _cal_dt(day, u.get("time", ""))
        if dt is None:
            if day < now.astimezone(NY).date().isoformat():
                continue
            dt = datetime.fromisoformat(day).replace(hour=23, minute=59, tzinfo=NY)
        elif dt + timedelta(hours=1) < now:           # one hour of grace: the talk may still be going on
            continue
        out.append((dt, u))
    return [u for _, u in sorted(out, key=lambda x: x[0])]


def _no_talks(d: dict, now: float = None) -> str:
    """'No governor talks in the next two weeks' only when the calendar was actually read recently (2026-11-16 backlog fix:
    a failed calendar fetch used to print the same sentence)."""
    import time
    from datetime import datetime, timedelta, timezone
    now = time.time() if now is None else now
    ok = float(((d.get("ts_each") or {}).get("cal")) or 0)
    if ok and now - ok < 2 * 86400:
        return '<p class="small muted">官方行事曆上接下來兩週沒有理事演講。</p>'
    when = datetime.fromtimestamp(ok, timezone(timedelta(hours=8))).strftime("%m/%d") if ok else None
    return ('<p class="small muted">聯準會官方行事曆這次沒有抓到' + (f'（最後一次成功是 {when}）' if when else '')
            + '，所以不確定接下來兩週誰要講，請以<a href="https://www.federalreserve.gov/newsevents/calendar.htm" target="_blank" rel="noopener">官方行事曆</a>為準。</p>')


THEME_ZH = {"AI": "對你的意思：聯準會開始為 AI 的不同結局做準備，包含投資回報不如預期、股價估值下跌、失業上升的情境；這是在做準備，不是預測，但代表官方承認這條風險路徑存在。",
            "金融穩定": "對你的意思：講者點出金融體系的脆弱處（資產價格、槓桿、非銀行放款）；這類風險平常不顯眼，一旦出事會讓股債一起跌。"}


def big_move_line(policy: List[Dict]) -> str:
    """🟡 when a rate talk fell on a day the 2-year yield moved ≥ 2σ (backlog 11-12: Waller 11/10, +17bp).
    Worded 「同一天」: other news lands the same day, so the talk is not called the cause."""
    hits = [s for s in policy if (s.get("_mv") or {}).get("k") is not None and s["_mv"]["k"] >= 2]
    if not hits:
        return ""
    s = max(hits, key=lambda x: x["_mv"]["k"])
    m = s["_mv"]
    return (f'🟡 {esc(_who(s))}講話的同一天（{_dtxt(s)}），2 年期美債殖利率 {m["bp"]:+.0f}bp，是平常一天波動的 {m["k"]:.1f} 倍；'
            "同一天可能還有其他消息，不能直接說是演講造成，但代表市場那天在重新定價聯準會的路徑。")


def _speech_chart(speeches):
    from tools import viz as VZ
    from wsb.data import fed_speeches as FS
    stance = {"tight": "收緊", "ease": "放寬", "hold": "觀望", "unknown": "方向未明"}
    bars = []
    by_day = lambda r: speech_day(r) or pd.Timestamp.min
    reported = [s for s in sorted(speeches, key=by_day, reverse=True) if (s.get("_mv") or {}).get("bp") is not None]
    clear = [s for s in reported if s.get("key_dir") in stance][:10]
    other = [s for s in reported if s.get("key_dir") not in stance and FS.lean(s) != "—"]
    for s in sorted(clear + other[:10 - len(clear)], key=by_day, reverse=True):
        key = s.get("key_dir")
        bp = (s.get("_mv") or {}).get("bp")
        if key not in stance:
            key = "unknown"
        who = f"{_dtxt(s)} {_who(s)}"
        lab = f'{esc(who)} <span class="vz-direction v-{key}">{stance[key]}</span>'
        bars.append((lab, bp, f'{who} · {stance[key]}|{bp:+.0f} bp'))
    chart = VZ.divbars(bars, unit=" bp", cls_="vz-talks")
    if not chart and bars:
        chart = VZ.rows([(lab, "0 bp") for lab, _, _ in bars])
    if not chart:
        return ""
    return ('<h3>重點句方向與當日美債反應</h3>'
            '<p class="small muted">優先列出重點句方向明確的演講，再補上近期談經濟的場次，最多 10 場。橫條為美東當天 2 年期殖利率的變化，1 bp 等於 0.01 個百分點。同日演講共用行情，無法判定因果。</p>'
            + chart)


def sec_fed_speeches(eng) -> str:
    try:
        from wsb.data import fed_speeches as FS
        d = FS.load()
    except Exception:  # noqa: BLE001
        return ""
    sp = d.get("speeches") or []
    if not sp:
        return ""
    try:
        dgs2 = eng.fred.get("DGS2")
    except Exception:  # noqa: BLE001
        dgs2 = pd.Series(dtype=float)
    dgs2, from_ust = with_treasury(dgs2, d.get("ust2"))
    cutoff = pd.Timestamp(_today()) - pd.Timedelta(days=14)   # two weeks back from today, not from the newest item
    recent = [s for s in sp if (speech_day(s) is not None and speech_day(s) >= cutoff)]
    policy = [s for s in recent if FS.lean(s) != "—"]
    for s in sp:
        s["_mv"] = yield_move(dgs2, speech_day(s))
    if policy:
        lead = (f'最近兩週有 {len({s["who"] for s in policy})} 位聯準會官員公開談經濟與利率：'
                + "；".join(f'{esc(_who(s))}（{_dtxt(s)}）{FS.lean(s)}'
                           + (f'，{FS.DIR_ZH[s.get("key_dir", "")]}' if s.get("key_dir") else "") for s in policy[:3]) + "。")
    else:
        lead = ("最近兩週聯準會官員的公開講話都不是談利率，市場沒有新的利率訊號從這裡來。" if recent
                else "最近兩週聯準會官員沒有新的公開講話（下面是更早的紀錄）。")
    lead += big_move_line(policy)
    quotes = []
    for s in policy[:3]:
        if s.get("key"):
            quotes.append(f'<li><b>{esc(_who(s))}</b> <span class="small muted">{esc(_dtxt(s))} 演講（美東日期）・'
                          f'同一天 2 年期美債殖利率 {esc(_move_txt(s["_mv"]))}</span><br>'
                          f'<span class="small">原文重點句：「{esc(s["key"])}」</span> <a class="small" href="{esc(s["url"])}" target="_blank" rel="noopener">全文</a></li>')
    # 11-28: talks that are not about rates but name a risk (Warsh 11/16: the Board staff's AI scenarios, one with equity
    # valuations falling and unemployment rising) — quoted as is, with one plain line on what the theme means for the reader
    risky = [x for x in sp if x.get("risk") and (speech_day(x) is not None and speech_day(x) >= pd.Timestamp(_today()) - pd.Timedelta(days=30))]
    risk_html = "".join(f'<li><b>{esc(_who(x))}</b> <span class="small muted">{esc(_dtxt(x))}・{esc(x.get("topic", ""))}</span><br>'
                        + "".join(f'<span class="small">原文：「{esc(q)}」</span><br>' for q in x["risk"])
                        + f'<span class="small">{THEME_ZH.get(x.get("theme", ""), "")}</span> '
                        f'<a class="small" href="{esc(x["url"])}" target="_blank" rel="noopener">全文</a></li>' for x in risky[:4])
    if risky and any(x.get("theme") == "AI" for x in risky):
        lead += "另外，聯準會已經在推演 AI 的不同結局，其中一種是股價估值下跌、失業上升（見下方原文）。"
    up = upcoming_talks(d.get("upcoming"), _now())                       # a stale calendar must not list past talks
    up_html = "".join(f'<li>{esc(_cal_time(u["date"], u.get("time", "")))}・{esc(KIND.get(u["title"].split(" - ")[0].strip(), u["title"].split(" - ")[0]))}・'
                      f'{esc(_role(u["title"]))} {esc(u["title"].split(" - ")[-1].split()[-1])}：{esc(u.get("topic", ""))}</li>' for u in up[:6])
    trs = [f'<tr><td>{esc(_dtxt(s))}</td><td>{esc(_who(s))}</td><td class="small">{esc(s.get("topic", ""))}</td>'
                  f'<td>{FS.lean(s)}</td><td class="r small">{s.get("infl", "—")}／{s.get("jobs", "—")}</td>'
                  f'<td class="r small">{esc(_move_txt(s["_mv"]))}</td></tr>' for s in sp]   # all; 12 shown, rest folded
    table = fold_rows(trs, 12, '<tr><th>演講日（美東）</th><th>誰</th><th>題目（原文）</th><th>多談哪邊</th>'
                      '<th class="r">通膨／就業 次數</th><th class="r">當天 2 年期殖利率</th></tr>', "場演講")
    note = (f'資料：<a href="{FS.PAGE}" target="_blank" rel="noopener">聯準會理事會演講</a>與<a href="{FS.CAL_PAGE}" target="_blank" rel="noopener">官方行事曆</a>'
            '（主席、副主席與理事都有 FOMC 永久投票權）'
            + "".join(f'＋<a href="{m["page"]}" target="_blank" rel="noopener">{m["name"]}總裁演講</a>' for m in FS.REGIONAL.values())
            + '（12 位地方聯準會總裁中，紐約固定有投票權，其餘 11 位每年輪 4 席；目前只收有乾淨官方 RSS 的銀行；紐約聯準會的 RSS 會擋自動程式，所以沒有）。「多談哪邊」只是數原文提到通膨和就業的次數，'
            '多 1.5 倍以上算多談那一邊；重點句是第一句「講者自己看法＋利率」的原文，「偏向收緊／放寬／觀望」只看這一句裡的字眼，不是 AI 判讀，也不翻譯以免失真，請點全文確認。'
            '2 年期殖利率最貼近市場對聯準會未來一兩年利率的猜測；同一天常有其他消息，所以只寫「同一天」，不說是演講造成的。資料來源 FRED DGS2，比市場晚一天'
            + (f'；FRED 還沒更新的 {", ".join(x.strftime("%m/%d") for x in sorted(from_ust))} 先用<a href="{FS.UST_PAGE}" target="_blank" rel="noopener">美國財政部當天公布的殖利率曲線</a>補上（FRED 之後刊登的是同一個數字）'
               if from_ust else "") + '。')
    body = (f'<p class="rimp big2"><b>{lead}</b></p>'
            + _speech_chart(sp)
            + (f'<ul>{"".join(quotes)}</ul>' if quotes else "")
            + (f'<h3>沒談利率、但講到風險的演講</h3><ul>{risk_html}</ul>' if risk_html else "")
            + (f'<h3>接下來兩週誰要講</h3><ul class="small">{up_html}</ul>' if up_html else _no_talks(d))
            + f'<details class="sgx"><summary>{T("看最近 12 篇講話", "Recent speeches")}</summary>{table}</details>'
            + f'<p class="note">{note}</p>')
    return card("聯準會官員怎麼說：利率的線索", "Fed speakers: clues on rates", body, "wide")
