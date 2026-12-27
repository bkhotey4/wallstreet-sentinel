"""財報日曆的第二來源：Nasdaq 財報日曆擋掉程式（GitHub Actions 自 11-10、家裡電腦自 12-17）時，改用 Finnhub 的財報日曆。

  * 來源：finnhub.io/api/v1/calendar/earnings?from=&to=（官方 API，免費金鑰，每分鐘 60 次；金鑰放在 FINNHUB_API_KEY）
  * 每列：代號、公布日、時段（bmo 盤前／amc 盤後／dmh 盤中）、財年與季別、EPS 與營收的預期與實際
  * 沒有公司名與市值：名稱與市值沿用本站自己的清單（全市場清單、日曆快取、SEC 備援的大型公司名單），查不到的留空

寫進 data_cache/earn_days.json，列的格式和 Nasdaq 一樣（sym / name / time / fq / eps_f / eps / mcap…），多一個 src="finnhub"。
規則：今天往前 3 天以前、Nasdaq 已經定案的日子不動（那時的 Nasdaq 資料有預期家數等更多欄位）；其他日子以 Finnhub 為準
（公司會改期，舊的 Nasdaq 未來日期是 12-17 前的快照），同代號保留舊列的名稱、市值、預期家數；SEC 8-K 備援列照樣保留。
沒有金鑰就什麼都不做（和以前一樣，只靠 SEC 8-K 補過去的日子）。"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

from ..config import DATA_DIR, env
from . import http

log = logging.getLogger(__name__)
URL = "https://finnhub.io/api/v1/calendar/earnings"
HOUR = {"bmo": "pre", "amc": "after", "dmh": ""}
CHUNK_DAYS = 7                  # one request per week of calendar: a busy week has ~1,500 rows, well inside one answer
SETTLED_DAYS = 3                # Nasdaq days older than this are final (same rule as earnings_data.refresh_calendar)


def key() -> str:
    return env("FINNHUB_API_KEY")


def _num(x) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None          # NaN → None


def surprise(eps: Optional[float], eps_f: Optional[float]) -> Optional[float]:
    """Percent beat / miss against the estimate, the same sense as Nasdaq's surprise column."""
    if eps is None or eps_f is None or eps_f == 0:
        return None
    return round((eps - eps_f) / abs(eps_f) * 100, 2)


def meta(days: Dict[str, Dict], lists_us: Iterable[Dict] = (), known: Optional[Dict[str, Dict]] = None) -> Dict[str, Dict]:
    """{sym: {name, mcap, ind, sub}} from what the site already holds: the full-market list (name, sector, market cap ≥ $1B),
    the SEC fallback's ≥ $100B list, and the newest calendar row of each company (Nasdaq rows carry name and market cap)."""
    out: Dict[str, Dict] = {}
    for d in sorted(days):
        for r in (days[d] or {}).get("rows") or []:
            s = r.get("sym")
            if s and (r.get("name") or r.get("mcap")):
                o = out.setdefault(s, {})
                if r.get("name") and r.get("name") != s:
                    o["name"] = r["name"]
                if r.get("mcap"):
                    o["mcap"] = r["mcap"]
    for s, v in (known or {}).items():
        o = out.setdefault(s, {})
        o.setdefault("name", v.get("name"))
        if v.get("mcap"):
            o["mcap"] = v["mcap"]
    for r in lists_us or []:                              # the full-market list is the most complete name / sector source
        s = r.get("sym")
        if not s:
            continue
        o = out.setdefault(s, {})
        if r.get("name"):
            o["name"] = r["name"]
        if r.get("mcap") and not o.get("mcap"):
            o["mcap"] = r["mcap"]
        for k in ("ind", "sub"):
            if r.get(k):
                o[k] = r[k]
    return out


def parse(js: Dict, info: Dict[str, Dict]) -> Dict[str, List[Dict]]:
    """Finnhub answer → {US date: [row]} in the calendar cache's row format."""
    out: Dict[str, List[Dict]] = {}
    for r in (js or {}).get("earningsCalendar") or []:
        sym = str(r.get("symbol") or "").strip().upper().replace(".", "-")
        d = str(r.get("date") or "")[:10]
        if not sym or len(d) != 10 or any(c in sym for c in " ^/"):
            continue
        m = info.get(sym) or {}
        eps, eps_f = _num(r.get("epsActual")), _num(r.get("epsEstimate"))
        q, y = r.get("quarter"), r.get("year")
        row = {"sym": sym, "name": m.get("name") or sym, "time": HOUR.get(str(r.get("hour") or "").lower(), ""),
               "fq": "", "fy_q": f"{y}Q{q}" if q and y else "", "eps_f": eps_f, "n_est": None, "eps_ly": None,
               "mcap": m.get("mcap"), "eps": eps, "surprise": surprise(eps, eps_f),
               "rev_f": _num(r.get("revenueEstimate")), "rev": _num(r.get("revenueActual")), "src": "finnhub"}
        day = out.setdefault(d, [])
        if not any(x["sym"] == sym for x in day):
            day.append(row)
    return out


def merge(days: Dict[str, Dict], got: Dict[str, List[Dict]], covered: Iterable[str], today: date, now: float) -> int:
    """Write the Finnhub rows into `days` for every date in `covered` (the dates a request answered).  Returns days changed."""
    changed = 0
    for d in sorted(set(covered)):
        try:
            dd = date.fromisoformat(d)
        except ValueError:
            continue
        old = days.get(d) or {}
        old_rows = old.get("rows") or []
        settled = (today - dd).days > SETTLED_DAYS
        if settled and old.get("final") and old_rows and old.get("src") != "finnhub":
            continue                                       # a settled Nasdaq day keeps its fuller rows
        prev = {r.get("sym"): r for r in old_rows if r.get("sym")}
        rows = []
        for r in got.get(d) or []:
            p = prev.get(r["sym"]) or {}
            r = dict(r)
            for k in ("name", "mcap", "n_est", "eps_ly", "fq"):
                if not r.get(k) or (k == "name" and r[k] == r["sym"]):
                    if p.get(k):
                        r[k] = p[k]
            if r.get("eps_f") is None and p.get("eps_f") is not None and p.get("src") != "sec":
                r["eps_f"] = p["eps_f"]
            # A later calendar snapshot can lag the release watcher. Keep confirmed results.
            if p.get("eps") is not None and r.get("eps") is None:
                r["eps"] = p["eps"]
            if p.get("rev") is not None and r.get("rev") is None:
                r["rev"] = p["rev"]
            r["surprise"] = surprise(r.get("eps"), r.get("eps_f"))
            rows.append(r)
        have = {r["sym"] for r in rows}
        rows += [r for r in old_rows if r.get("sym") not in have and
                 (r.get("src") == "sec" or r.get("eps") is not None or r.get("rev") is not None)]
        if not rows and dd.weekday() >= 5:
            continue
        rec = {"ts": now, "rows": rows, "final": settled, "src": "finnhub"}
        if old.get("src_fallback"):
            rec["src_fallback"] = old["src_fallback"]
        if rows != old_rows or old.get("src") != "finnhub":
            changed += 1
        days[d] = rec
    return changed


async def poll_results(days: Dict[str, Dict], day: date) -> Optional[int]:
    """One bounded request for Discord's release watcher. Only enrich already scheduled companies."""
    k, d = key(), day.isoformat()
    if not k:
        return None
    js = await http.get(URL, params={"from": d, "to": d}, headers={"X-Finnhub-Token": k}, timeout=8, retries=0)
    got = parse(js, {}).get(d) or []
    if not got:
        return None
    actuals = {r["sym"]: r for r in got if r.get("eps") is not None}
    rec = days.get(d) or {}
    changed = 0
    for row in rec.get("rows") or []:
        result = actuals.get(row.get("sym"))
        if not result or row.get("eps") is not None:
            continue
        for field in ("eps", "eps_f", "rev", "rev_f", "fy_q"):
            if result.get(field) not in (None, "") and row.get(field) in (None, ""):
                row[field] = result[field]
        row.update(src="finnhub", surprise=surprise(row["eps"], row.get("eps_f")))
        changed += 1
    if changed:
        rec["ts"] = time.time()
    return changed


def windows(lo: date, hi: date, step: int = CHUNK_DAYS) -> List[Tuple[date, date]]:
    out, a = [], lo
    while a <= hi:
        b = min(hi, a + timedelta(days=step - 1))
        out.append((a, b))
        a = b + timedelta(days=1)
    return out


def _lists_us() -> List[Dict]:
    try:
        return (json.loads((DATA_DIR / "fullmarket_lists.json").read_text(encoding="utf-8")).get("markets") or {}).get("us") or []
    except (OSError, ValueError):
        return []


def _known() -> Dict[str, Dict]:
    try:
        from . import earn_official as EO
        return EO.load().get("known") or {}
    except Exception:  # noqa: BLE001
        return {}


async def fill(days: Dict[str, Dict], today: date, back: int, ahead: int, budget_s: float = 40) -> Tuple[int, int, int]:
    """Refresh `days` from Finnhub for today − back … today + ahead.  Returns (requests answered, failures, days changed).
    No key → (0, 0, 0) and nothing is touched."""
    k = key()
    if not k:
        return 0, 0, 0
    info = meta(days, _lists_us(), _known())
    t0, ok, err, changed = time.time(), 0, 0, 0
    for a, b in windows(today - timedelta(days=back), today + timedelta(days=ahead)):
        if time.time() - t0 > budget_s:
            break
        try:
            js = await http.get(URL, params={"from": a.isoformat(), "to": b.isoformat()}, headers={"X-Finnhub-Token": k},
                                timeout=30, retries=1)
        except Exception as e:  # noqa: BLE001
            err += 1
            log.info("finnhub earnings %s..%s: %s", a, b, e if str(e) else type(e).__name__)
            if err >= 2 and not ok:
                break
            continue
        if not isinstance(js, dict) or "earningsCalendar" not in js:
            err += 1
            log.info("finnhub earnings %s..%s: unexpected answer %s", a, b, str(js)[:120])
            continue
        ok += 1
        cover = [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]
        changed += merge(days, parse(js, info), cover, today, time.time())
        await asyncio.sleep(1.1)                           # free tier: 60 requests a minute
    log.info("earnings calendar (Finnhub): %d requests, %d failed, %d days changed", ok, err, changed)
    return ok, err, changed
