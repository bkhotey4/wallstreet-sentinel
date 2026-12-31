"""SEC 重大申報警報（建置端）：追蹤公司申報 8-K 第 5.02 項（董事或高階主管離職、任命、薪酬安排），或少見而本身就是新聞的
項目（1.03 破產、1.05 重大資安事件、2.06 資產減損、3.01 下市通知、4.02 財報須重編；2026-11-14 起加上 2.04 債務被要求提前清償、
5.01 控制權變動、2.05 裁員或關廠重整、2.01 完成重大收購或出售），就記下來，保留 3 天。
另外讀 SEC 最新的 Schedule 13D（有人持股逾 5% 而且不排除介入經營；13D/A 是更新），對象是追蹤公司時也記一則。

即時的部分在 Cloudflare 函式 /api/news（每 2 分鐘看 SEC 最新 100 份 8-K）；SEC 的「最新申報」清單忙的時候 1～2 小時就滾掉，
所以每次建置也翻頁讀到上次看過的地方，記進 data_cache/econ_sec502.json（CI 保留 econ_*），寫成公開的 sec_alerts.json，
函式把它和即時清單合併，警報不會因為清單滾動而消失。
判斷「離職／任命／薪酬」與職位（執行長、財務長…）只看申報原文第 5.02 項開頭的文字，判斷不出來就只寫「高層人事異動」。"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from html import unescape
from typing import Dict, List, Optional

from ..config import DATA_DIR, SEC_USER_AGENT
from . import http

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_sec502.json"
FEED = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&company=&dateb=&owner=include"
        "&count=100&start={start}&output=atom")
HDR = {"User-Agent": SEC_USER_AGENT}
KEEP_S = 3 * 86400
PAGES = 8
KIND_V = 8                      # bump when kind() changes: stored personnel alerts are read again once (8: 12-26 「may elect to defer」 is a choice, not an election;4/5: 11-18 HD flags, initials; 6: 12-10 pay-only, dated background, unit heads)
FEED_13D = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=SCHEDULE+13D&company=&dateb=&owner=include"
            "&count=100&start={start}&output=atom")
PAGES_13D = 3
# 12-05: NVIDIA's NT 10-Q (12-04 16:45 ET: material weaknesses, ICFR conclusions no longer relied on, Taiwan shipments
# re-evaluated) reached neither Discord nor the site — only 8-Ks and 13Ds were read.  A late-filing notice is one page.
FEED_NT = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=NT&company=&dateb=&owner=include"
           "&count=100&start=0&output=atom")
NT_FORMS = ("NT 10-Q", "NT 10-K", "NT 20-F")
# 12-05 (backlog #317): a 10-Q / 10-K that newly says its disclosure controls "were not effective" is the filing-day form of
# "the company found a material weakness".  NVIDIA's came as an NT 10-Q first; most companies just write it into Item 4 /
# Item 9A.  SEC full-text search (EFTS) on the standard conclusion sentence, watched companies only, and only when the
# same company's filings of the year before did not already say it (a weakness carried quarter after quarter is old news).
EFTS = "https://efts.sec.gov/LATEST/search-index"
MW_Q = '"disclosure controls and procedures were not effective"'
MW_EVERY_S = 6 * 3600
MW_FORMS = {"10-Q": "季報", "10-K": "年報", "10-Q/A": "季報修正版", "10-K/A": "年報修正版"}


def parse_mw(js: Dict) -> List[Dict]:
    """EFTS hits → {cik, acc, form, date, url} (one row per filing; exhibits of the same filing are dropped)."""
    out, seen = [], set()
    for h in ((js or {}).get("hits") or {}).get("hits") or []:
        src, _id = h.get("_source") or {}, str(h.get("_id") or "")
        acc, _, fn = _id.partition(":")
        form = src.get("form") or src.get("root_form") or ""
        ciks = src.get("ciks") or []
        if form not in MW_FORMS or not ciks or not acc or not fn or acc in seen:
            continue
        seen.add(acc)
        cik = str(int(ciks[0]))
        out.append({"cik": cik, "acc": acc, "form": form, "date": src.get("file_date") or "",
                    "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{fn}"})
    return out


def _ymd(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


async def mw_new(watch: Dict[str, list], now: float, get=None) -> List[Dict]:
    """Watched companies whose 10-Q/10-K of the last 4 days says controls were not effective, and whose filings of the
    13 months before did not."""
    get = get or (lambda params: http.get(EFTS, kind="json", headers=HDR, params=params, timeout=20, retries=0))
    rows = []
    for page in range(5):
        js = await get({"q": MW_Q, "forms": ",".join(MW_FORMS), "dateRange": "custom", "startdt": _ymd(now - 4 * 86400),
                        "enddt": _ymd(now), "from": page * 100})
        got = parse_mw(js)
        rows += got
        if len(((js or {}).get("hits") or {}).get("hits") or []) < 100:
            break
    out = []
    for r in rows:
        if r["cik"] not in watch:
            continue
        d = datetime.strptime(r["date"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() if r["date"] else now
        prev = await get({"q": MW_Q, "ciks": f"{int(r['cik']):010d}", "dateRange": "custom",
                          "startdt": _ymd(d - 400 * 86400), "enddt": _ymd(d - 86400)})
        if parse_mw(prev):
            continue                                   # said so before: not new
        out.append({**r, "ts": int(d)})
    return out


# 12-31 (backlog 12-28): Super Micro's proxy (PRE 14A 12-14, DEF 14A 12-23) asks holders to lift the authorized common shares from
# 1.0 to 1.75 billion; no 8-K is filed for that, so nothing told the user.  SEC full-text search on the standard phrases, watched
# companies only, and only when the text itself gives "from N to M" shares (Lam's 2026-09-24 proxy has the phrase, no numbers).
# Replay 2026-09-01 -> 12-31, 192 companies: 1 alert.  A DEF 14A that repeats its own PRE 14A is not a second alert.
AU_QS = ('"increase the number of authorized shares"', '"increase in the number of authorized shares"',
         '"increase in authorized shares"', '"increase the total number of authorized shares"')
AU_FORMS = ("PRE 14A", "DEF 14A")
AU_EVERY_S = 6 * 3600
AU_BUDGET_S = 12
_AU_RX = re.compile(r"(?i)authorized[^.;]{0,160}?\bfrom\s+(\d[\d,]{6,})\s+(?:shares\s+)?to\s+(\d[\d,]{6,})")


def authorized_of(text: str) -> Optional[Dict[str, int]]:
    """{"from": N, "to": M} when a proxy asks to raise the authorized shares; None otherwise (a cut, or no numbers)."""
    for m in _AU_RX.finditer(text or ""):
        a, b = (int(x.replace(",", "")) for x in m.groups())
        if b > a:
            return {"from": a, "to": b}
    return None


def shares_zh(n: int) -> str:
    return f"{n / 1e8:,.4g} 億股" if n >= 1e8 else f"{n / 1e4:,.0f} 萬股"


async def au_new(watch: Dict[str, list], now: float, get=None, text=None) -> List[Dict]:
    """Watched companies whose proxy of the last 4 days asks for more authorized shares, first time in 90 days."""
    get = get or (lambda params: http.get(EFTS, kind="json", headers=HDR, params=params, timeout=8, retries=2))     # answers 500 now and then
    text = text or (lambda url: http.get(url, kind="text", headers=HDR, timeout=8, retries=0))

    async def find(a: float, b: float, cik: str = "") -> Dict[str, Dict]:
        base = {"forms": ",".join(AU_FORMS), "dateRange": "custom", "startdt": _ymd(a), "enddt": _ymd(b), **({"ciks": f"{int(cik):010d}"} if cik else {})}
        got: Dict[str, Dict] = {}
        for js in await asyncio.gather(*(get({"q": q, **base}) for q in AU_QS)):
            if "hits" not in (js or {}):
                raise ValueError("SEC full-text search gave no result list")     # an error answer is not "none found"
            for h in (js["hits"] or {}).get("hits") or []:
                src, (acc, _, fn) = h.get("_source") or {}, str(h.get("_id") or "").partition(":")
                c = str(int((src.get("ciks") or ["0"])[0]))
                if acc and fn and src.get("form") in AU_FORMS and c in watch:
                    got.setdefault(acc, {"cik": c, "acc": acc, "form": src["form"], "date": src.get("file_date") or "",
                                         "url": f"https://www.sec.gov/Archives/edgar/data/{c}/{acc.replace('-', '')}/{fn}"})
        return got

    out = []
    for r in (await find(now - 4 * 86400, now)).values():
        n = authorized_of(_text(await text(r["url"])))
        if not n:
            continue
        d = datetime.strptime(r["date"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() if r["date"] else now
        if any(x["acc"] != r["acc"] for x in (await find(d - 90 * 86400, d, r["cik"])).values()):
            continue                                     # the preliminary version already said it
        out.append({**r, "ts": int(d), "sh_from": n["from"], "sh_to": n["to"]})
    return out


NT_FLAGS = (("material weakness", "重大內控缺失"), ("investigation", "調查中"), ("no longer be relied", "先前結論不可再信賴"),
            ("restate", "可能重編財報"), ("export control", "出口管制"), ("subpoena", "收到傳票"), ("resign", "有人辭職"))


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def _text(x: str) -> str:
    x = re.sub(r"<!\[CDATA\[(.*?)\]\]>", lambda m: m.group(1), x or "", flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(re.sub(r"<[^>]+>", " ", x)))).strip()   # escaped HTML too


def parse_feed(xml: str) -> List[Dict]:
    """Every 8-K entry: {cik, ts, url, acc, items}."""
    out = []
    for e in re.findall(r"<entry>.*?</entry>", xml or "", re.S):
        title = _text((re.search(r"<title>(.*?)</title>", e, re.S) or [None, ""])[1])
        cm = re.search(r"\((\d{10})\)", title)
        um = re.search(r'<link[^>]*href="([^"]+)"', e)
        tm = re.search(r"<updated>([^<]+)</updated>", e)
        if not (cm and um and tm):
            continue
        try:
            ts = int(datetime.fromisoformat(tm.group(1)).timestamp())
        except ValueError:
            continue
        summ = _text((re.search(r"<summary[^>]*>(.*?)</summary>", e, re.S) or [None, ""])[1])
        am = re.search(r"accession-number=([\d-]+)", e) or re.search(r"AccNo:\s*([\d-]+)", summ)
        acc = am.group(1) if am else ""
        out.append({"cik": str(int(cm.group(1))), "ts": ts, "url": um.group(1).replace("http://", "https://"), "acc": acc,
                    "items": re.findall(r"Item (\d\.\d\d)", summ)})
    return out


# 12-30: Alphabet's 8-K 1.05 (12-29 09:24 ET, Gemini code stolen) sent no alert: the latest-filings feed prints no line at all for
# item 1.05 (553 entries read: 1.05 never appears, and an 8-K with 1.05 + 9.01 would show only 9.01).  The filing's own index page
# does list it, so the items of a watched company's 8-K are read there.
ITEMS_V = 2                     # bump to page the last RESCAN_S again once after the item reading changes
RESCAN_S = 2 * 86400


def index_items(page: str) -> List[str]:
    """Item numbers on an EDGAR filing index page (the header block above the document table)."""
    return re.findall(r"Item (\d\.\d\d)", _text(page).split("Document Format Files")[0])


async def read_items(index_url: str) -> Optional[List[str]]:
    """The 8-K's items from its index page; None when SEC could not be read or the page lists none."""
    try:
        return index_items(await http.get(index_url, kind="text", headers=HDR, timeout=10, retries=0)) or None
    except Exception as e:  # noqa: BLE001
        log.info("SEC 8-K items %s: %s", index_url, e or type(e).__name__)
        return None


def parse_13d(xml: str) -> List[Dict]:
    """Schedule 13D / 13D/A filings, one row each: {cik (the company held), filer, form, ts, url, acc}."""
    by: Dict[str, Dict] = {}
    for e in re.findall(r"<entry>.*?</entry>", xml or "", re.S):
        title = _text((re.search(r"<title>(.*?)</title>", e, re.S) or [None, ""])[1])
        m = re.match(r"SCHEDULE 13D(/A)?\s*-\s*(.*?)\s*\((\d{10})\)\s*\((Subject|Filed by)\)", title)
        am = re.search(r"accession-number=([\d-]+)", e)
        um = re.search(r'<link[^>]*href="([^"]+)"', e)
        tm = re.search(r"<updated>([^<]+)</updated>", e)
        if not (m and am and um and tm):
            continue
        try:
            ts = int(datetime.fromisoformat(tm.group(1)).timestamp())
        except ValueError:
            continue
        d = by.setdefault(am.group(1), {"acc": am.group(1), "ts": ts, "form": "13D/A" if m.group(1) else "13D", "filer": "", "cik": ""})
        if m.group(4) == "Subject":
            d["cik"], d["url"] = str(int(m.group(3))), um.group(1).replace("http://", "https://")
        elif not d["filer"]:
            d["filer"] = m.group(2).strip()
    return [d for d in by.values() if d["cik"] and d.get("url")]


def parse_nt(xml: str) -> List[Dict]:
    """NT 10-Q / NT 10-K / NT 20-F filings: {cik, form, ts, url, acc} (fund forms such as NT-NCEN are left out)."""
    out = []
    for e in re.findall(r"<entry>.*?</entry>", xml or "", re.S):
        title = _text((re.search(r"<title>(.*?)</title>", e, re.S) or [None, ""])[1])
        m = re.match(r"(NT 10-Q|NT 10-K|NT 20-F)(/A)?\s*-\s*.*?\((\d{10})\)", title)
        am = re.search(r"accession-number=([\d-]+)", e)
        um = re.search(r'<link[^>]*href="([^"]+)"', e)
        tm = re.search(r"<updated>([^<]+)</updated>", e)
        if not (m and am and um and tm) or m.group(2):
            continue
        try:
            ts = int(datetime.fromisoformat(tm.group(1)).timestamp())
        except ValueError:
            continue
        out.append({"cik": str(int(m.group(3))), "form": m.group(1), "ts": ts, "acc": am.group(1),
                    "url": um.group(1).replace("http://", "https://")})
    return out


def nt_flags(text: str) -> List[str]:
    """What the late-filing notice's narrative admits, in plain words."""
    low = (text or "").lower()
    i = low.find("part iii")
    seg = low[i:i + 8000] if i >= 0 else low[:8000]
    return [zh for en, zh in NT_FLAGS if en in seg]


async def read_nt(index_url: str) -> Dict:
    try:
        idx = await http.get(index_url, kind="text", headers=HDR, timeout=20, retries=1)
        m = re.search(r'href="(?:/ix\?doc=)?(/Archives/edgar/data/[^"]+?\.htm)"', idx or "")   # the notice is the first document
        doc = m.group(1) if m else ""
        if not doc:
            return {}
        return {"flags": nt_flags(_text(await http.get("https://www.sec.gov" + doc, kind="text", headers=HDR, timeout=20, retries=1)))}
    except Exception as e:  # noqa: BLE001
        log.info("SEC NT %s: %s", index_url, e)
        return {}


# ---- 2026-11-29 backlog: 13D/A were listed but never read.  Since 2024-12-18 a Schedule 13D is structured XML
# (primary_doc.xml) whose cover page gives each reporting person's percentOfClass, so "raised to 9 %" or "fell below 5 %"
# can be told from a routine update.  The previous percent comes from the holder's own previous 13D/13D-A on the same
# company (data.sec.gov submissions of the first reporting person); older paper-style SC 13D filings are not read.
def parse_13d_xml(x: str) -> Dict:
    """{pct (highest reporting person's percent of class), amend, issuer (CIK), persons [CIK…]} from primary_doc.xml."""
    pcts = []
    for v in re.findall(r"<percentOfClass>\s*([\d.]+)\s*</percentOfClass>", x or ""):
        try:
            pcts.append(float(v))
        except ValueError:
            pass
    am = re.search(r"<amendmentNo>\s*(\d+)\s*</amendmentNo>", x or "")
    im = re.search(r"<issuerCIK>\s*(\d+)\s*</issuerCIK>", x or "")
    return {"pct": max(pcts) if pcts else None, "amend": int(am.group(1)) if am else 0,
            "issuer": str(int(im.group(1))) if im else "",
            "persons": [str(int(c)) for c in re.findall(r"<reportingPersonCIK>\s*(\d+)\s*</reportingPersonCIK>", x or "")]}


def fmt_pct(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def holder_move(form: str, pct: Optional[float], prev: Optional[float]) -> Dict:
    """moved (worth pinning and a message) and its loudness for a 13D/A: below 5 % = the holder is out (final amendment);
    a change of ≥ 1 point vs the holder's last filing; ≥ 2 points or crossing 10 % / 20 % is louder."""
    if form != "13D/A" or pct is None:
        return {"moved": False}
    if pct < 5:
        return {"moved": True, "sev13": 3}
    if prev is not None and abs(pct - prev) >= 1:
        cross = any(min(pct, prev) < b <= max(pct, prev) for b in (10, 20))
        return {"moved": True, "sev13": 3 if abs(pct - prev) >= 2 or cross else 2}
    return {"moved": False}


def alert_ts(a: Dict) -> float:
    """When the alert could first be sent.  Full-text search gives only the filing DATE (midnight UTC), and the search runs every
    6 hours, so those alerts were always older than the 6-hour push limit and never reached Discord (found 12-31, "MW" since 12-05)."""
    return a.get("found") or a["ts"]


def listed_only(a: Dict) -> bool:
    """A routine 13D/A: shown on the site, never pinned or pushed."""
    return a.get("item") == "13D/A" and not a.get("moved")


async def read_13d(index_url: str, acc: str, budget_s: float = 8) -> Dict:
    """Percent of class now and in the same holder's previous 13D/13D-A on this company (None when not found)."""
    t0 = time.monotonic()
    base = index_url.rsplit("/", 1)[0]
    try:
        cur = parse_13d_xml(await http.get(base + "/primary_doc.xml", kind="text", headers=HDR, timeout=8, retries=0))
    except Exception as e:  # noqa: BLE001
        log.info("SEC 13D xml %s: %s", acc, e)
        return {}
    out = {"pct": cur["pct"], "amend": cur["amend"], "prev": None}
    if cur["pct"] is None or not cur["persons"] or not cur["issuer"] or not cur["amend"]:
        return out
    try:
        js = await http.get(f"https://data.sec.gov/submissions/CIK{int(cur['persons'][0]):010d}.json", headers=HDR, timeout=8, retries=0)
        r = ((js or {}).get("filings") or {}).get("recent") or {}
        rows = list(zip(r.get("form") or [], r.get("accessionNumber") or []))
        accs = [x[1] for x in rows]
        i = accs.index(acc) if acc in accs else -1
        tries = 0
        for f, a in rows[i + 1:] if i >= 0 else []:
            if f not in ("SCHEDULE 13D", "SCHEDULE 13D/A"):
                continue
            if tries >= 3 or time.monotonic() - t0 > budget_s:
                break
            tries += 1
            px = parse_13d_xml(await http.get(f"https://www.sec.gov/Archives/edgar/data/{int(cur['persons'][0])}/{a.replace('-', '')}/primary_doc.xml",
                                              kind="text", headers=HDR, timeout=8, retries=0))
            if px["issuer"] == cur["issuer"] and px["pct"] is not None:
                out["prev"] = px["pct"]
                break
    except Exception as e:  # noqa: BLE001
        log.info("SEC 13D previous %s: %s", acc, e)
    return out


def main_doc(index_html: str) -> str:
    """The 8-K document itself from a filing index page (the row typed 8-K), not an exhibit such as the press release."""
    for row in re.findall(r"<tr.*?</tr>", index_html or "", re.S | re.I):
        m = re.search(r'href="(?:/ix\?doc=)?(/Archives/edgar/data/[^"]+?\.htm)"', row)       # inline-XBRL viewer links too
        if m and re.search(r">\s*8-K\s*<", row):
            return m.group(1)
    return ""


# 2026-12-10: on the 10 personnel filings of 12-07 → 12-09, five titles were wrong.  NVIDIA 「執行長離職」 was a pay filing that
# recounts November's resignation (he is back since 11-22); Constellation 「執行長離職」 was its CEO handing over the President title;
# Accenture's was the head of the Americas; Lowe's 「高層離職」 was an option grant; AMD's 「總裁離職」 was an Executive Vice President.
# The rules below (same in functions/api/news.js): the item's own letters, dated background, what the person keeps, whose CEO.
_MONTH = {m: i + 1 for i, m in enumerate("January February March April May June July August September October November December".split())}
_DATE_RX = re.compile(r"\b(" + "|".join(_MONTH) + r")\s+(\d{1,2}),\s+(20\d\d)\b")
_LEAVE = re.compile(r"\bresign(?:s|ed|ing|ation)?\b|\bstep(?:s|ped|ping)? down\b|\bdepart(?:s|ed|ing|ure)?\b|\bwill not stand\b|not (?:to )?stand for re-?election"
                    r"|\bleav(?:e|es|ing) the company\b|\bcease[sd]? to (?:serve|be)\b", re.I)
_LEAVE_SOFT = re.compile(r"\bretir(?:e|es|ed|ing|ement)\b|\bterminat(?:e|es|ed|ing|ion)\b", re.I)    # also words of pay plans
_IF = re.compile(r"\bif\b|\bin the event\b|\bwithout cause\b|\bgood reason\b|\bseverance\b|\bdisability\b|\beligib|\bqualifying\b|\bvest", re.I)
_JOIN = re.compile(r"\b(?:appoint(?:s|ed|ing|ment|ments)?|named(?! executive)|elect(?:s|ed|ion)?|promot(?:e|es|ed|ion)|succeed(?:s|ed)?)\b", re.I)
_BACK = re.compile(r"\breinstat(?:e|es|ed|ing|ement)\b", re.I)
# a new director's biography: 「served as Chief Executive Officer until his retirement in 2024」 (HII 10-20, VRTX 10-20)
_BIO = re.compile(r"\b(?:until|before|prior to|following|after|since)\b[^.;]{0,30}\b(?:his|her|their|he|she)\b[^.;]{0,25}\b(?:retire|resign|depart|step)|\bhas served\b|\bserved as\b|\bformer(?:ly)?\b", re.I)
_PAY = re.compile(r"compensat|bonus|award|salary|incentive|equity grant|option", re.I)
_KEEPS = re.compile(r"\b(?:remain|continu\w+)(?:\s+(?:in|to|his|her|their|serve|serving|role|roles|position|service|employment|with|the|company|until))*\s+as\s+[^.;,]*", re.I)
_CEO = re.compile(r"Chief Executive Officer|\bCEO\b")
# "Chief Executive Officer—Americas", "CEO of its Asia division": a unit's head, not the company's
_UNIT = re.compile(r"(?:Chief Executive Officer|\bCEO\b)(?:\s*[—–-]\s*[A-Z]\w+|,?\s+(?:of|for)\s+(?:the |its |our )?(?:[A-Z][\w&]*\s+){1,5}"
                   r"(?:division|segment|business|unit|region|group|operations)\b)|(?-i:\bPresident,\s+(?!Chief|CEO|and\b)[A-Z]\w+(?:\s+[A-Z&]\w*)*)", re.I)
_VP = re.compile(r"(?:(?:Senior|Executive|Corporate|Group)\s+)*Vice\s+(?:President|Chair(?:man|woman|person)?)", re.I)

_TOLD = re.compile(r"\b(?:notified|announced|informed|gave notice|decision|intent(?:ion)?)\b", re.I)                # …unless it is the notice itself (DELL 10-21)


def item502(text: str) -> str:
    """The text of Item 5.02 only.  AT&T's cover page alone is longer than the 12,000 characters read before 12-10."""
    i = re.search(r"Item\s*5\.02", text or "", re.I)
    w = text[i.start(): i.start() + 6000] if i else (text or "")[:6000]
    # the item's standard heading names every kind ("Departure of Directors…; Appointment…; Compensatory Arrangements…") — drop it
    w = re.sub(r"Item\s*5\.02[.:]?\s*Departure of Directors.*?Compensatory Arrangements? of Certain Officers\.?", " ", w, count=1, flags=re.I | re.S)
    return re.split(r"Item\s*(?!5\.02)\d\.\d\d|\bSIGNATURES?\b", w, maxsplit=1)[0].strip()


def letters(w: str) -> set:
    """The item's own letters when it opens with one: (a)/(b) a departure, (c)/(d) an appointment, (e) pay alone."""
    head = re.match(r"[\s.]*((?:\(([a-f])\)[\s,&]*(?:and\s+)?)+)", w)
    if not head:
        return set()
    return set(re.findall(r"\(([a-f])\)", head.group(1))) | set(re.findall(r"(?<=[.:])\s+\(([a-f])\)\s+(?=[A-Z])", w))


def event_date(text: str) -> Optional[datetime]:
    m = re.search(r"earliest\s+event\s+reported\)?\W{0,5}", text or "", re.I)
    d = _DATE_RX.search((text or "")[m.start() - 60: m.end() + 60]) if m and m.start() >= 60 else None
    return _d(d) if d else None


def _d(m) -> Optional[datetime]:
    try:
        return datetime(int(m.group(3)), _MONTH[m.group(1)], int(m.group(2)))
    except ValueError:
        return None


def old_news(sent: str, ev: Optional[datetime]) -> bool:
    """Every full date in the sentence is more than 10 days before the event reported (the form is due in 4 business days)."""
    ds = [x for x in (_d(m) for m in _DATE_RX.finditer(sent)) if x]
    return bool(ev and ds) and max(ds) < ev - timedelta(days=10)


def seat_of(sent: str) -> str:
    x = _VP.sub(" ", sent)
    if re.search(r"\b(?:resign\w*|retire\w*|step(?:ping)? down|depart\w*)\s+from\s+(?:its|the|our)\s+Board\b", x, re.I):
        return "董事"                                             # the new job elsewhere may be named in the same sentence (ABBV 11-02)
    if re.search(r"(?:from|on|to|of) (?:its|the|our) Board\b(?! of Directors of (?!the Company))|re-?election|as (?:a |an )?(?:independent )?director\b", x, re.I) \
            and not re.search(r"\bas\s+(?:the |its |our |interim )?(?:[\w’'&]+\s+){0,4}?(?:President|Chief \w+ Officer|CEO|CFO|COO|Chair)", x):
        return "董事"
    if _UNIT.search(x):
        return "部門主管"
    return ("執行長" if _CEO.search(x) else "財務長" if re.search(r"Chief Financial Officer|\bCFO\b", x)
            else "營運長" if re.search(r"Chief Operating Officer|\bCOO\b", x)
            else "董事長" if re.search(r"Chair(?:man|woman|person)? of the Board|\bChair\b", x)
            else "董事" if re.search(r"independent director|to (?:its|the|our) Board|as (?:a )?director", x, re.I)
            else "總裁" if re.search(r"\bPresident\b", x) else "董事" if re.search(r"directors?\b|\bBoard\b", x, re.I) else "")


def kind(text: str) -> Dict[str, str]:
    """離職 / 復職 / 任命 / 職務調整 / 薪酬安排 and the seat, from Item 5.02 of the filing."""
    w, ev = item502(text), event_date(text)
    let = letters(w)
    if let == {"e"}:                                            # a resignation it mentions is background
        return {"what": "薪酬安排", "seat": ""}
    # the seat comes from the sentence that carries the action, not from biographies further down
    # ("…appointment of three independent directors…"; a new director's bio may say "former Chief Executive Officer of X")
    # 11-18: never split after an honorific / abbreviation — 「…succession process, … Mr. Decker will step down」 was cut at
    # 「Mr.」 and the reason fell into the previous piece
    sents = re.split(r"(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!Mrs\.)(?<!Inc\.)(?<!\bJr\.)(?<!\bSr\.)(?<!\bNo\.)(?<!\bSt\.)(?<![\s.][A-Z]\.)(?<=[.;])\s+", w)
    fresh = [x for x in sents if not old_news(x, ev)]
    back = next((x for x in fresh if _BACK.search(x)), "")
    if back and seat_of(back):
        return {"what": "復職", "seat": seat_of(back)}
    sent = "" if let and not let & {"a", "b"} else next(
        (x for x in fresh if (not _BIO.search(x) or _TOLD.search(x)) and (_LEAVE.search(x) and not re.search(r"\bif\b", x)
                                                    or _LEAVE_SOFT.search(x) and not _IF.search(x))), "")
    # 12-26: a pay plan's 「may elect to defer」/「a participant's election」 is a choice: elect* alone counts only next to a seat
    joins = [x for x in fresh if _JOIN.search(x) and (seat_of(x) or any(not m.group(0).lower().startswith("elect") for m in _JOIN.finditer(x)))]
    join = next((x for x in joins if len(x) > 60), joins[0] if joins else "")      # past a sub-heading such as 「Election of Directors.」
    if not sent or (not seat_of(sent) and seat_of(join) in ("執行長", "財務長")):     # KO 11-23: a new CFO; the old one retires later
        what = "任命" if join else "薪酬安排" if any(_PAY.search(x) for x in fresh) else ""
        return {"what": what, "seat": seat_of(join) if join else ""}
    what = "離職"
    gone, kept = _KEEPS.sub(" ", sent), " ".join(_KEEPS.findall(sent))
    seat = seat_of(gone)
    if seat != "執行長" and _CEO.search(kept):                 # gives up one title, stays in charge
        return {"what": "職務調整", "seat": seat, "keeps": "執行長"}
    out = {"what": what, "seat": seat}
    k = sents.index(sent) if sent in sents else 0
    out["flags"] = unsaid(w, " ".join(sents[k:k + 2]))          # the reason is looked for next to the departure, not in bios
    return out


def unsaid(w: str, zone: str = "") -> List[str]:
    """What a departure filing does NOT say (11-17: NVIDIA's CEO 8-K gave no reason, took effect immediately, had no
    transition or advisory role, named an interim CEO and a new board chair the same day — the pattern of a forced exit,
    not a planned succession).  A pattern to look into, never a conclusion.  `zone` = the departure sentence and the next
    one (a new director's biography can say 'a private family office')."""
    # 11-18, Home Depot: a planned hand-over (「ongoing executive succession process」, effective 11/23, CFO promoted, the old
    # CEO stays chair) was flagged 沒寫原因／由人暫代／同時換董事長 — a succession is a reason, an interim set-up that is
    # ENDING is not a stand-in, and 「continue to serve as Chair」 is the same chair, not a new one
    out = []
    if not re.search(r"reason|due to|in order to|to pursue|personal|health|family|retire|disagree|not the result of"
                     r"|succession|planned", zone or w, re.I):
        out.append("沒寫原因")
    if re.search(r"effective immediately|with immediate effect", w, re.I):
        out.append("立即生效")
    if not re.search(r"transition|remain|continue to serve|advis|consult|until (?:a|his|her) successor", w, re.I):
        out.append("沒有交接或留任")
    if re.search(r"(?:appoint|nam|designat|elect|serve)\w*[^.]{0,80}\b(?:interim|acting)\b(?![^.]{0,80}\b(?:conclude|cease|end)\w*)"
                 r"|\b(?:interim|acting) (?:Chief|CEO|President|principal)", w, re.I) and not re.search(
                 r"\binterim\b[^.]{0,120}\b(?:conclude|cease|end)\w*", w, re.I):
        out.append("由人暫代")
    # an initial's period ("Harvey C. Jones", NVIDIA 11/11) must not end the gap between 「appointed」 and 「as Chair」
    if re.search(r"(?:appoint|nam|elect)\w*(?:[^.]|(?<=\b[A-Z])\.){0,80}\bas (?:the )?(?:new |independent |non-executive )?"
                 r"(?:Chair|Chairman|Chairwoman|Chairperson)\b", w, re.I):
        out.append("同時換董事長")
    return out


# the 8-K items worth an alert: rare, and each one is news on its own (routine items like 7.01 / 8.01 / 9.01 are not;
# 1.01 重大合約 is left out on purpose: big companies file it for every credit line)
ITEMS = {"5.02": "高層人事異動", "1.03": "破產或接管", "1.05": "重大資安事件", "2.06": "重大資產減損",
         "3.01": "收到下市或不符上市規定通知", "4.02": "過去財報不可再信賴（須重編）",
         "2.04": "債務被要求提前清償（觸發違約或加速條款）", "5.01": "公司控制權變動",
         "2.05": "裁員或關廠重整（認列退出成本）", "2.01": "完成重大收購或資產出售", "1.01M": "簽訂併購協議"}
# how loud each one is: 4 = the company itself is in question; 3 = a restructuring, or a new 5 % holder who may push for change;
# 2 = a deal closing (usually announced earlier); 1 = an update to an existing 13D
SEV = {"1.03": 4, "1.05": 4, "2.06": 4, "3.01": 4, "4.02": 4, "2.04": 4, "5.01": 4, "2.05": 3, "2.01": 2, "13D": 3, "13D/A": 1,
       "1.01M": 3}
# 1.01M (2026-11-29): a 1.01 whose item text opens with a merger agreement.  11-23 CrowdStrike signed to merge with Zscaler
# (8-K 1.01) and nothing was pinned.  Replay 2026-08-31 → 11-28 over the 191 watched companies: SEC full-text search found 16
# 8-Ks naming "Agreement and Plan of Merger"; only 3 open item 1.01 with it (VRT 9/2, MRVL 11/2, CRWD 11/23) — DUK 11/10 was a
# credit-line amendment that only mentions one, so the phrase must sit in the first part of the item, not anywhere.
MERGER_RX = re.compile(r"\b(?:Agreement and Plan of (?:Merger|Amalgamation)|Business Combination Agreement|Arrangement Agreement"
                       r"|Merger Agreement|Agreement and Plan of Reorganization)\b", re.I)
_ENT_RX = re.compile(r"([A-Z][A-Za-z0-9.&'\- ]{1,60}?(?:,? (?:Inc|Corp|Corporation|Ltd|plc|N\.V|S\.A|LLC|L\.P|Co|Holdings|AG|SE)\.?)?)"
                     r"\s*(?:\(\s*[“\"][^”\"]{1,40}[”\"]\s*\))?\s*,\s*an? (?:[A-Z][a-z]+ )*(?:corporation|limited liability company|company"
                     r"|public limited company|limited company|exempted company|société anonyme)")


def merger_of(text: str) -> Optional[Dict[str, str]]:
    """Item 1.01 opening with a merger agreement → {"party": the other company's name or ""}; anything else → None."""
    i = (text or "").find("Item 1.01")
    if i < 0:
        return None
    seg = text[i:i + 1200]
    if not MERGER_RX.search(seg[:500]):
        return None
    names = []
    for m in _ENT_RX.finditer(seg):
        n = re.sub(r"\s*\(.*$", "", m.group(1)).strip(" ,")
        n = re.sub(r"^.*(?:Agreement and Plan of \w+|Agreement|Merger)\s+(?=[A-Z])", "", n)      # a heading run into the name (VRT)
        after = seg[m.end():m.end() + 60]
        if (re.search(r"merger sub|\bsub\b|subsidiary", n, re.I)
                or re.match(r"\s*(?:and )?(?:an? )?(?:(?:direct|indirect) )?wholly[- ]owned", after, re.I)):    # this entity is a merger sub
            continue
        names.append(n)
    own = names[0].split()[0].lower() if names else ""
    party = next((n for n in names[1:] if n.split()[0].lower() != own), "")
    return {"party": party[:60]}


async def read_merger(index_url: str) -> Optional[Dict[str, str]]:
    """{"party": …} for a merger 1.01, {} for any other 1.01, None when SEC could not be read."""
    try:
        doc = main_doc(await http.get(index_url, kind="text", headers=HDR, timeout=30, retries=1))
        if not doc:
            return {}
        return merger_of(_text(await http.get("https://www.sec.gov" + doc, kind="text", headers=HDR, timeout=30, retries=1))) or {}
    except Exception as e:  # noqa: BLE001
        log.info("SEC 8-K 1.01 %s: %s", index_url, e)
        return None


def pick_item(items: List[str]) -> Optional[str]:
    """The loudest alert item in one 8-K; 5.02 only when none of the rare ones is there."""
    rare = [i for i in items if i in ITEMS and i != "5.02"]
    return max(rare, key=lambda i: SEV[i]) if rare else ("5.02" if "5.02" in items else None)


def severity(a: Dict) -> int:
    """The item's own level (see SEV); for personnel filings +2 a departure, +1 a top seat (CEO / CFO / chair).
    ≥ 3 is a filing worth an extra voice edition and a direct message."""
    t, item = a.get("t", ""), a.get("item", "5.02")
    if item == "13D/A" and a.get("moved"):
        return int(a.get("sev13") or 2)
    if item in NT_FORMS:                         # late filing: 3; with an admitted weakness / probe / non-reliance: 4
        return 4 if set(a.get("flags") or []) & {"重大內控缺失", "調查中", "先前結論不可再信賴", "可能重編財報"} else 3
    if item == "MW":
        return 4
    if item == "AUTH":                           # a ceiling, not an issue: worth knowing, not an emergency
        return 2
    if item != "5.02":
        return SEV.get(item, 4)
    return (2 if re.search("離職|復職", t) else 0) + (1 if re.search(r"執行長|財務長|董事長", t) else 0)


def title_of(sym: str, zh: str, k: Dict[str, str], item: str = "5.02") -> str:
    if item in ("13D", "13D/A"):
        who = k.get("filer") or "有股東"
        pct, prev = k.get("pct"), k.get("prev")
        if item == "13D":
            held = f"{fmt_pct(pct)}%" if pct is not None else "逾 5%"
            return f"SEC 申報：{who} 申報持有 {zh}（{sym}）{held} 股權，不排除介入經營（Schedule 13D）"
        if pct is not None and pct < 5:
            was = f"，上次 {fmt_pct(prev)}%" if prev is not None else ""
            return f"SEC 申報：{who} 對 {zh}（{sym}）的持股降到 {fmt_pct(pct)}%{was}（低於 5%，之後不必再申報；Schedule 13D/A）"
        if pct is not None and prev is not None and abs(pct - prev) >= 1:
            return (f"SEC 申報：{who} 把 {zh}（{sym}）持股從 {fmt_pct(prev)}% {'提高' if pct > prev else '降低'}到 {fmt_pct(pct)}%"
                    "（Schedule 13D/A）")
        if pct is not None:
            was = f"，上次 {fmt_pct(prev)}%" if prev is not None else ""
            return f"SEC 申報：{who} 更新對 {zh}（{sym}）的大股東持股申報（持股 {fmt_pct(pct)}%{was}；Schedule 13D/A）"
        return f"SEC 申報：{who} 更新對 {zh}（{sym}）的大股東持股申報（Schedule 13D/A）"
    if item in NT_FORMS:
        what = {"NT 10-Q": "季報", "NT 10-K": "年報", "NT 20-F": "年報"}[item]
        fl = k.get("flags") or []
        said = f"；文件寫到：{'、'.join(fl)}" if fl else ""
        return f"SEC 申報：{zh}（{sym}）來不及在期限內交{what}，申請延期（{item}）{said}"
    if item == "MW":
        return (f"SEC 申報：{zh}（{sym}）{MW_FORMS.get(k.get('form', ''), '財報')}寫明「揭露控制與程序沒有效」"
                "（通常代表找到重大內控缺失；這家公司前一年的財報沒這樣寫）")
    if item == "AUTH":
        return (f"SEC 申報：{zh}（{sym}）請股東投票，把可發行股數上限從 {shares_zh(k['sh_from'])}提高到 {shares_zh(k['sh_to'])}"
                "（委託書；這是上限，不等於馬上發新股，但日後增資或發可轉債會更容易稀釋持股）")
    if item == "1.01M":
        who =f"（對象：{k['party']}）" if k.get("party") else ""
        return f"SEC 申報：{zh}（{sym}）簽訂併購協議{who}（8-K 第 1.01 項；交易還要股東與主管機關核准）"
    if item != "5.02":
        return f"SEC 申報：{zh}（{sym}）{ITEMS[item]}（8-K 第 {item} 項）"
    body = f'{k.get("seat") or "高層"}{k["what"]}' if k.get("what") else "高層人事異動"
    if k.get("keeps"):
        body += f"（{k['keeps']}沒有換人）"
    fl = k.get("flags") or []
    odd = f"；文件{'、'.join(fl)}（不像事先規劃的交接）" if len(fl) >= 3 else ""   # 11-17: what the filing does not say
    return f"SEC 申報：{zh}（{sym}）{body}（8-K 第 5.02 項）{odd}"


async def read_kind(index_url: str) -> Optional[Dict[str, str]]:
    """Open the filing index, then the 8-K document, and classify it; None when SEC could not be read."""
    try:
        doc = main_doc(await http.get(index_url, kind="text", headers=HDR, timeout=30, retries=1))
        if not doc:
            return {"what": "", "seat": ""}
        return kind(_text(await http.get("https://www.sec.gov" + doc, kind="text", headers=HDR, timeout=30, retries=1)))
    except Exception as e:  # noqa: BLE001
        log.info("SEC 8-K %s: %s", index_url, e)
        return None


async def earn_direct(due: Dict[str, list], have: set, now: float, budget_s: float = 15) -> List[Dict]:
    """8-K item 2.02 filings of the companies reporting today/yesterday, read straight from data.sec.gov submissions
    (answers in ~0.5 s).  2026-11-17: the current-8-K feed can take 20+ s per page; this keeps the 財報出爐 notice for the
    big reporters working when that feed is slow.  `due` = {cik: [sym, 中文名]}, at most a handful."""
    t0, out = time.monotonic(), []
    for cik, (sym, zh) in list(due.items())[:12]:
        if time.monotonic() - t0 > budget_s:
            break
        try:
            js = await http.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=HDR, timeout=8, retries=0)
        except Exception as e:  # noqa: BLE001
            log.info("SEC submissions %s: %s", sym, e)
            continue
        f = ((js or {}).get("filings") or {}).get("recent") or {}
        forms = f.get("form") or []
        for i, form in enumerate(forms[:20]):
            items = str((f.get("items") or [""] * len(forms))[i] or "")
            acc = (f.get("accessionNumber") or [""] * len(forms))[i]
            if form != "8-K" or "2.02" not in items or not acc or acc in have:
                continue
            try:
                ts = datetime.fromisoformat(str((f.get("acceptanceDateTime") or [""] * len(forms))[i]).replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
            if now - ts >= KEEP_S:
                continue
            doc = (f.get("primaryDocument") or [""] * len(forms))[i]
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}-index.htm"
            out.append({"acc": acc, "ts": int(ts), "sym": sym, "zh": zh, "url": url, "doc": doc})
    return out


async def refresh(watch: Dict[str, list], now: float = 0, budget_s: float = 30, due: Optional[Dict[str, list]] = None) -> Dict:
    """Page the SEC current-8-K feed back to the last entry seen; record 5.02 filings by watched companies.
    2026-11-16: a time budget — when the SEC feed is slow (US market hours), stop paging, SAVE what was found, and keep the
    old 'last seen' mark so the next run pages the rest again (before, a 60-second timeout threw the whole run away)."""
    now = now or time.time()
    t0 = time.monotonic()
    complete = True
    st = load()
    seen_ts = int(st.get("last_ts") or (now - 6 * 3600))
    if st.get("last_ts") and st.get("items_v") != ITEMS_V:
        seen_ts = min(seen_ts, int(now - RESCAN_S))
    checked = {a: t for a, t in (st.get("checked") or {}).items() if now - t < KEEP_S}      # 8-Ks whose items were read on the index page
    unread = False
    alerts = {a["acc"]: a for a in st.get("alerts") or [] if now - a["ts"] < KEEP_S}
    for a in alerts.values():                            # written under older rules → classify again from the filing
        if a.get("item", "5.02") == "5.02" and a.get("v") != KIND_V:
            k = await read_kind(a["url"])
            if k is not None:
                a.update(k, v=KIND_V, t=title_of(a["sym"], a["zh"], k))
    # 財報新聞稿（8-K 第 2.02 項）：不是警報，只記下「這家公司剛公布財報」，給財報出爐後的通知用（保留 3 天）
    earn = {e["acc"]: e for e in st.get("earn") or [] if now - e["ts"] < KEEP_S}
    newest = seen_ts
    for p in range(PAGES):
        if time.monotonic() - t0 > budget_s:
            complete = False
            break
        try:
            # the feed answers in 0.4 s or in 20+ s (11-17 00:00–00:45); page 0 gets 14 s and one retry so a single slow answer
            # does not lose the round (a 20 s / no-retry setting made it fail on most runs), later pages one short try each
            xml = await http.get(FEED.format(start=p * 100), kind="text", headers=HDR, timeout=14 if p == 0 else 10, retries=1 if p == 0 else 0)
        except Exception as e:  # noqa: BLE001
            # 11-17: page 0 used to raise and lose the whole round (and the 60 s outer timeout cut the save); now the round
            # keeps going: the direct 2.02 check below still runs, and the old 'last seen' mark stays so nothing is skipped
            log.info("SEC feed page %d: %s", p, e or type(e).__name__)
            complete = False
            break
        rows = parse_feed(xml)
        if not rows:
            break
        for r in rows:
            newest = max(newest, r["ts"])
            hit = watch.get(r["cik"])
            if hit and r["acc"] and r["acc"] not in checked and r["acc"] not in alerts and now - r["ts"] < KEEP_S:
                full = await read_items(r["url"]) if time.monotonic() - t0 <= budget_s else None
                if full:
                    r["items"] = list(dict.fromkeys(r["items"] + full))
                    checked[r["acc"]] = r["ts"]
                else:
                    unread = True                          # the feed's own items are used now; the next run asks again
            if hit and "2.02" in r["items"] and r["acc"] and now - r["ts"] < KEEP_S:
                earn.setdefault(r["acc"], {"acc": r["acc"], "ts": r["ts"], "sym": hit[0], "zh": hit[1], "url": r["url"]})
            item = pick_item(r["items"])
            k = {"what": "", "seat": ""}
            if (hit and "1.01" in r["items"] and SEV.get(item or "", 0) < SEV["1.01M"] and r["acc"] and r["acc"] not in alerts
                    and now - r["ts"] < KEEP_S and time.monotonic() - t0 <= budget_s):
                mg = await read_merger(r["url"])           # a merger outranks a personnel note or a deal closing in the same 8-K
                if mg:
                    item, k = "1.01M", {**k, **mg}
            if hit and item and r["acc"] and r["acc"] not in alerts and now - r["ts"] < KEEP_S:
                if item == "5.02":                           # only personnel filings need the text read
                    k = (await read_kind(r["url"])) or k
                alerts[r["acc"]] = {"acc": r["acc"], "ts": r["ts"], "sym": hit[0], "zh": hit[1], "url": r["url"], **k, "item": item, "v": KIND_V,
                                    "t": title_of(hit[0], hit[1], k, item)}
        if min(r["ts"] for r in rows) <= seen_ts:
            break
    if due:
        acc_of = lambda a: a.replace("-", "")  # noqa: E731   (the feed and submissions may differ in dashes)
        have = {acc_of(a) for a in earn}
        for e in await earn_direct(due, set(), now):
            if acc_of(e["acc"]) not in have:
                earn[e["acc"]] = {k: e[k] for k in ("acc", "ts", "sym", "zh", "url")}
                have.add(acc_of(e["acc"]))
    last13 = int(st.get("last_13d") or (now - 6 * 3600))
    new13 = last13
    try:                                                 # 大股東申報：一份申報有兩列（Subject＝被持股的公司、Filed by＝申報人）
        for p in range(PAGES_13D if time.monotonic() - t0 <= budget_s else 0):
            rows = parse_13d(await http.get(FEED_13D.format(start=p * 100), kind="text", headers=HDR, timeout=12, retries=0))
            if not rows:
                break
            for r in rows:
                new13 = max(new13, r["ts"])
                hit = watch.get(r["cik"])
                if hit and r["acc"] not in alerts and now - r["ts"] < KEEP_S:
                    k = {"what": "", "seat": "", "filer": r["filer"]}
                    if time.monotonic() - t0 <= budget_s + 15:          # rare (watched companies only): read the cover page
                        x13 = await read_13d(r["url"], r["acc"])
                        k.update({kk: x13.get(kk) for kk in ("pct", "prev", "amend") if kk in x13})
                        k.update(holder_move(r["form"], k.get("pct"), k.get("prev")))
                    alerts[r["acc"]] = {"acc": r["acc"], "ts": r["ts"], "sym": hit[0], "zh": hit[1], "url": r["url"], **k, "item": r["form"],
                                        "v": KIND_V, "t": title_of(hit[0], hit[1], k, r["form"])}
            if min(r["ts"] for r in rows) <= last13:
                break
    except Exception as e:  # noqa: BLE001
        log.info("SEC 13D feed: %s", e)
    try:                                                 # 延遲申報（NT 10-Q / NT 10-K）：量很少，一頁就夠
        if time.monotonic() - t0 <= budget_s + 10:
            for r in parse_nt(await http.get(FEED_NT, kind="text", headers=HDR, timeout=10, retries=0)):
                hit = watch.get(r["cik"])
                if hit and r["acc"] not in alerts and now - r["ts"] < KEEP_S:
                    k = {"what": "", "seat": "", **(await read_nt(r["url"]))}
                    alerts[r["acc"]] = {"acc": r["acc"], "ts": r["ts"], "sym": hit[0], "zh": hit[1], "url": r["url"], **k, "item": r["form"],
                                        "v": KIND_V, "t": title_of(hit[0], hit[1], k, r["form"])}
    except Exception as e:  # noqa: BLE001
        log.info("SEC NT feed: %s", e)
    mw_ts = int(st.get("mw_ts") or 0)
    try:                                                 # 季報／年報新寫「控制沒有效」：全文搜尋，6 小時一次
        if now - mw_ts >= MW_EVERY_S and time.monotonic() - t0 <= budget_s + 10:
            for r in await mw_new(watch, now):
                hit = watch[r["cik"]]
                if r["acc"] not in alerts:
                    k = {"what": "", "seat": "", "form": r["form"]}
                    alerts[r["acc"]] = {"acc": r["acc"], "ts": max(r["ts"], int(now) - KEEP_S + 3600), "found": int(now), "sym": hit[0], "zh": hit[1],
                                        "url": r["url"], **k, "item": "MW", "v": KIND_V, "t": title_of(hit[0], hit[1], k, "MW")}
            mw_ts = int(now)
    except Exception as e:  # noqa: BLE001
        log.info("SEC material-weakness search: %s", e)
    au_ts = int(st.get("au_ts") or 0)
    if now - au_ts >= AU_EVERY_S and time.monotonic() - t0 <= budget_s:        # 委託書要求提高可發行股數：6 小時一次
        try:
            for r in await asyncio.wait_for(au_new(watch, now), AU_BUDGET_S):
                hit = watch[r["cik"]]
                if r["acc"] not in alerts:
                    k = {"what": "", "seat": "", "form": r["form"], "sh_from": r["sh_from"], "sh_to": r["sh_to"]}
                    alerts[r["acc"]] = {"acc": r["acc"], "ts": max(r["ts"], int(now) - KEEP_S + 3600), "found": int(now), "sym": hit[0], "zh": hit[1],
                                        "url": r["url"], **k, "item": "AUTH", "v": KIND_V, "t": title_of(hit[0], hit[1], k, "AUTH")}
            au_ts = int(now)
        except Exception as e:  # noqa: BLE001
            log.info("SEC authorized-shares search: %s", e or type(e).__name__)
            au_ts = int(now) - AU_EVERY_S + 1800                               # try again in 30 minutes, not every run
    complete = complete and not unread
    st = {"items_v": ITEMS_V if complete else st.get("items_v"), "checked": checked, "last_ts": newest if complete else seen_ts, "last_13d": new13, "mw_ts": mw_ts, "au_ts": au_ts, "alerts": sorted(alerts.values(), key=lambda a: -a["ts"]),
          "earn": sorted(earn.values(), key=lambda e: -e["ts"]), "ts": int(now)}
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)
    return st


def public(st: Dict) -> Dict:
    """sec_alerts.json: the same item shape /api/news uses."""
    tg = lambda i: ("人事" if i == "5.02" else "大股東" if i.startswith("13D") else "併購" if i == "1.01M"  # noqa: E731
                    else "延遲申報" if i in NT_FORMS else "重大申報")
    return {"ts": st.get("ts", 0), "items": [{"t": a["t"], "u": a["url"], "s": "SEC 申報", "ts": a["ts"], "lang": "zh", "off": True,
                                             "tags": ["美股", tg(a.get("item", "5.02"))], "alert": not listed_only(a),   # a routine update to an old 13D is listed, not pinned
                                             "sym": a["sym"], "kind": a.get("what", ""),
                                             "item": a.get("item", "5.02"), "sev": severity(a),
                                             **({"pct": a["pct"]} if a.get("pct") is not None else {})}
                                            for a in st.get("alerts") or []]}
