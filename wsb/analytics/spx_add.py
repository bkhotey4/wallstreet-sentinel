"""S&P 500 納入預測：下一批最可能被加進標普 500 的公司（2026-12-21，SK 選「19 項分批做」的第 6 項）。

S&P 委員會的公開條件（S&P U.S. Indices 方法論；市值門檻每季檢討，2025-07 公告為 227 億美元，放在 settings.spx_add.min_mcap_b）：
  市值 ≥ 門檻、美國公司（這裡用「有用美國會計準則申報 10-Q／10-K」來判斷，外國公司申報 20-F 不會有）、
  最近四季淨利合計 > 0 且最近一季淨利 > 0、流通股夠多、上市滿 12 個月、交易量夠（這三項免費資料抓不到，卡上註明）。
委員會有裁量權（產業平衡、有沒有成分股被併購空出位子），所以這是「條件都符合、市值排前面」的名單，不是保證。
排序：條件都符合的在前，同組再看市值超過門檻多少；另列「市值夠但最近一季虧損」的公司（下一季轉盈就可能入選）。
自動打分數：每天記下 SPY 成分股；新加入的公司如果加入前 30 天內在本站名單前 10 名，算命中（econ_spx_add_log.json）。
固定時程：每季調整在 3、6、9、12 月第三個星期五後生效，通常提前約兩週的星期五盤後公告；臨時調整（成分股被併購）隨時會有。
統計描述，不是買賣建議。
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from datetime import date, timedelta
from typing import Dict, List, Optional, Set

from ..config import DATA_DIR, SETTINGS

LOG_FILE = DATA_DIR / "econ_spx_add_log.json"
META_FILE = DATA_DIR / "econ_spx_meta.json"
META_TTL = 30 * 86400
US_STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK "
                "OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY".split())
NOT_COMMON = re.compile(r"Preferred|Depositary|\bUnits?\b|Warrant|\bNotes?\b|Debenture|\bRights?\b|Series [A-Z]$", re.I)
PARTNERSHIP = re.compile(r"\bL\.?\s?P\.?$|\bPartners\b|\bL\.?P\.?\b", re.I)
N_FETCH = 45            # this many of the largest non-members get their SEC filings read (fundamentals refresh)
TOP = 10


log = logging.getLogger(__name__)


def cfg() -> Dict:
    return SETTINGS.get("spx_add", {}) or {}


def min_mcap() -> float:
    return float(cfg().get("min_mcap_b", 22.7)) * 1e9


def _norm(s: str) -> str:
    return s.upper().replace(".", "-")


def members(spy: Dict) -> Set[str]:
    return {_norm(k) for k in (spy.get("w") or {})}


def _same_company(sym: str, mem: Set[str]) -> bool:
    """Another share class of a member (GOOG / GOOGL, BRK-A / BRK-B, FOX / FOXA, NWS / NWSA)."""
    base = sym.split("-")[0]
    return any(m == base or m.split("-")[0] == base or m.rstrip("A") == sym.rstrip("A") and len(m) > 2 for m in mem)


def non_members(us_list: List[Dict], mem: Set[str], floor: float) -> List[Dict]:
    out = []
    for r in us_list:
        s = _norm(r.get("sym") or "")
        if not s or s in mem or _same_company(s, mem) or float(r.get("mcap") or 0) < floor:
            continue
        if r.get("ind") in ("ETF",) or NOT_COMMON.search(r.get("name") or ""):
            continue
        out.append(r)
    out.sort(key=lambda r: -float(r.get("mcap") or 0))
    return out


def _foreign(rec: Optional[Dict]) -> bool:
    """Read already and no US-GAAP net income (IFRS / 20-F filers): not eligible, and not worth re-reading every week."""
    return bool(rec and rec.get("pv", 0) >= 3 and (rec.get("p") is None or not (rec["p"] or {}).get("ni")) and "error" not in rec) \
        or bool(rec and rec.get("error") == "no CIK")


def _sibling(sym: str, mem: Set[str], cik: Dict[str, int]) -> bool:
    """Another share class of a member, or a preferred / second line of the same company (AGNCN next to AGNC)."""
    c = cik.get(sym)
    if not c:
        return False
    if any(cik.get(m) == c for m in mem):
        return True
    return any(o != sym and len(o) < len(sym) and sym.startswith(o) and cik.get(o) == c for o in (sym[:k] for k in range(1, len(sym))))


def fetch_list(us_list: List[Dict], spy: Dict, fund: Optional[Dict] = None, cik: Optional[Dict[str, int]] = None,
               meta: Optional[Dict] = None) -> List[str]:
    """Symbols whose filings the fundamentals refresh should read: the largest non-members above 60 % of the threshold,
    skipping names already known to be foreign filers and other share classes of members (same SEC CIK)."""
    fund, cik, mem, meta = fund or {}, cik or {}, members(spy), meta or {}
    out = []
    for r in non_members(us_list, mem, 0.6 * min_mcap()):
        s = r["sym"]
        if _foreign(fund.get(s)) or _sibling(s, mem, cik) or (meta.get(s) and not meta[s]["ok"]):
            continue
        out.append(s)
        if len(out) >= N_FETCH:
            break
    return out


def next_rebalance(today: date) -> Dict:
    def third_friday(y: int, m: int) -> date:
        d = date(y, m, 15)
        return d + timedelta(days=(4 - d.weekday()) % 7)
    for k in range(0, 15):
        y, m = today.year + (today.month - 1 + k) // 12, (today.month - 1 + k) % 12 + 1
        if m in (3, 6, 9, 12):
            tf = third_friday(y, m)
            if tf >= today:
                return {"effective": (tf + timedelta(days=3)).isoformat(), "third_friday": tf.isoformat(),
                        "announce": (tf - timedelta(days=14)).isoformat(), "days": (tf - today).days}
    return {}


def build(us_list: List[Dict], spy: Dict, fund: Dict[str, Dict], today: date, asof_list: Optional[str] = None,
          cik: Optional[Dict[str, int]] = None, meta: Optional[Dict] = None) -> Optional[Dict]:
    mem, cik, meta = members(spy), cik or {}, meta or {}
    if len(mem) < 400 or not us_list:
        return None
    thr = min_mcap()
    cands = non_members(us_list, mem, thr)
    rows, near, n_foreign = [], [], 0
    for r in cands:
        s = r["sym"]
        if _sibling(s, mem, cik):
            continue
        if _foreign(fund.get(s)) or (meta.get(s) and not meta[s]["ok"]):
            n_foreign += 1
            continue
        if len(rows) + len(near) >= 60:
            break
        p = ((fund.get(s) or {}).get("p") or {})
        ni = (p.get("ni") or {}).get("v")
        niq = p.get("ni_q")
        gaap = bool(p and p.get("ni"))
        row = {"sym": s, "name": r.get("name") or s, "ind": r.get("ind") or "", "mcap": float(r["mcap"]), "x": float(r["mcap"]) / thr,
               "ni": ni, "niq": niq, "gaap": gaap, "read": bool(p)}
        if s not in meta:
            row["why"] = "還沒查註冊地"
        elif not p:
            row["why"] = "還沒讀到財報"
        elif not gaap:
            row["why"] = "沒有美國會計準則的淨利（多半是外國公司）"
        elif ni is None or niq is None:
            row["why"] = "淨利資料不全"
        elif ni <= 0:
            row["why"] = "最近四季合計虧損"
        elif niq <= 0:
            row["why"] = "最近一季虧損"
        row["ok"] = "why" not in row
        (rows if row["ok"] else near).append(row)
    mem_caps = sorted(float(r["mcap"]) for r in us_list if _norm(r.get("sym") or "") in mem and r.get("mcap"))
    return {"top": rows[:TOP], "rest": rows[TOP:], "near": [r for r in near if r["read"] and r["why"] != "還沒查註冊地"][:15], "unread": [r for r in near if not r["read"] or r["why"] == "還沒查註冊地"][:10],
            "thr": thr, "n_mem": len(mem), "n_foreign": n_foreign, "n_cand": len(cands), "spy_asof": spy.get("asof"), "list_asof": asof_list,
            "min_member": mem_caps[0] if mem_caps else None, "p05_member": mem_caps[len(mem_caps) // 20] if mem_caps else None,
            "next": next_rebalance(today)}


# ------------------------------------------------------------ domicile / structure (SEC submissions, once a month per company)
def load_meta() -> Dict:
    try:
        return json.loads(META_FILE.read_text(encoding="utf-8")) if META_FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def parse_sub(js: Dict) -> Dict:
    biz = ((js.get("addresses") or {}).get("business") or {})
    rec = (js.get("filings") or {}).get("recent") or {}
    forms = rec.get("form") or []
    recent = forms[:200]
    days = rec.get("filingDate") or []
    yago = (date.today() - timedelta(days=365)).isoformat()
    ipo = any(f in ("424B4", "S-1") and d >= yago for f, d in zip(forms[:300], days[:300]))
    name = js.get("name") or ""
    st = (biz.get("stateOrCountry") or "").upper()
    us_hq = st in US_STATES
    domestic = any(f in ("10-K", "10-Q") for f in recent) and not any(f in ("20-F", "40-F") for f in recent[:60])
    why = None
    if not us_hq:
        why = f"總部不在美國（{biz.get('stateOrCountryDescription') or st or '不明'}）"
    elif not domestic:
        why = "申報外國公司表格（20-F／40-F）"
    elif PARTNERSHIP.search(name):
        why = "合夥企業（MLP），標普 500 不收"
    elif ipo:
        why = "上市可能未滿 12 個月（一年內有 IPO 申報）"
    return {"ok": why is None, "why": why, "hq": st, "inc": js.get("stateOfIncorporation") or "", "name": name,
            "sic": js.get("sicDescription") or "", "ts": time.time()}


async def refresh_meta(syms: List[str], cik: Dict[str, int], budget_s: float = 20) -> Dict:
    from ..data import http
    from ..data.distress_data import SEC_HDR
    meta, t0, n = load_meta(), time.time(), 0
    for s in syms:
        if time.time() - t0 > budget_s:
            break
        if time.time() - float((meta.get(s) or {}).get("ts", 0)) < META_TTL or not cik.get(s):
            continue
        try:
            js = await http.get(f"https://data.sec.gov/submissions/CIK{int(cik[s]):010d}.json", headers=SEC_HDR, timeout=20, retries=1)
            meta[s] = parse_sub(js or {})
            n += 1
        except Exception as e:  # noqa: BLE001
            log.info("spx meta %s: %s", s, e if str(e) else type(e).__name__)
        await asyncio.sleep(0.15)
    if n:
        tmp = META_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, META_FILE)
    return meta


# ------------------------------------------------------------ ledger
def load_log() -> Dict:
    try:
        return json.loads(LOG_FILE.read_text(encoding="utf-8")) if LOG_FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def update_log(v: Optional[Dict], spy: Dict, today: date) -> Dict:
    """members by day (only changes are stored) + our top-10 by day; additions are scored against the list 1–30 days before."""
    lg = load_log()
    mem = sorted(members(spy))
    day = today.isoformat()
    if len(mem) >= 400:
        last = lg.get("mem") or []
        if not last:
            lg["mem"] = mem
        elif mem != last:
            added = sorted(set(mem) - set(last))
            removed = sorted(set(last) - set(mem))
            lg.setdefault("changes", []).append({"day": day, "added": added, "removed": removed})
            lg["mem"] = mem
    if v and v.get("top"):
        tops = lg.setdefault("tops", {})
        tops[day] = [r["sym"] for r in v["top"]]
        lo = (today - timedelta(days=60)).isoformat()
        lg["tops"] = {d: t for d, t in tops.items() if d >= lo}
    tmp = LOG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(lg), encoding="utf-8")
    os.replace(tmp, LOG_FILE)
    return lg


def score(lg: Dict) -> Dict:
    hits, miss = [], []
    for ch in lg.get("changes") or []:
        d = date.fromisoformat(ch["day"])
        window = [t for k, t in (lg.get("tops") or {}).items() if d - timedelta(days=30) <= date.fromisoformat(k) < d]
        if not window:
            continue
        ours = set(s for t in window for s in t)
        for s in ch["added"]:
            (hits if s in ours else miss).append({"sym": s, "day": ch["day"]})
    return {"hits": hits, "miss": miss, "changes": (lg.get("changes") or [])[-8:]}
