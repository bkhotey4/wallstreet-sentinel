"""分析師獲利預估修正趨勢：每天存一份「下一季每股盈餘（EPS）共識預估」的快照，看預估整體往上修還是往下修、速度多快。

來源：Nasdaq 公開 JSON（資料由 Zacks 提供）。estimate-momentum 給目前、1 週前、1 個月前的共識與 4 週內上修／下修人數；
earnings-forecast 給分析師人數。不用 Yahoo quoteSummary（要 crumb 驗證，不繞過）。只存 EPS 預估，不碰股價預估。

歷史：本站自己的快照從第一次成功抓取那天開始累積，7／30 天比較優先用本站快照（同一財季才比）；快照還不夠久時用 Nasdaq
提供的 1 週前／1 個月前共識，並在頁面標明。Nasdaq 標示的「當季」不一定是下一份要公布的財報（少數公司已往後滾動一季），
所以永遠以它標示的財季為準。

失敗處理：抓不到就保留上一筆，ts 不前進；要有一半以上的公司在最近一天內更新過，ts 才算新。快取 data_cache/earn_estrev.json。

備援（12-21）：Nasdaq 從 12-17 起擋所有程式讀取（Akamai，本站不繞過）。設了 ALPHAVANTAGE_API_KEY 而 Nasdaq 超過一天沒回應時，
改用 Alpha Vantage EARNINGS_ESTIMATES（免費金鑰一天 25 次）：每天輪流更新最多 24 家，先更新兩週內要公布財報的公司；
它一樣給 7／30 天前的共識、30 天內上修／下修人數和分析師人數，所以同一套比較直接沿用。每 6 小時用一檔試 Nasdaq，通了就換回去。"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import date, datetime, timedelta, timezone
from statistics import median
from typing import Dict, Iterable, List, Optional, Tuple

from ..config import DATA_DIR
from ..health import HEALTH, redact
from . import http
from .econcal import NQ_HDR, num, us_today

log = logging.getLogger(__name__)
FILE = DATA_DIR / "earn_estrev.json"
BASE = "https://api.nasdaq.com/api/analyst"
DAY_S = 20 * 3600                # one snapshot per symbol per day
RETRY_S = 3600                   # a failed symbol waits this long
WORKERS = 3                      # requests at a time; one by one, 400 names would not finish in a day of passes
N_TTL = 7 * 86400                # analyst counts move slowly: one extra request per symbol per week
NONE_TTL = 7 * 86400             # symbols Nasdaq has no estimates for (e.g. BRK.B) are asked again weekly
FRESH_S = 26 * 3600
HIST_KEEP = 120                  # snapshots per symbol
MAX_SYMS = 400                   # large caps on the earnings calendar, on top of the curated universe
MIN_MCAP = 1e10                  # the size the site already uses for revision tracking (canary.record_revisions)
EPS_PCT = 0.5                    # a change under 0.5% is rounding, not a revision (same line as sector_brief.rev_block)
MIN_BASE = 0.10                  # |EPS| below this makes percentages meaningless: use the sign of the change only
MOVER_BASE, MOVER_N = 0.25, 3    # the biggest-change list needs a real base and at least 3 analysts
HORIZONS = (7, 30)
PLACEHOLDER = 999.0              # Zacks fills a missing consensus with 999
STALE_DAYS = 3                   # a symbol older than the newest snapshot by more than this leaves the counts

AV_URL = "https://www.alphavantage.co/query"
AV_ENV = "ALPHAVANTAGE_API_KEY"
AV_DAY_CAP = 24                  # free key: 25 requests per UTC day; one spare for a manual check
AV_PER_PASS = 5                  # requests per refresh pass, AV_GAP_S apart (the free tier also limits requests per minute)
AV_GAP_S = 12.5
AV_STALE_DAYS = 10               # ~24 names a day: a name refreshed within this many days still counts
AV_SOON_D = 14                   # names reporting within this many days come first ...
AV_SOON_AGE = 2                  # ... and are asked again after this many days; the rest after AV_AGE
AV_AGE = 7
NQ_PROBE_S = 6 * 3600            # while on Alpha Vantage, try one Nasdaq request this often
_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class AVLimit(Exception):
    """Alpha Vantage answered with its daily/minute limit note instead of data."""


def load() -> Dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: Dict) -> None:
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, FILE)


def parse_momentum(js: Dict) -> Optional[Dict]:
    data = (js or {}).get("data") or {}
    c = data.get("changeInConsensus") or {}
    ec = data.get("estimatesChanged") or {}
    fq = str(c.get("fiscalQtrEndText") or "").replace("Fiscal Quarter End", "").strip()
    cur = num((c.get("currentData") or {}).get("qtrMean"))
    if not fq or cur is None or abs(cur) >= PLACEHOLDER:      # 12-08: HEI.A carried 999.0, Zacks' "no estimate" filler
        return None
    return {"fq": fq, "eps": cur, "wk": num((c.get("weekData") or {}).get("qtrMean")), "mo": num((c.get("monthData") or {}).get("qtrMean")),
            "up": num((ec.get("quarterDataUp") or {}).get("changeValue")), "dn": num((ec.get("quarterDataDown") or {}).get("changeValue"))}


def parse_forecast(js: Dict) -> Optional[Tuple[str, float]]:
    rows = (((js or {}).get("data") or {}).get("quarterlyForecast") or {}).get("rows") or []
    if not rows:
        return None
    n = num(rows[0].get("noOfEstimates"))
    return (str(rows[0].get("fiscalEnd") or ""), n) if n is not None else None


def symbols(days: Optional[Dict] = None, today: Optional[date] = None) -> List[str]:
    """The earnings universe: the curated US list, then the largest names on the earnings calendar (≥ $10B, one full
    quarterly cycle back, so a name does not drop out the day after it reports)."""
    from .stocks import universe
    cur = list((universe().get("us") or {}).get("symbols", {}))
    today = today or us_today()
    lo, big = (today - timedelta(days=100)).isoformat(), {}
    for d, rec in (days or {}).items():
        if d < lo:
            continue
        for r in rec.get("rows", []):
            if r.get("sym") and (r.get("mcap") or 0) >= MIN_MCAP:
                big[r["sym"]] = max(big.get(r["sym"], 0), r["mcap"])
    top = sorted(big, key=lambda s: -big[s])[:MAX_SYMS]
    return list(dict.fromkeys(cur + top))


async def _get(sym: str, ep: str) -> Dict:
    return await http.get(f"{BASE}/{sym.replace('-', '.')}/{ep}", headers=NQ_HDR, timeout=20, retries=1)


def _snap(d: Dict, sym: str, got: Dict, today: str, now: float) -> None:
    recs, hist = d["syms"], d["hist"]
    old = recs.get(sym) or {}
    rec = {**old, **got, "ts": now, "try": now, "d": today}
    rec.pop("none", None)
    if "src" not in got:
        rec.pop("src", None)
    recs[sym] = rec
    h = hist.setdefault(sym, [])
    if h and h[-1][0] == today:
        h.pop()
    h.append([today, got["fq"], got["eps"]])
    del h[:-HIST_KEEP]
    if not d.get("first"):
        d["first"] = today


def av_key() -> str:
    return (os.environ.get(AV_ENV) or "").strip()


def report_dates(days: Optional[Dict], today: date) -> Tuple[Dict[str, date], Dict[str, date]]:
    """From the earnings calendar cache: each symbol's next report date (today or later) and its last one before today."""
    nxt: Dict[str, date] = {}
    last: Dict[str, date] = {}
    for d, rec in (days or {}).items():
        try:
            x = date.fromisoformat(d)
        except ValueError:
            continue
        for r in (rec or {}).get("rows", []):
            s = r.get("sym")
            if not s:
                continue
            if x >= today:
                if s not in nxt or x < nxt[s]:
                    nxt[s] = x
            elif s not in last or x > last[s]:
                last[s] = x
    return nxt, last


def pick_quarter(rows: List[Dict], today: date, nxt: Optional[date] = None, last: Optional[date] = None) -> Optional[Dict]:
    """The fiscal quarter the next report will cover.  Known next report date: the last quarter that ends before it.
    Known last report date: the first quarter that ends after it.  Neither: the first quarter ending within 30 days ago or later."""
    q = []
    for r in rows or []:
        if r.get("horizon") != "fiscal quarter":
            continue
        try:
            q.append((date.fromisoformat(str(r.get("date"))), r))
        except ValueError:
            continue
    q.sort(key=lambda x: x[0])
    if nxt:
        before = [r for e, r in q if e < nxt and e >= nxt - timedelta(days=120)]
        if before:
            return before[-1]
    lo = last if last else today - timedelta(days=30)
    after = [r for e, r in q if e > lo] if last else [r for e, r in q if e >= lo]
    return after[0] if after else None


def parse_av(js: Dict, today: date, nxt: Optional[date] = None, last: Optional[date] = None) -> Optional[Dict]:
    """EARNINGS_ESTIMATES → the same record shape the Nasdaq parser makes.  Raises AVLimit on the limit note."""
    js = js or {}
    if not js.get("estimates"):
        note = str(js.get("Information") or js.get("Note") or "")
        if note and ("limit" in note.lower() or "rate" in note.lower() or "premium" in note.lower()):
            raise AVLimit(note[:160])
        if js.get("Error Message") or note:
            raise ValueError(str(js.get("Error Message") or note)[:160])
        return None
    row = pick_quarter(js["estimates"], today, nxt, last)
    if not row:
        return None
    eps = num(row.get("eps_estimate_average"))
    if eps is None or abs(eps) >= PLACEHOLDER:
        return None
    e = date.fromisoformat(str(row["date"]))
    return {"fq": f"{_MON[e.month - 1]} {e.year}", "eps": eps, "wk": num(row.get("eps_estimate_average_7_days_ago")),
            "mo": num(row.get("eps_estimate_average_30_days_ago")), "up": num(row.get("eps_estimate_revision_up_trailing_30_days")),
            "dn": num(row.get("eps_estimate_revision_down_trailing_30_days")), "n": num(row.get("eps_estimate_analyst_count")), "src": "av"}


async def _av_get(sym: str, key: str) -> Dict:
    return await http.get(AV_URL, params={"function": "EARNINGS_ESTIMATES", "symbol": sym, "apikey": key}, timeout=25, retries=0)


def av_queue(d: Dict, syms: List[str], days: Optional[Dict], today: date, now: float) -> List[str]:
    """Who to ask today, in order: names reporting within AV_SOON_D days (nearest first), then the rest, oldest data first."""
    nxt, _ = report_dates(days, today)
    out = []
    for i, s in enumerate(syms):
        r = d["syms"].get(s) or {}
        if now - float(r.get("av_try", 0)) < DAY_S:
            continue
        if r.get("av_none") and now - float(r.get("av_try", 0)) < NONE_TTL:
            continue
        try:
            age = (today - date.fromisoformat(r["d"])).days if r.get("d") else 999
        except ValueError:
            age = 999
        soon = s in nxt and (nxt[s] - today).days <= AV_SOON_D
        if r.get("src") == "av":
            due = age >= (AV_SOON_AGE if soon else AV_AGE)
        else:
            due = age > STALE_DAYS or (soon and age >= AV_SOON_AGE)   # Nasdaq-era records: as good as missing once the view drops them
        if due:
            out.append(((0, nxt[s].toordinal(), i) if soon else (1, -age, i), s))
    return [s for _, s in sorted(out)]


async def av_pass(d: Dict, syms: List[str], days: Optional[Dict], key: str, budget_s: float = 90,
                  per_pass: Optional[int] = None, gap_s: Optional[float] = None) -> Tuple[int, int, bool]:
    """(answered, failed, limit hit).  The day's count lives in the cache so repeated builds never pass AV_DAY_CAP."""
    per_pass = AV_PER_PASS if per_pass is None else per_pass
    gap_s = AV_GAP_S if gap_s is None else gap_s
    av = d.setdefault("av", {})
    utc_day = datetime.now(timezone.utc).date().isoformat()
    if av.get("day") != utc_day:
        av.clear()
        av.update(day=utc_day, n=0)
    today, t0 = us_today(), time.time()
    nxt, last = report_dates(days, today)
    ok, bad, limit = 0, 0, False
    for k, s in enumerate(av_queue(d, syms, days, today, t0)[:max(0, min(per_pass, AV_DAY_CAP - int(av.get("n", 0))))]):
        if time.time() - t0 > budget_s:
            break
        if k:
            await asyncio.sleep(gap_s)
        r = d["syms"].setdefault(s, {})
        now = time.time()
        r["av_try"] = now
        av["n"] = int(av.get("n", 0)) + 1
        try:
            got = parse_av(await _av_get(s, key), today, nxt.get(s), last.get(s))
        except AVLimit as e:
            log.info("alpha vantage limit: %s", e)
            av["n"], limit = AV_DAY_CAP, True
            break
        except Exception as e:  # noqa: BLE001
            log.info("alpha vantage %s: %s", s, redact(str(e)) or type(e).__name__)
            bad += 1
            continue
        if got is None:
            r["av_none"] = True
            continue
        r.pop("av_none", None)
        if r.get("fq") and r["fq"] != got["fq"]:
            r.pop("n_ts", None)
        got["n_ts"] = now
        _snap(d, s, got, today.isoformat(), now)
        ok += 1
    return ok, bad, limit


def _finish_av(d: Dict, syms: List[str], ok: int, bad: int, limit: bool) -> None:
    now = time.time()
    live = [s for s in syms if not (d["syms"].get(s) or {}).get("none")]
    cut = (us_today() - timedelta(days=AV_STALE_DAYS)).isoformat()
    fresh = sum(1 for s in live if (d["syms"].get(s) or {}).get("src") == "av" and ((d["syms"].get(s) or {}).get("d") or "") >= cut)
    d["cov"], d["src"] = [fresh, len(live)], "av"
    if ok and fresh >= 10:
        d["ts"] = now
    if ok or bad or limit:
        dates = [r["d"] for r in d["syms"].values() if r.get("d")]
        d["asof"] = max(dates) if dates else None
    _save(d)
    if bad and not ok and not limit:
        HEALTH.fail("est_revisions", f"alpha vantage: {bad} failed", every=DAY_S)
    elif ok:
        HEALTH.ok("est_revisions", fresh, every=DAY_S)


async def refresh(syms: Iterable[str], budget_s: float = 120, force: bool = False, days: Optional[Dict] = None) -> Dict:
    """Pick up where the last pass stopped: each symbol is due once a day.  Nothing a failed request touches changes."""
    d = load()
    d.setdefault("syms", {})
    d.setdefault("hist", {})
    syms = list(syms)
    key = av_key()
    if key and syms and not force and time.time() - float(d.get("nq_ok") or d.get("ts") or 0) > FRESH_S:
        t_av = time.time()
        probe = not http.nasdaq_paused() and t_av - float(d.get("nq_probe", 0)) >= NQ_PROBE_S
        if probe:                                             # one request tells whether Nasdaq is back
            d["nq_probe"] = time.time()
            try:
                probe = parse_momentum(await _get(syms[0], "estimate-momentum")) is not None
            except Exception as e:  # noqa: BLE001
                log.info("nasdaq estimate probe: %s", e if str(e) else type(e).__name__)
                probe = False
        if not probe:
            a, b, lim = await av_pass(d, syms, days, key, budget_s=max(10.0, budget_s - (time.time() - t_av) - 30))
            _finish_av(d, syms, a, b, lim)
            return d
    if syms and http.nasdaq_paused():
        HEALTH.fail("est_revisions", "Nasdaq paused, keeping previous estimates", every=DAY_S)
        return d
    today, t0 = us_today().isoformat(), time.time()
    ok, bad, empty = 0, 0, []
    gate = asyncio.Semaphore(WORKERS)

    async def one(s: str) -> Tuple[int, int]:
        async with gate:
            r = d["syms"].get(s) or {}
            now = time.time()
            if now - t0 > budget_s or http.nasdaq_paused():
                return 0, 0
            try:
                got = parse_momentum(await _get(s, "estimate-momentum"))
                r["try"] = now
                d["syms"][s] = r
                if got is None:
                    empty.append(s)                           # judged after the pass: a broken feed is not "no coverage"
                    return 0, 0
                rolled = bool(r.get("fq")) and r["fq"] != got["fq"]
                if rolled:                                    # the analyst count of the old quarter no longer applies
                    r.pop("n", None)
                    r.pop("n_ts", None)
                if rolled or now - float(r.get("n_ts", 0)) > N_TTL:
                    try:
                        f = parse_forecast(await _get(s, "earnings-forecast"))
                        if f and f[0] == got["fq"]:           # the count must belong to the quarter being tracked
                            got.update(n=f[1], n_ts=now)
                    except Exception as e:  # noqa: BLE001
                        log.info("estimate count %s: %s", s, e)
                _snap(d, s, got, today, now)
                return 1, 0
            except Exception as e:  # noqa: BLE001
                if not http.nasdaq_paused():  # queued requests skipped by the host breaker are still due
                    r["try"] = now
                    d["syms"][s] = r
                log.info("estimate revisions %s: %s", s, e if str(e) else type(e).__name__)
                return 0, 1
            finally:
                if not http.nasdaq_paused():
                    await asyncio.sleep(0.25)

    def due(s: str) -> bool:
        r, now = d["syms"].get(s) or {}, time.time()
        wait = NONE_TTL if r.get("none") else RETRY_S
        return force or (now - float(r.get("ts", 0)) >= DAY_S and now - float(r.get("try", 0)) >= wait)
    for a, b in await asyncio.gather(*(one(s) for s in syms if due(s))):
        ok, bad = ok + a, bad + b
    if bad and not ok and not empty and http.nasdaq_paused():
        HEALTH.fail("est_revisions", "Nasdaq paused, keeping previous estimates", every=DAY_S)
        return d  # keep the original coverage and dates when the first request opened the breaker
    t_now = time.time()
    proven = ok or (t_now - float(d.get("ts", 0)) < FRESH_S)  # the feed answered today: an empty symbol really has no estimates
    if proven:                                                # (12-08: HEI.A kept being retried hourly, alone, and flagged
        for s in empty:                                       #  the whole source degraded while 406 of 407 were fresh)
            if abs(d["syms"][s].get("eps") or PLACEHOLDER) >= PLACEHOLDER:   # never had a real estimate
                d["syms"][s]["none"] = True
    now = time.time()
    live = [s for s in syms if not (d["syms"].get(s) or {}).get("none")]
    fresh = sum(1 for s in live if now - float((d["syms"].get(s) or {}).get("ts", 0)) < FRESH_S)
    d["cov"] = [fresh, len(live)]
    if ok:
        d["nq_ok"], d["src"] = now, "nasdaq"
    if ok and live and fresh * 2 >= len(live):                # a handful of symbols must not make the whole card look current
        d["ts"] = now
    if ok or empty or bad:
        dates = [r["d"] for r in d["syms"].values() if r.get("d")]
        d["asof"] = max(dates) if dates else None
        _save(d)
    if (bad or (empty and not proven)) and not ok:
        HEALTH.fail("est_revisions", f"no estimate answered ({bad} failed, {len(empty)} empty)", every=DAY_S)
    elif ok:
        HEALTH.ok("est_revisions", fresh, every=DAY_S)
    return d


# ------------------------------------------------------------------ the view (pure: tested without a network)
def _dir(new: float, old: float) -> Tuple[int, Optional[float]]:
    """(direction, % change).  Tiny bases have no meaningful percentage: the sign of the change alone counts."""
    diff = new - old
    if abs(diff) < 0.005:
        return 0, 0.0
    if abs(old) < MIN_BASE:
        return (1 if diff > 0 else -1), None
    pct = diff / abs(old) * 100
    return (0 if abs(pct) < EPS_PCT else 1 if pct > 0 else -1), pct


def _baseline(sym: str, rec: Dict, hist: List, days: int, today: date) -> Tuple[Optional[float], str]:
    """Own snapshot of the same fiscal quarter if one is old enough, otherwise Nasdaq's own look-back."""
    cut = (today - timedelta(days=days)).isoformat()
    own = [x for x in hist or [] if x[0] <= cut and x[1] == rec.get("fq")]
    if own:
        return own[-1][2], "own"
    v = rec.get("wk" if days == 7 else "mo")
    return (v, "src") if v is not None else (None, "")


def view(d: Optional[Dict] = None) -> Dict:
    d = load() if d is None else d
    recs = {s: r for s, r in (d.get("syms") or {}).items() if r.get("eps") is not None and r.get("d")}
    asof = d.get("asof") or (max(r["d"] for r in recs.values()) if recs else None)
    if len(recs) < 10 or not asof:
        return {"available": False, "asof": asof, "first": d.get("first"), "n": len(recs)}
    today = date.fromisoformat(asof)
    cut = (today - timedelta(days=STALE_DAYS)).isoformat()
    cut_av = (today - timedelta(days=AV_STALE_DAYS)).isoformat()
    live = {s: r for s, r in recs.items() if r["d"] >= (cut_av if r.get("src") == "av" else cut)}
    n_av = sum(1 for r in live.values() if r.get("src") == "av")
    out: Dict = {"available": True, "asof": asof, "first": d.get("first"), "ts": d.get("ts"), "cov": d.get("cov"), "n": len(live),
                 "src": d.get("src") or "nasdaq", "n_av": n_av,
                 "n_all": len(recs), "days": (today - date.fromisoformat(d["first"])).days if d.get("first") else 0, "h": {}}
    for hz in HORIZONS:
        up, dn, flat, chg, own, src, rows = 0, 0, 0, [], 0, 0, []
        for s, r in live.items():
            base, how = _baseline(s, r, (d.get("hist") or {}).get(s), hz, today)
            if base is None:
                continue
            di, pct = _dir(r["eps"], base)
            up, dn, flat = up + (di > 0), dn + (di < 0), flat + (di == 0)
            own, src = own + (how == "own"), src + (how == "src")
            if pct is not None:
                chg.append(pct)
                if di and abs(base) >= MOVER_BASE and (r.get("n") or 0) >= MOVER_N:
                    rows.append({"sym": s, "fq": r["fq"], "old": base, "new": r["eps"], "pct": pct, "n": r.get("n")})
        n = up + dn + flat
        if not n:
            continue
        rows.sort(key=lambda x: -x["pct"])
        out["h"][hz] = {"n": n, "up": up, "dn": dn, "flat": flat, "up_pct": up / n * 100, "dn_pct": dn / n * 100, "net": (up - dn) / n * 100,
                        "med": median(chg) if chg else None, "own": own, "src": src,
                        "top": [x for x in rows[:5] if x["pct"] > 0], "low": [x for x in rows[::-1][:5] if x["pct"] < 0]}
    a, b = out["h"].get(7), out["h"].get(30)
    if a and b:
        gap = a["net"] - b["net"] * 7 / 30                    # this week's net share vs the 30-day pace per week
        out["speed"] = "steady" if abs(gap) < 2 else "up" if gap > 0 else "down"
    out["available"] = bool(out["h"])
    return out
