"""法案到了總統桌上以後（2026-12-24）。

起因：晶片出口管制法案 S.6088 在 12-21 兩院通過，本站 12-23 晚上寫「還沒送交總統，10 天還沒開始算」；那時讀到的官方狀態檔
是 12-22 的版本。12-23 更新的同一個檔寫的是 12-21 就送交了，期限是美東 1/1 午夜。倒數清單上完全沒有這件事。
所以：狀態由程式每 3 小時重讀官方檔，期限由送交日算出來，不靠手寫。

來源：美國政府出版局 govinfo 的法案狀態 XML（國會圖書館提供，公有領域、免登入）
  https://www.govinfo.gov/bulkdata/BILLSTATUS/{屆}/{類型}/BILLSTATUS-{屆}{類型}{號}.xml
看哪些法案：眾議院表決紀錄（wsb/data/house_votes）裡有市場主題、而且「法案通過」的那些，不是手寫名單。
規則：美國憲法第 1 條第 7 項第 2 款——總統收到後 10 天內（星期日不算）不簽也不退回，國會開會中就自動成為法律；
國會休會使他無法退回時則不成為法律（口袋否決）。聖誕節到新年的「形式會議」算不算休會有爭議，本站只寫兩種結果，不猜。

12-25 加：govinfo 的狀態檔比事情晚 1～3 天（12-25 讀到的還是 12-23 版）。白宮「Briefings & Statements」當天就貼
「Congressional Bill S. 240 Signed into Law」或「… Vetoed」，內文第一句寫簽署日。有法案在等總統時每 15 分鐘讀一次它的 RSS；
只認標題點名的法案編號，而且公告日不能早於眾院通過日。總統「說會簽」不是簽署：另放 bill_said.json（附日期與出處），只當註記。

12-28 加：川普 12-27 改口「不簽，但讓它成為法律」，10 多家媒體報導，本站倒數磚到隔天上午還寫「說會簽」，也沒有通知。
手寫的註記會過期，所以有法案在等總統時，每 15 分鐘拿本站即時新聞的標題比一次：比註記新、至少 2 家媒體、說法不同
才換掉，並推一則通知。標題仍只是「說法」，不是結果；結果只看官方紀錄與白宮公告。"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional
from xml.etree import ElementTree as ET_
from zoneinfo import ZoneInfo

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_bill_watch.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "bill_watch_seed.json"
URL = "https://www.govinfo.gov/bulkdata/BILLSTATUS/{c}/{t}/BILLSTATUS-{c}{t}{n}.xml"
PAGE = "https://www.congress.gov/bill/{c}th-congress/{k}/{n}"
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
ET, TPE = ZoneInfo("America/New_York"), ZoneInfo("Asia/Taipei")
TTL = 3 * 3600
WH_FEED = "https://www.whitehouse.gov/briefings-statements/feed/"
WH_TTL = 900                             # only while a bill is on the president's desk
WH_STALE_H = 3                           # sys_health: no notice page read for this long while a bill waits = say so
SAID = "bill_said.json"
LOOK_D = 45                              # bills passed in the last 45 days
CAP = 12
SIGN_DAYS = 10                           # Constitution, Art. I §7 cl. 2: ten days, Sundays excepted (checked 2026-12-24)
SUNDAY = 6
KINDS = {"H R": ("hr", "house-bill"), "S": ("s", "senate-bill"), "H J RES": ("hjres", "house-joint-resolution"),
         "S J RES": ("sjres", "senate-joint-resolution")}      # H RES / H CON RES never go to the president
NAMES = {"Export Controls Modernization Act": "晶片出口管制法案"}     # plain Chinese names; anything else keeps its English title


def bill_id(legis: str) -> Optional[tuple]:
    m = re.fullmatch(r"(H R|S|H J RES|S J RES) (\d+)", str(legis or "").strip())
    return (KINDS[m.group(1)][0], int(m.group(2)), KINDS[m.group(1)][1]) if m else None


def congress_of(day: str) -> int:
    """The Congress sitting on a date: the 119th began 2025-01-03; each lasts two years."""
    d = date.fromisoformat(day)
    y = d.year if (d.month, d.day) >= (1, 3) else d.year - 1
    return 119 + (y - 2025) // 2


def deadline(presented: str) -> date:
    """Last day of the ten-day window: the day of presentment is not counted, and neither are Sundays."""
    d, n = date.fromisoformat(presented), 0
    while n < SIGN_DAYS:
        d += timedelta(days=1)
        n += d.weekday() != SUNDAY
    return d


def parse(xml: str) -> Optional[Dict]:
    """→ {title, updated, presented, signed, law, vetoed, latest, latest_date}; None when it is not a bill-status file."""
    if "<billStatus" not in (xml or ""):
        return None
    try:
        b = ET_.fromstring(xml.encode("utf-8")).find("bill")
    except ET_.ParseError:
        return None
    if b is None:
        return None
    txt = lambda e, p: (e.findtext(p) or "").strip()          # noqa: E731
    out = {"title": txt(b, "title"), "updated": txt(b, "updateDate"), "presented": "", "signed": "", "law": "", "vetoed": "",
           "latest": txt(b, "latestAction/text"), "latest_date": txt(b, "latestAction/actionDate")}
    for a in b.findall("actions/item"):
        t, d = txt(a, "text"), txt(a, "actionDate")
        for k, rx in (("presented", r"^Presented to President"), ("signed", r"^Signed by President"),
                      ("law", r"^Became (?:Public|Private) Law"), ("vetoed", r"^(?:Pocket )?Vetoed by President")):
            if re.match(rx, t, re.I):
                out[k] = out[k] or d
    return out


WH_TITLE = re.compile(r"^Congressional Bills?\s.*\b(Signed into Law|Vetoed)\s*$", re.I)
WH_BILL = re.compile(r"\b(H\.\s?R\.|S\.|H\.\s?J\.\s?Res\.|S\.\s?J\.\s?Res\.)\s*(\d+)", re.I)
WH_DAY = re.compile(r"On \w+day, (\w+ \d{1,2}, \d{4}), the President (?:signed|vetoed)")


def parse_wh(xml: str) -> List[Dict]:
    """White House notices → [{legis: 「S 240」, step: signed / vetoed, day, url}].  The day is the one in the text; a notice
    without it (vetoes print the whole message) uses the posting time in Washington."""
    out: List[Dict] = []
    if "<rss" not in (xml or "")[:2000]:
        return out
    from email.utils import parsedate_to_datetime
    try:
        its = ET_.fromstring(xml.encode("utf-8")).findall("channel/item")
    except ET_.ParseError:
        return out
    for i in its:
        t = " ".join((i.findtext("title") or "").replace("\xa0", " ").split())
        m = WH_TITLE.match(t)
        if not m:
            continue
        body = " ".join(re.sub(r"<[^>]+>", " ", i.findtext("{http://purl.org/rss/1.0/modules/content/}encoded") or "").replace("\xa0", " ").split())
        try:
            d = WH_DAY.search(body)
            day = (datetime.strptime(d.group(1), "%B %d, %Y").date() if d else parsedate_to_datetime(i.findtext("pubDate")).astimezone(ET).date()).isoformat()
        except (TypeError, ValueError):
            continue
        for k, n in WH_BILL.findall(t):
            out.append({"legis": " ".join(k.upper().replace(".", " ").split()) + " " + n, "step": "vetoed" if m.group(1).lower() == "vetoed" else "signed",
                        "day": day, "url": (i.findtext("link") or "").strip()})
    return out


def overlay(b: Dict, wh: List[Dict]) -> Dict:
    """The White House notice fills in what the slower official status file does not have yet; it never overrides that file."""
    if any(b.get(k) for k in ("signed", "law", "vetoed")):
        return b
    for w in wh:
        if w["legis"] == b.get("legis") and w["day"] >= str(b.get("house") or "9"):
            return {**b, w["step"]: w["day"], "wh_url": w["url"]}
    return b


def status(b: Dict, today: date) -> str:
    """law / vetoed / signed / waiting (on the president's desk) / overdue (window over, record not updated yet) / passed."""
    for k in ("law", "vetoed", "signed"):
        if b.get(k):
            return k
    if not b.get("presented"):
        return "passed"
    return "waiting" if today <= deadline(b["presented"]) else "overdue"


def wanted(votes: List[Dict], today: date) -> List[Dict]:
    out, seen = [], set()
    for v in votes:
        i = bill_id(v.get("legis"))
        if (not i or not v.get("topic") or v.get("kind") != "passage" or "pass" not in str(v.get("result")).lower()
                or str(v.get("date")) < (today - timedelta(days=LOOK_D)).isoformat()):
            continue
        c = congress_of(v["date"])
        key = f"{c}{i[0]}{i[1]}"
        if key not in seen:
            seen.add(key)
            out.append({"key": key, "c": c, "t": i[0], "n": i[1], "legis": v["legis"], "topic": v["topic"], "sym_zh": v.get("sym_zh"),
                        "house": v["date"], "src": URL.format(c=c, t=i[0], n=i[1]), "page": PAGE.format(c=c, k=i[2], n=i[1])})
    return out[:CAP]


def _get(url: str) -> str:
    import requests
    r = requests.get(url, headers=UA, timeout=15)
    return r.text if r.status_code == 200 else ""


def _load(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    """The newer official copy of each bill, from this machine's cache or the PC's relayed seed."""
    d, s = _load(FILE), _load(SEED)
    bills = dict(s.get("bills") or {})
    for k, b in (d.get("bills") or {}).items():
        if str(b.get("updated") or "") >= str((bills.get(k) or {}).get("updated") or ""):
            bills[k] = b
    wh = (d.get("wh") or []) + [w for w in s.get("wh") or [] if w not in (d.get("wh") or [])]
    said = said_notes()
    for src in (s, d):                                      # a newer statement found in the headlines replaces the hand note
        for k, v in (src.get("shift") or {}).items():
            if float(v.get("ts") or 0) > (float(said[k].get("ts") or 0) or _read_ts(said[k]) if k in said else 0):
                said[k] = v
    return {"shift": {k: v for k, v in said.items() if v.get("auto")}, "ts": max(float(d.get("ts") or 0), float(s.get("ts") or 0)), "wh": wh, "wh_ts": max(float(d.get("wh_ts") or 0), float(s.get("wh_ts") or 0)),
            "bills": {k: {**overlay(b, wh), **({"said": said[k]} if k in said else {})} for k, b in bills.items()}}


# ---- the president's stated intention, read from headlines (pure, tested on the real 12-27/28 headlines)
NEWS_API = "https://wallstreet-sentinel.pages.dev/api/news"
SAID_OUTLETS, SAID_MAX_H = 2, 48
NEWS_TOPIC = {"晶片與出口管制": re.compile(r"(?:chip|semiconductor|export[- ]controls?)\b.*\b(?:bill|act|law|legislation)\b|\b(?:bill|act|law)\b.*(?:chip|export[- ]control)"
                                    r"|(?:晶片|出口管制|出口).*法案|法案.*(?:晶片|出口管制)", re.I)}
PRES = re.compile(r"Trump|\bpresident\b|川普|特朗普|總統", re.I)
LET = re.compile(r"without (?:his |a )?signature|\blets?\b.{0,40}\b(?:pass|become law|take effect)|allows?\b.{0,40}\b(?:become law|take effect)|become law without|不簽署?也不否決|自動(?:生效|成為法律)", re.I)
NOSIGN = re.compile(r"(?:won[’']?t|will not|refus\w+ to|not going to|declin\w+ to) sign|拒簽|拒絕簽|不簽|不會簽", re.I)
VETO = re.compile(r"\b(?:will|to|vows? to|plans? to|threatens? to) veto\b|(?:將|會|揚言|打算)否決", re.I)
SIGN = re.compile(r"\b(?:will|to|going to|plans? to) sign\b|(?:將|會|擬)簽", re.I)
NOT_SAID = re.compile(r"\?|\bif\b|\bshould\b|\burges?\b|若|如果|是否|呼籲|促", re.I)            # questions, conditions and appeals are not a statement
STANCE_ZH = {"let": "總統說不簽，但會讓它自動成為法律", "nosign": "總統說不會簽", "veto": "總統說會否決", "sign": "總統說會簽"}


def stance(title: str) -> str:
    """let / nosign / veto / sign / '' from one headline."""
    t = str(title or "")
    if not PRES.search(t) or NOT_SAID.search(t):
        return ""
    return next((k for k, rx in (("let", LET), ("nosign", NOSIGN), ("veto", VETO), ("sign", SIGN)) if rx.search(t)), "")


def _read_ts(n: Dict) -> float:
    """When the hand note was read (「2026-12-25 11:00 台北」); without it, the end of the note's own day in Washington."""
    try:
        return datetime.strptime(str(n.get("read"))[:16], "%Y-%m-%d %H:%M").replace(tzinfo=TPE).timestamp()
    except ValueError:
        try:
            return datetime.fromisoformat(str(n.get("date")) + "T23:59").replace(tzinfo=ET).timestamp()
        except ValueError:
            return 0.0


def said_shift(b: Dict, note: Optional[Dict], news: List[Dict], now: float) -> Optional[Dict]:
    """A newer statement than the note on file, carried by at least SAID_OUTLETS outlets → a note of the same shape (auto=True).
    A plain "won't sign" counts with "lets it become law": most headlines print only half of that statement."""
    rx = NEWS_TOPIC.get(str(b.get("topic")))
    since = max(_read_ts(note or {}), now - SAID_MAX_H * 3600)
    if not rx:
        return None
    hits = sorted(((float(i.get("ts") or 0), stance(i.get("t")), i) for i in news or []
                   if since < float(i.get("ts") or 0) <= now + 600 and rx.search(str(i.get("t") or ""))), key=lambda x: -x[0])
    side = lambda s: "no" if s in ("let", "nosign") else s          # noqa: E731
    hits = [h for h in hits if h[1]]
    for g in dict.fromkeys(side(h[1]) for h in hits):              # the newest statement first
        mine = [h for h in hits if side(h[1]) == g]
        if len({h[2].get("o") or h[2].get("s") for h in mine}) < SAID_OUTLETS:
            continue
        k = "let" if any(h[1] == "let" for h in mine) else mine[0][1]
        if note and side(str(note.get("stance") or "sign")) == g:
            return None                                            # the note already says so
        first = min((h for h in mine if h[1] == k), key=lambda h: h[0])
        return {"date": datetime.fromtimestamp(first[0], ET).date().isoformat(), "zh": STANCE_ZH[k], "stance": k, "src": str(first[2].get("s") or "媒體報導"),
                "url": first[2].get("u"), "ts": first[0], "n": len({h[2].get("o") or h[2].get("s") for h in mine}), "auto": True,
                "was": (note or {}).get("zh") or ""}
    return None


def refresh_said(now: float, fetch=None) -> None:
    """Every 15 minutes while a bill waits: does the note on file still match what the president says?"""
    d = _load(FILE)
    today = datetime.fromtimestamp(now, ET).date()
    wait = {k: b for k, b in load()["bills"].items() if status(b, today) == "waiting"}
    if not wait or now - float(d.get("said_try") or 0) < WH_TTL:
        return
    d["said_try"] = now
    try:
        news = json.loads((fetch or _get)(NEWS_API) or "{}").get("items") or []
    except Exception as e:  # noqa: BLE001
        log.info("bill headlines: %s", e)
        news = []
    notes, old = said_notes(), d.get("shift") or {}
    out = {k: v for k, v in old.items() if k in wait}
    for k, b in wait.items():
        cur = max((x for x in (notes.get(k), old.get(k)) if x), key=lambda n: float(n.get("ts") or _read_ts(n)), default=None)
        s = said_shift(b, cur, news, now)
        if s:
            out[k] = s
    d["shift"] = out
    _write(d)


def said_notes() -> Dict:
    """What the president said he would do (dated, with its source).  A statement is not a signature: shown only while waiting."""
    for root in (SEED.parent, SEED.parents[2] / "wallstreet-sentinel" / "research_feed"):
        n = _load(root / SAID).get("bills")
        if n:
            return {k: v for k, v in n.items() if v.get("date") and v.get("zh") and v.get("url")}
    return {}


def _write(d: Dict) -> None:
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(FILE)
    except OSError:
        pass


def refresh_wh(now: float, fetch=None) -> None:
    """Every 15 minutes, only while a bill is waiting (or its window just closed without a recorded result)."""
    d = _load(FILE)
    today = datetime.fromtimestamp(now, ET).date()
    if now - float(d.get("wh_try") or 0) < WH_TTL or not any(status(b, today) in ("waiting", "overdue") for b in load()["bills"].values()):
        return
    try:
        xml = (fetch or _get)(WH_FEED)
    except Exception as e:  # noqa: BLE001
        log.info("white house notices: %s", e)
        xml = ""
    d["wh_try"] = now
    if "<rss" in (xml or "")[:2000]:
        d["wh"], d["wh_ts"] = parse_wh(xml), now
    _write(d)


def refresh(force: bool = False, now: Optional[float] = None, fetch=None, votes: Optional[List[Dict]] = None) -> Dict:
    now = time.time() if now is None else now
    d = _load(FILE)
    if not force and now - float(d.get("ts_try") or 0) < TTL:
        refresh_wh(now, fetch)
        refresh_said(now, fetch)
        return load()
    if votes is None:
        from . import house_votes as HV
        votes = HV.load().get("votes") or []
    today = datetime.fromtimestamp(now, ET).date()
    old, bills, ok = d.get("bills") or {}, {}, 0
    for w in wanted(votes, today):
        got = None
        try:
            got = parse((fetch or _get)(w["src"]))
        except Exception as e:  # noqa: BLE001
            log.info("bill status %s: %s", w["key"], e)
        if got:
            ok += 1
            bills[w["key"]] = {**w, **got, "read": now}
        elif w["key"] in old:
            bills[w["key"]] = old[w["key"]]                  # keep the last official copy, with its own read time
    _write({**{k: d[k] for k in ("wh", "wh_ts", "wh_try", "shift", "said_try") if k in d},
            "ts_try": now, "ts": now if ok or not bills else float(d.get("ts") or 0), "bills": bills})
    refresh_wh(now, fetch)
    refresh_said(now, fetch)
    return load()


def write_seed(path=SEED) -> Dict:
    d = refresh()
    if d.get("bills"):
        Path(path).write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return d


def name_zh(b: Dict) -> str:
    t = str(b.get("title") or "")
    no = str(b.get("legis") or "").replace("H R ", "H.R. ").replace("S ", "S.", 1)
    return next((f"{zh}（{no}）" for en, zh in NAMES.items() if en in t), f"{t or no}（{no}）" if t else no)


def ends(b: Dict) -> datetime:
    """The window closes at midnight Washington time at the end of its last day."""
    d = deadline(b["presented"])
    return datetime(d.year, d.month, d.day, 23, 59, tzinfo=ET)


RULE_ZH = f"總統收到後有 {SIGN_DAYS} 天（星期日不算）：簽了就生效；退回就是否決，國會要三分之二才能推翻；不簽也不退，國會開會中會自動生效，休會則可能作廢"


def said_zh(b: Dict) -> str:
    n = b.get("said") or {}
    return f"{int(n['date'][5:7])}/{int(n['date'][8:10])} {n['zh']}（{n.get('src') or '媒體報導'}）；" + ("這是說法，正式結果看官方紀錄" if n.get("stance") in ("let", "nosign", "veto") else "說了不等於簽了") if n else ""


def line_zh(b: Dict, today: date) -> str:
    s, md = status(b, today), lambda x: f"{int(x[5:7])}/{int(x[8:10])}"      # noqa: E731
    if s == "waiting":
        e = ends(b)
        return f"{name_zh(b)}：{md(b['presented'])} 已送交總統，等他決定；期限是美東 {e.month}/{e.day} 午夜（台北 {e.astimezone(TPE):%m/%d %H:%M}）" + (f"。{said_zh(b)}" if said_zh(b) else "")
    if s == "overdue":
        return (f"{name_zh(b)}：{md(b['presented'])} 送交總統，期限已過，官方紀錄還沒寫結果（到 {b.get('updated', '')[:10]} 的版本）"
                + "；沒簽也沒退、而且國會開會中，就會自動成為法律")
    return {"law": f"{name_zh(b)}：{md(b.get('law') or b['latest_date'])} 已成為法律", "vetoed": f"{name_zh(b)}：{md(b.get('vetoed') or b['latest_date'])} 被總統否決",
            "signed": f"{name_zh(b)}：{md(b.get('signed') or b['latest_date'])} 總統已簽署" + ("（白宮公告）" if b.get("wh_url") else "")}.get(
        s, f"{name_zh(b)}：眾議院 {md(b['house'])} 通過，官方紀錄還沒有送交總統")


def items(now: datetime, days: int, d: Optional[Dict] = None) -> List[Dict]:
    """Countdown rows for bills waiting on the president's desk whose window ends within `days` days."""
    out = []
    for b in ((d or load()).get("bills") or {}).values():
        if status(b, now.astimezone(ET).date()) != "waiting":
            continue
        e = ends(b)
        if e <= now + timedelta(days=days):
            out.append({"kind": "policy", "key": "bill:" + b["key"], "zh": f"{name_zh(b)}：總統簽署或否決的期限", "et": e.strftime("%Y-%m-%dT%H:%M"),
                        "tpe": e.astimezone(TPE).strftime("%Y-%m-%d %H:%M"), "presented": b["presented"], "read": b.get("updated"), "src": b["page"], "said": said_zh(b),
                        "said_url": (b.get("said") or {}).get("url")})
    return out


def alerts(d: Dict, now: float) -> List[Dict]:
    """One message per step: on the president's desk (seen within 5 days), the last day before the window closes, and the result."""
    out, t = [], datetime.fromtimestamp(now, ET)
    for b in (d.get("bills") or {}).values():
        s = status(b, t.date())
        fresh = lambda x: 0 <= (t.date() - date.fromisoformat(x)).days <= 5         # noqa: E731
        step = None
        if s == "waiting":
            step = "eve" if (ends(b).timestamp() - now) <= 36 * 3600 else "desk" if fresh(b["presented"]) else None
            n = b.get("said") or {}
            if n.get("auto") and now - float(n.get("ts") or 0) <= SAID_MAX_H * 3600:
                out.append({"key": f"bill:{b['key']}:said:{n['stance']}:{n['date']}", "step": "said", "item": b, "line": said_zh(b)})
        elif s == "overdue" and now - ends(b).timestamp() <= 2 * 86400 and now - float(d.get("wh_ts") or 0) < WH_STALE_H * 3600:
            step = "closed"                                       # unsigned bills get no White House notice; the official file is days behind
        elif s in ("law", "signed", "vetoed") and fresh(b.get(s)):
            step = "vetoed" if s == "vetoed" else "law"           # signed and "became law" are one event
        if step:
            out.append({"key": f"bill:{b['key']}:{step}", "step": step, "item": b, "line": line_zh(b, t.date())})
    return out[:3]
