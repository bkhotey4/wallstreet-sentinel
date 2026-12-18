"""美股放空餘額與軋空名單（2026-12-16，使用者選的第 2 項）。

網站原本只有 FINRA 每日「場外放空成交量」（暗池指數，wsb/data/darkpool.py），那是當天成交裡放空的比例，
不是「現在還有多少股被放空沒回補」。真正的空單餘額是 FINRA 每月兩次的 Equity Short Interest：
  https://cdn.finra.org/equity/otcmarket/biweekly/shrt{YYYYMMDD}.csv（免登入、| 分隔，約 2.7 MB、2.2 萬列，含交易所上市股）
結算日是每月 15 日前後與月底，約 8 個營業日後公布；不存在的日期回 403，所以從最後一個已知結算日往後試。
12-16 家裡電腦實測：最新 2026-11-30、前一期 2026-11-13。

自己算的兩個數字：
  * 回補天數＝空單股數 ÷ 平均日成交量。FINRA 的 daysToCoverQuantity 最低只顯示 1.00（NVDA 實際 0.84），所以不用它的。
  * 占流通股＝空單股數 ÷ SEC 封面的流通股數（dei:EntityCommonStockSharesOutstanding，valhist 的 SEC frames），
    FINRA 沒有這個欄位；查不到流通股的公司這欄空白，不猜。
「軋空候選」只代表放空多、要回補很多天，萬一股價上漲空方可能被迫買回；不代表一定會軋空，也不是買賣建議。"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_short_interest.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "short_interest_seed.json"
URL = "https://cdn.finra.org/equity/otcmarket/biweekly/shrt{d}.csv"
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)"}
TTL = 6 * 3600
LISTED = {"NNM", "NCM", "NYSE", "AMEX", "ARCA", "BZX", "NGM", "NSC", "SC"}   # exchange-listed classes; OTC rows are left out
KNOWN = ["2026-11-30", "2026-11-13"]                     # first fill starts here (12-16 PC check)
MIN_ADV = 300_000                                        # thin names: one block trade swings the ratios
SQ_PCT, SQ_DTC = 15.0, 5.0                               # 軋空候選: ≥ 15 % of shares out and ≥ 5 days to cover
SQ_MCAP = 3e8
SIBLING_X = 3          # a same-CIK ticker this many times smaller is a units/notes/side class (METAM, GOOGN)
KEEP_ROWS = 400
ET = timezone(timedelta(hours=-5))


def _num(x) -> Optional[float]:
    try:
        return float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse(txt: str) -> Dict[str, Dict]:
    """FINRA pipe file → {sym: {name, cls, cur, prev, adv, settle}} for exchange-listed rows."""
    out: Dict[str, Dict] = {}
    for r in csv.DictReader(io.StringIO(txt or ""), delimiter="|"):
        cls = (r.get("marketClassCode") or "").strip()
        sym = (r.get("symbolCode") or "").strip().upper()
        if not sym or cls not in LISTED:
            continue
        cur, prev, adv = _num(r.get("currentShortPositionQuantity")), _num(r.get("previousShortPositionQuantity")), _num(r.get("averageDailyVolumeQuantity"))
        if cur is None:
            continue
        out[sym.replace(".", "-").replace("/", "-")] = {"name": (r.get("issueName") or "").strip(), "cls": cls, "cur": cur,
                                                        "prev": prev, "adv": adv, "settle": (r.get("settlementDate") or "").strip(),
                                                        "split": bool((r.get("stockSplitFlag") or "").strip())}
    return out


def candidates(after: str, today: date) -> List[str]:
    """Settlement days worth trying after the last known one: the 10th–17th and the last 4 days of each month, up to today
    (FINRA's schedule moves by a day or two around weekends and holidays)."""
    out = []
    d = date.fromisoformat(after) + timedelta(days=1)
    while d <= today:
        last = (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        if 10 <= d.day <= 17 or d.day >= last.day - 3:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _fetch(day: str) -> Optional[str]:
    import requests
    r = requests.get(URL.format(d=day.replace("-", "")), headers=UA, timeout=90)
    if r.status_code in (403, 404):
        return None
    r.raise_for_status()
    return r.content.decode("utf-8-sig", "replace")


SHARES_FILE = DATA_DIR / "econ_sec_shares.json"
SHARES_TTL = 7 * 86400
FRAME = "https://data.sec.gov/api/xbrl/frames/dei/EntityCommonStockSharesOutstanding/shares/CY{y}Q{q}I.json"
NOT_COMMON = re.compile(r"\bunits?\b|\bnotes?\b|preferred|\bpfd\b|warrants?\b|\brights?\b|debenture|\d+(?:\.\d+)?\s?%|"
                        r"series [a-z]\b.*(?:corporate|depositary)|depositary shares", re.I)


def _quarters(today: date, n: int = 4) -> List[str]:
    """'CY2026Q3'… newest first: the cover-page share count is dated near the filing, so recent instant frames."""
    y, q = today.year, (today.month - 1) // 3 + 1
    out = []
    for _ in range(n):
        out.append((y, q))
        y, q = (y, q - 1) if q > 1 else (y - 1, 4)
    return [f"{y}-{q}" for y, q in out]


def sec_shares(today: Optional[date] = None, fetch=None) -> Dict[str, float]:
    """12-16: {cik: cover-page shares} straight from SEC frames (one file per quarter covers every filer), cached a week.
    The PC has no fullmarket_val_us.json, so the valhist copy alone left every 占流通股 blank there."""
    try:
        c = json.loads(SHARES_FILE.read_text(encoding="utf-8")) if SHARES_FILE.exists() else {}
    except (OSError, ValueError):
        c = {}
    if c.get("v") and time.time() - float(c.get("ts") or 0) < SHARES_TTL:
        return c["v"]
    today = today or date.today()
    out: Dict[str, float] = {}
    for yq in _quarters(today):
        y, q = yq.split("-")
        try:
            if fetch:
                js = fetch(y, q)
            else:
                import requests
                from ..config import SEC_USER_AGENT
                r = requests.get(FRAME.format(y=y, q=q), headers={"User-Agent": SEC_USER_AGENT, "Accept": "application/json"}, timeout=60)
                js = r.json() if r.status_code == 200 else {}
        except Exception as e:  # noqa: BLE001
            log.info("SEC shares frame %s: %s", yq, e)
            js = {}
        for row in (js or {}).get("data") or []:
            if row.get("val") and str(int(row["cik"])) not in out:
                out[str(int(row["cik"]))] = float(row["val"])
        time.sleep(0.2)
    if out:
        try:
            SHARES_FILE.write_text(json.dumps({"ts": time.time(), "v": out}), encoding="utf-8")
        except OSError:
            pass
        return out
    return c.get("v") or {}


def ticker_ciks(fetch=None) -> Dict[str, str]:
    """SEC company_tickers map (common stock and ADR tickers) → cik; also the list that says 'this is an ordinary share'.
    12-16: an empty data folder (cloud, a new PC) has no sec_tickers.json yet, so fetch it here in the same format."""
    from .edgar_holdings import _MAP_FILE
    try:
        cmap = json.loads(_MAP_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cmap = {}
        try:
            if fetch is None:
                import requests
                from ..config import SEC_USER_AGENT
                r = requests.get("https://www.sec.gov/files/company_tickers.json",
                                 headers={"User-Agent": SEC_USER_AGENT, "Accept": "application/json"}, timeout=60)
                js = r.json() if r.status_code == 200 else {}
            else:
                js = fetch()
            cmap = {v["ticker"].upper(): {"cik": int(v["cik_str"]), "title": v["title"]} for v in (js or {}).values()}
            if cmap:
                _MAP_FILE.parent.mkdir(parents=True, exist_ok=True)
                _MAP_FILE.write_text(json.dumps(cmap, ensure_ascii=False), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            log.info("SEC ticker map unavailable: %s", e)
    return {sym.upper().replace(".", "-"): str(int(v["cik"])) for sym, v in cmap.items() if isinstance(v, dict) and v.get("cik")}


def shares_out(ciks: Optional[Dict[str, str]] = None) -> Dict[str, float]:
    """{ticker: shares outstanding}: the valhist SEC frames when present, else SEC frames fetched here."""
    ciks = ticker_ciks() if ciks is None else ciks
    by_cik: Dict[str, float] = {}
    try:
        from .earn_official import latest_shares
        from . import valhist as V
        by_cik = latest_shares((V.load("us") or {}).get("frames") or {})
    except Exception as e:  # noqa: BLE001
        log.info("valhist shares unavailable: %s", e)
    if len(by_cik) < 1000:
        by_cik = {**sec_shares(), **by_cik}
    return {sym: by_cik[c] for sym, c in ciks.items() if by_cik.get(c)}


def common(sym: str, name: str, ciks: Dict[str, str], mc: Optional[Dict[str, Dict]] = None) -> bool:
    """12-16: SOMN (Southern Co corporate units) and METAM were listed as 'big companies' — units, notes, preferreds and
    suffixed tickers are not the company's ordinary shares.  FINRA cuts names at 30 characters ('Southern Company (The)
    2025 Se'), so the full-market name is checked too.  With the SEC map at hand, only its tickers count, and a ticker whose
    sibling under the same CIK is worth ≥ SIBLING_X times more (METAM vs META, GOOGN vs GOOGL) is a side security."""
    mc = mc or {}
    if NOT_COMMON.search(name or "") or NOT_COMMON.search((mc.get(sym) or {}).get("name") or ""):
        return False
    if not ciks:
        return True
    if sym not in ciks:
        return False
    own = (mc.get(sym) or {}).get("mcap") or 0
    if own > 0:
        cik = ciks[sym]
        for other, c in ciks.items():
            if c == cik and other != sym and ((mc.get(other) or {}).get("mcap") or 0) >= own * SIBLING_X:
                return False
    return True


def mcaps() -> Dict[str, Dict]:
    """{sym: {'mcap', 'name'}} from the full-market US list (FINRA cuts names at 30 characters)."""
    try:
        rows = (json.loads((DATA_DIR / "fullmarket_lists.json").read_text(encoding="utf-8")).get("markets") or {}).get("us") or []
        return {r["sym"]: {"mcap": float(r.get("mcap") or 0), "name": r.get("name")} for r in rows if r.get("sym")}
    except (OSError, ValueError):
        return {}


def enrich(rows: Dict[str, Dict], shares: Dict[str, float], mcap: Dict[str, Dict]) -> List[Dict]:
    out = []
    for sym, r in rows.items():
        adv, cur, prev = r.get("adv") or 0, r["cur"], r.get("prev")
        sh = shares.get(sym)
        pct = cur / sh * 100 if sh and sh > cur else None            # > 100 % means a stale share count: left blank
        m = mcap.get(sym) or {}
        out.append({"sym": sym, "name": m.get("name") or r["name"], "cur": cur, "prev": prev, "adv": adv,
                    "dtc": round(cur / adv, 2) if adv else None,
                    "chg": round((cur / prev - 1) * 100, 1) if prev else None,
                    "pct": round(pct, 1) if pct is not None else None, "mcap": m.get("mcap"), "split": r.get("split")})
    return out


def squeeze(rows: Iterable[Dict], n: int = 20) -> List[Dict]:
    """Large short positions that would take many days to buy back: ≥ SQ_PCT % of shares and ≥ SQ_DTC days, liquid enough."""
    xs = [r for r in rows if (r.get("pct") or 0) >= SQ_PCT and (r.get("dtc") or 0) >= SQ_DTC and (r.get("adv") or 0) >= MIN_ADV
          and (r.get("mcap") or 0) >= SQ_MCAP and not r.get("split")]
    return sorted(xs, key=lambda r: (-(r["pct"] or 0), -(r["dtc"] or 0)))[:n]


def risers(rows: Iterable[Dict], n: int = 15, min_mcap: float = 1e10) -> List[Dict]:
    """Big companies whose short position grew the most since the previous settlement (shares, not price)."""
    xs = [r for r in rows if (r.get("mcap") or 0) >= min_mcap and r.get("chg") is not None and (r.get("adv") or 0) >= MIN_ADV
          and not r.get("split") and (r.get("prev") or 0) > 0]
    return sorted(xs, key=lambda r: -r["chg"])[:n]


def tracked_syms() -> List[str]:
    try:
        from .stocks import universe
        return sorted(set((universe().get("us") or {}).get("symbols") or {}))
    except Exception:  # noqa: BLE001
        return []


def compact(rows: List[Dict], tracked: Iterable[str]) -> Dict[str, Dict]:
    """What the site keeps: tracked names + every squeeze candidate + top risers + the largest positions."""
    by = {r["sym"]: r for r in rows}
    keep = set(s for s in tracked if s in by)
    keep |= {r["sym"] for r in squeeze(rows, 60)}
    keep |= {r["sym"] for r in risers(rows, 40)}
    keep |= {r["sym"] for r in sorted(rows, key=lambda r: -(r.get("pct") or 0))[:80] if (r.get("mcap") or 0) >= 1e9}
    return {s: by[s] for s in sorted(keep)[:KEEP_ROWS * 2]}


def _load(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def refresh(force: bool = False, today: Optional[date] = None, fetch=None) -> Dict:
    d = _load(FILE)
    now = time.time()
    if not force and now - float(d.get("ts_try") or 0) < TTL and d.get("rows"):
        return with_seed(d)
    d["ts_try"] = now
    today = today or datetime.now(ET).date()
    known = sorted(set((d.get("dates") or []) + KNOWN))
    newest = d.get("settle")
    tried = errs = 0
    todo = candidates(known[-1], today) if newest else []
    got = None
    for day in reversed(todo):                           # newest first; one success is enough
        tried += 1
        try:
            txt = (fetch or _fetch)(day)
        except Exception as e:  # noqa: BLE001
            log.info("FINRA short interest %s: %s", day, e)
            txt = None
            errs += 1
        if txt:
            got = (day, txt)
            break
    if not newest:                                       # first fill: the last known date
        try:
            txt = (fetch or _fetch)(known[-1])
            got = (known[-1], txt) if txt else None
        except Exception as e:  # noqa: BLE001
            log.info("FINRA short interest %s: %s", known[-1], e)
    if got:
        rows = parse(got[1])
        if len(rows) > 50:
            ciks, mc = ticker_ciks(), mcaps()
            rows = {k: v for k, v in rows.items() if common(k, v["name"], ciks, mc)}
            full = enrich(rows, shares_out(ciks), mc)
            d.update(settle=got[0], rows=compact(full, tracked_syms()), n_all=len(full), ts=now,
                     sq=[r["sym"] for r in squeeze(full)], up=[r["sym"] for r in risers(full)],
                     fetched=time.strftime("%Y-%m-%d %H:%M"))
            d["dates"] = sorted(set(known + [got[0]]))[-12:]
    d["tried"] = tried
    if newest and (got or not errs):                     # 12-18: every candidate answered (new file or "not published yet"):
        d["checked"] = now                               # the card was checked now, even though the settlement is unchanged
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(FILE)
    except OSError:
        pass
    return with_seed(d)


def with_seed(d: Dict) -> Dict:
    s = _load(SEED)
    out = d
    if s.get("rows") and str(s.get("settle") or "") > str(d.get("settle") or ""):
        out = s
    elif s.get("rows") and str(s.get("settle") or "") == str(d.get("settle") or "") and len(s["rows"]) > len(d.get("rows") or {}):
        out = s                                          # same period, but the PC had the SEC share counts
    if out is s and str(s.get("settle") or "") == str(d.get("settle") or ""):
        c = max(float(s.get("checked") or 0), float(d.get("checked") or 0))
        if c:
            out = dict(s, checked=c)                     # either side's clean check counts for the same period
    return out


def load() -> Dict:
    return with_seed(_load(FILE))


def write_seed(path=SEED) -> Dict:
    d = refresh()
    if d.get("rows"):
        Path(path).write_text(json.dumps({k: d[k] for k in ("settle", "rows", "n_all", "sq", "up", "dates", "fetched", "ts", "checked") if k in d},
                                         ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return d


def view(d: Dict, watch: Optional[Iterable[str]] = None) -> Optional[Dict]:
    rows = d.get("rows") or {}
    if not rows:
        return None
    sq = [rows[s] for s in d.get("sq") or [] if s in rows]
    up = [rows[s] for s in d.get("up") or [] if s in rows]
    w = [rows[s] for s in (watch or []) if s in rows]
    return {"settle": d.get("settle"), "sq": sq, "up": up, "watch": sorted(w, key=lambda r: -(r.get("pct") or 0)),
            "n_all": d.get("n_all"), "n_pct": sum(1 for r in rows.values() if r.get("pct") is not None)}
