"""政府做了什麼：美國聯邦公報（Federal Register）官方 API，免金鑰。

抓過去 45 天三類文件：
  * 總統文件（行政命令、公告、備忘錄、國家緊急狀態延長）
  * 商務部工業安全局 BIS（出口管制、實體清單）的規則與公告
  * 美國貿易代表署 USTR（301 條款關稅、產品排除）的公告
  * （2026-11-19）醫保署 CMS 的正式與擬議規則、財政部 OFAC 制裁
  * （2026-12-26）能源部的正式與擬議規則，只留電網設備
只留和市場有關的（標題或摘要命中 TOPICS 關鍵字），去掉行政雜項（資料蒐集徵詢、個別公司的出口禁令續期、人事）。
每則標一個主題和「先動的資產」，卡片端算該資產在公報刊登當天漲跌，和平常一天比。
注意：刊登日常晚於簽署日（新聞通常在簽署當天就出來），所以市場反應可能早就發生；只說「刊登當天」，不說「因為這份文件」。
（2026-12-13）另抓「預先公開」（public inspection）：同樣機關的文件在刊登前 1～3 個工作天就有官方全文，每小時一次，放在 d["pi"]。
快取 data_cache/econ_fedreg.json，6 小時一次。"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date, timedelta
from typing import Dict, List, Optional

from ..config import DATA_DIR
from ..health import HEALTH
from . import http

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_fedreg.json"
TTL = 6 * 3600
API = "https://www.federalregister.gov/api/v1/documents.json"
PAGE = "https://www.federalregister.gov/"
DAYS = 45
FIELDS = ("title", "abstract", "publication_date", "signing_date", "type", "subtype", "html_url", "agencies",
          "executive_order_number", "document_number",
          # 11-28 gap review (the 301 miss): the forward timeline — comment deadlines, hearings, effective dates
          "comments_close_on", "effective_on", "dates")
DOD = "defense-department"
DOD_LIST = re.compile(r"chinese military compan", re.I)
QUERIES = (
    ("pres", {"conditions[type][]": "PRESDOCU"}),
    ("bis", {"conditions[agencies][]": "industry-and-security-bureau"}),
    ("ustr", {"conditions[agencies][]": "trade-representative-office-of-united-states"}),
    # 2026-11-19: UnitedHealth −6% and CVS −4% on a CMS anti-fraud rule that this card never saw (Gemini found it) —
    # Medicare / Medicaid rules move the insurers and drug makers; final and proposed rules only (CMS posts many notices)
    ("cms", {"conditions[agencies][]": "centers-for-medicare-medicaid-services", "conditions[type][]": "RULE"}),
    ("cms_p", {"conditions[agencies][]": "centers-for-medicare-medicaid-services", "conditions[type][]": "PRORULE"}),
    ("ofac", {"conditions[agencies][]": "foreign-assets-control-office"}),
    # 2026-12-26: DOE's 12/23 proposal to review foreign-made grid equipment (EO 14421) was in the Taiwan press but in no official
    # source here.  DOE posts many appliance-efficiency rules, so only the grid topic is kept (off_grid).
    ("doe", {"conditions[agencies][]": "energy-department", "conditions[type][]": "RULE"}),
    ("doe_p", {"conditions[agencies][]": "energy-department", "conditions[type][]": "PRORULE"}),
    # 2026-12-29: the Pentagon took CXMT off its Chinese-military-company list (2026-26493, filed 12/28 08:45 ET, before the US
    # open; memory stocks fell) and only the press carried it here.  Its other notices are off-topic (off_dod).
    ("dod", {"conditions[agencies][]": DOD, "conditions[term]": '"Chinese military"'}),
)
GRID_TOPIC = "電網設備"
# (主題, 英文, 關鍵字, 先動的資產 symbol, 資產中文) — 依序比對，第一個命中的算數
TOPICS = (
    (GRID_TOPIC, "Grid equipment", r"bulk-?\s?power system|(?:electric|power) grid equipment", "XLU", "公用事業 ETF"),
    # 12-06: "(?<!arms )" — a Syria defense-aid determination citing the Arms Export Control Act was filed under chips and
    # tied NVDA/AVGO to it on the dots list; weapons-export law is not chip export control
    ("出口管制／半導體", "Export controls / chips", r"(?<!arms )export control|entity list|semiconductor|integrated circuit|chip|polysilicon|advanced computing|end-user|remote access|super ?intelligence|frontier (?:ai|model)|model weights|ai (?:model|chip|compute)",
     "SMH", "半導體 ETF"),
    ("關稅與貿易", "Tariffs & trade", r"tariff|duty|duties|section 301|section 232|\bimport(?!an)|trade agreement|reciprocal|customs|product exclusion|de minimis",
     "^GSPC", "標普 500"),
    ("能源與制裁", "Energy & sanctions", r"\biran\b|russia|venezuela|\boil\b|petroleum|crude|natural gas|\blng\b|sanction|energy emergency",
     "BZ=F", "布蘭特原油"),
    ("航運與造船", "Shipping", r"maritime|shipbuilding|vessel|port fees|logistics", "BZ=F", "布蘭特原油"),
    # 中國排在金融之前：「…Securities Investments That Finance Certain Companies of the PRC」是中國題目，不是加密資產。
    # 用美國掛牌的中概股 ETF：港股在美國公布之前就收盤了，看恒指等於看「消息出來前」的那一天
    ("中國", "China", r"\bchina\b|people's republic|chinese", "KWEB", "中概網路股 ETF"),
    ("金融與加密資產", "Finance & crypto", r"digital asset|crypto|stablecoin|\bbank|federal reserve|treasury market",
     "BTC-USD", "比特幣"),
    ("醫療保險與藥價", "Medicare & drug prices", r"medicare|medicaid|drug price|health insurance|managed care|risk adjustment|"
     r"part d\b|affordable care|program integrity|fraud, waste", "XLV", "醫療保健 ETF"),
    ("人工智慧", "AI", r"artificial intelligence|\bai\b|data center", "SMH", "半導體 ETF"),
)
# 每年例行的延長（國家緊急狀態續期）：內容不變，不算新政策，不列入「大動」
ROUTINE = re.compile(r"continuation of the national emergency|continuation of the emergency", re.I)
# 2026-12-13 (12-12 gap: BIS filed the backside-power chip-design rule 2026-25447 for public inspection on 12/11 14:00 ET,
# printed 12/15; the 232 battery notice 2026-25552 filed 12/11, printed 12/16 — the card only saw them on the print day).
# Public inspection = the official text, readable 1–3 business days before publication. Same agencies as QUERIES.
PI_API = "https://www.federalregister.gov/api/v1/public-inspection-documents/current.json"
PI_TTL = 3600
PI_AGENCIES = {"industry-and-security-bureau", "trade-representative-office-of-united-states", "foreign-assets-control-office"}
PI_RULES_ONLY = {"centers-for-medicare-medicaid-services", "energy-department"}   # many notices; rules only, as in QUERIES
SKIP = re.compile(r"information collection|performance review board|temporary denial|denying export privileges|order renewing|"
                  r"sunshine act|meeting|; correction$|national .{0,30} (day|week|month)|week, 20\d\d|day, 20\d\d|monument|anniversary|honoring", re.I)


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except Exception:  # noqa: BLE001
        return {}


def topic(title: str, abstract: str = "") -> Optional[Dict]:
    if SKIP.search(title or ""):
        return None
    txt = f"{title} {abstract or ''}"
    for zh, en, pat, sym, sym_zh in TOPICS:
        if re.search(pat, txt, re.I):
            return {"topic": zh, "topic_en": en, "sym": sym, "sym_zh": sym_zh}
    return None


def off_grid(r: Dict, t: Dict) -> bool:
    """Pure: an Energy Department document that is not about grid equipment — appliance standards, LNG paperwork, and FERC's
    routine reliability filings (which also say "Bulk-Power System")."""
    slugs = {a.get("slug") for a in r.get("agencies") or []}
    return "energy-department" in slugs and (t["topic"] != GRID_TOPIC or "federal-energy-regulatory-commission" in slugs)


def off_dod(r: Dict) -> bool:
    """Pure: a Defense Department document that is not about the list of Chinese military companies (Section 1260H)."""
    return DOD in {a.get("slug") for a in r.get("agencies") or []} and not DOD_LIST.search(r.get("title") or "")


def keep(r: Dict) -> Optional[Dict]:
    t = topic(r.get("title", ""), r.get("abstract", ""))
    if not t or off_grid(r, t) or off_dod(r):
        return None
    ags = [a.get("name") or a.get("raw_name") or "" for a in r.get("agencies") or []]
    return {"id": r.get("document_number"), "title": r.get("title", ""), "date": r.get("publication_date"),
            "signed": r.get("signing_date"), "type": r.get("subtype") or r.get("type"), "eo": r.get("executive_order_number"),
            "url": r.get("html_url"), "agency": ags[0] if ags else "", "routine": bool(ROUTINE.search(r.get("title", ""))),
            "close": r.get("comments_close_on"), "effective": r.get("effective_on"), "dates": (r.get("dates") or "")[:600], **t}


def keep_pi(r: Dict) -> Optional[Dict]:
    """Pure: one public-inspection document → a card row, or None when off-agency or off-topic."""
    slugs = {a.get("slug") for a in r.get("agencies") or []}
    typ = r.get("type") or ""
    if not (slugs & PI_AGENCIES or DOD in slugs or typ == "Presidential Document"
            or (slugs & PI_RULES_ONLY and typ in ("Rule", "Proposed Rule"))):
        return None
    title = " ".join((r.get("title") or "").split())
    t = topic(title)
    if not t or off_grid(r, t) or off_dod(r) or not r.get("document_number"):
        return None
    names = [a.get("name") or a.get("raw_name") or "" for a in r.get("agencies") or []]
    return {"id": r["document_number"], "title": title, "date": r.get("publication_date"), "filed": (r.get("filed_at") or "")[:16],
            "type": typ, "url": r.get("html_url"), "raw": r.get("raw_text_url"), "agency": names[0] if names else "",
            "routine": bool(ROUTINE.search(title)), "pi": True, **t}


def pending(d: Dict, today: date) -> List[Dict]:
    """Pure: public-inspection rows not yet printed (publication date after today, or today but not yet in docs)."""
    seen = {x.get("id") for x in d.get("docs") or []}
    return [x for x in d.get("pi") or [] if (x.get("date") or "") >= today.isoformat() and x.get("id") not in seen]


async def _refresh_pi(d: Dict, now: float, force: bool) -> bool:
    from .freshness import due
    if not due(d, ["pi"], PI_TTL, now, force, retry=900):
        return False
    d["try_each"]["pi"] = now
    try:
        js = await http.get(PI_API, timeout=60, retries=1)
        d["pi"] = [k for k in (keep_pi(r) for r in js.get("results") or []) if k]
        d["ts_each"]["pi"] = now
        HEALTH.ok("fed_register_pi", len(d["pi"]), every=PI_TTL)
    except Exception as e:  # noqa: BLE001
        log.warning("Federal Register public inspection: %s", e if str(e) else type(e).__name__)
        HEALTH.fail("fed_register_pi", str(e) or type(e).__name__, every=PI_TTL)
    return True


# 2026-12-19: BIS filed the 47-name Entity List rule (2026-26009, 12 of them in Taiwan) on 12/18 12:30 ET with no press
# release, and the Discord alert watched only the press-release page — nothing was sent.  BIS rules on public inspection now
# alert too.  Replay of 2026-06-20 → 12-19: 10 of 13 BIS rules match, at most 2 on one day.
PI_FRESH_S = 30 * 3600
DOD_FRESH_S = 6 * 3600                     # the list moves stocks the same session; later the press has it


def filed_ts(x: Dict) -> float:
    """Pure: "2026-12-18T12:30" (US Eastern, as the Federal Register writes it) → epoch seconds; 0 when missing."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    try:
        return datetime.fromisoformat((x.get("filed") or "")[:16]).replace(tzinfo=ZoneInfo("America/New_York")).timestamp()
    except ValueError:
        return 0.0


def pi_alerts(d: Dict, now: float) -> List[Dict]:
    """Pure: BIS rules (final or proposed) about chips / export control filed within 30 hours; corrections (C1-…) are not news."""
    out = []
    for x in d.get("pi") or []:
        ts = filed_ts(x)
        if (x.get("agency") == "Industry and Security Bureau" and x.get("type") in ("Rule", "Proposed Rule") and x.get("sym") == "SMH"
                and not str(x.get("id")).startswith("C") and 0 <= now - ts <= PI_FRESH_S):
            out.append({"key": f"bispi:{x['id']}", "item": {**x, "ts": ts}})
        elif DOD_LIST.search(x.get("title") or "") and 0 <= now - ts <= DOD_FRESH_S:
            out.append({"key": f"dodpi:{x['id']}", "item": {**x, "ts": ts, "dod": True}})
    return out


async def refresh_pi(now: float) -> Dict:
    """Only the public-inspection list (one request), for the 3-minute alert loop; the 45-day history stays with refresh()."""
    d = load()
    if await _refresh_pi(d, now, False):
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, FILE)
    return d


_PLACES = {"Taiwan": "台灣", "People's Republic of China": "中國", "China": "中國", "Hong Kong": "香港", "Singapore": "新加坡", "Malaysia": "馬來西亞",
           "Japan": "日本", "South Korea": "南韓", "Korea, South": "南韓", "Indonesia": "印尼", "Thailand": "泰國", "Vietnam": "越南", "India": "印度",
           "UAE": "阿聯", "United Arab Emirates": "阿聯", "Russia": "俄羅斯", "Pakistan": "巴基斯坦", "Iran": "伊朗", "Turkey": "土耳其",
           "Brazil": "巴西", "France": "法國", "Germany": "德國", "United Kingdom": "英國", "Canada": "加拿大", "Netherlands": "荷蘭"}


def entity_list(text: str) -> Dict:
    """Pure: an Entity List rule's official text → {"total": 47, "by": {"新加坡": 13, …}, "tw": [company names]}.
    A name listed under two places counts once in the rule's own total (2026-26009: 51 lines, 47 names), so the check is on
    unique names; empty when they do not add up, so a half-parsed count is never shown."""
    t = (text or "").replace("\u00e2\u0080\u0099", "'").replace("\u2019", "'").replace("\u00e2\u0080\u00a2", "\u2022")
    m = re.search(r"adding (\d+) entit", t)
    a = re.search(r"adds the following (?:\d+ )?entit[^:]*:", t)
    if not m or not a:
        return {}
    end = re.search(r"Modifications? to the Entity List|Savings Clause|Removals? from the Entity List", t[a.end():])
    total, cur, by, tw, names = int(m.group(1)), None, {}, [], set()
    for ln in (x.strip() for x in t[a.end():a.end() + end.start() if end else None].splitlines()):
        if ln in _PLACES:
            cur = _PLACES[ln]
            continue
        name = re.sub(r"(;\s*and|;)$", "", ln.lstrip("\u2022 ").strip()).strip()
        if not cur or len(name) < 3 or not re.search(r"[A-Za-z]{2}", name):
            continue
        by[cur] = by.get(cur, 0) + 1
        names.add(re.sub(r"[^a-z0-9]", "", name.lower()))
        if cur == "台灣" and re.search(r"\b(Co|Ltd|Limited|Corp\w*|Inc|LLC)\b", name):      # companies only: no private persons in a message
            tw.append(name)
    return {"total": total, "by": dict(sorted(by.items(), key=lambda kv: -kv[1])), "tw": tw} if len(names) == total else {}


async def rule_text(x: Dict) -> str:
    return await http.get(x["raw"], kind="text", timeout=25, retries=1) if x.get("raw") else ""


_MON = "January|February|March|April|May|June|July|August|September|October|November|December"
_DATE = re.compile(rf"({_MON})\s+(\d{{1,2}}),\s+(\d{{4}})")


def timeline(doc: Dict, today: date) -> List[Dict]:
    """Pure: future dated steps of one document — comment deadline, effective date, and every 'Month D, YYYY' in its DATES text
    with the clause around it (e.g. a public hearing).  One entry per date, the most specific wording kept."""
    from datetime import datetime as _dt
    out: Dict[str, str] = {}
    if doc.get("close"):
        out[doc["close"]] = "意見徵詢截止"
    if doc.get("effective"):
        out[doc["effective"]] = "生效"
    # "12:01 a.m. eastern time on January 9" — abbreviations must not end the clause (11-28)
    text = re.sub(r"\b([ap])\.m\.", r"\1m", doc.get("dates") or "", flags=re.I).replace("U.S.", "US")
    for m in _DATE.finditer(text):
        try:
            d = _dt.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%B %d %Y").date().isoformat()
        except ValueError:
            continue
        a = max(text.rfind(".", 0, m.start()), text.rfind(";", 0, m.start())) + 1
        b = min([i for i in (text.find(".", m.end()), text.find(";", m.end())) if i >= 0] or [len(text)])
        clause = text[a:b].strip()
        out.setdefault(d, clause[:200])
    return [{"date": d, "what": w} for d, w in sorted(out.items()) if d >= today.isoformat()]


async def refresh(force: bool = False) -> Dict:
    from .freshness import due
    d = load()
    now = time.time()
    d["ts_check"] = now
    stale_fields = any("dates" not in x for x in d.get("docs") or [])   # 11-28: cached docs from before the timeline fields
    pi_done = await _refresh_pi(d, now, force)
    if not due(d, ["docs"], TTL, now, force or stale_fields):
        if pi_done:
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            os.replace(tmp, FILE)
        return d
    d["try_each"]["docs"] = now
    since = (date.today() - timedelta(days=DAYS)).isoformat()
    out, bad = {}, []
    for name, cond in QUERIES:
        try:
            for page in range(1, 6):                              # 100 per page; a busy 45 days can need more than one
                params = {"per_page": "100", "page": str(page), "order": "newest", "conditions[publication_date][gte]": since, **cond}
                qs = list(params.items()) + [("fields[]", f) for f in FIELDS]
                js = await http.get(API + "?" + "&".join(f"{k}={v}" for k, v in qs), timeout=60, retries=1)
                for r in js.get("results") or []:
                    k = keep(r)
                    if k and k["id"]:
                        out[k["id"]] = {**k, "src": name}
                if page >= int(js.get("total_pages") or 1):
                    break
        except Exception as e:  # noqa: BLE001
            bad.append(name)
            log.warning("Federal Register %s: %s", name, e if str(e) else type(e).__name__)
    if len(bad) < len(QUERIES):
        for x in d.get("docs") or []:                            # a failed query keeps that source's earlier docs
            if x.get("src") in bad and x.get("id") not in out and (x.get("date") or "") >= since:
                out[x["id"]] = x
        d["docs"] = sorted(out.values(), key=lambda x: (x["date"] or "", x["id"]), reverse=True)
        if not bad:                                               # partial success: retried in an hour, not after a full TTL
            d["ts_each"]["docs"], d["ts"] = now, now
    if bad:
        HEALTH.fail("fed_register", "failed: " + ", ".join(bad), every=TTL)
    else:
        HEALTH.ok("fed_register", len(d.get("docs") or []), every=TTL)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    os.replace(tmp, FILE)
    return d


TYPE_ZH = {"Executive Order": "行政命令", "Proclamation": "總統公告", "Memorandum": "總統備忘錄", "Notice": "公告",
           "Rule": "規則", "Proposed Rule": "規則草案", "Presidential Document": "總統文件", "Determination": "總統裁定"}


def type_zh(t: str) -> str:
    return TYPE_ZH.get(t or "", t or "")
