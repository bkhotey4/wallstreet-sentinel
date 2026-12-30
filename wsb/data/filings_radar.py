"""全市場申報雷達：全部美股的 8-K、內部人買賣（Form 4）、大股東（13D／13G）、增資（S-1／S-3／424B）、外國公司公告（6-K）、
委託書（DEF 14A、委託書爭奪）、延遲申報（NT）（2026-12-10）。

使用者 12-10：10-Q 深度體檢做好後，列出其他申報類型，使用者：「把上述都列進去吧~」「加入排成任務吧」。原本這些只看追蹤池或持股
（sec_officers：追蹤公司的 8-K 重大項目、13D、NT；edgar_holdings：追蹤池內部人；IPO 雷達：S-1／424B），DEF 14A 完全沒有。

來源：SEC「最新申報」清單（browse-edgar getcurrent，每類各一條，申報後幾分鐘就有、往回約 2～3 個營業日），每次建置往回翻到上次
看過的地方（翻不完就保留舊記號，下次再補）。只留有股票代號的公司（SEC company_tickers，含 OTC）。程式全部免費：
  8-K：清單本身就列出項目編號，不用下載；破產（1.03）、債務加速（2.04）、財報不可信賴（4.02）、換會計師（4.01）、下市通知（3.01）、
       資安事件（1.05）、減損（2.06）、控制權變動（5.01）、重整裁員（2.05）、私募增資（3.02）、高層異動（5.02）分級。
  Form 4：每份下載完整申報（一個 .txt，約 5 KB）讀 XML，只記公開市場買進（P）與賣出（S）；30 天內單人買 ≥ 100 萬美元、
       3 位以上內部人都買、執行長／財務長／董事長賣 ≥ 500 萬美元，標出來（註明是否事先排定的 10b5-1 計畫）。
  13D：新的 13D（持股 5% 以上且可能介入經營）讀封面 XML 的持股比例與目的（Item 4）；13D/A 記比例變化；13G 只計數。
  S-1／S-3／424B（不含 424B2 結構型商品）、6-K、DEF 14A／DEFM14A／DEFC14A／PREC14A／DFAN14A、NT：列出來。
排進 AI 深讀（和 10-Q 深度體檢同一個雲端排程，tenq_queue.json 的 radar 清單）：嚴重 8-K（4.02、1.03、2.04、4.01、1.05、3.01、
5.01）與新的 13D、委託書爭奪，且是追蹤池或公眾持股市值 ≥ 20 億美元；追蹤池公司的年度委託書（DEF 14A）。
13F（機構季報）每季八千多家、每份數 MB，全市場讀太重，維持大師名單（edgar_holdings Gurus）。
快取 data_cache/earn_radar.json（earn_* 在網站 workflow 快取裡）；網站 filings_radar.json＋「全市場申報雷達」卡。"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from ..config import DATA_DIR
from ..health import HEALTH
from . import http
from .tenq import SEC_HDR, by_cik, page_current

log = logging.getLogger(__name__)
FILE = DATA_DIR / "earn_radar.json"
KEEP_DAYS = 30
SEEN_DAYS = 5
# feed type (a prefix: "4" also returns 424B* and 40-F, "DEF" every DEF form) → pages per build at most
# small feeds first, the two busy ones last (a first fill of "4" alone can take the whole time slice)
FEEDS = {"DEF": 3, "PREC14A": 1, "DFAN14A": 2, "NT": 2, "S-1": 2, "S-3": 2, "6-K": 5, "SCHEDULE 13": 6, "8-K": 8, "4": 25}
FIRST_PAGES = 4               # first run of a feed: this many pages are the starting window
ITEM_ZH = {"1.03": "破產或接管", "2.04": "債務被要求提前清償", "4.02": "過去財報不可再信賴（須重編）", "4.01": "更換會計師",
           "3.01": "收到下市或不符上市規定通知", "1.05": "重大資安事件", "2.06": "重大資產減損", "5.01": "公司控制權變動",
           "2.05": "裁員或關廠重整", "3.02": "私募發行新股（稀釋）", "5.02": "董事或高層異動", "2.01": "完成重大收購或出售",
           "1.01": "簽訂重大合約", "5.03": "修改公司章程", "2.03": "新增重大債務"}
ITEM_SEV = {"1.03": 5, "4.02": 5, "2.04": 4, "1.05": 4, "4.01": 3, "3.01": 3, "5.01": 3, "2.06": 3, "2.05": 2, "3.02": 2, "5.02": 1,
            "2.01": 1, "1.01": 0, "5.03": 0, "2.03": 0}
AI_ITEMS = {"4.02", "1.03", "2.04", "4.01", "1.05", "3.01", "5.01"}
OFFER = {"S-1": "首次或再次公開發行（S-1）", "S-1/A": "公開發行修正（S-1/A）", "S-3": "儲架發行登記（S-3，之後可隨時增資）",
         "S-3/A": "儲架發行修正（S-3/A）", "S-3ASR": "大公司自動生效儲架（S-3ASR）", "424B1": "發行說明書定稿（424B1）",
         "424B3": "發行或轉售說明書（424B3）", "424B4": "發行定價（424B4）", "424B5": "從儲架實際增資（424B5）", "424B7": "股東轉售說明書（424B7）"}
PROXY = {"DEF 14A": "年度委託書", "DEFM14A": "併購案委託書", "DEFC14A": "委託書爭奪（公司版）", "PREC14A": "委託書爭奪（初稿）",
         "DFAN14A": "非公司方的委託書徵求（常是激進股東）", "DEF 14C": "資訊聲明（已取得多數同意）"}
FIGHT = {"DEFC14A", "PREC14A", "DFAN14A"}
LATE = {"NT 10-Q": "季報延遲申報", "NT 10-K": "年報延遲申報", "NT 20-F": "外國公司年報延遲申報"}
BIG_BUY = 1_000_000
BIG_SELL = 5_000_000
TOP_SEAT = re.compile(r"chief executive|\bceo\b|chief financial|\bcfo\b|chair", re.I)
AI_FLOAT = 2e9
F4_PER_BUILD = 160
X13_PER_BUILD = 12


def _read() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    return _read()


def _day(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone(timedelta(hours=-5))).date().isoformat()


def form4_xml(txt: str) -> str:
    m = re.search(r"<XML>\s*(.*?)\s*</XML>", txt or "", re.S)
    return m.group(1) if m else ""


def x13(xml: str) -> Dict:
    """Schedule 13D/G cover XML (since 2024-12): highest percent of class and the stated purpose (Item 4), clipped."""
    pcts = []
    for v in re.findall(r"<percentOfClass>\s*([\d.]+)\s*</percentOfClass>", xml or ""):
        try:
            pcts.append(float(v))
        except ValueError:
            pass
    pm = re.search(r"<transactionPurpose>(.*?)</transactionPurpose>", xml or "", re.S)
    purpose = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", pm.group(1))).strip() if pm else ""
    from html import unescape
    return {"pct": max(pcts) if pcts else None, "purpose": unescape(purpose)[:600]}


def group13(rows: List[Dict]) -> Dict[str, Dict]:
    """Schedule 13D/G rows → one per filing: the company held (Subject) and the holder (Filed by)."""
    by: Dict[str, Dict] = {}
    for r in rows:
        if not r["form"].startswith("SCHEDULE 13"):
            continue
        d = by.setdefault(r["acc"], {"acc": r["acc"], "form": r["form"].replace("SCHEDULE ", ""), "ts": r["ts"], "date": r["date"], "cik": 0,
                                     "filer": "", "url": r["url"]})
        if r["role"] == "Subject":
            d["cik"], d["url"] = r["cik"], r["url"]
        elif not d["filer"]:
            d["filer"] = r["name"]
    return {a: d for a, d in by.items() if d["cik"]}


def ingest(st: Dict, rows: List[Dict], ck: Dict[int, Tuple[str, str]]) -> None:
    """Feed rows → the radar's lists (8-K, 13D/G, offerings, 6-K, proxies, NT) and the Form 4 to-do list."""
    ev, hold, off, fk, prx, late, todo = (st.setdefault(k, {}) for k in ("ev", "hold", "off", "fk", "prx", "late", "f4todo"))
    seen4 = st.setdefault("seen4", {})
    cnt = st.setdefault("cnt", {})

    def base(r: Dict) -> Dict:
        sym, title = ck[r["cik"]]
        return {"acc": r["acc"], "cik": r["cik"], "sym": sym, "name": title, "form": r["form"], "ts": r["ts"], "date": r["date"], "url": r["url"]}

    def count(fam: str, r: Dict) -> None:
        k = f"{r['date']}|{fam}"
        c = cnt.setdefault(k, [])
        if r["acc"] not in c:
            c.append(r["acc"])

    for a, d in group13(rows).items():
        if d["cik"] in ck and a not in hold:
            count("13D" if d["form"].startswith("13D") else "13G", d)
            hold[a] = {**base({**d, "form": d["form"]}), "filer": d["filer"]}
    for r in rows:
        f, c = r["form"], r["cik"]
        if c not in ck or f.startswith("SCHEDULE 13"):
            continue
        if f in ("4", "4/A"):
            if r["role"] == "Issuer" and r["acc"] not in seen4 and r["acc"] not in todo:
                todo[r["acc"]] = {"cik": c, "ts": r["ts"], "url": r["url"]}
                count("4", r)
            continue
        if f in ("8-K", "8-K/A"):
            count("8-K", r)
            sev = max([ITEM_SEV.get(i, 0) for i in r["items"]] or [0])
            if sev >= 1 and r["acc"] not in ev:
                ev[r["acc"]] = {**base(r), "items": [i for i in r["items"] if i in ITEM_ZH], "sev": sev}
        elif f in OFFER:
            count("增資", r)
            off.setdefault(r["acc"], base(r))
        elif f in ("6-K", "6-K/A"):
            count("6-K", r)
            fk.setdefault(r["acc"], base(r))
        elif f in PROXY:
            count("委託書", r)
            prx.setdefault(r["acc"], base(r))
        elif f in LATE:
            count("NT", r)
            late.setdefault(r["acc"], base(r))


def insider_row(acc: str, cik: int, ts: int, url: str, f4: Dict, ck: Dict[int, Tuple[str, str]]) -> Optional[Dict]:
    buy = sum(t["usd"] for t in f4.get("tx") or [] if t["code"] == "P")
    sell = sum(t["usd"] for t in f4.get("tx") or [] if t["code"] == "S")
    if not (buy or sell):
        return None
    sym, title = ck.get(cik, (f4.get("sym") or "", ""))
    days = sorted({t["date"] for t in f4["tx"] if t.get("date")})
    return {"acc": acc, "cik": cik, "sym": sym, "name": title, "owner": f4.get("owner") or "", "title": f4.get("title") or "",
            "plan": bool(f4.get("plan")), "buy": round(buy), "sell": round(sell), "ts": ts, "date": days[-1] if days else _day(ts), "url": url}


def insider_flags(ins: Dict[str, Dict], now: float) -> List[Dict]:
    """Per company, last 30 days: big buys, several insiders buying, big sales by the CEO / CFO / chair."""
    lo = _day(int(now - KEEP_DAYS * 86400))
    by: Dict[int, List[Dict]] = {}
    for r in ins.values():
        if r["date"] >= lo:
            by.setdefault(r["cik"], []).append(r)
    out = []
    for c, rs in by.items():
        buyers: Dict[str, float] = {}
        sellers: Dict[str, Tuple[float, str, bool]] = {}
        for r in rs:
            if r["buy"]:
                buyers[r["owner"]] = buyers.get(r["owner"], 0) + r["buy"]
            if r["sell"] and TOP_SEAT.search(r["title"] or ""):
                v = sellers.get(r["owner"], (0, r["title"], True))
                sellers[r["owner"]] = (v[0] + r["sell"], r["title"], v[2] and r["plan"])
        why, sev = [], 0
        big = {o: v for o, v in buyers.items() if v >= BIG_BUY}
        if big:
            why.append("內部人大額買進：" + "、".join(f"{o} {v / 1e6:,.1f} 百萬美元" for o, v in sorted(big.items(), key=lambda x: -x[1])[:3]))
            sev = max(sev, 3)
        if len(buyers) >= 3:
            why.append(f"{len(buyers)} 位內部人都在公開市場買進")
            sev = max(sev, 3)
        bs = {o: v for o, v in sellers.items() if v[0] >= BIG_SELL}
        if bs:
            why.append("高層大額賣出：" + "、".join(f"{o}（{v[1]}）{v[0] / 1e6:,.1f} 百萬美元{'，事先排定計畫' if v[2] else ''}"
                                             for o, v in sorted(bs.items(), key=lambda x: -x[1][0])[:3]))
            sev = max(sev, 2)
        if why:
            rs.sort(key=lambda r: r["date"], reverse=True)
            out.append({"cik": c, "sym": rs[0]["sym"], "name": rs[0]["name"], "why": why, "sev": sev, "buy": sum(buyers.values()),
                        "sell": sum(r["sell"] for r in rs), "last": rs[0]["date"], "url": rs[0]["url"]})
    out.sort(key=lambda x: (x["sev"], x["buy"], x["sell"]), reverse=True)
    return out


# 12-30: the latest-filings feed never prints item 1.05 (material cybersecurity incident), so AGCO 12-07, International Bancshares
# 12-08 and Alphabet 12-29 were not in the radar.  SEC full-text search carries the item list of each filing.
CYBER_Q, CYBER_DAYS = '"Material Cybersecurity Incidents"', 10


def cyber_rows(js: Dict) -> List[Dict]:
    """Pure: full-text search hits → 8-Ks that really carry item 1.05: {acc, cik, form, date, ts, url}."""
    out = {}
    for h in ((js or {}).get("hits") or {}).get("hits") or []:
        src, acc = h.get("_source") or {}, str(h.get("_id") or "").partition(":")[0]
        if "1.05" not in (src.get("items") or []) or not acc or not src.get("ciks") or not src.get("file_date"):
            continue
        cik = int(src["ciks"][0])
        ts = int(datetime.fromisoformat(src["file_date"] + "T21:00:00+00:00").timestamp())     # the search gives the day only
        out[acc] = {"acc": acc, "cik": cik, "form": src.get("form") or "8-K", "date": src["file_date"], "ts": ts,
                    "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{acc}-index.htm"}
    return list(out.values())


def add_cyber(st: Dict, rows: List[Dict], ck: Dict[int, Tuple[str, str]]) -> int:
    ev, n = st.setdefault("ev", {}), 0
    for r in rows:
        if r["cik"] not in ck or "1.05" in ((ev.get(r["acc"]) or {}).get("items") or []):
            continue
        old = ev.get(r["acc"])
        if old:
            old["items"], old["sev"] = ["1.05"] + list(old.get("items") or []), max(ITEM_SEV["1.05"], old.get("sev") or 0)
        else:
            sym, title = ck[r["cik"]]
            ev[r["acc"]] = {**{k: r[k] for k in ("acc", "cik", "form", "ts", "date", "url")}, "sym": sym, "name": title,
                            "items": ["1.05"], "sev": ITEM_SEV["1.05"]}
        n += 1
    return n


async def _f4(acc: str, v: Dict) -> Dict:
    url = f"https://www.sec.gov/Archives/edgar/data/{int(v['cik'])}/{acc.replace('-', '')}/{acc}.txt"
    from .edgar_holdings import parse_form4
    return parse_form4(form4_xml(await http.get(url, kind="text", headers=SEC_HDR, timeout=20, retries=0)))


async def refresh(budget_s: float = 60, now: Optional[float] = None) -> Dict:
    now = time.time() if now is None else now
    t0 = time.time()
    st = _read()
    from .edgar_holdings import ticker_map
    try:
        ck = by_cik(await ticker_map())
    except Exception as e:  # noqa: BLE001
        log.warning("radar: SEC ticker map: %s", e)
        return st
    last = dict(st.get("last") or {})
    bad = []
    # 1) latest-filings feeds, each back to where the last build stopped
    rows: List[Dict] = []
    for t, pages in FEEDS.items():
        if time.time() - t0 > budget_s * 0.55:
            bad.append(f"feed {t}: out of time")
            continue
        got, newest, ok = await page_current(t, int(last.get(t) or 0), pages if last.get(t) else min(pages, FIRST_PAGES), t0 + budget_s * 0.55)
        rows += got
        if ok or not last.get(t):
            last[t] = newest
        elif not got:
            bad.append(f"feed {t}")
    ingest(st, rows, ck)
    try:
        lo, hi = (datetime.fromtimestamp(now - d * 86400, timezone.utc).strftime("%Y-%m-%d") for d in (CYBER_DAYS, 0))
        add_cyber(st, cyber_rows(await http.get("https://efts.sec.gov/LATEST/search-index", kind="json", headers=SEC_HDR, timeout=12, retries=0,
                                                params={"q": CYBER_Q, "forms": "8-K", "dateRange": "custom", "startdt": lo, "enddt": hi})), ck)
    except Exception as e:  # noqa: BLE001
        bad.append(f"cyber search: {e if str(e) else type(e).__name__}")
    # 2) Schedule 13D cover pages: percent held and purpose (new 13Ds first)
    hold = st.get("hold") or {}
    need = [a for a, d in hold.items() if d["form"].startswith("13D") and "pct" not in d]
    need.sort(key=lambda a: (hold[a]["form"] == "13D", hold[a]["ts"]), reverse=True)
    for a in need[:X13_PER_BUILD]:
        if time.time() - t0 > budget_s * 0.6:
            break
        try:
            base = hold[a]["url"].rsplit("/", 1)[0]
            hold[a].update(x13(await http.get(base + "/primary_doc.xml", kind="text", headers=SEC_HDR, timeout=10, retries=0)))
        except Exception as e:  # noqa: BLE001
            hold[a]["pct"] = None                          # older paper-style filing, or not there: do not try again
            log.info("radar 13D %s: %s", a, e if str(e) else type(e).__name__)
        await asyncio.sleep(0.12)
    # 3) Form 4: newest first, three at a time (SEC asks for ≤ 10 requests a second)
    todo, seen4, ins = st.setdefault("f4todo", {}), st.setdefault("seen4", {}), st.setdefault("ins", {})
    order = sorted(todo, key=lambda a: -todo[a]["ts"])[:F4_PER_BUILD]
    n4 = 0
    for i in range(0, len(order), 3):
        if time.time() - t0 > budget_s * 0.95:
            break
        part = order[i:i + 3]
        res = await asyncio.gather(*(_f4(a, todo[a]) for a in part), return_exceptions=True)
        for a, r in zip(part, res):
            v = todo[a]
            if isinstance(r, Exception):
                v["tries"] = v.get("tries", 0) + 1
                if v["tries"] >= 3:
                    todo.pop(a)
                    seen4[a] = v["ts"]
                continue
            n4 += 1
            todo.pop(a)
            seen4[a] = v["ts"]
            row = insider_row(a, v["cik"], v["ts"], v["url"], r, ck)
            if row:
                ins[a] = row
        await asyncio.sleep(0.35)
    # 4) prune
    lo = now - KEEP_DAYS * 86400
    for k in ("ev", "hold", "off", "fk", "prx", "late", "ins"):
        st[k] = {a: r for a, r in (st.get(k) or {}).items() if r["ts"] >= lo}
    st["seen4"] = {a: t for a, t in seen4.items() if t >= now - SEEN_DAYS * 86400}
    st["f4todo"] = {a: v for a, v in todo.items() if v["ts"] >= now - SEEN_DAYS * 86400}
    lo_d = _day(int(lo))
    st["cnt"] = {k: v for k, v in (st.get("cnt") or {}).items() if k.split("|")[0] >= lo_d}
    st.update({"last": last, "ts": now, "n4": n4})
    if bad:
        log.info("radar: %s", "; ".join(bad[:5]))
    HEALTH.ok("radar", len(rows) + n4, every=86400) if rows or n4 or not bad else HEALTH.fail("radar", "; ".join(bad[:3]), every=86400)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE)
    return st


# ------------------------------------------------------------------ AI candidates (read by the 10-Q routine) and site output
def _float(d: Optional[Dict] = None) -> Dict[str, float]:
    from . import tenq as TQ
    d = TQ.load() if d is None else d
    return (d.get("mkt") or {}).get("float") or {}


def pool_ciks(d: Optional[Dict] = None) -> Dict[int, str]:
    from . import tenq as TQ
    d = TQ.load() if d is None else d
    return {int(v["cik"]): s for s, v in (d.get("scan") or {}).items() if v.get("cik")}


def candidates(st: Optional[Dict] = None, d: Optional[Dict] = None, done: Optional[set] = None, now: Optional[float] = None) -> List[Dict]:
    """Filings worth an AI read: serious 8-Ks, new 13Ds and proxy fights at 追蹤池 or big (float ≥ $2B) companies; 追蹤池 proxies."""
    st = load() if st is None else st
    now = time.time() if now is None else now
    done = done or set()
    flo, pc = _float(d), pool_ciks(d)
    out = []

    def add(r: Dict, kind: str, why: str, score: int, days: int) -> None:
        if r["acc"] in done or r["ts"] < now - days * 86400:
            return
        big = (flo.get(str(r["cik"])) or 0) >= AI_FLOAT
        if not (big or r["cik"] in pc):
            return
        out.append({"acc": r["acc"], "kind": kind, "sym": r["sym"], "name": r["name"], "cik": r["cik"], "form": r["form"], "filed": r["date"],
                    "url": r["url"], "why": why, "score": score + (1 if r["cik"] in pc else 0), "pool": r["cik"] in pc,
                    "float": flo.get(str(r["cik"]))})

    for r in (st.get("ev") or {}).values():
        hit = [i for i in r.get("items") or [] if i in AI_ITEMS]
        if hit:
            add(r, "8-K", "、".join(ITEM_ZH[i] for i in hit), max(ITEM_SEV[i] for i in hit) + 2, 10)
    for r in (st.get("hold") or {}).values():
        if r["form"] == "13D":
            add(r, "13D", f"新的 13D：{r.get('filer') or '有股東'}" + (f" 持有 {r['pct']:g}%" if r.get("pct") else ""), 5, 10)
    for r in (st.get("prx") or {}).values():
        if r["form"] in FIGHT:
            add(r, "委託書爭奪", PROXY[r["form"]], 5, 14)
        elif r["form"] in ("DEF 14A", "DEFM14A") and r["cik"] in pc:
            add(r, "委託書", PROXY[r["form"]], 2, 30)
    out.sort(key=lambda x: (x["score"], x["filed"]), reverse=True)
    return out


def public(st: Optional[Dict] = None, d: Optional[Dict] = None, done: Optional[set] = None, now: Optional[float] = None) -> Dict:
    st = load() if st is None else st
    now = time.time() if now is None else now
    flo, pc = _float(d), pool_ciks(d)
    lo7 = _day(int(now - 7 * 86400))

    def size(r: Dict) -> float:
        return flo.get(str(r["cik"])) or 0

    def strip(r: Dict, *extra: str) -> Dict:
        return {k: r.get(k) for k in ("sym", "name", "form", "date", "url", *extra)} | {"float": flo.get(str(r["cik"])), "pool": r["cik"] in pc}

    ev = sorted((st.get("ev") or {}).values(), key=lambda r: (r["sev"], r["date"], size(r)), reverse=True)
    ev = [r for r in ev if r["sev"] >= 2 or (r["sev"] >= 1 and (size(r) >= 1e10 or r["cik"] in pc))]
    hold = sorted((st.get("hold") or {}).values(), key=lambda r: (r["date"], size(r)), reverse=True)
    g13: Dict[str, Dict] = {}
    for r in hold:
        if r["form"].startswith("13G") and r["date"] >= lo7:
            x = g13.setdefault(r["sym"], {"sym": r["sym"], "name": r["name"], "n": 0, "who": []})
            x["n"] += 1
            if r.get("filer") and r["filer"] not in x["who"]:
                x["who"].append(r["filer"])
    cnt7: Dict[str, int] = {}
    for k, v in (st.get("cnt") or {}).items():
        dd, fam = k.split("|", 1)
        if dd >= lo7:
            cnt7[fam] = cnt7.get(fam, 0) + len(v)
    return {"updated": datetime.fromtimestamp(float(st.get("ts") or now), timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if st.get("ts") else None,
            "count7": cnt7, "f4_waiting": len(st.get("f4todo") or {}),
            "events": [strip(r, "items", "sev") | {"what": [ITEM_ZH[i] for i in r.get("items") or [] if i in ITEM_ZH]} for r in ev[:400]],
            "insiders": [x | {"float": flo.get(str(x["cik"])), "pool": x["cik"] in pc} for x in insider_flags(st.get("ins") or {}, now)[:200]],
            "activists": [strip(r, "filer", "pct", "purpose") for r in hold if r["form"] == "13D"][:150],
            "holder_updates": [strip(r, "filer", "pct") for r in hold if r["form"] == "13D/A"][:200],
            "passive": sorted(g13.values(), key=lambda x: -x["n"])[:100],
            "offerings": [strip(r) | {"what": OFFER.get(r["form"], r["form"])} for r in sorted((st.get("off") or {}).values(), key=lambda r: (r["date"], size(r)), reverse=True)][:300],
            "proxies": [strip(r) | {"what": PROXY.get(r["form"], r["form"])} for r in sorted((st.get("prx") or {}).values(), key=lambda r: (r["form"] in FIGHT, r["date"], size(r)), reverse=True)][:300],
            "foreign": [strip(r) for r in sorted((st.get("fk") or {}).values(), key=lambda r: (r["date"], size(r)), reverse=True) if r["date"] >= lo7][:300],
            "late": [strip(r) | {"what": LATE.get(r["form"], r["form"])} for r in sorted((st.get("late") or {}).values(), key=lambda r: (r["date"], size(r)), reverse=True)][:200],
            "ai": candidates(st, d, done, now),
            "note": "SEC 最新申報清單，有股票代號的美國申報公司（含 OTC 與外國公司）；保留 30 天。程式分級，AI 只讀重大的。"}


def write_out(out, st: Optional[Dict] = None, done: Optional[set] = None, now: Optional[float] = None) -> Dict:
    p = public(st, done=done, now=now)
    (out / "filings_radar.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    return p
