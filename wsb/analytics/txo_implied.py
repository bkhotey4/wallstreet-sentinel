"""台指選擇權隱含機率：用期交所每天公布的 TXO 結算價，讀出市場對加權指數在每個到期日的機率分布（2026-12-19，SK「繼續」那一輪的第 2 項）。

資料：期交所 OpenAPI「選擇權每日交易行情」https://openapi.taifex.com.tw/v1/DailyMarketReportOpt（只有最近一個交易日）。
  * 只用一般交易時段：盤後時段的結算價和未平倉全是空的（12-19 電腦端實測）。
  * 用「結算價」（SettlementPrice）不用收盤價：收盤價可能是好幾個小時前的成交（12-17 202612W4 38450 賣權收盤 875、結算 730），
    買賣價也常只有一邊（202703 只有 39/424 個履約價兩邊都有報價）；結算價是期交所每天每個履約價都給的官方價格，買權賣權一致。
  * 契約代碼：YYYYMM＝月選（第三個星期三到期）、YYYYMMWn＝第 n 個星期三到期的週選、YYYYMMFn＝第 n 個星期五到期的週選。
    到期日遇證交所休市日順延到下一個交易日；交易日數扣掉休市日（wsb.data.exchange_cal 的證交所休市表）。
  * 最後結算價＝到期日收盤前 30 分鐘加權指數的平均，所以到期時間取到期日 13:30；結算價是當天 13:45 的價格。
算法和美股那張卡一樣（wsb.analytics.implied_dist）：買賣權平價算遠期價和折現 → 價外選擇權反推隱含波動 → 平滑微笑曲線 →
  Breeden–Litzenberger 讀出到期時的機率分布。「現在的位置」取最近一個到期日的遠期價（13:45 的台指期位置）。
雲端常連不到期交所，所以由家裡電腦接力（tools.relay_seeds 每 3 小時）把精簡後的報價寫進 research_feed/txo_seed.json；
每天記一筆市場分布，到期後用加權指數收盤（近似最後結算價）對答案。統計描述，不是投資建議。"""
from __future__ import annotations

import json
import logging
import math
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..config import DATA_DIR
from . import implied_dist as ID

log = logging.getLogger(__name__)
TPE = ZoneInfo("Asia/Taipei")
FILE = DATA_DIR / "econ_txo_implied.json"                 # econ_* is kept by the site workflow's cache
LOG_FILE = DATA_DIR / "econ_txo_implied_log.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "txo_seed.json"
TTL = 3 * 3600
SESSION = "一般"
MIN_DAYS = 2.0                                            # a contract this close to expiry has no distribution left to read
MAX_DAYS = 200
KEEP_DAYS = 3 * 365
_CODE = re.compile(r"^(\d{4})(\d{2})(?:([WF])(\d))?$")


def _num(x) -> Optional[float]:
    try:
        v = float(str(x).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def expiry(code: str) -> Optional[date]:
    """Last trading day of a TXO contract code (monthly: 3rd Wednesday; Wn: n-th Wednesday; Fn: n-th Friday)."""
    m = _CODE.match(str(code).strip())
    if not m:
        return None
    y, mo, kind, n = int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4) or 3)
    wd = 4 if kind == "F" else 2
    d = date(y, mo, 1)
    first = d + timedelta(days=(wd - d.weekday()) % 7)
    out = first + timedelta(days=7 * (n - 1))
    return out if out.month == mo else None


def chain(rows: List[Dict]) -> Optional[Dict]:
    """TAIFEX rows → {'day': 'YYYY-MM-DD', 'c': {code: {'exp': iso, 'k': [[K, call, put, call_oi, put_oi], ...]}}} (regular session,
    settlement prices; a strike missing either side's settlement is left out)."""
    tx = [r for r in rows or [] if r.get("Contract") == "TXO" and r.get("TradingSession") == SESSION]
    if not tx:
        return None
    day = max(str(r.get("Date") or "") for r in tx)
    if not re.fullmatch(r"\d{8}", day):
        return None
    by: Dict[str, Dict[float, List[Optional[float]]]] = {}
    for r in tx:
        if str(r.get("Date")) != day:
            continue
        code = str(r.get("ContractMonth(Week)") or "").strip()
        k, st = _num(r.get("StrikePrice")), _num(r.get("SettlementPrice"))
        side = 0 if "買" in str(r.get("CallPut")) else 1 if "賣" in str(r.get("CallPut")) else None
        if not code or k is None or side is None or expiry(code) is None:
            continue
        x = by.setdefault(code, {}).setdefault(k, [None, None, 0.0, 0.0])
        x[side] = st
        x[2 + side] = _num(r.get("OpenInterest")) or 0.0
    out = {}
    hol = closed()
    for code, ks in by.items():
        k = [[kk, c, p, co, po] for kk, (c, p, co, po) in sorted(ks.items()) if c is not None and p is not None and c > 0 and p > 0]
        if len(k) >= 10:
            out[code] = {"exp": roll(expiry(code), hol).isoformat(), "k": k}
    if not out:
        return None
    return {"day": f"{day[:4]}-{day[4:6]}-{day[6:]}", "c": out}


def years(day: str, exp: str) -> float:
    """Settlement prices are 13:45 on `day`; the final settlement is the index average of 13:00–13:30 on `exp`."""
    a = datetime.fromisoformat(day).replace(hour=13, minute=45, tzinfo=TPE)
    b = datetime.fromisoformat(exp).replace(hour=13, minute=30, tzinfo=TPE)
    return (b - a).total_seconds() / 86400 / 365


def fit_one(c: Dict, day: str) -> Optional[Dict]:
    T = years(day, c["exp"])
    if T * 365 < MIN_DAYS or T * 365 > MAX_DAYS:
        return None
    q = {}
    for k, call, put, coi, poi in c["k"]:
        q[(float(k), "C")] = {"mid": float(call), "iv": 0.0, "oi": coi, "vol": 0.0, "theo": 0.0}
        q[(float(k), "P")] = {"mid": float(put), "iv": 0.0, "oi": poi, "vol": 0.0, "theo": 0.0}
    fd = ID.forward(q, 0.0, T)
    if not fd:
        return None
    F, D = fd
    pts = ID.smile(q, F, D, T, "mid")
    f = ID.fit(pts, F, T)
    if not f or f["wobble"] > ID.MAX_WOBBLE:
        return None
    f.update(mode="mid", D=D, root="TXO", day=c["exp"])
    return f


def closed() -> List[str]:
    """Taiwan weekday market holidays from the TWSE schedule the site already keeps (wsb.data.exchange_cal); [] when missing."""
    try:
        from ..data import exchange_cal as XC
        return sorted(XC.tw_closed())
    except Exception:  # noqa: BLE001
        return []


def sessions(a: date, b: date, hol: Optional[List[str]] = None) -> int:
    """Taiwan trading sessions after `a` up to `b`, TWSE holidays removed (12-19 PC check: Lunar New Year made 2/17 44 → 35)."""
    hol = closed() if hol is None else hol
    return max(1, int(np.busday_count(a + timedelta(days=1), b + timedelta(days=1), holidays=hol)))


def roll(d: date, hol: List[str]) -> date:
    """An expiry falling on a TWSE holiday moves to the next trading day."""
    while d.weekday() >= 5 or d.isoformat() in hol:
        d += timedelta(days=1)
    return d


def build(ch: Dict, twii: Optional[pd.Series] = None) -> Optional[Dict]:
    """Card/ledger data: every readable contract's distribution summary, referenced to the nearest contract's forward."""
    if not ch or not ch.get("c"):
        return None
    day = ch["day"]
    fits = {}
    for code, c in sorted(ch["c"].items(), key=lambda kv: kv[1]["exp"]):
        f = fit_one(c, day)
        if f:
            fits[code] = f
    if not fits:
        return None
    near = min(fits.values(), key=lambda f: f["T"])
    ref = float(near["F"])
    d0 = date.fromisoformat(day)
    hol = closed()
    rows = []
    for code, f in sorted(fits.items(), key=lambda kv: (kv[1]["day"], kv[0])):
        s = ID.summary(f, ref)
        n = sessions(d0, date.fromisoformat(f["day"]), hol)
        s.update(code=code, kind="月選" if len(code) == 6 else "週選", sessions=n, fwd_pct=round((f["F"] / ref - 1) * 100, 2))
        if twii is not None and len(twii) > 300:
            s["hist"] = ID.hist_odds(twii, n)
        rows.append(s)
    return {"day": day, "ref": round(ref, 2), "ref_code": next(k for k, f in fits.items() if f is near), "rows": rows,
            "curves": {r["code"]: ID.compact_cdf(fits[r["code"]], 41) for r in rows}}


def pick(v: Dict) -> List[Dict]:
    """What the card shows: the nearest weekly (≥ MIN_DAYS) and the monthly contracts out to ~3 months."""
    rows = v.get("rows") or []
    wk = [r for r in rows if r["kind"] == "週選"]
    mo = [r for r in rows if r["kind"] == "月選" and r["dte"] <= 100]
    out = ([min(wk, key=lambda r: r["dte"])] if wk else []) + mo[:3]
    return sorted(out, key=lambda r: r["dte"])


# ---------------------------------------------------------------- fetch / seed (PC relay) / cache
def _fetch() -> List[Dict]:
    from ..data import tw_opt_strikes as TOS
    return TOS._fetch()


def _load(p) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def _write(p, d: Dict) -> None:
    try:
        Path(p).write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except OSError:
        pass


def write_seed(path=SEED, fetch=None) -> Dict:
    """PC relay: fetch TAIFEX, keep the compact chain only (≈ 60 KB), write the seed."""
    ch = chain((fetch or _fetch)())
    if ch:
        ch.update(fetched=time.strftime("%Y-%m-%d %H:%M"), ts=time.time())
        _write(path, ch)
    return ch or {}


def refresh(force: bool = False, fetch=None) -> Dict:
    """The newer of: a direct fetch (cloud often blocked; at most every TTL) and the PC's seed."""
    d = _load(FILE)
    if force or time.time() - float(d.get("ts_try") or 0) >= TTL:
        d["ts_try"] = time.time()
        try:
            ch = chain((fetch or _fetch)())
        except Exception as e:  # noqa: BLE001
            log.info("TXO chain: %s", e if str(e) else type(e).__name__)
            ch = None
        if ch:
            d.update(ch, ts=time.time(), fetched=time.strftime("%Y-%m-%d %H:%M"))
        _write(FILE, d)
    return load(d)


def load(d: Optional[Dict] = None) -> Dict:
    d = d if d is not None else _load(FILE)
    s = _load(SEED)
    if s.get("c") and str(s.get("day") or "") > str(d.get("day") or ""):
        return s
    return d if d.get("c") else s


# ---------------------------------------------------------------- ledger and scoring
def record(v: Dict, today: Optional[date] = None) -> Dict:
    """One row per (TAIFEX data day, contract) for the contracts the card shows; the same day's later build overwrites."""
    lg = _load(LOG_FILE)
    rows = {(r["d"], r["h"]): r for r in lg.get("rows") or []}
    for s in pick(v):
        rows[(v["day"], s["code"])] = {"d": v["day"], "u": "TXO", "h": s["code"], "exp": s["day"], "ref": v["ref"], "q": s["q"], "p": s["p"]}
    cut = ((today or date.today()) - timedelta(days=KEEP_DAYS)).isoformat()
    lg["rows"] = sorted((r for r in rows.values() if r["d"] >= cut), key=lambda r: (r["d"], r["h"]))
    _write(LOG_FILE, lg)
    return lg


def calibration(twii: Optional[pd.Series], today: Optional[date] = None, lg: Optional[Dict] = None) -> Dict:
    """Matured readings: how many TAIEX closes on the expiry day landed inside the market's 90 % / 50 % ranges."""
    lg = lg if lg is not None else _load(LOG_FILE)
    if twii is None or not len(twii):
        return {"n": 0, "pending": len(lg.get("rows") or [])}
    one = ID.calibration(lg, {"TXO": twii}, today or date.today())
    n = sum(o["n"] for o in one.values())
    out = {"n": n, "pending": sum(1 for r in lg.get("rows") or [] if r["exp"] >= (today or date.today()).isoformat())}
    if n:
        out.update(in90=sum(o["in90"] for o in one.values()), in50=sum(o["in50"] for o in one.values()),
                   below_med=sum(o["below_med"] for o in one.values()))
    return out


def _twii(eng) -> Optional[pd.Series]:
    try:
        s = eng.market.series("^TWII").dropna()
        return s if len(s) else None
    except Exception:  # noqa: BLE001
        return None


def view(eng, today: Optional[date] = None, write: bool = True) -> Optional[Dict]:
    tw = _twii(eng)
    ch = refresh() if write else load()
    v = build(ch, tw)
    if not v:
        return None
    v["fetched"], v["ts"] = ch.get("fetched"), ch.get("ts")
    v["show"] = pick(v)
    if write:
        record(v, today)
    v["cal"] = calibration(tw, today)
    try:                                                  # same horizon in New York: SPX 1-month odds from the US card
        spx = ((ID.load().get("u") or {}).get("_SPX") or {}).get("hz", {}).get("30")
        v["spx30"] = spx
    except Exception:  # noqa: BLE001
        v["spx30"] = None
    return v
