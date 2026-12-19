"""市場用錢押的機率：選擇權整條報價曲線換算的漲跌分布（2026-12-17，SK：「繼續優化，朝向華爾街金融分析情報預判的工具」）。

華爾街交易台每天看的「市場隱含機率」：同一個到期日、所有履約價的選擇權價格，合起來就是市場對到期時價格的一整條
機率分布（Breeden–Litzenberger：賣權價格對履約價的斜率 = 到期跌破該履約價的機率）。本站原本只用 VIX 一個數字套
常態分布，看不到「下跌比上漲貴」的偏斜；這裡用整條曲線，所以下檔尾巴的機率是市場真的付錢買的。

做法（每個標的、每個到期日）：
  1. 遠期價與折現：同履約價的買權減賣權 = D×(F − K)（買賣權平價），在價平附近做直線回歸，斜率 = −D、截距 = D×F。
     SPX／NDX／VIX 在美股收盤後還有夜盤報價（Cboe GTH），所以台灣白天看到的是夜盤已經反映的位置，不是昨天收盤。
  2. 價外選擇權（低於 F 用賣權、高於 F 用買權）的買賣中價反推 Black-76 隱含波動率；沒有雙邊報價時（個股、ETF 在
     美股盤外）改用 Cboe 自己算的隱含波動率（mode「收盤估值」），遠期價 = 現價 × e^(rT)。
  3. 波動率微笑：以「幾個標準差」為橫軸，每 0.1 個標準差取中位數、再用高斯核輕度平滑（不用多項式：低次多項式跟不上
     指數賣權那一側的陡峭，會在遠端尾巴做出假的機率），資料範圍外沿用兩端的斜率（平的外插會讓尾巴機率在邊界跳一階）；超出報價範圍的門檻標「外推」。
  4. 機率：CDF(K) = N(−d2) + φ(d2)·√T·∂σ/∂x ÷ (σ√T)（Black-76 數位賣權，含微笑斜率），強制單調、夾在 0～1。
  5. 門檻落在有報價的履約價範圍外就標「外推」。

這是「風險中性」機率：裡面含有大家願意多付的保險費，所以下跌機率通常比歷史實際頻率高、上漲機率偏低。
因此每個數字旁邊並排「歷史上同樣天數真的漲跌這麼多的頻率」，兩邊差多少本身就是資訊（保險變貴 = 市場比平常怕）。

對答案（calibration）：每天記一筆各標的、各期限的分位數，到期後用實際收盤算它落在市場分布的哪個位置
（機率積分轉換 PIT）。市場的 90% 區間應該包住約 90% 的結果、一半結果在中位數以下；偏離太多 = 選擇權系統性付太多或太少。
描述用的統計，不是預測，也不是買賣建議。"""
from __future__ import annotations

import json
import logging
import math
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..config import DATA_DIR

log = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")
FILE = DATA_DIR / "econ_implied_dist.json"           # econ_* is kept by the site workflow's cache
LOG_FILE = DATA_DIR / "econ_implied_dist_log.json"
URL = "https://cdn.cboe.com/api/global/delayed_quotes/options/{sym}.json"
TTL = 25 * 60                                        # CBOE delays ~15 min; one fetch per build is plenty

# (Cboe 代號, 歷史價格代號, 中文名, 類別)。歷史頻率用指數本身（IWM 追蹤羅素 2000，漲跌幅一樣）。
UNDER: List[Tuple[str, str, str, str]] = [
    ("_SPX", "^GSPC", "標普 500", "index"),
    ("_NDX", "^NDX", "那斯達克 100", "index"),
    ("IWM", "^RUT", "羅素 2000 小型股", "etf"),
    ("SMH", "SMH", "半導體 ETF（SMH）", "etf"),
    ("NVDA", "NVDA", "輝達", "stock"),
    ("TSM", "TSM", "台積電 ADR", "stock"),
    ("TLT", "TLT", "20 年以上美債 ETF", "etf"),
    ("_VIX", "^VIX", "VIX 恐慌指數", "vix"),
]
NAMES = {u[0]: u[2] for u in UNDER}
HIST_SYM = {u[0]: u[1] for u in UNDER}
HORIZONS: Tuple[Tuple[int, str], ...] = ((7, "1 週"), (30, "1 個月"), (91, "3 個月"), (182, "6 個月"), (365, "12 個月"))
LONG = {"_SPX", "_NDX"}                              # index options listed past a year: kept to ~13 months (多空情境 12 個月)
MOVES = (-0.20, -0.10, -0.05, 0.05, 0.10)            # 相對目前位置
VIX_LEVELS = (15.0, 20.0, 30.0, 40.0)                # VIX 用絕對水準：15 看「收在以下」，其餘看「收在以上」
VIX_LOW = 15.0
QS = (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)
RR_X = 0.674                                         # ±0.674 σ ≈ the 25-delta put / call (zero drift)
MAX_WOBBLE = 0.03                                    # raw CDF falling back more than this = quotes too thin to read
RATE = 0.04                                          # 沒有 SPX 平價可借時的年利率假設（只影響收盤估值模式的遠期價）
KEEP_DAYS = 3 * 365
_SYM = re.compile(r"^([A-Z]+W?)(\d{6})([CP])(\d{8})$")
AM_ROOTS = {"SPX", "NDX", "VIX", "RUT"}              # 月選，開盤結算


def vix_key(lv: float) -> str:
    return f"<={lv:g}" if lv <= VIX_LOW else f">={lv:g}"


def _ncdf(x):
    return 0.5 * (1 + np.vectorize(math.erf)(np.asarray(x, dtype=float) / math.sqrt(2)))


def _n1(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def black(F: float, K: float, T: float, s: float, D: float, cp: str) -> float:
    if s <= 0 or T <= 0:
        return D * max(0.0, (F - K) if cp == "C" else (K - F))
    sd = s * math.sqrt(T)
    d1 = (math.log(F / K) + 0.5 * sd * sd) / sd
    d2 = d1 - sd
    return D * (F * _n1(d1) - K * _n1(d2)) if cp == "C" else D * (K * _n1(-d2) - F * _n1(-d1))


def implied_vol(price: float, F: float, K: float, T: float, D: float, cp: str) -> Optional[float]:
    """Black-76 implied vol by bisection; None when the price is at/below intrinsic or above any sane vol."""
    intr = D * max(0.0, (F - K) if cp == "C" else (K - F))
    if not (price > intr + 1e-9) or T <= 0:
        return None
    lo, hi = 1e-4, 6.0
    if black(F, K, T, hi, D, cp) < price:
        return None
    for _ in range(70):
        m = 0.5 * (lo + hi)
        if black(F, K, T, m, D, cp) > price:
            hi = m
        else:
            lo = m
    return 0.5 * (lo + hi)


def expiry_utc(root: str, ymd: str) -> datetime:
    d = datetime.strptime(ymd, "%y%m%d")
    hh, mm = (9, 30) if root in AM_ROOTS else (16, 0)
    return d.replace(hour=hh, minute=mm, tzinfo=NY).astimezone(timezone.utc)


def parse(js: Dict, now: Optional[datetime] = None) -> Dict:
    """Cboe delayed JSON → {'spot', 'asof', 'exps': {exp_iso: {'root','T','q': {(K, cp): {...}}}}}.
    Several roots on one day (SPX AM monthly + SPXW PM weekly): the one with more quotes wins."""
    now = now or datetime.now(timezone.utc)
    data = js.get("data") or {}
    spot = float(data.get("current_price") or data.get("close") or 0)
    by: Dict[Tuple[str, str], Dict] = {}
    for o in data.get("options") or []:
        m = _SYM.match(str(o.get("option") or ""))
        if not m:
            continue
        root, ymd, cp, k = m.groups()
        exp = expiry_utc(root, ymd)
        T = (exp - now).total_seconds() / 86400 / 365
        if T <= 0.5 / 365:                                # same-day expiries: no distribution left to read
            continue
        bid, ask = float(o.get("bid") or 0), float(o.get("ask") or 0)
        two = bid > 0 and ask >= bid and (ask - bid) <= max(0.5 * (ask + bid) / 2, 0.10)
        e = by.setdefault((root, exp.astimezone(NY).date().isoformat()), {"root": root, "T": T, "q": {}})
        e["q"][(int(k) / 1000, cp)] = {"mid": (bid + ask) / 2 if two else 0.0, "iv": float(o.get("iv") or 0),
                                       "oi": float(o.get("open_interest") or 0), "vol": float(o.get("volume") or 0),
                                       "theo": float(o.get("theo") or 0)}
    exps: Dict[str, Dict] = {}
    for (root, day), e in by.items():
        n = sum(1 for v in e["q"].values() if v["mid"] > 0)
        if day not in exps or n > exps[day]["_n"]:
            exps[day] = {**e, "_n": n}
    ts = js.get("timestamp")
    try:
        # 12-18 PC check: Cboe's "timestamp" is UTC (raw 15:51:22 when it was 15:52 UTC), not New York time
        asof = datetime.strptime(str(ts), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc) if ts else now
    except ValueError:
        asof = now
    return {"spot": spot, "asof": asof.strftime("%Y-%m-%d %H:%M UTC"), "asof_dt": asof, "exps": exps}


def forward(q: Dict, guess: float, T: float, band: float = 0.08) -> Optional[Tuple[float, float]]:
    """(F, D) from put–call parity: C − P = D·F − D·K, least squares over strikes near the money.  `guess` centres the band
    (VIX: the futures level is far from spot, so the first pass uses the strike where C − P changes sign)."""
    pairs = [(k, q[(k, "C")]["mid"] - q[(k, "P")]["mid"]) for (k, cp) in q if cp == "C"
             and (k, "P") in q and q[(k, "C")]["mid"] > 0 and q[(k, "P")]["mid"] > 0]
    if len(pairs) < 3:
        return None
    k0, d0 = min(pairs, key=lambda p: abs(p[1]))
    centre = k0 + d0                                      # crude forward, D ≈ 1
    near = [p for p in pairs if abs(p[0] / centre - 1) <= band]
    if len(near) < 3:
        near = sorted(pairs, key=lambda p: abs(p[0] - centre))[:6]
    X = np.array([p[0] for p in near], dtype=float)
    Y = np.array([p[1] for p in near], dtype=float)
    if np.ptp(X) <= 0:
        return None
    b, a = np.polyfit(X, Y, 1)
    D = -b
    if 0.80 < D < 1.02 and abs((a / D) / centre - 1) < 0.05:
        return float(a / D), float(min(D, 1.0))
    D = math.exp(-RATE * T)
    return float(k0 + d0 / D), D


def smile(q: Dict, F: float, D: float, T: float, mode: str) -> List[Tuple[float, float, float]]:
    """[(log-moneyness, vol, strike)] from out-of-the-money quotes (puts below F, calls above)."""
    pts = []
    for (k, cp), v in q.items():
        if k <= 0 or cp != ("P" if k < F else "C"):
            continue
        if mode == "mid":
            if v["mid"] <= 0:
                continue
            s = implied_vol(v["mid"], F, k, T, D, cp)
        else:                                             # Cboe's own vol from the last marks (no live two-sided quote)
            if v["iv"] <= 0.01 or v["theo"] <= 0.01 or (v["oi"] <= 0 and v["vol"] <= 0):
                continue
            s = v["iv"]
        if s and 0.01 < s < 5:
            pts.append((math.log(k / F), float(s), float(k)))
    return sorted(pts)


def _smooth_smile(x: np.ndarray, v: np.ndarray, xs: np.ndarray, width: float = 0.3) -> Tuple[np.ndarray, float, float]:
    """Smile on the grid `xs`: median vol per 0.1-σ bin (quote noise), linear between bins and beyond the quoted range,
    then a Gaussian kernel of `width` σ so the slope (which the CDF needs) has no kinks.  No polynomial: a low-order fit
    cannot follow the steep index put wing and puts a bump in the far tail (SPX 1 month: 2.9 % vs 0.8 % read straight
    off the put prices, 12-17)."""
    b = np.round(x / 0.1).astype(int)
    kx, kv = [], []
    for i in np.unique(b):
        m = b == i
        kx.append(float(np.mean(x[m])))
        kv.append(float(np.median(v[m])))
    kx, kv = np.array(kx), np.array(kv)
    if len(kv) >= 3:                                      # one light [1,2,1] pass between neighbouring bins
        kv = np.concatenate([[kv[0]], (kv[:-2] + 2 * kv[1:-1] + kv[2:]) / 4, [kv[-1]]])
    s = np.interp(xs, kx, kv)
    # beyond the last quoted strike: keep the edge SLOPE (not a flat vol) — a flat extension makes the slope term of the
    # CDF vanish at the edge, and the CDF steps down there (a fake bump in the far tail)
    for side, edge in ((xs < kx[0], 0), (xs > kx[-1], -1)):
        near = np.abs(kx - kx[edge]) <= 0.6
        m = float(np.polyfit(kx[near], kv[near], 1)[0]) if near.sum() >= 2 else 0.0
        s[side] = kv[edge] + m * (xs[side] - kx[edge])
    s = np.clip(s, 0.01, 3.0)
    step = float(xs[1] - xs[0])
    r = max(1, int(round(3 * width / step)))
    ker = np.exp(-0.5 * (np.arange(-r, r + 1) * step / width) ** 2)
    ker /= ker.sum()
    s = np.convolve(np.pad(s, r, mode="edge"), ker, mode="valid")
    return s, float(kx.min()), float(kx.max())


def fit(pts: List[Tuple[float, float, float]], F: float, T: float) -> Optional[Dict]:
    """Smooth the smile in standard-deviation units and turn it into the risk-neutral CDF of the price at expiry."""
    if len(pts) < 6 or T <= 0:
        return None
    pts = [p for p in pts if abs(p[0]) <= 2.5]           # |ln(K/F)| > 2.5 (K < 8 % or > 12× F): junk strikes, not a wing
    if len(pts) < 6:
        return None
    k = np.array([p[0] for p in pts])
    v = np.array([p[1] for p in pts])
    atm = float(np.interp(0.0, k, v)) if k.min() <= 0 <= k.max() else float(v[np.argmin(np.abs(k))])
    sd = atm * math.sqrt(T)
    if not sd > 0:
        return None
    x = k / sd                                            # keep every quote: cutting the far wing leaves a cliff in the slope
    xs = np.linspace(min(-6.0, float(x.min()) - 0.5), max(6.0, float(x.max()) + 0.5), 3001)
    s, lo, hi = _smooth_smile(x, v, xs)
    ds = np.gradient(s, xs)
    sT = s * math.sqrt(T)
    K = F * np.exp(xs * sd)
    d2 = (np.log(F / K) - 0.5 * sT * sT) / sT
    cdf = _ncdf(-d2) + np.exp(-0.5 * d2 * d2) / math.sqrt(2 * math.pi) * math.sqrt(T) * ds / sd
    bad = float(np.max(np.maximum.accumulate(cdf) - cdf))   # how far the raw curve ever falls back
    cdf = np.clip(np.maximum.accumulate(cdf), 0.0, 1.0)
    rr = float(np.interp(-RR_X, xs, s) - np.interp(RR_X, xs, s))   # 25-delta risk reversal, vol units
    return {"K": K, "cdf": cdf, "atm": atm, "rr": rr, "wobble": round(bad, 4), "n": int(len(x)),
            "klo": float(F * math.exp(lo * sd)), "khi": float(F * math.exp(hi * sd)), "F": F, "T": T}


def prob_below(f: Dict, level: float) -> float:
    return float(np.interp(level, f["K"], f["cdf"], left=0.0, right=1.0))


def quantile(f: Dict, p: float) -> float:
    c, K = f["cdf"], f["K"]
    i = np.searchsorted(c, p, side="left")                # first grid point at/above p (cdf is non-decreasing)
    i = int(min(max(i, 1), len(c) - 1))
    c0, c1 = c[i - 1], c[i]
    return float(K[i] if c1 == c0 else K[i - 1] + (p - c0) / (c1 - c0) * (K[i] - K[i - 1]))


def distributions(js: Dict, now: Optional[datetime] = None, rate_D: Optional[Dict[int, float]] = None,
                  max_days: int = 200, vix: bool = False, index: bool = True) -> Dict:
    """Every expiry up to `max_days` → fitted distribution.  rate_D: {days: D} borrowed from SPX parity for the
    Cboe-vol fallback (an equity outside US hours has no two-sided quotes, so no parity of its own)."""
    p = parse(js, now)
    out = {"spot": p["spot"], "asof": p["asof"], "exps": {}}
    for day, e in sorted(p["exps"].items()):
        T = e["T"]
        if T * 365 > max_days:
            continue
        q = e["q"]
        mode = "mid" if e["_n"] >= 16 else "cboe"
        fd = forward(q, p["spot"], T, band=0.25 if vix else 0.08) if mode == "mid" else None
        if fd is None:
            if vix:                                       # VIX forward = its futures; spot is no stand-in
                continue
            mode = "cboe"
            D = rate_D.get(min(rate_D, key=lambda d: abs(d - T * 365))) if rate_D else math.exp(-RATE * T)
            F = p["spot"] / D
        else:
            F, D = fd
        pts = smile(q, F, D, T, mode)
        if mode == "mid" and len(pts) < 8 and not vix:   # too few live quotes on this date: use Cboe's vols
            mode = "cboe"
            pts = smile(q, F, D, T, mode)
        if mode == "mid" and not vix and not index and abs(F * D / p["spot"] - 1) > 0.01:
            mode = "cboe"                                 # an ETF/stock's last quotes from another time than its price: stale
            D = rate_D.get(min(rate_D, key=lambda d: abs(d - T * 365))) if rate_D else math.exp(-RATE * T)
            F = p["spot"] / D
            pts = smile(q, F, D, T, mode)
        f = fit(pts, F, T)
        if f and (f["wobble"] > MAX_WOBBLE or (vix and f["n"] < 15)):
            log.info("implied dist: %s %s skipped (wobble %.3f, %d strikes)", p.get("sym") or "", day, f["wobble"], f["n"])
            f = None
        if f:
            f.update(mode=mode, D=D, root=e["root"], day=day)
            out["exps"][day] = f
    return out


def ref_level(d: Dict) -> Tuple[float, str]:
    """Where the market is now: the shortest live-quoted expiry's forward (≤ 10 days, carry negligible), else the spot.
    In Taipei daytime SPX/NDX options trade in Cboe's overnight session, so this moves while the cash close stands still."""
    live = [f for f in d["exps"].values() if f["mode"] == "mid" and f["T"] * 365 <= 10]
    if live:
        f = min(live, key=lambda z: z["T"])
        return float(f["F"]), "parity"
    return float(d["spot"]), "spot"


def pick(d: Dict, days: int, today: date) -> Optional[Dict]:
    """Expiry closest to `days` calendar days out (ties → the later one), within ±40 % of the horizon."""
    best = None
    for day, f in d["exps"].items():
        dd = (date.fromisoformat(day) - today).days
        gap = abs(dd - days)
        if gap <= max(3, 0.4 * days) and (best is None or gap < best[0] or (gap == best[0] and dd > best[1])):
            best = (gap, dd, f)
    return best[2] if best else None


def summary(f: Dict, ref: float, vix: bool = False) -> Dict:
    """Odds and quantiles of one fitted expiry, relative to the current level (VIX: absolute levels)."""
    out = {"day": f["day"], "dte": round(f["T"] * 365, 1), "F": round(f["F"], 4), "atm": round(f["atm"], 4),
           "mode": f["mode"], "n": f["n"], "wobble": f["wobble"], "klo": round(f["klo"], 4), "khi": round(f["khi"], 4)}
    out["q"] = {f"{p:.2f}": round(quantile(f, p), 4) for p in QS}
    if vix:
        out["lv"] = {vix_key(lv): round(prob_below(f, lv) if lv <= VIX_LOW else 1 - prob_below(f, lv), 4) for lv in VIX_LEVELS}
        out["ext"] = [vix_key(lv) for lv in VIX_LEVELS if not (f["klo"] <= lv <= f["khi"])]
    else:
        out["p"] = {f"{m:+.2f}": round(prob_below(f, ref * (1 + m)) if m < 0 else 1 - prob_below(f, ref * (1 + m)), 4)
                    for m in MOVES}
        out["ext"] = [f"{m:+.2f}" for m in MOVES if not (f["klo"] <= ref * (1 + m) <= f["khi"])]
    # 下檔偏斜（交易台叫 25-delta risk reversal）：同樣價外程度的賣權波動率 − 買權波動率（百分點）；越大 = 跌的保險越貴
    out["skew"] = round(f["rr"] * 100, 2)
    return out


# ---------------------------------------------------------------- history: how often did it really move that much?
def hist_odds(close: pd.Series, sessions: int, years: int = 20) -> Optional[Dict]:
    """Share of past `sessions`-day windows (overlapping, last `years` years) ending ≥ each MOVE away, all days and days
    whose 20-day realised vol sat in the same fifth of its history as today's (similar-calm or similar-stormy)."""
    s = close.dropna()
    s = s[s > 0]
    if len(s) < 300 or sessions < 1:
        return None
    s = s[s.index >= s.index[-1] - pd.DateOffset(years=years)]
    r = np.log(s.shift(-sessions) / s).dropna()
    if len(r) < 250:
        return None
    rv = np.log(s / s.shift(1)).rolling(20).std().reindex(r.index)
    now_rv = float(np.log(s / s.shift(1)).rolling(20).std().iloc[-1])
    edges = np.nanpercentile(rv.dropna(), [20, 40, 60, 80])
    bucket = lambda x: int(np.searchsorted(edges, x))    # noqa: E731
    same = rv.dropna().map(bucket) == bucket(now_rv)
    rs = r.reindex(same[same].index).dropna()

    def odds(x: pd.Series) -> Dict[str, float]:
        out = {}
        for m in MOVES:
            t = math.log(1 + m)
            out[f"{m:+.2f}"] = round(float((x <= t).mean() if m < 0 else (x >= t).mean()), 4)
        return out
    return {"all": odds(r), "n": int(len(r)), "eff": int(len(r) // sessions), "same": odds(rs) if len(rs) >= 120 else None,
            "n_same": int(len(rs)), "rv20": round(now_rv * math.sqrt(252), 4), "years": years}


def sessions_between(a: date, b: date) -> int:
    return max(1, int(np.busday_count(a, b)))


# ---------------------------------------------------------------- refresh (site build) and the daily ledger
def _fetch(sym: str) -> Dict:
    import requests
    from ..data.http import UA
    r = requests.get(URL.format(sym=sym), headers={"User-Agent": UA, "Accept": "application/json",
                                                  "Referer": "https://www.cboe.com/"}, timeout=40)
    r.raise_for_status()
    return r.json()


def _load(path) -> Dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _write(path, d: Dict) -> None:
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        log.warning("implied dist write failed: %s", e)


def compact_cdf(f: Dict, pts: int = 61) -> List[List[float]]:
    """[[K, P(≤K)], …] at evenly spaced probabilities, small enough to keep for every expiry (forecast scoring reads it)."""
    out = []
    for p in np.linspace(0.005, 0.995, pts):
        out.append([round(quantile(f, float(p)), 4), round(float(p), 4)])
    return out


def build_one(sym: str, js: Dict, now: datetime, rate_D: Optional[Dict[int, float]] = None) -> Optional[Dict]:
    vix = sym == "_VIX"
    index = sym.startswith("_")
    d = distributions(js, now, rate_D, max_days=400 if sym in LONG else 200, vix=vix, index=index)
    if not d["exps"]:
        return None
    ref, how = ref_level(d) if index and not vix else (float(d["spot"]), "spot")
    today = now.astimezone(NY).date()
    hz = {}
    for days, _ in HORIZONS:
        f = pick(d, days, today)
        if f:
            hz[str(days)] = summary(f, ref, vix)
    curves = {day: compact_cdf(f) for day, f in d["exps"].items()} if sym in ("_SPX", "_VIX", "_NDX") else {}
    return {"spot": d["spot"], "ref": round(ref, 4), "ref_how": how, "asof": d["asof"], "hz": hz, "curves": curves,
            "n_exp": len(d["exps"]),
            # 12-18: ATM vol and exact time to each expiry (years) → event-day variance (wsb.analytics.event_odds)
            "term": ({day: [round(f["T"], 7), round(f["atm"], 5)] for day, f in d["exps"].items() if f["mode"] == "mid"}
                     if sym in ("_SPX", "_NDX") else {}),
            # 12-19: every VIX expiry's parity forward = the market's price for VIX on that day (wsb.analytics.vix_signal)
            "fwd": ({day: round(f["F"], 3) for day, f in d["exps"].items()} if vix else {}),
            "rates": {str(int(round(f["T"] * 365))): round(f["D"], 6) for f in d["exps"].values() if f["mode"] == "mid"}}


def refresh(force: bool = False, budget_s: float = 120, fetch=None, now: Optional[datetime] = None) -> Dict:
    d = _load(FILE)
    t0 = time.time()
    if not force and t0 - float(d.get("ts_try") or 0) < TTL and d.get("u"):
        return d
    now = now or datetime.now(timezone.utc)
    d["ts_try"] = t0
    got: Dict[str, Dict] = {}
    rate_D: Optional[Dict[int, float]] = None
    for sym, *_ in UNDER:
        if time.time() - t0 > budget_s:
            log.info("implied dist: budget spent before %s", sym)
            break
        try:
            js = (fetch or _fetch)(sym)
            one = build_one(sym, js, now, rate_D)
        except Exception as e:  # noqa: BLE001
            log.info("implied dist %s: %s", sym, e if str(e) else type(e).__name__)
            continue
        if one:
            got[sym] = one
            if sym == "_SPX":                             # SPX parity discount factors → rates for the equity fallback
                rate_D = {int(k): v for k, v in (one.get("rates") or {}).items()} or None
    if got:
        u = dict(d.get("u") or {})
        u.update(got)                                     # a symbol that failed this time keeps its last good reading
        d.update(u=u, ts=time.time(), fetched=now.strftime("%Y-%m-%d %H:%M UTC"))
        update_log(got, now)
    _write(FILE, d)
    return d


def load() -> Dict:
    return _load(FILE)


def update_log(got: Dict[str, Dict], now: datetime) -> Dict:
    """One row per (New York quote day, symbol, horizon); a later build the same day overwrites it (≈ the closing view)."""
    lg = _load(LOG_FILE)
    rows = {(r["d"], r["u"], r["h"]): r for r in lg.get("rows") or []}
    for sym, one in got.items():
        try:
            day = datetime.strptime(one["asof"], "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc).astimezone(NY).date()
        except ValueError:
            day = now.astimezone(NY).date()
        for h, s in one["hz"].items():
            rows[(day.isoformat(), sym, int(h))] = {"d": day.isoformat(), "u": sym, "h": int(h), "exp": s["day"],
                                                    "ref": one["ref"], "q": s["q"], "p": s.get("p") or s.get("lv")}
    cut = (now.date() - timedelta(days=KEEP_DAYS)).isoformat()
    lg["rows"] = sorted((r for r in rows.values() if r["d"] >= cut), key=lambda r: (r["d"], r["u"], r["h"]))
    _write(LOG_FILE, lg)
    return lg


def load_log() -> Dict:
    return _load(LOG_FILE)


def pit(row: Dict, realized: float) -> float:
    """Where the realised close landed in that day's market distribution (0 = far below, 1 = far above), linear between
    the kept quantiles and flat 2.5 % / 97.5 % beyond the outer ones."""
    ps = [float(p) for p in row["q"]]
    ks = [float(row["q"][p]) for p in row["q"]]
    if realized <= ks[0]:
        return ps[0] / 2
    if realized >= ks[-1]:
        return (1 + ps[-1]) / 2
    return float(np.interp(realized, ks, ps))


def calibration(lg: Dict, closes: Dict[str, pd.Series], today: date) -> Dict[str, Dict]:
    """Per symbol-horizon: matured readings, how many ended inside the market's 90 % / 50 % ranges and below its median.
    Realised = that symbol's close on the expiry day (monthly SPX/VIX settle at the open — close is the approximation)."""
    out: Dict[str, Dict] = {}
    for r in lg.get("rows") or []:
        if r["exp"] >= today.isoformat():
            continue
        s = closes.get(r["u"])
        if s is None or not len(s):
            continue
        s = s.dropna()
        try:
            v = s[s.index.normalize() <= pd.Timestamp(r["exp"])]
        except TypeError:
            continue
        if not len(v) or (pd.Timestamp(r["exp"]) - v.index[-1].normalize()).days > 4:
            continue
        realized = float(v.iloc[-1])
        if r["u"] != "_VIX":                              # ETF/stock close vs a ref measured on the same instrument
            pass
        x = pit(r, realized)
        k = f'{r["u"]}:{r["h"]}'
        o = out.setdefault(k, {"n": 0, "in90": 0, "in50": 0, "below_med": 0, "last": None})
        o["n"] += 1
        o["in90"] += int(0.05 <= x <= 0.95)
        o["in50"] += int(0.25 <= x <= 0.75)
        o["below_med"] += int(x < 0.5)
        o["last"] = r["exp"]
    return out


# ---------------------------------------------------------------- forecast scoring hook (forecast_score.three_way)
def prob_range(sym: str, lo: Optional[float], hi: Optional[float], by: date, d: Optional[Dict] = None,
               max_gap: int = 3) -> Optional[Tuple[float, str]]:
    """P(lo ≤ price ≤ hi at `by`) from the expiry within `max_gap` days of `by`; None when no such expiry is kept."""
    d = d if d is not None else load()
    one = (d.get("u") or {}).get(sym) or {}
    curves = one.get("curves") or {}
    best = None
    for day, cv in curves.items():
        gap = abs((date.fromisoformat(day) - by).days)
        if gap <= max_gap and (best is None or gap < best[0]):
            best = (gap, day, cv)
    if not best:
        return None
    K = [c[0] for c in best[2]]
    P = [c[1] for c in best[2]]

    def F(x: float) -> float:
        return float(np.interp(x, K, P, left=0.0, right=1.0))
    p = (1.0 if hi is None else F(hi)) - (0.0 if lo is None else F(lo))
    return max(0.0, min(1.0, p)), best[1]


def zone_odds(sym: str, days: int, lo: float, hi: float, today: date, d: Optional[Dict] = None) -> Optional[Dict]:
    """Market odds of ending ≤ lo, between, ≥ hi (simple returns from the current level) on the kept expiry closest to
    `days` out (within ±40 %).  For the 多空情境 card."""
    d = d if d is not None else load()
    one = (d.get("u") or {}).get(sym) or {}
    ref, curves = one.get("ref"), one.get("curves") or {}
    best = None
    for day, cv in curves.items():
        dd = (date.fromisoformat(day) - today).days
        gap = abs(dd - days)
        if dd > 0 and gap <= 0.4 * days and (best is None or gap < best[0]):
            best = (gap, day, cv)
    if not ref or not best:
        return None
    K, P = [c[0] for c in best[2]], [c[1] for c in best[2]]
    bear = float(np.interp(ref * (1 + lo), K, P, left=0.0, right=1.0))
    bull = 1 - float(np.interp(ref * (1 + hi), K, P, left=0.0, right=1.0))
    ext = not (K[0] <= ref * (1 + lo) and ref * (1 + hi) <= K[-1])
    return {"bear": bear, "base": max(0.0, 1 - bear - bull), "bull": bull, "day": best[1], "ref": ref, "ext": ext}


# ---------------------------------------------------------------- view for the card
def _close(eng, sym: str) -> pd.Series:
    for src in ("market", "stockprices"):
        o = getattr(eng, src, None) if eng is not None else None
        if o is None:
            continue
        try:
            s = o.series(sym)
        except Exception:  # noqa: BLE001
            s = None
        if s is not None and len(s.dropna()) > 300:
            return s.dropna()
    return pd.Series(dtype=float)


def view(eng=None, today: Optional[date] = None) -> Optional[Dict]:
    d = load()
    u = d.get("u") or {}
    if not u:
        return None
    today = today or datetime.now(NY).date()
    rows = []
    closes: Dict[str, pd.Series] = {}
    for sym, hs, name, kind in UNDER:
        one = u.get(sym)
        if not one:
            continue
        px = _close(eng, hs)
        if sym in ("IWM",):                               # ledger scores the ETF itself; odds use the index's longer history
            closes[sym] = _close(eng, "IWM")
        else:
            closes[sym] = px
        hz = {}
        for h, s in (one.get("hz") or {}).items():
            row = dict(s)
            if kind != "vix" and len(px):
                try:
                    row["hist"] = hist_odds(px, sessions_between(today, date.fromisoformat(s["day"])))
                except Exception:  # noqa: BLE001
                    row["hist"] = None
            hz[h] = row
        rows.append({"sym": sym, "name": name, "kind": kind, "ref": one["ref"], "ref_how": one.get("ref_how"),
                     "spot": one["spot"], "asof": one["asof"], "hz": hz})
    cal = calibration(load_log(), closes, today)
    n_log = len({r["d"] for r in load_log().get("rows") or []})
    return {"rows": rows, "cal": cal, "fetched": d.get("fetched"), "days_logged": n_log, "ts": d.get("ts")}


def cal_summary(eng, today: Optional[date] = None) -> Dict:
    """All symbols and horizons together, for the site-wide track record: matured readings and how many ended inside the
    market's 90 % range."""
    today = today or datetime.now(NY).date()
    closes = {sym: _close(eng, "IWM" if sym == "IWM" else hs) for sym, hs, _n, _k in UNDER}
    cal = calibration(load_log(), closes, today)
    n = sum(c["n"] for c in cal.values())
    return {"n": n, "in90": sum(c["in90"] for c in cal.values()), "in50": sum(c["in50"] for c in cal.values()),
            "start": min((r["d"] for r in load_log().get("rows") or []), default=None)}


def gaps(v: Dict, top: int = 4) -> List[Dict]:
    """Where options and history disagree most (±10 % moves, 1–3 months, ≥ 1 % on either side).  History = the days whose
    realised vol sat in today's fifth when there are enough of them (a calm market is not compared with 2008 and 2020),
    else every day.  12-17 PC run: SPX 1-month −10 %: market 4.7 %, all days 2.2 %, similar-vol days 5.3 %."""
    out = []
    for r in v["rows"]:
        if r["kind"] == "vix":
            continue
        for h in ("30", "91"):
            s = r["hz"].get(h)
            hi = (s or {}).get("hist") or {}
            if not s or not hi.get("all"):
                continue
            base, same = (hi["same"], True) if hi.get("same") else (hi["all"], False)
            for m in ("-0.10", "+0.10"):
                pm, ph = s["p"].get(m), base.get(m)
                if pm is None or ph is None or max(pm, ph) < 0.01 or m in s.get("ext", []):
                    continue
                ratio = (pm + 0.005) / (ph + 0.005)
                out.append({"sym": r["sym"], "name": r["name"], "h": h, "m": m, "mkt": pm, "hist": ph, "ratio": ratio,
                            "day": s["day"], "same": same})
    out.sort(key=lambda g: -abs(math.log(g["ratio"])))
    return out[:top]
