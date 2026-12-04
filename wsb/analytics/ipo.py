"""IPO 觀察 — where each listing candidate is in the process, when it is likely to list (from the timing of past cases,
not a fixed rule), what its prospectus says, and how past IPOs actually did after listing.

US timing: among operating-company IPOs priced in the data window, the days from the first public S-1 / F-1 to the 424B4,
and from the last amendment before pricing to the 424B4 (25th / 50th / 75th percentile).  A pending filer's window is its
first public filing + those percentiles; past the 75th it is "slower than most" (many such filings are later withdrawn).
After listing (offer price from the 424B4): first-day close vs the offer, 60 / 120 trading days from the first close vs
the S&P 500, today vs the offer, and the ±5 trading days around the lock-up expiry (offer date + lock-up days, 180 when the
prospectus does not say) vs the S&P 500; also split by the money raised (>= US$100 million vs smaller), since the many
tiny Nasdaq Capital Market / NYSE American listings dominate the plain medians.  Taiwan: dates are in the 公開申購公告; after listing the first close vs 承銷價,
20 trading days vs 承銷價 and 60 days vs the TAIEX.  Descriptive statistics, not a forecast or advice."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

ACTIVE_DAYS = 270
LOCK = 180
STAGE_DAYS = 21            # an 8-A12B / EFFECT older than this, still unpriced, no longer means "within days"
STAB = 30                  # days of the underwriters' stabilization / over-allotment window (the usual greenshoe term)
BIG_RAISE = 100.0          # US$ million raised in the IPO (offer price × shares offered on the 424B4 cover)


def _d(s: Optional[str]) -> Optional[date]:
    try:
        return date.fromisoformat(str(s)[:10]) if s else None
    except ValueError:
        return None


def _pct(v: List[float]) -> Optional[Dict]:
    if len(v) < 5:
        return None
    a = np.asarray(v, dtype=float)
    return {"p25": float(np.percentile(a, 25)), "med": float(np.median(a)), "p75": float(np.percentile(a, 75)), "n": len(a)}


def _trading(d: date) -> date:
    """The next NYSE trading day on or after d (an IPO prices and lists on a trading day; 11-17: "約 11-21" was a Saturday)."""
    from ..data.exchange_cal import us_open
    for _ in range(7):
        if us_open(d):
            return d
        d += timedelta(days=1)
    return d


def _first_bar(s: pd.Series, d: date) -> Optional[int]:
    """Index of the first close on/after the day before the 424B4 date (the IPO usually trades the day the final
    prospectus is filed or the day before)."""
    s = s.dropna()
    if s.empty:
        return None
    i = int(s.index.searchsorted(pd.Timestamp(d - timedelta(days=1))))
    return i if i < len(s) and (s.index[i].date() - d).days <= 7 else None


def _ret(s: pd.Series, i: int, j: int) -> Optional[float]:
    return float(s.iloc[j] / s.iloc[i] - 1) * 100 if 0 <= i < len(s) and 0 <= j < len(s) else None


def _bench(b: Optional[pd.Series], a: pd.Timestamp, z: pd.Timestamp) -> Optional[float]:
    if b is None or b.empty:
        return None
    b = b.dropna()
    i, j = b.index.searchsorted(a), b.index.searchsorted(z, side="right") - 1
    return float(b.iloc[j] / b.iloc[i] - 1) * 100 if 0 <= i < len(b) and 0 <= j < len(b) and j >= i else None


def after_listing(s: pd.Series, d: date, offer: Optional[float], bench: Optional[pd.Series], lock: int, today: date) -> Optional[Dict]:
    s = s.dropna()
    i = _first_bar(s, d)
    if i is None:
        return None
    t0 = s.index[i]
    out: Dict = {"first": str(t0.date()), "close1": float(s.iloc[i]), "now": float(s.iloc[-1]), "days": len(s) - 1 - i}
    if offer:
        out["day1"] = (s.iloc[i] / offer - 1) * 100
        out["vs_offer"] = (s.iloc[-1] / offer - 1) * 100
    for n in (60, 120):
        if i + n < len(s):
            r, b = _ret(s, i, i + n), _bench(bench, t0, s.index[i + n])
            out[f"x{n}"] = r - b if r is not None and b is not None else None
    # 穩價期（greenshoe window, 11-17）：承銷商可在約 30 天內在市場買回股票撐價格；結束後就沒有這個支撐
    se = t0.date() + timedelta(days=STAB)
    out["stab_end"] = str(se)
    if offer:
        w = s.iloc[i:][s.index[i:] <= pd.Timestamp(se)]
        a = s[(s.index > pd.Timestamp(se)) & (s.index <= pd.Timestamp(se + timedelta(days=30)))]
        out["below_in"] = bool(len(w) and (w < offer).any())
        if today > se + timedelta(days=30) and len(a):
            out["below_after"] = bool((a < offer).any())
    ld = t0.date() + timedelta(days=lock)
    out["lock"] = str(ld)
    k = int(s.index.searchsorted(pd.Timestamp(ld)))
    if k + 5 < len(s) and k - 5 >= 0:
        r, b = _ret(s, k - 5, k + 5), _bench(bench, s.index[k - 5], s.index[k + 5])
        out["lockx"] = r - b if r is not None and b is not None else None
    return out


LISTED_GAP_DAYS = 90            # same rule as ipo_data.listed_already, on the saved record


def listed_long_ago(f: Dict) -> bool:
    """Already trading: SEC shows an exchange for the company and its exchange registration (8-A12B) is months older than
    its newest registration statement, so that S-1 is a resale or follow-on (MapLight, 2026-11-19).  A company still on the
    way to its IPO has no exchange in the SEC record (Anthropic had none two days before listing)."""
    a12, last = _d(f.get("a12")), _d(f.get("last"))
    return bool(f.get("exchanges") and a12 and last and (last - a12).days > LISTED_GAP_DAYS)


def us_view(d: Dict, px: pd.DataFrame, spx: Optional[pd.Series], today: date) -> Dict:
    fl = ((d.get("us") or {}).get("filers") or {})
    ipo = [{"cik": c, **f} for c, f in fl.items() if f.get("kind") == "ipo"]
    priced = [f for f in ipo if f.get("priced")]
    t_first = [(_d(f["priced"]) - _d(f["s1"])).days for f in priced if _d(f.get("s1")) and _d(f["priced"]) >= _d(f["s1"])]
    t_last = [(_d(f["priced"]) - _d(f["last_pre"])).days for f in priced if _d(f.get("last_pre"))]
    tf, tl = _pct(t_first), _pct(t_last)
    # days from the exchange registration (8-A12B) to pricing, from IPOs already priced (11-17)
    t_a12 = [(_d(f["priced"]) - _d(f["a12"])).days for f in priced if _d(f.get("a12")) and _d(f["priced"]) >= _d(f["a12"])]
    ta = _pct(t_a12)
    t_eff = [(_d(f["priced"]) - _d(f["eff"])).days for f in priced if _d(f.get("eff")) and _d(f["priced"]) >= _d(f["eff"])]
    te = _pct(t_eff)
    lo_act = (today - timedelta(days=ACTIVE_DAYS)).isoformat()
    pend, other = [], 0
    for f in ipo:
        if f.get("priced") or f.get("rw") or not f.get("s1") or f.get("last", "") < lo_act or listed_long_ago(f):
            continue
        cv = f.get("cover") or {}
        if not cv.get("exchange"):
            other += 1
            continue
        since = (today - _d(f["s1"])).days
        row = {"cik": f["cik"], "name": f.get("name"), "sicd": f.get("sicd"), "foreign": f.get("foreign"), "drs": f.get("drs"),
               "s1": f["s1"], "last": f.get("last"), "amends": f.get("amends", 0), "since": since, "exchange": cv.get("exchange"),
               "symbol": cv.get("symbol"), "lo": cv.get("lo"), "hi": cv.get("hi"), "shares": cv.get("shares"), "lockup": cv.get("lockup"),
               "acc": (f.get("doc") or {}).get("acc"), "fin": f.get("fin"),
               **{k: cv.get(k) for k in ("gs_shares", "gs_days", "pp", "pp_total", "ioi_usd", "vote_ctrl", "sell_shares") if cv.get(k) is not None}}
        if tf:
            row["win_lo"] = str(_d(f["s1"]) + timedelta(days=int(tf["p25"])))
            row["win_hi"] = str(_d(f["s1"]) + timedelta(days=int(tf["p75"])))
            row["slow"] = since > tf["p75"]
        if cv.get("lo") and tl:
            row["near"] = str(_trading(_d(f["last"]) + timedelta(days=int(tl["med"]))))
        # the latest step and its own past wait: EFFECT (SEC declared the S-1 effective → prices that evening or the next
        # day) is closer than the 8-A12B exchange registration, so each uses its own distribution (11-17)
        is_eff = bool(f.get("eff") and f.get("eff") >= (f.get("a12") or ""))
        late = f.get("eff") if is_eff else f.get("a12")
        dist = (te if is_eff else ta) or ta
        med = int(dist["med"]) if dist else 1
        # only a fresh step counts: filed in the last STAGE_DAYS days, no earlier than 3 days before the latest amendment,
        # the usual wait not run out (past the 75th percentile with no 424B4 = stalled), and the estimate not gone by
        # (11-17: 26 old 8-A12Bs, then 11 dates already past, were all listed as "即將定價")
        fresh = (late and (today - _d(late)).days <= STAGE_DAYS and _d(late) >= _d(f.get("last") or late) - timedelta(days=3)
                 and (not dist or (today - _d(late)).days <= int(dist["p75"]) + 2)
                 and _trading(_d(late) + timedelta(days=med)) >= today)
        if fresh:                                       # registered on the exchange / declared effective: days, not weeks
            row["near"] = str(_trading(_d(late) + timedelta(days=med)))
            if dist:
                row["near_lo"] = str(_trading(max(today, _d(late) + timedelta(days=int(dist["p25"])))))
                row["near_hi"] = str(_trading(_d(late) + timedelta(days=int(dist["p75"]))))
            row["stage"] = "SEC 已宣告生效" if is_eff else "已向交易所登記股票"
            row["stage_n"] = dist["n"] if dist else 0
            row["stage_med"], row["stage_p25"], row["stage_p75"] = (dist["med"], dist["p25"], dist["p75"]) if dist else (None, None, None)
        fl_ = f.get("fwp_list") or {}
        if fl_.get("list") and fl_["list"] >= today.isoformat():   # the company's own timetable beats any estimate (11-17)
            row["near"], row["listing"] = str(_trading(_d(fl_["list"]) - timedelta(days=1))), fl_["list"]
            row["stage"], row["stage_src"] = "公司公布的時間表", fl_
            row.pop("near_lo", None), row.pop("near_hi", None)
        pend.append(row)
    pend.sort(key=lambda r: r["last"], reverse=True)               # price range set first (closest to pricing), then newest
    pend.sort(key=lambda r: 0 if r.get("lo") else 1)
    pend.sort(key=lambda r: 0 if r.get("stage") else 1)              # registered on the exchange: closest of all
    done = []
    for f in priced:
        sym = (f.get("tickers") or [None])[0] or (f.get("cover") or {}).get("symbol")
        rec = {"name": f.get("name"), "sym": sym, "priced": f["priced"], "offer": f.get("offer"), "sicd": f.get("sicd"),
               "lockup": (f.get("cover") or {}).get("lockup") or LOCK,
               "raise": f["offer"] * f["offer_shares"] / 1e6 if f.get("offer") and f.get("offer_shares") else None}
        if f.get("final") and f.get("offer"):           # the 424B4's own deal numbers, for the folded 承銷結構 under the row
            rec["final"] = f["final"]
        if sym and sym in px.columns:
            a = after_listing(px[sym], _d(f["priced"]), f.get("offer"), spx, rec["lockup"], today)
            if a:
                rec.update(a)
        done.append(rec)
    done.sort(key=lambda r: r["priced"], reverse=True)
    st = stats_us(done)
    st["big"] = stats_us([r for r in done if (r.get("raise") or 0) >= BIG_RAISE])
    st["small"] = stats_us([r for r in done if r.get("raise") is not None and r["raise"] < BIG_RAISE])
    soon = [r for r in done if r.get("lock") and today.isoformat() <= r["lock"] <= (today + timedelta(days=30)).isoformat()]
    covers_left = sum(1 for f in fl.values() if f.get("kind") == "ipo" and not f.get("priced") and not f.get("rw") and f.get("doc")
                      and f.get("last", "") >= lo_act and f.get("cover_acc") != f["doc"].get("acc"))
    filling = (not fl or any("kind" not in f for f in fl.values()) or (d.get("us") or {}).get("disc_to", "") < str(today - timedelta(days=3))
               or covers_left > 20)
    return {"pending": pend, "other": other, "filling": filling, "recent": [r for r in done if r["priced"] >= (today - timedelta(days=120)).isoformat()],
            "n_priced": len(priced), "t_first": tf, "t_last": tl, "t_a12": ta, "stats": st, "lock_soon": sorted(soon, key=lambda r: r["lock"]),
            "from": min((f["priced"] for f in priced), default=None)}


def _share(v: List[float]) -> Optional[float]:
    return float(np.mean([x > 0 for x in v]) * 100) if v else None


def stats_us(done: List[Dict]) -> Dict:
    g = lambda k: [r[k] for r in done if r.get(k) is not None]  # noqa: E731
    out: Dict = {}
    for k in ("day1", "x60", "x120", "vs_offer", "lockx"):
        v = g(k)
        out[k] = {"n": len(v), "med": float(np.median(v)), "pos": _share(v)} if len(v) >= 10 else None
    # 穩價期（11-17）：只算穩價期與之後 30 天都已經走完的案子，比較「期間」和「結束後」跌破發行價的比例
    both = [r for r in done if r.get("below_after") is not None and r.get("below_in") is not None]
    if len(both) >= 10:
        out["stab"] = {"n": len(both), "in": sum(r["below_in"] for r in both) / len(both) * 100,
                       "after": sum(r["below_after"] for r in both) / len(both) * 100,
                       "held_then_broke": sum((not r["below_in"]) and r["below_after"] for r in both) / len(both) * 100}
    return out


def tw_view(d: Dict, px: pd.DataFrame, twii: Optional[pd.Series], today: date) -> Dict:
    tw = d.get("tw") or {}
    rows = {(r["code"], r.get("list")): r for y in (tw.get("public") or {}).values() for r in y.get("rows", [])}
    esb = (tw.get("esb") or {}).get("rows") or {}
    fin = tw.get("fin") or {}
    lg = tw.get("apply_log") or {}
    t = today.isoformat()
    up, past, cancelled = [], [], []
    for r in rows.values():
        if r.get("cancel"):
            # 取消公開抽籤 (the exchange's own column): 宏偉 and 耐特 were pulled 11/09–11/10 for too few auction bids, yet the
            # card went on naming them as 「即將掛牌 11-19」 (Gemini SITE-3, 2026-11-20).  Neither upcoming nor a past listing.
            cancelled.append(dict(r))
            continue
        rec = dict(r)
        e = esb.get(r["code"]) or {}
        f = {k: v for k, v in (fin.get(r["code"]) or {}).items() if k != "ts"}
        if e.get("avg") and r.get("price"):
            rec["esb_avg"], rec["disc"] = e["avg"], (r["price"] / e["avg"] - 1) * 100
        if f:
            rec["fin"] = f
        if lg.get(r["code"]) and r.get("list"):
            rec["wait"] = (_d(r["list"]) - _d(lg[r["code"]]["apply"])).days
        if (r.get("list") or "") >= t:
            up.append(rec)
            continue
        sym = f"{r['code']}.{'TWO' if r['mk'] == '初上櫃' else 'TW'}"
        if sym in px.columns and r.get("price"):
            s = px[sym].dropna()
            i = _first_bar(s, _d(r["list"]) + timedelta(days=1)) if r.get("list") else None
            if i is not None:
                rec["day1"] = (s.iloc[i] / r["price"] - 1) * 100
                if i + 20 < len(s):
                    rec["d20"] = (s.iloc[i + 20] / r["price"] - 1) * 100
                if i + 60 < len(s):
                    a, b = _ret(s, i, i + 60), _bench(twii, s.index[i], s.index[i + 60])
                    rec["x60"] = a - b if a is not None and b is not None else None
                rec["vs_offer"] = (s.iloc[-1] / r["price"] - 1) * 100
        past.append(rec)
    up.sort(key=lambda r: r.get("list") or "")
    past.sort(key=lambda r: r.get("list") or "", reverse=True)
    listed = {r["code"] for r in rows.values()}
    applying = []
    for c, e in esb.items():
        if not e.get("apply") or c in listed:
            continue
        f = {k: v for k, v in (fin.get(c) or {}).items() if k != "ts"}
        applying.append({"code": c, "name": e["name"], "apply": e["apply"], "to": e.get("to"), "avg": e.get("avg"),
                         "since": (today - _d(e["apply"])).days, **({"fin": f} if f else {})})
    applying.sort(key=lambda r: r["apply"])
    g = lambda k: [r[k] for r in past if r.get(k) is not None]  # noqa: E731
    st = {k: ({"n": len(g(k)), "med": float(np.median(g(k))), "pos": _share(g(k))} if len(g(k)) >= 10 else None)
          for k in ("day1", "d20", "x60", "vs_offer")}
    wins = [r["win"] for r in past if r.get("win")]
    waits = _pct([r["wait"] for r in past if r.get("wait") is not None])
    return {"upcoming": up, "past": past, "cancelled": cancelled, "applying": applying, "stats": st, "win_med": float(np.median(wins)) if wins else None,
            "wait": waits, "from": min((r["list"] for r in past if r.get("list")), default=None)}


def build(eng=None, today: Optional[date] = None) -> Optional[Dict]:
    from ..data import ipo_data as I
    d = I.load()
    if not d:
        return None
    today = today or date.today()
    px = I.load_px()

    def ser(t):
        try:
            return eng.market.series(t) if eng is not None else None
        except Exception:  # noqa: BLE001
            return None
    out = {"us": us_view(d, px, ser("^GSPC"), today), "tw": tw_view(d, px, ser("^TWII"), today), "asof": today.isoformat()}
    if d.get("ts"):                                  # when SEC / TWSE / TPEx were last read (待辦 #163)
        from datetime import datetime, timezone, timedelta as _td
        out["fetched"] = datetime.fromtimestamp(float(d["ts"]), timezone(_td(hours=8))).strftime("%Y-%m-%d %H:%M")
    try:
        from ..ai import ipo_ai
        ai = ipo_ai.load()
        for r in out["us"]["pending"]:
            if r.get("acc") and r["acc"] in ai:
                r["ai"] = ai[r["acc"]]
    except Exception:  # noqa: BLE001
        pass
    return out
