"""美國眾議員股票交易申報（Periodic Transaction Report, PTR）— 2026-12-13，來自 day-trader-skill 的 trader-pelosi。

眾議員本人、配偶或受扶養子女買賣股票，依 STOCK Act 要在知道交易後 30 天內、最晚交易後 45 天內申報，
眾議院書記處（Clerk of the House）公開：
  ・索引：https://disclosures-clerk.house.gov/public_disc/financial-pdfs/<年>FD.zip（裡面一份 XML，FilingType P＝PTR）
  ・每份 PTR：https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/<年>/<DocID>.pdf
PDF 用 pypdf 讀成文字（requirements.txt）；沒有裝 pypdf 就只能知道「誰申報了」，看不到買賣什麼，這時不送通知。
參議院的申報網站要先手動同意使用條款，這裡不做。

狀態存 data_cache/congress_ptr.json（不進版控）：看過哪些申報、讀出來的交易（保留 60 天，網站或晨報之後可以直接用）。
第一次執行把索引裡已經有的申報都記成「舊的」，只通知之後新出現的。

申報晚到是常態、金額只有區間；這是公開資料，不是內線，也不是買賣建議。
解析規則改寫自 github.com/Jakeschincariol/day-trader-skill（MIT License, Copyright (c) 2026 Jake Schincariol）。"""
from __future__ import annotations

import io
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

log = logging.getLogger(__name__)

INDEX_URL = "https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{y}FD.zip"
PTR_URL = "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{y}/{doc}.pdf"
UA = "WallStreetSentinel/1.0 (public disclosure reader)"
FRESH_DAYS = 7          # 只通知 7 天內申報的
KEEP_DAYS = 60          # 讀出來的交易保留多久
MAX_PDF = 12            # 每一輪最多下載幾份 PDF（其餘留到下一輪）
MAX_TRY = 3             # 一份 PDF 讀失敗幾次就放棄
BIG_LOW = 250_001       # 不在追蹤名單的股票：金額下限 ≥ 這個才通知
LATE_DAYS = 45
SITE_DAYS = 30          # 公開網站的國會交易表：讀最近 30 天的每一份
SITE_PDF = 25

TXN_ZH = {"P": "買進", "S": "賣出", "S (partial)": "部分賣出", "E": "交換"}
OWNER_ZH = {"SP": "配偶", "JT": "共同", "DC": "子女", "": "本人"}
KIND_ZH = {"ST": "股票", "OP": "選擇權"}


# ------------------------------------------------------------------ 索引
def iso(mdy: str) -> Optional[str]:
    """'8/21/2026' → '2026-08-21'（兩位數年份當 20xx）。"""
    m = re.match(r"^\s*(\d{1,2})/(\d{1,2})/(\d{2,4})\s*$", mdy or "")
    if not m:
        return None
    mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    y = y + 2000 if y < 100 else y
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def parse_index(data: bytes, year: int) -> List[Dict]:
    """PTRs (FilingType P) in a <YEAR>FD.zip (or its XML), newest first."""
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xs = [n for n in z.namelist() if n.lower().endswith(".xml")]
            if not xs:
                return []
            data = z.read(xs[0])
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return []
    out = []
    for m in root.iter("Member"):
        f = {c.tag: (c.text or "").strip() for c in m}
        if f.get("FilingType") != "P" or not f.get("DocID"):
            continue
        y = int(f.get("Year") or year)
        name = " ".join(x for x in (f.get("First"), f.get("Last"), f.get("Suffix")) if x)
        out.append({"doc": f["DocID"], "name": name, "last": f.get("Last", ""), "district": f.get("StateDst", ""),
                    "filed": iso(f.get("FilingDate", "")), "year": y, "url": PTR_URL.format(y=y, doc=f["DocID"])})
    out.sort(key=lambda r: (r["filed"] or "", r["doc"]), reverse=True)
    return out


# ------------------------------------------------------------------ 讀 PTR
TXN = re.compile(r"^\s*(?:(?P<owner>SP|JT|DC)\s+)?(?P<asset>.*?)\s+(?P<type>S \(partial\)|P|S|E)\s+"
                 r"(?P<date>\d{2}/\d{2}/\d{4})\s+(?P<notified>\d{2}/\d{2}/\d{4})\s+(?P<amount>\S.*?)\s*$")
DESC = re.compile(r"^\s*D(?:ESCRIPTION)?\s*:\s*(.*)$", re.I)
LABEL = re.compile(r"^\s*(F(?:ILING)?\s+S(?:TATUS)?|S(?:UBHOLDING)?\s+O(?:F)?|L(?:OCATION)?)\s*:", re.I)
PAGE_HEADER = re.compile(r"^\s*(ID\s+Owner\s+Asset|Type\s+Date\b|Type$|Date$|Gains >$|\$200\?$)", re.I)
END = re.compile(r"^\s*(\* For the complete|I CERTIFY|Digitally Signed|Filing ID #)", re.I)
TICK = re.compile(r"\(([A-Z][A-Z0-9.\-/]{0,9})\)")
CODE = re.compile(r"\[([A-Z]{2})\]")
MONEY = re.compile(r"\$([\d,]+)")
# 版面沒保留下來時的備案：整份壓成一行，找「(代號) [類別]」和它前面最近的一筆「類型 日期 日期 金額」
FLAT_TXN = re.compile(r"(?:\b(?P<owner>SP|JT|DC)\s+)?(?P<type>S \(partial\)|\bP|\bS|\bE)\s+(?P<date>\d{2}/\d{2}/\d{4})\s+"
                      r"(?P<notified>\d{2}/\d{2}/\d{4})\s+(?P<amount>\$[\d,]+(?:\s*-\s*\$[\d,]+)?|Over \$[\d,]+)")
FLAT_ASSET = re.compile(r"\(([A-Z][A-Z0-9.\-/]{0,9})\)\s*\[([A-Z]{2})\]")


def _money(text: str):
    n = [int(x.replace(",", "")) for x in MONEY.findall(text or "")]
    return (n[0] if n else None), (n[1] if len(n) > 1 else None)


def _row(owner: str, asset: str, typ: str, d: str, amount: str, desc: str = "", filed: Optional[str] = None) -> Dict:
    asset = " ".join(asset.split())
    t, c = TICK.findall(asset), CODE.findall(asset)
    name = CODE.sub("", asset)
    if t:
        name = name.replace(f"({t[-1]})", "")
    lo, hi = _money(amount)
    r = {"owner": owner, "asset": " ".join(name.split()).strip(" -"), "ticker": t[-1] if t else None, "kind": c[-1] if c else None,
         "type": typ, "date": iso(d), "amount": " ".join(amount.split()), "low": lo, "high": hi, "desc": " ".join(desc.split()) or None}
    if filed and r["date"]:
        r["days"] = (date.fromisoformat(filed) - date.fromisoformat(r["date"])).days
    return r


PLAIN_ROW = re.compile(r"(?P<asset>(?:(?!\[[A-Z]{2}\]).)*?)\[(?P<code>[A-Z]{2})\]\s+(?P<type>S \(partial\)|P|S|E)\s+"
                       r"(?P<date>\d{2}/\d{2}/\d{4})\s+(?P<notified>\d{2}/\d{2}/\d{4})\s+"
                       r"(?P<amount>\$[\d,]+(?:\s*-\s*\$[\d,]+)?|Over \$[\d,]+)")
PLAIN_DROP = re.compile(r"^\s*(F\s*S\s*:|S\s*O\s*:|L\s*:|C\s*:|\* For the complete|Filing ID #|I CERTIFY|Digitally Signed|Name:|Status:|"
                        r"State/District:|ID\s+Owner|Type\b|Date\b|Gains >|\$200\?|Amount\b|Cap\.|Transaction|Notification|P\s+T\s+R\b|"
                        r"Clerk of the House|F\s+I\s*$|T\s*$)", re.I)


def parse_plain(text: str, filed: Optional[str] = None) -> List[Dict]:
    """pypdf plain mode (12-13 PC run on real filings): each row is its asset name (wrapping freely, the ticker and the
    '[ST]' code sometimes on separate lines), then 'TYPE date date amount' (the amount's top sometimes on the next line),
    sometimes all on one line; then label lines (F S: / S O: / D:).  Label and header lines are dropped first, so a
    subholding name cannot leak into the next asset; a description (D:) and its wrapped lines are dropped too."""
    keep, in_desc = [], False
    for raw in (text or "").replace("\x00", "").splitlines():
        s = raw.strip()
        if not s:
            in_desc = False
            continue
        if re.match(r"^D\s*:", s):
            in_desc = True
            continue
        if PLAIN_DROP.match(s):
            in_desc = False
            continue
        if in_desc and not re.search(r"\[[A-Z]{2}\]", s) and not re.match(r"^(SP|JT|DC)\s", s):
            continue                                          # a wrapped description line
        in_desc = False
        keep.append(s)
    flat = " ".join(" ".join(keep).split())
    out = []
    for m in PLAIN_ROW.finditer(flat):
        asset = m.group("asset").strip()
        o = re.match(r"^(SP|JT|DC)\s+", asset)
        owner = o.group(1) if o else ""
        asset = asset[o.end():] if o else asset
        out.append(_row(owner, asset + f' [{m.group("code")}]', m.group("type"), m.group("date"), m.group("amount"), "", filed))
    return out


def parse_text(text: str, filed: Optional[str] = None, mode: str = "layout") -> List[Dict]:
    """Transactions in a PTR's text.  mode='plain' (pypdf's plain extraction): parse_plain.  mode='layout' (pdftotext -layout /
    pypdf layout mode, the same rules as day-trader-skill); if that finds nothing, a flattened scan for '(TICKER) [ST]'."""
    if mode == "plain":
        return parse_plain(text, filed)
    rows: List[Dict] = []
    cur: Optional[Dict] = None
    mode = None
    amount_open = False
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        s = line.strip()
        t = TXN.match(line)
        if t and iso(t.group("date")):
            if cur:
                rows.append(cur)
            cur = {"owner": t.group("owner") or "", "asset": t.group("asset"), "type": t.group("type"), "date": t.group("date"),
                   "amount": t.group("amount"), "desc": ""}
            amount_open = cur["amount"].endswith("-")
            mode = "asset"
            continue
        if cur is None or PAGE_HEADER.match(s):
            continue
        if not s:
            if mode == "description" or (mode == "asset" and "[" in cur["asset"]):
                mode = "labels"
            continue
        if END.match(s):
            mode = "labels"
            continue
        dm = DESC.match(line)
        if dm:
            cur["desc"], mode = dm.group(1).strip(), "description"
            continue
        if LABEL.match(line):
            mode = "labels"
            continue
        if mode == "asset":
            parts = re.split(r"\s{2,}", s)
            if amount_open and re.fullmatch(r"\$[\d,]+", parts[-1]):
                cur["amount"] += " " + parts.pop()
                amount_open = False
            if parts and parts[0]:
                cur["asset"] += " " + " ".join(parts)
        elif mode == "description":
            cur["desc"] += " " + s
    if cur:
        rows.append(cur)
    out = [_row(r["owner"], r["asset"], r["type"], r["date"], r["amount"], r["desc"], filed) for r in rows]
    if any(r["ticker"] for r in out):
        return out
    return parse_flat(text, filed)


def parse_flat(text: str, filed: Optional[str] = None) -> List[Dict]:
    """No layout: every space collapsed.  pdftotext-style text puts a row's transaction (type, dates, amount) BEFORE the
    '(TICKER) [ST]' that ends its asset name; pypdf's plain mode puts it right AFTER.  Each document is read the way that
    matches more of its rows (12-13 PC run: the 'before' reading alone shifted every row onto the next stock)."""
    flat = " ".join((text or "").split())
    assets = list(FLAT_ASSET.finditer(flat))
    if not assets:
        return []

    def after(i):
        end = assets[i + 1].start() if i + 1 < len(assets) else len(flat)
        m = FLAT_TXN.search(flat, assets[i].end(), end)
        return m if m and m.start() - assets[i].end() <= 12 else None

    def before(i):
        start = assets[i - 1].end() if i else 0
        tx = list(FLAT_TXN.finditer(flat, start, assets[i].start()))
        return tx[-1] if tx else None
    n_after = sum(after(i) is not None for i in range(len(assets)))
    n_before = sum(before(i) is not None for i in range(len(assets)))
    use_after = n_after > n_before
    out = []
    for i, m in enumerate(assets):
        x = after(i) if use_after else before(i)
        if not x:
            continue
        amt = x.group("amount")
        if not use_after:
            tail = re.match(r"\s*-?\s*(\$[\d,]+)", flat[m.end():m.end() + 40])     # the range's top wrapped past the asset name
            if "-" not in amt and not amt.startswith("Over") and tail:
                amt += " - " + tail.group(1)
        owner = x.group("owner") or ""
        if use_after and not owner:
            prev_end = assets[i - 1].end() if i else 0
            o = re.search(r"\b(SP|JT|DC)\s+[^()]*$", flat[max(prev_end, m.start() - 200):m.start()])
            owner = o.group(1) if o else ""
        out.append(_row(owner, m.group(0), x.group("type").strip(), x.group("date"), amt, "", filed))
    return out


def pdf_text(data: bytes) -> Optional[str]:
    r = pdf_read(data)
    return r[0] if r else None


def pdf_read(data: bytes) -> Optional[tuple]:
    """(text, 'layout' | 'plain')."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    try:
        rd = PdfReader(io.BytesIO(data))
        lay, plain = [], []
        for p in rd.pages:
            try:
                lay.append(p.extract_text(extraction_mode="layout") or "")
            except Exception:  # noqa: BLE001   (an old pypdf without layout mode, or a page it cannot lay out)
                lay.append("")
            try:
                plain.append(p.extract_text() or "")
            except Exception:  # noqa: BLE001
                plain.append("")
        # 12-13 PC run: layout mode often returns a blank first page (the one with the trades).  Use it only when every page
        # that has text in plain mode also has text in layout mode; otherwise read the plain text (parse_flat handles it).
        if all(len(a.strip()) >= 0.5 * len(b.strip()) for a, b in zip(lay, plain)):
            return "\n".join(lay), "layout"
        return "\n".join(plain), "plain"
    except Exception as e:  # noqa: BLE001
        log.info("PTR pdf: %s", e)
        return None


# ------------------------------------------------------------------ 狀態與更新
def _state_path():
    from wsb.config import DATA_DIR
    return DATA_DIR / "congress_ptr.json"


def load_state(path=None) -> Dict:
    p = path or _state_path()
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(st: Dict, path=None) -> None:
    p = path or _state_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def merge(st: Dict, index: List[Dict], today: date, site: bool = False) -> List[Dict]:
    """Add new index rows to the state; returns the filings whose PDF still has to be read.  The very first run marks
    everything already in the index as old (base), so the first alert is a genuinely new filing.  site=True (the public
    site's own state, 2026-12-13): nothing is base and every filing of the last SITE_DAYS days gets read, SITE_PDF per run."""
    f = st.setdefault("filings", {})
    first = not st.get("init") and not site
    cut = (today - timedelta(days=KEEP_DAYS)).isoformat()
    for r in index:
        if r["doc"] in f or (r["filed"] or "") < cut:
            continue
        f[r["doc"]] = {**r, "base": first, "rows": None, "tries": 0}
    for k in [k for k, v in f.items() if (v.get("filed") or "") < cut]:
        del f[k]
    st["init"] = True
    fresh = (today - timedelta(days=SITE_DAYS if site else FRESH_DAYS)).isoformat()
    return sorted((v for v in f.values() if not v["base"] and v["rows"] is None and v["tries"] < MAX_TRY
                   and (v.get("filed") or "") >= fresh), key=lambda v: v.get("filed") or "", reverse=True)[:SITE_PDF if site else MAX_PDF]


async def refresh(sess, now: Optional[float] = None, path=None, site: bool = False) -> Dict:
    """Read the index, download new PTRs, parse them.  Returns the state ({'filings': {doc: {..., 'rows': [...]}}})."""
    import aiohttp
    now = now or time.time()
    today = datetime.utcfromtimestamp(now).date()
    st = load_state(path)
    hdr = {"User-Agent": UA}
    years = [today.year] + ([today.year - 1] if today.month == 1 and today.day <= 20 else [])
    index: List[Dict] = []
    for y in years:
        try:
            async with sess.get(INDEX_URL.format(y=y), headers=hdr, timeout=aiohttp.ClientTimeout(total=40)) as r:
                if r.status < 300:
                    index += parse_index(await r.read(), y)
        except Exception as e:  # noqa: BLE001
            log.info("PTR index %s: %s", y, e)
    if not index:
        return st
    for v in merge(st, index, today, site):
        v["tries"] += 1
        try:
            async with sess.get(v["url"], headers=hdr, timeout=aiohttp.ClientTimeout(total=30)) as r:
                data = await r.read() if r.status < 300 else b""
        except Exception as e:  # noqa: BLE001
            log.info("PTR %s: %s", v["doc"], e)
            continue
        got = pdf_read(data) if data[:4] == b"%PDF" else None
        if got is None:
            continue
        v["rows"] = parse_text(got[0], v.get("filed"), got[1])
    st["ts"] = now
    save_state(st, path)
    return st


# ------------------------------------------------------------------ 通知
def todo(st: Dict, watch: Dict[str, str], done: Dict[str, float], today: date) -> List[Dict]:
    """New, parsed filings worth a message: a stock / option trade in the watch list ({SYM: 中文名}), or ≥ $250,001."""
    fresh = (today - timedelta(days=FRESH_DAYS)).isoformat()
    out = []
    for v in (st.get("filings") or {}).values():
        key = "cg:" + v["doc"]
        if v.get("base") or key in done or not v.get("rows") or (v.get("filed") or "") < fresh:
            continue
        hit = [r for r in v["rows"] if r.get("ticker") and r.get("kind") in (None, "ST", "OP")
               and (r["ticker"] in watch or (r.get("low") or 0) >= BIG_LOW)]
        if hit:
            out.append({**v, "key": key, "hit": hit})
    return sorted(out, key=lambda v: v.get("filed") or "")


def _line(r: Dict, watch: Dict[str, str]) -> str:
    zh = watch.get(r["ticker"]) or r.get("asset") or r["ticker"]
    what = KIND_ZH.get(r.get("kind") or "ST", "")
    amt = (f'${r["low"]:,}–${r["high"]:,}' if r.get("low") and r.get("high") else r.get("amount") or "")
    when = (r.get("date") or "")[5:].replace("-", "/")
    late = f'，交易後 {r["days"]} 天才申報' if isinstance(r.get("days"), int) and r["days"] > 0 else ""
    late += "（超過 45 天期限）" if isinstance(r.get("days"), int) and r["days"] > LATE_DAYS else ""
    own = OWNER_ZH.get(r.get("owner") or "", "")
    return f'  {when} {own}{TXN_ZH.get(r["type"], r["type"])} {zh}（{r["ticker"]}）{what} {amt}{late}'


def embed(items: List[Dict], watch: Dict[str, str]) -> Dict:
    parts = []
    for v in items:
        head = f'・{v["name"]}（{v.get("district") or "眾議院"}，{(v.get("filed") or "")[5:].replace("-", "/")} 申報，[原文]({v["url"]})）'
        rows = [_line(r, watch) for r in v["hit"][:6]]
        if len(v["hit"]) > 6:
            rows.append(f'  另外 {len(v["hit"]) - 6} 筆')
        parts.append("\n".join([head] + rows))
    syms = []
    for v in items:
        for r in v["hit"]:
            if r["ticker"] not in syms:
                syms.append(r["ticker"])
    who = "、".join(dict.fromkeys(v["name"] for v in items))
    title = f'🏛️ 國會議員交易申報｜{who}：{"、".join(syms[:5])}{"…" if len(syms) > 5 else ""}'
    return {"title": title[:256], "url": "https://disclosures-clerk.house.gov/FinancialDisclosure", "color": 0xD97706,
            "description": ("一句話看懂：眾議員申報了追蹤名單裡的股票交易（或金額 25 萬美元以上的交易）。\n" + "\n".join(parts) + "\n"
                            "申報最晚可以在交易後 45 天才公開，金額只有區間；這是公開資料，不是內線，也不是買賣建議。")[:4000],
            "footer": {"text": "美國眾議院書記處 PTR · WallStreet Sentinel"}}
