"""重大事件的市場定價：FOMC、CPI、非農公布那一天，標普 500 選擇權押「當天會動多大」，跟過去同類事件實際動多大比，
公布後自動對答案（2026-12-18，SK「繼續」後選的下一批第 1 項）。

怎麼從選擇權讀出「事件那一天」：
  每個到期日的價平隱含波動 σ 和到期時間 T（年）→ 總變異數 w = σ²·T（wsb.analytics.implied_dist 存的 term）。
  標普每天都有到期（SPXW），所以「事件前一天收盤到期」和「事件當天收盤到期」相減，就是市場給事件那一個交易日的變異數。
  平常日子的變異數：未來 45 天內、區間裡沒有任何重大事件的相鄰到期日，每個交易日的遠期變異數取中位數。
  事件日變異數 = (w_後 − w_前) − 平常日變異數 ×（區間交易日數 − 1）；比平常還小就當作平常（市場沒有多收保險費）。
  當天平均漲跌幅（不分方向）= 日標準差 × √(2/π)；當天漲跌超過 1% 的機率 = 常態雙尾。
  這是風險中性的數字（含保險費），常態近似會把極端日子算得偏少；它描述市場怎麼定價，不是預測方向。
歷史對照：wsb.analytics.event_clock.move_stats（1995 年起與近 3 年，同類事件當天標普收盤對收盤的平均漲跌幅、≥1% 的比例）。
對答案：公布前最後一次讀到的定價記一筆（data_cache/econ_event_odds_log.json），公布後用實際收盤算：實際 ÷ 市場預期、
「漲跌超過 1%」機率的 Brier 分數，跟「一律報近 3 年歷史比例」比。統計描述，不是投資建議。"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..config import DATA_DIR

log = logging.getLogger(__name__)
LOG_FILE = DATA_DIR / "econ_event_odds_log.json"         # econ_* is kept by the site workflow's cache
ET = ZoneInfo("America/New_York")
EVENTS = (("fomc", "FOMC 利率決議", "FOMC decision", (14, 0)), ("cpi", "CPI 消費者物價", "CPI", (8, 30)),
          ("nfp", "非農就業", "Jobs report", (8, 30)))
AHEAD_D = 50                     # events this far out (SPXW dailies reach ~7 weeks; 12-18: the next FOMC was 40 days out)
BASE_D = 45                      # expiries this far out feed the ordinary-day variance
MIN_BASE = 3                     # event-free intervals needed for the ordinary-day estimate
KEEP_DAYS = 3 * 365
SQ2PI = math.sqrt(2 / math.pi)
MED = 0.6745                     # median |z| of a normal: the market's median absolute move = 0.6745 σ
SAME = 1.15                      # event-day sd below this × an ordinary day: "about the same as usual"


def _ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def term_points(one: Dict) -> List[Tuple[date, float, float]]:
    """[(expiry day, T years, total variance σ²T)] sorted by day, total variance forced non-decreasing."""
    pts = []
    for day, (T, atm) in sorted((one.get("term") or {}).items()):
        if T > 0 and atm and atm > 0:
            pts.append((date.fromisoformat(day), float(T), float(atm) ** 2 * float(T)))
    return pts


_HOL: Dict[Tuple[int, int], List[str]] = {}


def _holidays(y0: int, y1: int) -> List[str]:
    if (y0, y1) not in _HOL:
        try:
            from ..data.exchange_cal import us_holidays
            _HOL[(y0, y1)] = sorted(us_holidays(y0, y1))
        except Exception:  # noqa: BLE001
            _HOL[(y0, y1)] = []
    return _HOL[(y0, y1)]


def sessions(a: date, b: date) -> int:
    """NYSE sessions in (a, b] (12-18 PC check: 12-24 → 12-28 is one session, not two)."""
    return int(np.busday_count(a + timedelta(days=1), b + timedelta(days=1), holidays=_holidays(a.year, b.year + 1)))


def base_var(pts: List[Tuple[date, float, float]], events: List[date], today: date) -> Optional[float]:
    """Median forward variance per session between neighbouring expiries with no event (of any kind) in between."""
    xs = []
    for (d1, _t1, w1), (d2, _t2, w2) in zip(pts, pts[1:]):
        if (d2 - today).days > BASE_D:
            break
        n = sessions(d1, d2)
        if n < 1 or w2 <= w1 or any(d1 < e <= d2 for e in events):
            continue
        xs.append((w2 - w1) / n)
    return float(np.median(xs)) if len(xs) >= MIN_BASE else None


def event_move(pts: List[Tuple[date, float, float]], day: date, base: float, today: date, others: List[date]) -> Optional[Dict]:
    """The session `day` (a release before the close moves that session's close): variance from the expiry before it to
    the first expiry on/after it, minus the ordinary sessions in between."""
    prev = [p for p in pts if p[0] < day]
    nxt = [p for p in pts if p[0] >= day]
    if not nxt:
        return None
    d1, w1 = (prev[-1][0], prev[-1][2]) if prev else (today, 0.0)
    d2, w2 = nxt[0][0], nxt[0][2]
    n = sessions(d1, d2)
    if n < 1 or (d2 - day).days > 4:                      # no expiry close behind the event: cannot isolate it
        return None
    ev = (w2 - w1) - base * (n - 1)
    var = max(ev, base)
    sd = math.sqrt(var)
    return {"sd": sd, "exp_abs": sd * SQ2PI * 100, "med_abs": sd * MED * 100, "p1": 2 * (1 - _ncdf(0.01 / sd)), "prem": math.sqrt(var / base),
            "base_abs": math.sqrt(base) * SQ2PI * 100, "from": d1.isoformat(), "to": d2.isoformat(), "n": n,
            "shared": [o.isoformat() for o in others if d1 < o <= d2 and o != day]}


def _asof(one: Dict) -> Optional[datetime]:
    try:
        return datetime.strptime(str(one.get("asof")), "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def upcoming(dates: Dict[str, List[str]], now: datetime) -> List[Dict]:
    out = []
    for key, zh, en, (hh, mm) in EVENTS:
        for x in dates.get(key) or []:
            t = datetime.fromisoformat(x).replace(hour=hh, minute=mm, tzinfo=ET)
            if now < t <= now + timedelta(days=AHEAD_D):
                out.append({"key": key, "zh": zh, "en": en, "day": x, "t": t})
    out.sort(key=lambda e: e["t"])
    return out


def build(one: Optional[Dict], dates: Dict[str, List[str]], hist: Dict[str, Dict], now: Optional[datetime] = None) -> Dict:
    """one = implied_dist's _SPX reading; dates = {key: [YYYY-MM-DD]}; hist = {key: {"all": move_stats, "recent": …}}."""
    now = now or datetime.now(timezone.utc)
    asof = _asof(one or {}) or now
    today = asof.astimezone(ET).date()
    pts = term_points(one or {})
    evs = upcoming(dates, asof)
    all_ev = sorted({date.fromisoformat(x) for k in dates for x in dates.get(k) or []
                     if today <= date.fromisoformat(x) <= today + timedelta(days=BASE_D + 10)})
    base = base_var(pts, all_ev, today) if pts else None
    rows = []
    for e in evs:
        m = event_move(pts, date.fromisoformat(e["day"]), base, today, all_ev) if base else None
        h = hist.get(e["key"]) or {}
        rows.append({**{k: v for k, v in e.items() if k != "t"}, "t": e["t"].isoformat(), "mkt": m,
                     "recent": h.get("recent"), "all": h.get("all")})
    return {"rows": rows, "base_abs": math.sqrt(base) * SQ2PI * 100 if base else None, "asof": asof.strftime("%Y-%m-%d %H:%M UTC"),
            "n_term": len(pts)}


# ---------------------------------------------------------------- ledger and scoring
def _load() -> Dict:
    try:
        d = json.loads(LOG_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: Dict) -> None:
    try:
        tmp = LOG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(LOG_FILE)
    except OSError as e:
        log.warning("event odds log not saved: %s", e)


def record(lg: Dict, v: Dict) -> None:
    """Keep the last reading taken before the release (later builds overwrite earlier ones; after the release: frozen)."""
    asof = v["asof"]
    for r in v["rows"]:
        m = r.get("mkt")
        if not m:
            continue
        t = datetime.fromisoformat(r["t"]).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if asof >= t:
            continue
        k = f'{r["key"]}|{r["day"]}'
        if (lg.get(k) or {}).get("act") is not None:
            continue
        rec = r.get("recent") or {}
        lg[k] = {"key": r["key"], "day": r["day"], "asof": asof, "exp_abs": round(m["exp_abs"], 3), "p1": round(m["p1"], 4),
                 "prem": round(m["prem"], 3), "base_abs": round(m["base_abs"], 3),
                 "hist_abs": round(rec["mean"], 3) if rec.get("mean") is not None else None,
                 "hist_p1": round(rec["big"] / 100, 4) if rec.get("big") is not None else None}


def resolve(lg: Dict, spx: pd.Series, today: date) -> None:
    s = spx.dropna() if spx is not None else pd.Series(dtype=float)
    for k, x in list(lg.items()):
        if x.get("act") is not None or x["day"] >= today.isoformat() or not len(s):
            continue
        d = pd.Timestamp(x["day"])
        if d not in s.index:
            if (pd.Timestamp(today) - d).days > 7:
                del lg[k]                                    # never traded that day (holiday) or no data: drop
            continue
        i = s.index.get_loc(d)
        if i < 1:
            continue
        x["act"] = round(float(s.iloc[i] / s.iloc[i - 1] - 1) * 100, 3)
    lo = (today - timedelta(days=KEEP_DAYS)).isoformat()
    for k in [k for k, x in lg.items() if x["day"] < lo]:
        del lg[k]


def stats(lg: Dict) -> Dict:
    done = [x for x in lg.values() if x.get("act") is not None]
    out: Dict = {"n": len(done), "pending": sum(1 for x in lg.values() if x.get("act") is None)}
    if not done:
        return out
    a = np.array([abs(x["act"]) for x in done])
    e = np.array([x["exp_abs"] for x in done])
    big = (a >= 1.0).astype(float)
    p = np.array([x["p1"] for x in done])
    hp = [x.get("hist_p1") for x in done]
    out.update({"act_abs": round(float(a.mean()), 2), "exp_abs": round(float(e.mean()), 2), "ratio": round(float(a.mean() / e.mean()), 2),
                "beat": int((a > e).sum()), "hits": int(((p >= 0.5) == (big > 0)).sum()), "base_no": int((big == 0).sum()), "brier": round(float(np.mean((p - big) ** 2)), 3),
                "brier_hist": round(float(np.mean([(h - b) ** 2 for h, b in zip(hp, big) if h is not None])), 3)
                if any(h is not None for h in hp) else None,
                "recent": sorted(done, key=lambda x: x["day"], reverse=True)[:8]})
    return out


# BLS official schedule (12-18 read on the PC from bls.gov/schedule/news_release/empsit.htm and cpi.htm; BLS notes dates
# can change).  Fallback only: on 12-18 neither FRED (ends 12-10 / 12-04) nor Nasdaq (no rows yet for 01-08 / 01-13) had
# January's releases, so the card called the 01-27 FOMC "the next event".  Extend when BLS posts more of 2027.
BLS_DATES = {"nfp": ["2027-01-08", "2027-02-05"], "cpi": ["2027-01-13", "2027-02-11"]}


def calendar_dates() -> Dict[str, List[str]]:
    """Upcoming CPI / jobs / FOMC days from the Nasdaq economic calendar cache (data_cache/econ_days.json, 45 days ahead)
    and the Fed's own meeting calendar (econ_fomc.json).  12-18: FRED's release-date list ended at 12-10 (CPI) and 12-04
    (jobs), so without this the card had no upcoming events at all."""
    out: Dict[str, List[str]] = {"fomc": [], "cpi": list(BLS_DATES["cpi"]), "nfp": list(BLS_DATES["nfp"])}
    try:
        from ..data import econcal as EC
        from . import macro_events as ME
        for e in ME.all_events(EC.load()):
            if e.get("key") in out and e.get("date"):
                out[e["key"]].append(str(e["date"]))
        for m in EC._fomc_cached():
            dd = m.get("date") if isinstance(m, dict) else None
            if dd:
                out["fomc"].append(str(dd)[:10])
    except Exception as e:  # noqa: BLE001
        log.info("event odds calendar dates: %s", e)
    return out


def view(eng, now: Optional[datetime] = None) -> Optional[Dict]:
    """Card data: reads the implied-dist file and the release dates, writes the ledger (call once per site build)."""
    from . import event_clock as CLK
    from . import implied_dist as ID
    now = now or datetime.now(timezone.utc)
    one = (ID.load().get("u") or {}).get("_SPX")
    d = CLK.load()
    dates = {k: CLK.dates_for(eng, k, d) for k, *_ in EVENTS}
    for k, extra in calendar_dates().items():               # FRED lists next year's CPI/jobs dates late; Nasdaq has the next 45 days
        dates[k] = sorted(set(dates.get(k) or []) | set(extra))
    try:
        spx = eng.market.series("^GSPC").dropna()
    except Exception:  # noqa: BLE001
        spx = pd.Series(dtype=float)
    today_s = now.astimezone(ET).date().isoformat()
    hist = {}
    if len(spx) > 500:
        for k in dates:
            past = [x for x in dates[k] if x < today_s]
            hist[k] = {"all": CLK.move_stats(spx, past, "1995-01-01"), "recent": CLK.move_stats(spx, past, f"{now.year - 3}-01-01")}
    v = build(one, dates, hist, now)
    lg = _load()
    record(lg, v)
    resolve(lg, spx, now.astimezone(ET).date())
    _save(lg)
    v["stats"] = stats(lg)
    return v if (v["rows"] or v["stats"].get("n")) else None


def load_stats() -> Dict:
    return stats(_load())
