"""國會重要表決自動追蹤（2026-12-16，使用者選的第 3 項）。

起因（待辦 12-11 晚班）：12-10 美東 15:32 眾院否決國防授權法案的議事規則（197–224，roll 351），
12-11 白天的主線還寫「還沒看到表決結果」：網站沒有任何地方讀國會表決。

來源：眾議院書記官的官方表決 XML https://clerk.house.gov/evs/{年}/roll{序號}.xml（免登入，序號每年從 1 起依序遞增）。
12-16 家裡電腦實測：舊的年度索引頁 index.asp 已經 404，但每一筆 XML 都讀得到；不存在的序號也回 200，
內容是 65 bytes 的錯誤字串，所以要看內容判斷。參議院的 vote_menu XML 回 403（沒有偽裝瀏覽器去繞），先不收。

每一筆：日期時間（美東）、法案編號、表決問題、結果、說明、贊成／反對（全體與兩黨）。用關鍵字對到市場主題
（撥款與停擺、債務上限、國防授權、關稅與貿易、中國與台灣、晶片、加密貨幣、稅、能源、銀行與聯準會、AI），
有主題的表決送進主線追蹤（官方文件），主題表決裡「議事規則被否決」或「法案通過／否決」另外推播。
只寫表決結果，不推論法案最後會不會成為法律。"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional
from xml.etree import ElementTree as ET_

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_house_votes.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "house_votes_seed.json"
URL = "https://clerk.house.gov/evs/{y}/roll{n:03d}.xml"
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
TTL = 3600
KEEP_D = 120
PER_RUN = 25
FIRST_BACK = 40                    # first fill: the last 40 roll calls of the year
ET = timezone(timedelta(hours=-5))

# topic, English pattern (vote description + bill number + question), first-moving asset, its Chinese name
TOPICS = (
    ("撥款與政府停擺", r"appropriation|continuing resolution|government shutdown|further continuing|omnibus", "^TNX", "美債 10 年殖利率"),
    ("債務上限", r"debt limit|debt ceiling|public debt limit|statutory limit on the public debt", "^TNX", "美債 10 年殖利率"),
    ("國防授權", r"national defense authorization|\bNDAA\b|defense appropriations", "ITA", "美國國防股 ETF"),
    ("關稅與貿易", r"tariff|trade agreement|trade act|reciprocal trade|section 232|section 301|customs|de minimis", "^GSPC", "標普 500"),
    ("中國與台灣", r"\bchina\b|chinese|people's republic|\bPRC\b|taiwan|hong kong|\bCCP\b", "TSM", "台積電 ADR"),
    ("晶片與出口管制", r"semiconductor|\bchips?\b|export control|outbound investment|entity list", "^SOX", "費城半導體"),
    ("加密貨幣與穩定幣", r"stablecoin|digital asset|crypto|blockchain|bitcoin|central bank digital currency|\bCBDC\b", "BTC-USD", "比特幣"),
    ("稅與預算調和", r"\btax\b|taxation|reconciliation|internal revenue|budget resolution", "^GSPC", "標普 500"),
    ("能源", r"\benergy\b|oil|natural gas|\bLNG\b|pipeline|nuclear|electric grid|permitting", "CL=F", "原油"),
    ("銀行與聯準會", r"federal reserve|\bbank(?:s|ing)?\b|financial stability|securities and exchange|deposit insurance|housing finance", "^TNX", "美債 10 年殖利率"),
    ("AI 與科技", r"artificial intelligence|\bAI\b|data center|broadband|technology platform|social media", "^NDX", "那斯達克 100"),
)
_RX = [(t, re.compile(p, re.I), s, z) for t, p, s, z in TOPICS]
PASSAGE = re.compile(r"on passage|suspend the rules and pass|conference report|motion to concur|overrid(?:e|ing) the veto|"
                     r"suspend the rules and agree", re.I)
RULE = re.compile(r"providing for consideration", re.I)
ERR = "Error sanitizing"


def topic(text: str) -> Optional[Dict]:
    hits = [(t, s, z) for t, rx, s, z in _RX if rx.search(text or "")]
    if not hits:
        return None
    return {"topic": "、".join(dict.fromkeys(t for t, _s, _z in hits)), "sym": hits[0][1], "sym_zh": hits[0][2]}


def _t(root, path: str) -> str:
    x = root.find(path)
    return (x.text or "").strip() if x is not None and x.text else ""


def parse(xml: str, year: int, roll: int) -> Optional[Dict]:
    """One roll-call XML → a plain row; None for the 65-byte 'Error sanitizing' body or anything unreadable."""
    if not xml or ERR in xml[:200] or "<rollcall-vote" not in xml:
        return None
    try:
        root = ET_.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)
    except ET_.ParseError:
        return None
    md = root.find("vote-metadata")
    if md is None:
        return None
    try:
        day = datetime.strptime(_t(md, "action-date"), "%d-%b-%Y").date()
    except ValueError:
        return None
    tm = md.find("action-time")
    hm = (tm.get("time-etz") if tm is not None else "") or "12:00"
    party = {}
    for p in md.findall("vote-totals/totals-by-party"):
        nm = _t(p, "party")
        try:
            party[nm[:1]] = [int(_t(p, "yea-total") or 0), int(_t(p, "nay-total") or 0)]
        except ValueError:
            pass
    tot = md.find("vote-totals/totals-by-vote")
    try:
        yea, nay = int(_t(tot, "yea-total") or 0), int(_t(tot, "nay-total") or 0)
    except (ValueError, AttributeError):
        yea = nay = None
    if yea is None or (not yea and not nay):            # some votes total Aye/No as yea/nay already; else count the records
        recs = [(_t(r, "vote") or "").lower() for r in root.findall("vote-data/recorded-vote")]
        yea = sum(v in ("yea", "aye") for v in recs)
        nay = sum(v in ("nay", "no") for v in recs)
    legis = _t(md, "legis-num")
    q, res, desc = _t(md, "vote-question"), _t(md, "vote-result"), _t(md, "vote-desc")
    try:
        ts = datetime.fromisoformat(f"{day.isoformat()} {hm}").replace(tzinfo=ET).timestamp()
    except ValueError:
        ts = datetime(day.year, day.month, day.day, 12, tzinfo=ET).timestamp()
    row = {"year": year, "roll": roll, "date": day.isoformat(), "time": hm, "ts": ts, "legis": legis, "question": q,
           "type": _t(md, "vote-type"), "result": res, "desc": desc, "yea": yea, "nay": nay, "party": party,
           "url": URL.format(y=year, n=roll)}
    row.update(topic(f"{desc} {legis}") or {})
    row["kind"] = kind(row)
    return row


def kind(r: Dict) -> str:
    """'rule_failed' (a rule for a bill voted down: rare, stalls the bill), 'passage' (final votes), 'rule', or 'other'."""
    q, desc, res = r.get("question") or "", r.get("desc") or "", (r.get("result") or "").lower()
    if RULE.search(desc) and "resolution" in q.lower():
        return "rule_failed" if "fail" in res else "rule"
    if PASSAGE.search(q):
        return "passage"
    return "other"


def result_zh(r: Dict) -> str:
    res = (r.get("result") or "").lower()
    return "通過" if ("pass" in res or "agreed" in res) else "否決" if ("fail" in res or "reject" in res) else (r.get("result") or "")


def kind_zh(r: Dict) -> str:
    return {"rule_failed": "議事規則被否決", "rule": "議事規則", "passage": "法案表決"}.get(r.get("kind"), "程序表決")


def _get(year: int, roll: int) -> str:
    import requests
    r = requests.get(URL.format(y=year, n=roll), headers=UA, timeout=20)
    return r.text if r.status_code == 200 else ""


def _exists(fetch, year: int, roll: int) -> Optional[Dict]:
    try:
        return parse(fetch(year, roll), year, roll)
    except Exception as e:  # noqa: BLE001
        log.info("house roll %s/%s: %s", year, roll, e)
        return None


def find_last(fetch, year: int, lo: int = 0) -> int:
    """Highest roll number that exists this year (exponential probe, then binary search); 0 when none yet."""
    hi = max(lo, 1)
    while _exists(fetch, year, hi) and hi < 2000:
        lo, hi = hi, hi * 2
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if _exists(fetch, year, mid):
            lo = mid
        else:
            hi = mid
    return lo


def refresh(force: bool = False, now: Optional[float] = None, fetch=None, per_run: int = PER_RUN) -> Dict:
    d = _load(FILE)
    now = time.time() if now is None else now
    if not force and now - float(d.get("ts_try") or 0) < TTL and d.get("votes"):
        return with_seed(d)
    d["ts_try"] = now
    fetch = fetch or _get
    year = datetime.fromtimestamp(now, ET).year
    last = d.setdefault("last", {})
    votes = {f"{v['year']}-{v['roll']}": v for v in d.get("votes") or []}
    n = int(last.get(str(year)) or 0)
    if not n:                                            # first fill of a year: find where the year is now
        top = find_last(fetch, year)
        n = max(0, top - FIRST_BACK)
    added, misses = 0, 0
    while added < per_run and misses < 2:
        r = _exists(fetch, year, n + 1)
        if not r:
            misses += 1                                  # one gap is retried next run (the clerk posts a few minutes late)
            break
        votes[f"{year}-{n + 1}"] = {**r, "seen": (votes.get(f"{year}-{n + 1}") or {}).get("seen") or now}
        n += 1
        added += 1
    last[str(year)] = n
    cut = now - KEEP_D * 86400
    d["votes"] = sorted((v for v in votes.values() if float(v.get("ts") or 0) >= cut), key=lambda v: (v["year"], v["roll"]), reverse=True)
    d["first_seen"] = d.get("first_seen") or now
    if added or d["votes"]:
        d["ts"] = now
    d["fetched"] = time.strftime("%Y-%m-%d %H:%M")
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(FILE)
    except OSError:
        pass
    return with_seed(d)


def _load(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def with_seed(d: Dict) -> Dict:
    s = _load(SEED)
    if not s.get("votes"):
        return d
    have = {f"{v['year']}-{v['roll']}": v for v in d.get("votes") or []}
    for v in s["votes"]:
        have.setdefault(f"{v['year']}-{v['roll']}", v)
    out = dict(d)
    out["votes"] = sorted(have.values(), key=lambda v: (v["year"], v["roll"]), reverse=True)
    out["ts"] = max(float(d.get("ts") or 0), float(s.get("ts") or 0))
    out["first_seen"] = min(x for x in (d.get("first_seen"), s.get("first_seen")) if x) if (d.get("first_seen") or s.get("first_seen")) else None
    return out


def load() -> Dict:
    return with_seed(_load(FILE))


def write_seed(path=SEED) -> Dict:
    d = refresh()
    if d.get("votes"):
        Path(path).write_text(json.dumps({k: d[k] for k in ("votes", "ts", "first_seen", "fetched") if k in d},
                                         ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return d


def title_en(v: Dict) -> str:
    """The thread-archive title: English words so the story-thread keywords match the bill text."""
    return (f"House roll call {v['roll']}: {v.get('legis')} {v.get('question')} — {v.get('result')} {v.get('yea')}–{v.get('nay')}. "
            f"{(v.get('desc') or '')[:220]}")


def thread_items(d: Dict) -> List[Dict]:
    """Topic votes as official items for wsb.analytics.threads.archive (t, u, s, o, ts, off, lang)."""
    return [{"t": title_en(v), "u": v["url"], "s": "美國眾議院", "o": "house", "ts": v["ts"], "off": True, "lang": "en"}
            for v in d.get("votes") or [] if v.get("topic")]


def alerts(d: Dict, now: float, fresh_h: float = 30) -> List[Dict]:
    """Votes worth a push: a market topic AND (a rule voted down, or a final passage vote); first seen in the last 30 hours,
    held in the last 48 hours, never on the first fill."""
    first = float(d.get("first_seen") or now)
    out = []
    for v in d.get("votes") or []:
        seen = float(v.get("seen") or 0)
        if not v.get("topic") or v.get("kind") not in ("rule_failed", "passage"):
            continue
        if now - seen > fresh_h * 3600 or seen <= first + 60 or now - float(v.get("ts") or 0) > 48 * 3600:
            continue                                     # (a first fill catching up on older votes never pushes them)
        out.append({"key": f"house:{v['year']}:{v['roll']}", "item": v, "lv": 2 if v["kind"] == "rule_failed" else 1})
    return out[:3]


def line_zh(v: Dict) -> str:
    """One plain Chinese line for the card and the Discord message (the bill text stays in English)."""
    p = v.get("party") or {}
    zh = {"R": "共和黨", "D": "民主黨", "I": "無黨籍"}
    parties = "；".join(f"{zh[k]} {y}–{n}" for k, (y, n) in p.items() if k in zh and (k != "I" or y or n))
    what = "議事規則被否決" if v.get("kind") == "rule_failed" else f"{kind_zh(v)}{result_zh(v)}"
    need = "，需三分之二" if "2/3" in str(v.get("type") or "") else ""
    return (f"眾議院 {v['date'][5:].replace('-', '/')} {v.get('time', '')}（美東）{what} {v.get('yea')}–{v.get('nay')}{need}"
            + (f"（{parties}）" if parties else "") + f"：{v.get('legis')}，{v.get('question')}")
