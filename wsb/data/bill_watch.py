"""法案到了總統桌上以後（2026-12-24）。

起因：晶片出口管制法案 S.6088 在 12-21 兩院通過，本站 12-23 晚上寫「還沒送交總統，10 天還沒開始算」；那時讀到的官方狀態檔
是 12-22 的版本。12-23 更新的同一個檔寫的是 12-21 就送交了，期限是美東 1/1 午夜。倒數清單上完全沒有這件事。
所以：狀態由程式每 3 小時重讀官方檔，期限由送交日算出來，不靠手寫。

來源：美國政府出版局 govinfo 的法案狀態 XML（國會圖書館提供，公有領域、免登入）
  https://www.govinfo.gov/bulkdata/BILLSTATUS/{屆}/{類型}/BILLSTATUS-{屆}{類型}{號}.xml
看哪些法案：眾議院表決紀錄（wsb/data/house_votes）裡有市場主題、而且「法案通過」的那些，不是手寫名單。
規則：美國憲法第 1 條第 7 項第 2 款——總統收到後 10 天內（星期日不算）不簽也不退回，國會開會中就自動成為法律；
國會休會使他無法退回時則不成為法律（口袋否決）。聖誕節到新年的「形式會議」算不算休會有爭議，本站只寫兩種結果，不猜。"""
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
    return {"ts": max(float(d.get("ts") or 0), float(s.get("ts") or 0)), "bills": bills}


def refresh(force: bool = False, now: Optional[float] = None, fetch=None, votes: Optional[List[Dict]] = None) -> Dict:
    now = time.time() if now is None else now
    d = _load(FILE)
    if not force and now - float(d.get("ts_try") or 0) < TTL:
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
    d = {"ts_try": now, "ts": now if ok or not bills else float(d.get("ts") or 0), "bills": bills}
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(FILE)
    except OSError:
        pass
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


def line_zh(b: Dict, today: date) -> str:
    s, md = status(b, today), lambda x: f"{int(x[5:7])}/{int(x[8:10])}"      # noqa: E731
    if s == "waiting":
        e = ends(b)
        return f"{name_zh(b)}：{md(b['presented'])} 已送交總統，等他決定；期限是美東 {e.month}/{e.day} 午夜（台北 {e.astimezone(TPE):%m/%d %H:%M}）"
    if s == "overdue":
        return f"{name_zh(b)}：{md(b['presented'])} 送交總統，期限已過，官方紀錄還沒寫結果（到 {b.get('updated', '')[:10]} 的版本）"
    return {"law": f"{name_zh(b)}：{md(b.get('law') or b['latest_date'])} 已成為法律", "vetoed": f"{name_zh(b)}：{md(b.get('vetoed') or b['latest_date'])} 被總統否決",
            "signed": f"{name_zh(b)}：{md(b.get('signed') or b['latest_date'])} 總統已簽署"}.get(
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
                        "tpe": e.astimezone(TPE).strftime("%Y-%m-%d %H:%M"), "presented": b["presented"], "read": b.get("updated"), "src": b["page"]})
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
        elif s in ("law", "signed", "vetoed") and fresh(b.get(s)):
            step = "vetoed" if s == "vetoed" else "law"           # signed and "became law" are one event
        if step:
            out.append({"key": f"bill:{b['key']}:{step}", "step": step, "item": b, "line": line_zh(b, t.date())})
    return out[:3]
