"""10-Q／10-K 深度體檢：每天免費掃描＋抽重點（2026-12-10）。

使用者 12-10 問「我們有針對 10-Q 做詳細分度分析嗎?? 不是只有輝達」。當時 10-Q 只做到兩件事：XBRL 數字（營收、毛利、資產負債）
和幾個固定警訊（內控無效、延遲申報、換會計師的 8-K）；逐家讀全文只有輝達、OpenAI 地圖約 10 家和穩定幣。使用者：「做!! 並在
每日排程去做掃描+深度分析+研究+結論」「不用做到每日，看你覺得要多久分析?」「並用自動，不要我手動」。

分兩段，程式這段不花 AI 額度：
  1. 掃描（這裡，網站建置主機 GitHub Actions 連得到 SEC）：追蹤池（個股評分的美股名單＋sec_watch）每家最新一份 10-Q／10-K／
     20-F／40-F（含修正版），用 SEC submissions；每家 12 小時看一次，在時間預算內輪流。
     全部美股（同日使用者：「且我希望10-Q是掃描全部美股」）：EDGAR 每日索引（daily-index/form.YYYYMMDD.idx）列出當天所有
     10-Q／10-K，有股票代號的公司（含 OTC，約 7,000 家）都下載本文跑同一套警訊，只留警訊與短節錄（tenq_market.json）；
     公眾持股市值 ≥ 20 億美元且有重大警訊（內控無效、繼續經營疑慮、NT 後補交）的，才和追蹤池一起排進 AI 深讀。
  2. 抽重點：新申報下載本文，切出 MD&A（開頭與流動性）、風險因子、內控、法律訴訟、其他資訊、買回，再從全文抓註記裡的
     擔保、採購承諾、客戶集中、繼續經營、債務條款、減損、重整、期後事項、調查、出口管制、關係人、表外、供應商融資、
     應收帳款出售等段落；加上 fundamentals 的六項財務壓力（收款變慢、存貨堆積、資金缺口…）與程式警訊（內控寫無效、
     繼續經營疑慮、延遲申報後補交、換會計師、風險因子有更新、修正版），算出優先分數。
  3. 發布：網站根目錄 tenq_queue.json（待讀清單、要不要叫 AI）與 tenq/<申報編號>.json（每份的重點節錄）。
雲端「10-Q／10-K 深度體檢」排程每天讀 tenq_queue.json：run 是 false 就結束（不花額度）；有待讀的才逐份讀全文、做外部研究、
寫結論到 research_feed/tenq_deep.json，每週一另寫一週彙整。讀過的（items 或 skipped 裡的 acc）下次就不再排進來。
快取 data_cache/earn_tenq.json（earn_* 已在網站 workflow 的快取裡，不必改快取鍵）。節錄是公司原文，網站不改寫。"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from ..config import DATA_DIR, SEC_USER_AGENT, SETTINGS
from ..health import HEALTH
from . import http

log = logging.getLogger(__name__)
FILE = DATA_DIR / "earn_tenq.json"
FEED = Path(__file__).resolve().parents[2] / "research_feed" / "tenq_deep.json"   # written by the cloud routine (site repo only)
SEC_HDR = {"User-Agent": SEC_USER_AGENT}
TPE = ZoneInfo("Asia/Taipei")
SITE = "https://wallstreet-sentinel.pages.dev"

FORMS = {"10-Q": "季報", "10-K": "年報", "20-F": "外國公司年報", "40-F": "加拿大公司年報",
         "10-Q/A": "季報修正版", "10-K/A": "年報修正版", "20-F/A": "外國公司年報修正版"}
LOOKBACK_DAYS = 400           # a foreign filer's 20-F comes once a year (TSMC: April)
SCAN_TTL = 12 * 3600          # each company's filing list is checked twice a day
PER_BUILD = 5                 # new documents downloaded per build (a 10-Q is 1-6 MB of inline XBRL)
PER_RUN = 6                   # filings the routine reads per run (urgent ones first)
PER_RUN_RADAR = 4             # plus this many radar filings (serious 8-K, new 13D, proxy) — shorter documents
URGENT = 6                    # score at which a filing is read even when the run is full
# 全市場（12-10 使用者：「且我希望10-Q是掃描全部美股」）：EDGAR 每日索引列出當天所有 10-Q／10-K，有股票代號的公司都掃（含 OTC）
MKT_BACK_DAYS = 75            # first fill: the Q3 season (10-Qs filed mid-Oct to mid-Nov)
IDX_PER_BUILD = 15            # daily index files fetched per build while back-filling
MKT_PER_BUILD = 20            # market documents read per build (only flags and short excerpts are kept)
MKT_PROMOTE_FLOAT = 2e9       # a market filing joins the AI queue only with public float ≥ $2B …
MKT_PROMOTE_SCORE = 6         # … and a serious flag (controls not effective, going concern, NT then filed, new auditor)
IDX_LINE = re.compile(r"^(10-Q(?:/A)?|10-K(?:/A)?|20-F(?:/A)?|40-F(?:/A)?|NT 10-Q(?:/A)?|NT 10-K(?:/A)?|NT 20-F(?:/A)?)\s+(.+?)\s+(\d{1,10})\s+(\d{8})\s+(edgar/data/\S+)\s*$")
NOT_PRIMARY = re.compile(r"(?i)(?:^|[_\-.])ex[-_]?\d|exhibit|^r\d+\.htm|filingsummary|index|^xslf|cover")
DOC_MAX = 40_000_000           # a BDC 10-Q (ARCC) is 25 MB: its schedule of investments comes before Part II

# section → (title pattern, characters kept)
SECTIONS = {"mdna": (r"management.{0,3}s\s+discussion|operating and financial review", 7000),
            "risk": (r"risk\s+factors", 8000),
            "market": (r"quantitative\s+and\s+qualitative", 1500),
            "controls": (r"controls\s+and\s+procedures", 3000),
            "legal": (r"legal\s+proceedings", 3000),
            "equity": (r"unregistered\s+sales|purchases?\s+of\s+equity|market\s+for\s+(?:the\s+)?registrant", 1500),
            "other": (r"^other\s+information", 2000)}
LIQ_MAX = 5000
# note paragraphs worth a human read, wherever they sit (label, pattern)
HITS = (("guarantee", "擔保", r"\bguarantee[sd]?\b|\bguaranty\b"),
        ("commit", "採購與租用承諾", r"purchase (?:obligations?|commitments?)|non-?cancel+able|take-or-pay|capacity (?:agreements?|commitments?)"),
        ("concentration", "客戶集中", r"(?:accounted for|represented|comprised)\s+(?:approximately\s+|about\s+)?\d{1,2}(?:\.\d)?\s*%\s+of\s+(?:our\s+|the company.s\s+|total\s+)*(?:net\s+)?(?:revenue|sales|accounts receivable)|concentration of (?:credit )?risk|significant customers?"),
        ("going", "繼續經營疑慮", r"substantial doubt|going concern"),
        ("covenant", "債務條款", r"\bcovenants?\b|event of default|cross-default"),
        ("impair", "減損", r"impairment (?:charges?|loss(?:es)?)|goodwill impairment|write-?downs?"),
        ("restructure", "重整與裁員", r"\brestructuring\b|workforce reduction|severance"),
        ("subsequent", "期後事項", r"subsequent events?"),
        ("probe", "調查與傳票", r"subpoena|wells notice|civil investigative demand|grand jury|department of justice|\bdoj\b|investigation by|sec staff|securities and exchange commission (?:is|has) (?:investigat|request)"),
        ("export", "出口管制", r"export controls?|entity list|license requirements?|bureau of industry and security"),
        ("related", "關係人交易", r"related[- ]part(?:y|ies)"),
        ("offbs", "表外安排", r"variable interest entit|off-balance[- ]sheet|unconsolidated (?:joint venture|entit)"),
        ("supfin", "供應商融資", r"supplier finance|supply chain financ|structured payables"),
        ("factor", "應收帳款出售", r"factoring|sales? of (?:trade )?receivables|receivables? purchase agreement|securitization"),
        ("mw", "內控缺失", r"material weakness"))
PER_HIT, HIT_CHARS, HITS_MAX = 3, 700, 12000
NO_CHANGE = re.compile(r"no material changes?|not materially changed|have not been any material changes|no material change", re.I)
NOT_EFFECTIVE = re.compile(r"(?:were|was|are|is)\s+not\s+effective", re.I)
# a weakness the company says exists, not "no assurance that … material weaknesses … in the future" (JPMorgan boilerplate)
MW_REAL = re.compile(r"(?:identified|existence of|continue[sd]? to exist|we have|there (?:is|are|was|were))\s.{0,80}material weakness"
                     r"|material weakness(?:es)?\s.{0,60}(?:was|were|has been|have been|had been)\s+identified", re.I)
RF_EDITS = re.compile(r"other than|except|supplement|updat|amend|set forth below|described below|listed below|following", re.I)
GOING = re.compile(r"substantial doubt (?:about|regarding|as to) (?:the company.s|our|its|the entity.s) ability to continue as a going concern", re.I)
NO_GOING = re.compile(r"(?:no|not raise|alleviat\w*|does not believe there is)\s.{0,60}substantial doubt", re.I)
PROBE = re.compile(HITS[8][2], re.I)
AUDITOR = re.compile(r"/s/\s*((?:[A-Z][\w&.,'’-]*\s){0,5}?(?:LLP|LLC|Ltd\.?|Limited|AG|N\.V\.|Accountants|S\.A\.|GmbH)\b)")
BIG = (("PricewaterhouseCoopers", "PwC"), ("Ernst & Young", "EY"), ("Deloitte", "Deloitte"), ("KPMG", "KPMG"),
       ("Grant Thornton", "Grant Thornton"), ("BDO", "BDO"), ("RSM", "RSM"), ("Crowe", "Crowe"), ("Moss Adams", "Moss Adams"))
HEAD = re.compile(r"(?im)^[ \t]*(?:part\s+[iv]+\s*[,.\-–—:]?\s*)?item[ \t]*(\d{1,2}[a-c]?)[ \t]*[.:\-–—]?[ \t]*(.{0,140})$")


# ------------------------------------------------------------------ cache / feed
def _read(p: Path) -> Dict:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    return _read(FILE)


def feed(path: Optional[Path] = None) -> Dict:
    """research_feed/tenq_deep.json as the routine wrote it ({} when absent)."""
    d = _read(Path(path or FEED))
    return d if isinstance(d, dict) else {}


def done_accs(fd: Dict) -> set:
    """Accession numbers the routine has read or set aside (never queued again)."""
    out = set()
    for k in ("items", "skipped"):
        for x in fd.get(k) or []:
            if isinstance(x, dict) and x.get("acc"):
                out.add(str(x["acc"]).strip())
    return out


def pool() -> Dict[str, str]:
    """sym → 中文名: the public 追蹤池 (個股評分的美股名單) plus sec_watch (AI 新雲、私募信貸、銀行)."""
    from .stocks import universe
    out = {s: v[0] for s, v in ((universe().get("us") or {}).get("symbols") or {}).items()}
    for s in SETTINGS.get("sec_watch") or []:
        out.setdefault(str(s).upper(), str(s).upper())
    return out


# ------------------------------------------------------------------ filings list
def periodic(js: Dict, since: str) -> Tuple[List[Dict], List[str]]:
    """(10-Q/10-K/20-F/40-F filings on/after `since`, newest first; NT 10-Q/10-K filing dates)."""
    f = ((js or {}).get("filings") or {}).get("recent") or {}
    forms = f.get("form") or []
    col = lambda k: f.get(k) or [""] * len(forms)  # noqa: E731
    acc, fd, prim, rep = col("accessionNumber"), col("filingDate"), col("primaryDocument"), col("reportDate")
    out, nt = [], []
    for i, form in enumerate(forms):
        d = str(fd[i] or "")
        if d < since:
            continue
        if form in FORMS:
            out.append({"acc": acc[i], "date": d, "form": form, "primary": prim[i], "period": rep[i] or ""})
        elif str(form).startswith("NT 10-") or form == "NT 20-F":
            nt.append(d)
    out.sort(key=lambda x: (x["date"], x["acc"]), reverse=True)
    return out, sorted(nt)


def doc_url(cik, acc: str, primary: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{primary}"


def index_url(cik, acc: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}-index.htm"


# ------------------------------------------------------------------ text
def to_text(page: str) -> str:
    """Filing HTML → plain lines.  The inline-XBRL header (hidden contexts and facts) goes first."""
    from .earn_releases import to_text as _t
    s = re.sub(r"(?is)<ix:header>.*?</ix:header>", " ", page or "")
    s = re.sub(r"(?is)<div[^>]*display:\s*none[^>]*>.*?</div>", " ", s)
    s = re.sub(r"(?i)</td>", " </td>", s)
    s = re.sub(r"[\u2000-\u200b\u202f\u205f\u3000]|&#8201;|&#8202;|&#8239;|&thinsp;", " ", s)   # TSMC writes "ITEM\u20095."
    return _t(s, limit=len(s) + 1)


def headings(text: str) -> List[Tuple[int, str, str]]:
    """[(offset, item number, title)].  A bare 'Item 2.' line takes its title from the next line."""
    out = []
    for m in HEAD.finditer(text):
        title = (m.group(2) or "").strip()
        if len(title) < 4:
            nl = text.find("\n", m.end() + 1)
            title = text[m.end():nl if nl > 0 else m.end() + 140].strip()[:140]
        if re.match(r"(?i)(of|in|and|to|,)\b", title):         # "Item 1A of our Annual Report …" is a sentence, not a heading
            continue
        out.append((m.start(), m.group(1).upper(), title))
    return out


def section(text: str, heads: List[Tuple[int, str, str]], pat: str) -> str:
    """The longest span that starts at a heading whose title matches `pat` (the table of contents gives short spans)."""
    best = ""
    rx = re.compile(pat, re.I | re.M)
    for i, (pos, _no, title) in enumerate(heads):
        if not rx.search(title.strip()):
            continue
        end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        span = text[pos:end]
        if len(span) > len(best):
            best = span
    if not best and "risk" in pat:                             # 20-F: "D. Risk Factors" sits under Item 3, not on an Item line
        m = re.search(r"(?im)^[ \t]*(?:[A-Z]\.[ \t]*)?risk factors[ \t]*$", text)
        if m:
            best = text[m.start():m.start() + 60000]
    return best.strip()


def _clip(s: str, n: int) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rsplit("\n", 1)[0] + "\n…（節錄到這裡，完整原文看申報連結）"


def liquidity(mdna: str) -> str:
    m = re.search(r"(?im)^[ \t]*liquidity\s+and\s+capital\s+resources", mdna)
    if not m:
        m = re.search(r"(?i)liquidity\s+and\s+capital\s+resources", mdna[3000:])
        if not m:
            return ""
        return _clip(mdna[3000 + m.start():], LIQ_MAX)
    return _clip(mdna[m.start():], LIQ_MAX)


def note_hits(text: str, skip: str = "") -> Dict[str, List[str]]:
    """Paragraphs that mention each topic (≥ 80 characters, so table-of-contents lines are left out)."""
    out: Dict[str, List[str]] = {}
    lines = [ln for ln in text.splitlines() if len(ln) >= 80]
    seen, total = set(), 0
    for key, _zh, pat in HITS:
        rx = re.compile(pat, re.I)
        got = []
        for ln in lines:
            if len(got) >= PER_HIT or total > HITS_MAX:
                break
            m = rx.search(ln)
            if not m or ln in seen or (skip and ln in skip):
                continue
            if len(ln) > HIT_CHARS:
                a = max(0, m.start() - HIT_CHARS // 2)
                ln = ("…" if a else "") + ln[a:a + HIT_CHARS] + "…"
            seen.add(ln)
            got.append(ln)
            total += len(ln)
        if got:
            out[key] = got
    return out


def auditor(text: str) -> str:
    m = AUDITOR.search(text)
    name = m.group(1).strip() if m else ""
    if not m:                                                  # TSMC: "/s/ Deloitte & Touche" (Taiwan firm, no LLP)
        m = re.search(r"/s/\s*(" + "|".join(re.escape(k) for k, _s in BIG) + ")", text)
        name = m.group(1) if m else ""
    for k, short in BIG:
        if k.lower() in name.lower():
            return short
    return name


def extract(text: str, form: str) -> Dict:
    """Sections, note paragraphs and program flags of one filing's text."""
    heads = headings(text)
    sec = {k: section(text, heads, pat) for k, (pat, _n) in SECTIONS.items()}
    mdna = sec.get("mdna") or ""
    risk = sec.get("risk") or ""
    annual = not form.startswith("10-Q")
    if not annual and len(mdna) < 2000:                       # JPMorgan: the body MD&A has no Item line, only "INTRODUCTION"
        b = text.find(mdna[:200]) + len(mdna) if mdna else 0
        m = re.search(r"(?im)^.{0,40}management.s discussion and analysis of (?:the )?financial condition.{60,}$", text[b:])
        if m:
            a = b + m.start()
            mdna = text[a:a + 60000]
    rf_changed = None
    if not annual and risk:
        head = risk[:2500]
        nc = NO_CHANGE.search(head)
        if nc:
            rf_changed = bool(RF_EDITS.search(head[max(0, nc.start() - 200):nc.end() + 300])) or len(risk) > 4000
        elif len(risk) < 1200 and re.search(r"(?i)\brefer to\b|\bsee\b", head):   # only points back to the 10-K
            rf_changed = None
        else:
            rf_changed = True
    out = {"mdna": _clip(mdna, SECTIONS["mdna"][1]), "liquidity": liquidity(mdna),
           "risk": _clip(risk, SECTIONS["risk"][1] if (annual or rf_changed) else 1200)}
    for k in ("market", "controls", "legal", "equity", "other"):
        out[k] = _clip(sec.get(k) or "", SECTIONS[k][1])
    excerpted = "\n".join(out.values())
    hits = note_hits(text, excerpted)
    ctrl = sec.get("controls") or ""
    flags = []
    if NOT_EFFECTIVE.search(ctrl) or MW_REAL.search(ctrl):
        flags.append("mw")
    if GOING.search(text) and not NO_GOING.search(text):
        flags.append("going")
    if PROBE.search(text):
        flags.append("probe")
    if rf_changed:
        flags.append("rf_changed")
    return {"sections": {k: v for k, v in out.items() if v}, "hits": hits, "flags": flags, "rf_changed": rf_changed,
            "auditor": auditor(text) if annual else "", "chars": len(text), "found": sorted(k for k, v in sec.items() if v)}


FLAG_ZH = {"mw": ("內控寫明無效或有重大缺失", 6), "going": ("提到對繼續經營的重大疑慮", 6), "nt": ("先交延遲申報通知（NT）再補交", 4),
           "auditor": ("會計師和上一份年報不同", 4), "probe": ("提到政府調查、傳票或司法部", 2), "rf_changed": ("季報的風險因子有更新", 2),
           "amend": ("這是修正版", 2), "annual": ("年報（內容最完整）", 1)}


def score(dos: Dict, fund_flags: List[str], watch: bool) -> Tuple[int, List[str]]:
    s, why = 0, []
    for f in dos.get("flags") or []:
        zh, w = FLAG_ZH.get(f, (f, 1))
        s += w
        why.append(zh)
    if fund_flags:
        s += len(fund_flags)
        why.append("財務壓力：" + "、".join(fund_flags))
    if watch:
        s += 1
    return s, why


def fund_of(sym: str, cache: Optional[Dict] = None) -> Tuple[List[str], Dict]:
    """(fundamentals strain flags in Chinese, a few metrics) from data_cache/earn_fund.json (weekly XBRL)."""
    try:
        from . import fundamentals as FUND
        rec = (FUND.load() if cache is None else cache).get(sym) or {}
        m = rec.get("m") or {}
        if not m:
            return [], {}
        zh = {k: z for k, z, _e, _f in FUND.RULES}
        fl = [zh[k].split("：")[0] for k in FUND.flags(m)]
        keep = {k: (round(m[k], 1) if isinstance(m.get(k), float) else m.get(k))
                for k in ("end", "rev_growth", "dso", "dso_prev", "inv_minus_rev", "capex_ocf", "debt_growth", "int_burden") if m.get(k) is not None}
        return fl, keep
    except Exception:  # noqa: BLE001
        return [], {}


# ------------------------------------------------------------------ refresh (site build)
async def refresh(force: bool = False, budget_s: float = 100, now: Optional[float] = None) -> Dict:
    d = load()
    now = time.time() if now is None else now
    if not force and now - float(d.get("ts_try", 0)) < 1200:
        return d
    d["ts_try"] = now
    from .edgar_holdings import ticker_map
    try:
        tmap = await ticker_map()
    except Exception as e:  # noqa: BLE001
        log.warning("tenq: SEC ticker map: %s", e)
        return d
    names = pool()
    scan, dos, aud = dict(d.get("scan") or {}), dict(d.get("dos") or {}), dict(d.get("aud") or {})
    since = (datetime.fromtimestamp(now, timezone.utc).date() - timedelta(days=LOOKBACK_DAYS)).isoformat()
    t0, got, listed, bad = time.time(), 0, 0, []
    # 1) filing lists, oldest check first
    order = sorted(names, key=lambda s: float((scan.get(s) or {}).get("ts", 0)))
    for s in order:
        if time.time() - t0 > budget_s * 0.25:
            break
        if now - float((scan.get(s) or {}).get("ts", 0)) < SCAN_TTL:
            continue
        cik = (tmap.get(s) or tmap.get(s.replace(".", "-")) or tmap.get(s.replace("-", ".")) or {}).get("cik")
        if not cik:
            scan[s] = {"ts": now, "err": "no CIK"}
            continue
        try:
            js = await http.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=SEC_HDR, timeout=30, retries=1)
            fl, nt = periodic(js, since)
            scan[s] = {"ts": now, "cik": int(cik), "latest": fl[0] if fl else None, "nt": nt[-3:]}
            listed += 1
            await asyncio.sleep(0.12)
        except Exception as e:  # noqa: BLE001
            scan[s] = {**(scan.get(s) or {}), "ts": now - SCAN_TTL + 3600}            # retry in an hour
            bad.append(f"{s}: {e if str(e) else type(e).__name__}")
    # 2) documents of new filings, not yet read by the routine
    done = done_accs(feed())
    todo = [(s, v) for s, v in scan.items() if v.get("latest") and v["latest"]["acc"] not in dos and v["latest"]["acc"] not in done]
    todo.sort(key=lambda x: x[1]["latest"]["date"], reverse=True)
    for s, v in todo[:PER_BUILD]:
        if time.time() - t0 > budget_s * 0.5:
            break
        f = v["latest"]
        url = doc_url(v["cik"], f["acc"], f["primary"])
        try:
            page = await http.get(url, kind="text", headers=SEC_HDR, timeout=60, retries=1)
            text = to_text((page or "")[:DOC_MAX])
            ex = extract(text, f["form"])
            if ex["auditor"]:
                prev = [a for a in aud.get(s) or [] if a[0] < f["date"]]
                if prev and prev[-1][1] and prev[-1][1] != ex["auditor"]:
                    ex["flags"].append("auditor")
                    ex["prev_auditor"] = prev[-1][1]
                aud[s] = sorted({tuple(a) for a in (aud.get(s) or [])} | {(f["date"], ex["auditor"])})[-4:]
            if any(f["date"] >= n >= (date.fromisoformat(f["date"]) - timedelta(days=60)).isoformat() for n in v.get("nt") or []):
                ex["flags"].append("nt")
            if f["form"].endswith("/A"):
                ex["flags"].append("amend")
            if not f["form"].startswith("10-Q"):
                ex["flags"].append("annual")
            dos[f["acc"]] = {"sym": s, "cik": v["cik"], **f, "url": url, "index": index_url(v["cik"], f["acc"]), "seen": now, **ex}
            got += 1
            await asyncio.sleep(0.2)
        except Exception as e:  # noqa: BLE001
            bad.append(f"{s} {f['form']}: {e if str(e) else type(e).__name__}")
    # 3) the whole market: EDGAR daily indexes → every listed company's latest 10-Q/10-K, flags only (promoted ones get a dossier)
    try:
        mk = await refresh_market(d.get("mkt") or {}, tmap, {int(v["cik"]) for v in scan.values() if v.get("cik")}, dos, done, now,
                                  t0 + budget_s - time.time())
        d["mkt"] = mk
    except Exception as e:  # noqa: BLE001
        bad.append(f"market: {e if str(e) else type(e).__name__}")
        mk = d.get("mkt") or {}
    # 4) keep only the latest filing per company that the routine has not read; read ones keep a stub (no text)
    latest = {v["latest"]["acc"] for v in scan.values() if v.get("latest")} | {r["acc"] for r in (mk.get("f") or {}).values()}
    for acc in list(dos):
        if acc not in latest:
            dos.pop(acc)
        elif acc in done and "sections" in dos[acc]:
            dos[acc] = {k: dos[acc].get(k) for k in ("sym", "cik", "acc", "date", "form", "period", "url", "index", "flags", "seen", "src", "name")}
    d.update({"scan": scan, "dos": dos, "aud": aud, "ts": now})
    if bad:
        log.info("tenq: %s", "; ".join(bad[:5]))
    HEALTH.ok("tenq", got + listed, every=86400) if not bad or (got + listed) else HEALTH.fail("tenq", "; ".join(bad[:3]), every=86400)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE)
    return d


# ------------------------------------------------------------------ whole market (EDGAR daily index)
def parse_index(txt: str) -> List[Dict]:
    """EDGAR daily form index → [{form, name, cik, date, acc}] for 10-Q/10-K/20-F/40-F and NT forms."""
    out = []
    for ln in (txt or "").splitlines():
        m = IDX_LINE.match(ln.strip())
        if not m:
            continue
        form, name, cik, d8, fn = m.groups()
        acc = fn.rsplit("/", 1)[-1].replace(".txt", "")
        out.append({"form": form, "name": name.strip(), "cik": int(cik), "date": f"{d8[:4]}-{d8[4:6]}-{d8[6:]}", "acc": acc})
    return out


def index_day_url(day: date) -> str:
    return f"https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{(day.month - 1) // 3 + 1}/form.{day:%Y%m%d}.idx"


def qtr_dir(day: date) -> str:
    return f"https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{(day.month - 1) // 3 + 1}/"


def listed_days(html: str) -> List[str]:
    """Dates whose form index is out, from a QTR directory page.  12-10: SEC had published none since 12-04 (four business
    days late), and a missing day answers 403 just like a holiday — so a day is only taken from the listing, never guessed."""
    return sorted({f"{m[:4]}-{m[4:6]}-{m[6:]}" for m in re.findall(r"form\.(\d{8})\.idx", html or "")})


# ---- SEC 'latest filings' feed (browse-edgar?action=getcurrent): every form, minutes after filing, a few business days deep.
#      The type is a PREFIX ("4" also returns 424B2 and 40-F), so callers check the form in each row.
CURRENT = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type={t}&company=&dateb=&owner=include"
           "&count=100&start={s}&output=atom")
_ENT = re.compile(r"<entry>.*?</entry>", re.S)
_TITLE = re.compile(r"<title>\s*(.+?)\s+-\s+(.*)\((\d{10})\)\s*\(([^)]+)\)\s*</title>", re.S)


def current_url(t: str, start: int = 0) -> str:
    return CURRENT.format(t=t.replace(" ", "+"), s=start)


def parse_current(xml: str) -> List[Dict]:
    """[{form, name, cik, role (Filer / Issuer / Reporting / Subject / Filed by), ts, date, acc, url, items}] — a filing with
    several parties (Form 4, Schedule 13D/G) has one row per party."""
    from html import unescape
    out = []
    for e in _ENT.findall(xml or ""):
        m = _TITLE.search(e)
        am = re.search(r"accession-number=([\d-]+)", e)
        um = re.search(r'<link[^>]*href="([^"]+)"', e)
        tm = re.search(r"<updated>([^<]+)</updated>", e)
        if not (m and am and um and tm):
            continue
        try:
            ts = datetime.fromisoformat(tm.group(1).strip())
        except ValueError:
            continue
        summ = unescape((re.search(r"<summary[^>]*>(.*?)</summary>", e, re.S) or [None, ""])[1])
        fd = re.search(r"Filed:\s*</b>\s*(\d{4}-\d\d-\d\d)", summ)
        out.append({"form": unescape(m.group(1)).strip(), "name": unescape(m.group(2)).strip(), "cik": int(m.group(3)), "role": m.group(4).strip(),
                    "ts": int(ts.timestamp()), "date": fd.group(1) if fd else ts.date().isoformat(), "acc": am.group(1),
                    "url": um.group(1).replace("http://", "https://"), "items": re.findall(r"Item (\d\.\d\d)", summ)})
    return out


async def page_current(t: str, last_ts: int, pages: int, deadline: float, forms=None) -> Tuple[List[Dict], int, bool]:
    """Rows of feed type t newer than last_ts (newest first), paging back at most `pages` pages; (rows, newest ts, complete).
    Not complete (time or page cap) → the caller keeps its old mark, so the next build pages over the gap again."""
    rows, newest = [], last_ts
    for p in range(pages):
        if time.time() > deadline:
            return rows, (last_ts or newest), False          # first run: what was read is the starting window
        try:
            xml = await http.get(current_url(t, p * 100), kind="text", headers=SEC_HDR, timeout=14 if p == 0 else 10, retries=1 if p == 0 else 0)
        except Exception as e:  # noqa: BLE001
            log.info("SEC latest %s page %d: %s", t, p, e if str(e) else type(e).__name__)
            return rows, (last_ts or newest), False
        got = parse_current(xml)
        if not got:
            return rows, newest, True
        newest = max(newest, max(r["ts"] for r in got))
        rows += [r for r in got if r["ts"] > last_ts and (forms is None or r["form"] in forms)]
        if min(r["ts"] for r in got) <= last_ts:
            return rows, newest, True
        await asyncio.sleep(0.12)
    return rows, (newest if not last_ts else last_ts), not last_ts       # first run: one window is enough


def pick_primary(index: Dict) -> Optional[str]:
    """The main document of a filing: the largest .htm that is not an exhibit, an XBRL viewer page or the index."""
    items = (index.get("directory") or {}).get("item") or []

    def size(x):
        try:
            return int(x.get("size") or 0)
        except ValueError:
            return 0
    htm = [x for x in items if str(x.get("name", "")).lower().endswith((".htm", ".html")) and not NOT_PRIMARY.search(str(x["name"]))]
    return max(htm, key=size)["name"] if htm else None


def by_cik(tmap: Dict[str, Dict]) -> Dict[int, Tuple[str, str]]:
    """cik → (ticker, company name); SEC lists the main share class first."""
    out: Dict[int, Tuple[str, str]] = {}
    for t, v in tmap.items():
        c = int(v.get("cik") or 0)
        if c and c not in out:
            out[c] = (t, str(v.get("title") or t))
    return out


def light(ex: Dict) -> Dict:
    """What a market filing keeps: flags, counts and the few paragraphs that explain a serious flag."""
    snip = {}
    if "mw" in ex["flags"]:
        snip["內控"] = _clip(ex["sections"].get("controls") or "", 1500)
    for k in ("going", "probe"):
        if k in ex["flags"] and (ex["hits"].get(k)):
            snip[dict((a, z) for a, z, _p in HITS)[k]] = ex["hits"][k][:2]
    return {"flags": ex["flags"], "rf_changed": ex["rf_changed"], "auditor": ex["auditor"], "chars": ex["chars"],
            "hits_n": {k: len(v) for k, v in ex["hits"].items()}, "snip": snip}


async def refresh_market(mk: Dict, tmap: Dict[str, Dict], pool_ciks: set, dos: Dict, done: set, now: float, budget_s: float) -> Dict:
    t0 = time.time()
    mk = dict(mk)
    days, fl, nt = dict(mk.get("days") or {}), dict(mk.get("f") or {}), dict(mk.get("nt") or {})
    ck = by_cik(tmap)
    today = datetime.fromtimestamp(now, timezone(timedelta(hours=-5))).date()
    # public float (size, for ordering and for the AI queue): SEC frames, weekly
    if now - float(mk.get("float_ts") or 0) > 7 * 86400 and budget_s > 20:
        flo = dict(mk.get("float") or {})
        for y in (today.year - 1, today.year):
            try:
                js = await http.get(f"https://data.sec.gov/api/xbrl/frames/dei/EntityPublicFloat/USD/CY{y}Q2I.json", headers=SEC_HDR, timeout=60, retries=1)
                flo.update({str(r["cik"]): float(r["val"]) for r in js.get("data") or [] if r.get("val")})
            except Exception:  # noqa: BLE001                      # this year's frame may not exist yet
                continue
        mk["float"], mk["float_ts"] = flo, now
    flo = mk.get("float") or {}

    def take(r: Dict) -> None:
        if r["cik"] not in ck:                              # funds, trusts and other filers without a ticker
            return
        if r["form"].startswith("NT "):
            nt[str(r["cik"])] = sorted(set(nt.get(str(r["cik"])) or []) | {r["date"]})[-3:]
            return
        if r["cik"] in pool_ciks:                            # the 追蹤池 path reads these in full
            return
        cur = fl.get(str(r["cik"]))
        if cur and (cur["date"], cur["acc"]) >= (r["date"], r["acc"]):
            return
        sym, title = ck[r["cik"]]
        fl[str(r["cik"])] = {"acc": r["acc"], "sym": sym, "name": title, "form": r["form"], "date": r["date"], "st": "new"}

    # 0) which daily indexes SEC has published (directory pages of this quarter and, early in a quarter, the last one)
    avail: set = set(mk.get("avail") or [])
    if now - float(mk.get("avail_ts") or 0) > 3 * 3600 or not avail:
        got_l = set()
        for qd in sorted({qtr_dir(today), qtr_dir(today - timedelta(days=MKT_BACK_DAYS))}):
            try:
                got_l |= set(listed_days(await http.get(qd, kind="text", headers=SEC_HDR, timeout=30, retries=1)))
            except Exception as e:  # noqa: BLE001
                log.info("tenq market listing %s: %s", qd, e if str(e) else type(e).__name__)
        if got_l:
            avail, mk["avail_ts"] = got_l, now
    lo_av = (today - timedelta(days=MKT_BACK_DAYS + 5)).isoformat()
    mk["avail"] = sorted(k for k in avail if k >= lo_av)
    if int(mk.get("v") or 1) < 2 and avail:                   # v1 marked a late (403) day as done: forget those marks
        days = {k: v for k, v in days.items() if k in avail}
        mk["v"] = 2
    # 1) daily indexes that are out and not read yet, newest first
    n_idx = 0
    for k in sorted(avail, reverse=True):
        if k < (today - timedelta(days=MKT_BACK_DAYS)).isoformat():
            break
        if k in days:
            continue
        if n_idx >= IDX_PER_BUILD or time.time() - t0 > budget_s * 0.3:
            break
        n_idx += 1
        try:
            txt = await http.get(index_day_url(date.fromisoformat(k)), kind="text", headers=SEC_HDR, timeout=30, retries=1)
        except Exception as e:  # noqa: BLE001
            log.info("tenq market index %s: %s", k, e if str(e) else type(e).__name__)
            break
        for r in parse_index(txt):
            take(r)
        days[k] = now
        await asyncio.sleep(0.12)
    # 1b) the days the index has not caught up with: SEC's latest-filings feed (same rows, minutes after filing)
    lt = dict(mk.get("lt") or {})
    for t, forms in (("10-Q", ("10-Q", "10-Q/A")), ("10-K", ("10-K", "10-K/A")), ("20-F", ("20-F", "20-F/A")), ("40-F", ("40-F", "40-F/A")),
                     ("NT", ("NT 10-Q", "NT 10-K"))):
        if time.time() - t0 > budget_s * 0.4:
            break
        rows, newest, ok = await page_current(t, int(lt.get(t) or 0), 4, t0 + budget_s * 0.4, set(forms))
        for r in rows:
            take(r)
        if ok or not lt.get(t):
            lt[t] = newest
    mk["lt"] = lt
    # 2) documents: newest filings first, bigger companies first on the same day
    todo = [(c, r) for c, r in fl.items() if r.get("st") == "new" and r["acc"] not in done]
    todo.sort(key=lambda x: (x[1]["date"], flo.get(x[0], 0)), reverse=True)
    n_doc = 0
    for c, r in todo:
        if n_doc >= MKT_PER_BUILD or time.time() - t0 > budget_s * 0.92:
            break
        n_doc += 1
        base = f"https://www.sec.gov/Archives/edgar/data/{int(c)}/{r['acc'].replace('-', '')}"
        try:
            idx = await http.get(f"{base}/index.json", headers=SEC_HDR, timeout=30, retries=1)
            name = pick_primary(idx or {})
            if not name:
                r["st"] = "err"
                continue
            page = await http.get(f"{base}/{name}", kind="text", headers=SEC_HDR, timeout=60, retries=1)
            ex = extract(to_text((page or "")[:DOC_MAX]), r["form"])
            if any(r["date"] >= n >= (date.fromisoformat(r["date"]) - timedelta(days=60)).isoformat() for n in nt.get(c) or []):
                ex["flags"].append("nt")
            if r["form"].endswith("/A"):
                ex["flags"].append("amend")
            sc, why = score(ex, [], False)
            r.update({"st": "done", "url": f"{base}/{name}", "index": index_url(c, r["acc"]), "score": sc, "why": why,
                      "float": flo.get(c), **light(ex)})
            if sc >= MKT_PROMOTE_SCORE and (flo.get(c) or 0) >= MKT_PROMOTE_FLOAT:
                dos[r["acc"]] = {"sym": r["sym"], "cik": int(c), "acc": r["acc"], "date": r["date"], "form": r["form"], "period": "",
                                 "primary": name, "url": r["url"], "index": r["index"], "seen": now, "src": "market", "name": r["name"], **ex}
            await asyncio.sleep(0.15)
        except Exception as e:  # noqa: BLE001
            r["st"] = "err" if r.get("tries", 0) >= 2 else "new"
            r["tries"] = r.get("tries", 0) + 1
            log.info("tenq market %s: %s", r["sym"], e if str(e) else type(e).__name__)
    lo = (today - timedelta(days=MKT_BACK_DAYS + 5)).isoformat()
    mk.update({"days": {k: v for k, v in days.items() if k >= lo}, "f": fl, "nt": nt, "ts": now})
    return mk


def market_public(d: Optional[Dict] = None) -> Dict:
    """Every listed company's latest periodic filing the program has read, with its flags (site: tenq_market.json)."""
    d = load() if d is None else d
    mk = d.get("mkt") or {}
    fl = mk.get("f") or {}
    read = [r for r in fl.values() if r.get("st") == "done"]
    flagged = [r for r in read if r.get("score", 0) >= 4]
    flagged.sort(key=lambda r: (r.get("score", 0), r.get("float") or 0), reverse=True)
    cnt: Dict[str, int] = {}
    for r in read:
        for f in r.get("flags") or []:
            cnt[f] = cnt.get(f, 0) + 1
    return {"updated": datetime.fromtimestamp(float(mk.get("ts") or 0), timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if mk.get("ts") else None,
            "listed": len(fl), "read": len(read), "waiting": sum(1 for r in fl.values() if r.get("st") == "new"),
            "days": len(mk.get("days") or {}), "count": {FLAG_ZH.get(k, (k, 0))[0]: v for k, v in sorted(cnt.items(), key=lambda x: -x[1])},
            "flagged": [{k: r.get(k) for k in ("sym", "name", "form", "date", "url", "score", "why", "float", "snip")} for r in flagged[:300]],
            "note": "追蹤池以外、有股票代號的美國申報公司（含 OTC）最新一份 10-Q／10-K，由程式讀全文標警訊；公眾持股市值 ≥ 20 億美元且有重大警訊的，才排進 AI 深讀。"}


# ------------------------------------------------------------------ public queue (site output)
def _tpe(now: float) -> datetime:
    return datetime.fromtimestamp(now, TPE)


def week_due(fd: Dict, now: float) -> bool:
    """Monday (Taipei) and no weekly summary in the last 6 days, with reads in the last 7 days to summarise."""
    t = _tpe(now)
    if t.weekday() != 0:
        return False
    wk = str(((fd.get("week") or {}).get("date")) or "")
    if wk and wk >= (t.date() - timedelta(days=6)).isoformat():
        return False
    lo = (t.date() - timedelta(days=7)).isoformat()
    return any(str(x.get("analyzed") or "") >= lo for x in fd.get("items") or [] if isinstance(x, dict))


AIPROJ_FILE = Path(__file__).resolve().parents[2] / "research_feed" / "ai_projects.json"
AIPROJ_EVERY_D = 7


def aiproj_due(now: float, path: Optional[Path] = None) -> Optional[int]:
    """12-16: the AI 資料中心專案清單 was hand-curated with Gemini's help and stopped on 11-28 when Gemini stopped.  The same
    daily routine now refreshes it once a week: returns the list's age in days when it is due (≥ 7 days or missing), else None."""
    try:
        from tools.site_routines import parse_updated
        raw = json.loads(Path(path or AIPROJ_FILE).read_text(encoding="utf-8")).get("updated")
        ts = parse_updated(raw)
    except Exception:  # noqa: BLE001
        ts = None
    if ts is None:
        return 999
    age = int((now - ts) // 86400)
    return age if age >= AIPROJ_EVERY_D else None


HIST_FILE = Path(__file__).resolve().parents[2] / "research_feed" / "history.json"
HIST_EVERY_D = 30


def histlike_due(now: float, path: Optional[Path] = None) -> Optional[int]:
    """12-21 (SK 選 3): the 長歷史 card's 「今天像／不像的地方」 still said 11-07's market (費半 -38% to 11-05).  The same daily
    routine rewrites only those two lines once a month: the age in days of the last rewrite (today_updated, else updated) when
    it is ≥ 30 days, else None.  No file = nothing to refresh (the history itself is researched by hand)."""
    try:
        from tools.site_routines import parse_updated
        d = json.loads(Path(path or HIST_FILE).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if not d.get("patterns"):
        return None
    ts = parse_updated(d.get("today_updated") or d.get("updated"))
    if ts is None:
        return 999
    age = int((now - ts) // 86400)
    return age if age >= HIST_EVERY_D else None


def queue(d: Optional[Dict] = None, fd: Optional[Dict] = None, now: Optional[float] = None) -> Dict:
    d = load() if d is None else d
    fd = feed() if fd is None else fd
    now = time.time() if now is None else now
    names, done = pool(), done_accs(fd)
    watch = {str(s).upper() for s in SETTINGS.get("sec_watch") or []}
    fcache = None
    try:
        from . import fundamentals as FUND
        fcache = FUND.load()
    except Exception:  # noqa: BLE001
        fcache = {}
    pend = []
    for acc, x in (d.get("dos") or {}).items():
        if acc in done or "sections" not in x:
            continue
        fl, met = fund_of(x["sym"], fcache)
        src = x.get("src") or "pool"
        sc, why = score(x, fl, x["sym"] in watch)
        pend.append({"acc": acc, "sym": x["sym"], "zh": names.get(x["sym"], x.get("name") or x["sym"]), "cik": x.get("cik"), "form": x.get("form"), "src": src,
                     "form_zh": FORMS.get(x.get("form", ""), ""), "filed": x.get("date"), "period": x.get("period"), "url": x.get("url"),
                     "index": x.get("index"), "score": sc, "urgent": sc >= URGENT, "why": why, "quant": met,
                     "dossier": f"{SITE}/tenq/{acc}.json", "chars": x.get("chars")})
    # 追蹤池 urgent first, then market filings with a serious flag (big companies only), then the rest of the 追蹤池
    tier = lambda r: 0 if r["src"] == "pool" and r["urgent"] else 1 if r["src"] == "market" else 2  # noqa: E731
    pend.sort(key=lambda r: (r["score"], str(r["filed"] or "")), reverse=True)
    pend.sort(key=tier)
    scan = d.get("scan") or {}
    waiting = [s for s, v in scan.items() if v.get("latest") and v["latest"]["acc"] not in (d.get("dos") or {}) and v["latest"]["acc"] not in done]
    wk = week_due(fd, now)
    try:                                                 # 全市場申報雷達的重大件（嚴重 8-K、新 13D、委託書爭奪、追蹤池委託書）
        from . import filings_radar as FR
        radar = FR.candidates(d=d, done=done, now=now)
    except Exception as e:  # noqa: BLE001
        log.info("tenq queue: radar candidates: %s", e)
        radar = []
    ai_age = aiproj_due(now)
    hl_age = histlike_due(now)
    why = "；".join(x for x in (("有 %d 份 10-Q／10-K 還沒讀" % len(pend)) if pend else "",
                                 ("有 %d 份重大申報還沒讀" % len(radar)) if radar else "",
                                 ("AI 資料中心專案清單 %d 天沒更新" % ai_age) if ai_age is not None else "",
                                 ("長歷史的「今天像／不像」%d 天沒更新" % hl_age) if hl_age is not None else "") if x) or \
        ("週一彙整" if wk else "沒有新的 10-Q／10-K 或重大申報，也不是彙整日")
    return {"updated": datetime.fromtimestamp(float(d.get("ts") or now), timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "run": bool(pend) or bool(radar) or wk or ai_age is not None or hl_age is not None, "why": why, "week_due": wk,
            "aiproj_due": ai_age is not None, "aiproj_age_d": ai_age, "histlike_due": hl_age is not None, "histlike_age_d": hl_age, "per_run": PER_RUN, "urgent_at": URGENT,
            "radar": radar, "n_radar": len(radar), "per_run_radar": PER_RUN_RADAR,
            "pending": pend, "n_pending": len(pend), "n_done": len(done), "pool": len(names),
            "scanned": sum(1 for v in scan.values() if v.get("cik")), "no_filing": sorted(s for s, v in scan.items() if v.get("cik") and not v.get("latest")),
            "downloading": sorted(waiting), "market": {k: v for k, v in market_public(d).items() if k in ("listed", "read", "waiting", "count")},
            "note": "程式每天掃描追蹤池與全部美股最新一份 10-Q／10-K／20-F，先抽重點與警訊；這份清單是給雲端 AI 排程讀的待讀順序（追蹤池的重大警訊、全市場的重大警訊、追蹤池其他）。"}


def dossier(acc: str, d: Optional[Dict] = None) -> Optional[Dict]:
    d = load() if d is None else d
    x = (d.get("dos") or {}).get(acc)
    if not x or "sections" not in x:
        return None
    hz = {k: zh for k, zh, _p in HITS}
    return {"acc": acc, "sym": x["sym"], "zh": pool().get(x["sym"], x.get("name") or x["sym"]), "src": x.get("src") or "pool", "form": x.get("form"), "filed": x.get("date"),
            "period": x.get("period"), "url": x.get("url"), "index": x.get("index"),
            "flags": [FLAG_ZH.get(f, (f, 0))[0] for f in x.get("flags") or []], "auditor": x.get("auditor") or "",
            "prev_auditor": x.get("prev_auditor") or "", "rf_changed": x.get("rf_changed"), "found": x.get("found"),
            "sections": x.get("sections"), "hits": {hz.get(k, k): v for k, v in (x.get("hits") or {}).items()},
            "note": "公司申報原文的節錄（網站只去掉 HTML、切段落）；完整原文看 url。節錄可能漏掉表格與附註，結論前要回原文確認。"}


def write_out(out: Path, d: Optional[Dict] = None) -> Dict:
    """tenq_queue.json + tenq/<acc>.json for every pending filing (site root)."""
    d = load() if d is None else d
    q = queue(d)
    (out / "tenq_queue.json").write_text(json.dumps(q, ensure_ascii=False), encoding="utf-8")
    (out / "tenq_market.json").write_text(json.dumps(market_public(d), ensure_ascii=False), encoding="utf-8")
    sub = out / "tenq"
    sub.mkdir(parents=True, exist_ok=True)
    for r in q["pending"]:
        ds = dossier(r["acc"], d)
        if ds:
            (sub / f"{r['acc']}.json").write_text(json.dumps(ds, ensure_ascii=False), encoding="utf-8")
    return q
