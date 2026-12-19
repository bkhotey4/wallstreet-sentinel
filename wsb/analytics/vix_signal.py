"""VIX 期限結構訊號：今天 VIX 曲線的「形狀」，過去出現同樣形狀之後一個月標普怎麼走，前後兩段歷史各算一次看訊號穩不穩，
再加上選擇權押的 VIX 未來路徑，每天記一筆、21 個交易日後自動對答案（2026-12-19，SK「繼續」那一輪的第 1 項）。

和「VIX 期限結構」卡（wsb.analytics.vol_breadth.vix_term，只看倒掛 vs 平常）不同的地方：
  * 分四種形狀（VIX ÷ VIX3M）：倒掛 ≥ 1.00、接近倒掛 0.95–1.00、正常 0.85–0.95、很陡 < 0.85（近月特別便宜＝市場很平靜）。
  * 每種形狀之後 21 個交易日：期間內標普收盤曾比當天低 ≥ 5% 的比例、21 天後上漲的比例、報酬中位數、VIX 變成幾倍。
  * 樣本外檢查：歷史切成前 2/3 和後 1/3 各算一次；兩段都比平常高（≥ 1.3 倍）或都低（≤ 0.77 倍）才叫「兩段一致」。
  * 短天期（VIX9D ÷ VIX > 1）也倒掛時另外算一列，因為那代表恐慌集中在接下來幾天。
  * 選擇權押的 VIX：Cboe VIX 選擇權每個到期日用買賣權平價算出的遠期值（等同 VIX 期貨），跟「歷史上同樣形狀 21 天後 VIX 的中位數」並排。
對答案：每個交易日記「今天這個形狀的 21 天跌 ≥5% 歷史比例」（只用當天以前、而且已經滿 21 天的資料），21 個交易日後看實際有沒有跌到，
Brier 分數跟「一律報全部日子的比例」比。統計描述，不是投資建議。"""
from __future__ import annotations

import json
import logging
from datetime import date
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from ..config import DATA_DIR

log = logging.getLogger(__name__)
LOG_FILE = DATA_DIR / "econ_vix_signal_log.json"         # econ_* is kept by the site workflow's cache
H = 21                                                    # trading days ahead
DD = 0.05                                                 # "fell at least 5 % at some close within H days"
BUCKETS = (("inv", "倒掛", "Inverted", 1.0, 99.0), ("flat", "接近倒掛", "Near inversion", 0.95, 1.0),
           ("norm", "正常", "Normal", 0.85, 0.95), ("steep", "很陡（很平靜）", "Steep (calm)", 0.0, 0.85))
UP, DOWN = 1.3, 0.77                                      # lift vs all days that counts as "higher" / "lower"
SAME_LO, SAME_HI = 0.85, 1.18                             # both halves inside this band → "about the same as all days"
FEW_EPS = 10                                              # a half with fewer ~independent 21-day stretches than this gets a "thin" note
MIN_N = 60                                                # fewer days than this in a half → not judged
SPLIT = 2 / 3
KEEP = 400                                                # ledger rows kept


def bucket(r: float) -> Optional[str]:
    if r is None or not np.isfinite(r):
        return None
    for k, _zh, _en, lo, hi in BUCKETS:
        if lo <= r < hi:
            return k
    return None


def frame(v: pd.Series, v3: pd.Series, v9: Optional[pd.Series], spx: pd.Series) -> pd.DataFrame:
    """One row per day with VIX, VIX3M (VIX9D when there) and SPX, plus what happened over the next H sessions."""
    j = pd.concat({"v": v, "v3": v3, "spx": spx}, axis=1).dropna()
    if v9 is not None and len(v9):
        j["v9"] = v9.reindex(j.index)
    else:
        j["v9"] = np.nan
    j = j[(j["v"] > 0) & (j["v3"] > 0) & (j["spx"] > 0)]
    j["r"] = j["v"] / j["v3"]
    j["r9"] = j["v9"] / j["v"]
    j["b"] = [bucket(x) for x in j["r"]]
    px = j["spx"]
    fut_min = px[::-1].rolling(H, min_periods=H).min()[::-1].shift(-1)       # lowest close of the next H sessions
    j["low"] = fut_min / px - 1
    j["ret"] = px.shift(-H) / px - 1
    j["vx"] = j["v"].shift(-H) / j["v"]
    done = j["ret"].notna()
    j["dd"] = np.where(done, (j["low"] <= -DD).astype(float), np.nan)
    return j


def _grp(x: pd.DataFrame) -> Dict:
    y = x[x["dd"].notna()]
    n = len(y)
    if not n:
        return {"n": 0}
    return {"n": int(n), "dd": round(float(y["dd"].mean() * 100), 1), "up": round(float((y["ret"] > 0).mean() * 100), 1),
            "ret": round(float(y["ret"].median() * 100), 2), "vx": round(float(y["vx"].median()), 3),
            "eps": int(max(1, round(n / H)))}                                 # roughly independent 21-day stretches


def table(j: pd.DataFrame) -> Dict:
    """Per shape: whole history, first 2/3, last 1/3, and the stability verdict; plus the short-end inversion row."""
    y = j[j["dd"].notna()]
    if len(y) < 500:
        return {}
    cut = y.index[int(len(y) * SPLIT)]
    a, b = y[y.index < cut], y[y.index >= cut]
    base, base_a, base_b = _grp(y), _grp(a), _grp(b)
    rows = []
    for k, zh, en, lo, hi in BUCKETS:
        g, ga, gb = _grp(y[y["b"] == k]), _grp(a[a["b"] == k]), _grp(b[b["b"] == k])
        rows.append({"k": k, "zh": zh, "en": en, "lo": lo, "hi": hi, **g, "dd_a": ga.get("dd"), "n_a": ga.get("n", 0),
                     "dd_b": gb.get("dd"), "n_b": gb.get("n", 0), "verdict": verdict(ga, gb, base_a, base_b)})
    s9 = y[y["r9"] > 1]
    short = None
    if len(s9) >= MIN_N:
        g9, ga9, gb9 = _grp(s9), _grp(s9[s9.index < cut]), _grp(s9[s9.index >= cut])
        short = {**g9, "dd_a": ga9.get("dd"), "n_a": ga9.get("n", 0), "dd_b": gb9.get("dd"), "n_b": gb9.get("n", 0),
                 "verdict": verdict(ga9, gb9, base_a, base_b)}
    return {"rows": rows, "base": base, "base_a": base_a, "base_b": base_b, "short": short,
            "since": y.index[0].strftime("%Y-%m-%d"), "cut": cut.strftime("%Y-%m-%d"), "last": y.index[-1].strftime("%Y-%m-%d")}


def verdict(ga: Dict, gb: Dict, base_a: Dict, base_b: Dict) -> str:
    """'up' both halves ≥ 1.3× all days, 'down' both ≤ 0.77×, 'same' both within 0.85–1.18×, 'mixed' otherwise (not both past a
    line), 'few' when a half is too thin.  12-19 PC check: 'normal' was 0.91× and 1.05× — "inconsistent" misread that as noise."""
    if ga.get("n", 0) < MIN_N or gb.get("n", 0) < MIN_N or not base_a.get("dd") or not base_b.get("dd"):
        return "few"
    la, lb = ga["dd"] / base_a["dd"], gb["dd"] / base_b["dd"]
    if la >= UP and lb >= UP:
        return "up"
    if la <= DOWN and lb <= DOWN:
        return "down"
    if SAME_LO <= la <= SAME_HI and SAME_LO <= lb <= SAME_HI:
        return "same"
    return "mixed"


def p_asof(j: pd.DataFrame, i: int) -> Optional[Dict]:
    """The odds an observer had on row i: only days whose H-session outcome was already known by then."""
    k = j["b"].iloc[i]
    past = j.iloc[: max(0, i - H)]
    past = past[past["dd"].notna()]
    if k is None or len(past) < 500:
        return None
    g = past[past["b"] == k]
    if len(g) < MIN_N:
        return None
    return {"b": k, "p": round(float(g["dd"].mean()), 4), "base": round(float(past["dd"].mean()), 4)}


# ---------------------------------------------------------------- ledger
def _load() -> Dict:
    try:
        return json.loads(LOG_FILE.read_text(encoding="utf-8")) if LOG_FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def _save(lg: Dict) -> None:
    try:
        LOG_FILE.write_text(json.dumps(lg, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except OSError:
        pass


def record(lg: Dict, j: pd.DataFrame) -> None:
    """One row per trading day (the last build of the day wins); rows already resolved are frozen."""
    if not len(j):
        return
    i = len(j) - 1
    day = j.index[i].strftime("%Y-%m-%d")
    if (lg.get(day) or {}).get("hit") is not None:
        return
    x = p_asof(j, i)
    if x:
        lg[day] = {**x, "r": round(float(j["r"].iloc[i]), 4), "spx": round(float(j["spx"].iloc[i]), 2)}


def resolve(lg: Dict, spx: pd.Series) -> None:
    s = spx.dropna()
    for day, x in list(lg.items()):
        if x.get("hit") is not None:
            continue
        d = pd.Timestamp(day)
        if d not in s.index:
            continue
        i = s.index.get_loc(d)
        nxt = s.iloc[i + 1: i + 1 + H]
        if len(nxt) < H:
            continue
        x["low"] = round(float(nxt.min() / s.iloc[i] - 1) * 100, 2)
        x["hit"] = int(x["low"] <= -DD * 100)
    for day in sorted(lg)[:-KEEP]:
        del lg[day]


def stats(lg: Dict) -> Dict:
    done = [x for x in lg.values() if x.get("hit") is not None]
    out: Dict = {"n": len(done), "pending": sum(1 for x in lg.values() if x.get("hit") is None)}
    if not done:
        return out
    y = np.array([x["hit"] for x in done], float)
    p = np.array([x["p"] for x in done])
    b = np.array([x["base"] for x in done])
    out.update({"hits": int(y.sum()), "brier": round(float(np.mean((p - y) ** 2)), 4), "brier_base": round(float(np.mean((b - y) ** 2)), 4),
                "p_avg": round(float(p.mean() * 100), 1), "right": int(((p >= 0.5) == (y > 0)).sum()), "base_no": int((y == 0).sum())})
    return out


def load_stats() -> Dict:
    return stats(_load())


# ---------------------------------------------------------------- market's VIX path
def vix_path(today: date, d: Optional[Dict] = None, n: int = 8) -> Tuple[List[Dict], Optional[str]]:
    """([{day, dte, F}], quote time) — the next VIX expiries' parity forwards from the implied-dist file (≈ VIX futures)."""
    if d is None:
        from . import implied_dist as ID
        d = ID.load()
    one = (d.get("u") or {}).get("_VIX") or {}
    out = []
    for day, F in sorted((one.get("fwd") or {}).items()):
        dd = (date.fromisoformat(day) - today).days
        if dd >= 3 and F and F > 0:
            out.append({"day": day, "dte": dd, "F": float(F)})
    return out[:n], one.get("asof")


def match(path: List[Dict], data_day: date) -> Optional[Dict]:
    """The expiry closest to H trading sessions after the data day (≈ the day the historical 'VIX after 21 sessions' refers to)."""
    if not path:
        return None
    try:                                                  # NYSE holidays (12-19 PC: 12-17 + 21 sessions = 01-20, not 01-13)
        from ..data import exchange_cal as XC
        hol = list(XC.us_holidays(data_day.year, data_day.year + 1))
    except Exception:  # noqa: BLE001
        hol = []
    target = (pd.Timestamp(data_day) + pd.offsets.CustomBusinessDay(H, holidays=hol)).date()
    best = min(path, key=lambda p: abs((date.fromisoformat(p["day"]) - target).days))
    return best if abs((date.fromisoformat(best["day"]) - target).days) <= 7 else None


def _s(eng, t: str) -> pd.Series:
    try:
        return eng.market.series(t).dropna()
    except Exception:  # noqa: BLE001
        return pd.Series(dtype=float)


def view(eng, today: Optional[date] = None, implied: Optional[Dict] = None, write: bool = True) -> Optional[Dict]:
    v, v3, v9, v6, spx = (_s(eng, t) for t in ("^VIX", "^VIX3M", "^VIX9D", "^VIX6M", "^GSPC"))
    if len(v) < 1000 or len(v3) < 1000 or len(spx) < 1000:
        return None
    j = frame(v, v3, v9, spx)
    t = table(j)
    if not t:
        return None
    last = j.iloc[-1]
    today = today or date.today()
    now = {"date": j.index[-1].strftime("%Y-%m-%d"), "vix": float(last["v"]), "vix3m": float(last["v3"]),
           "vix9d": float(last["v9"]) if np.isfinite(last["v9"]) else None, "r": float(last["r"]),
           "r9": float(last["r9"]) if np.isfinite(last["r9"]) else None, "b": last["b"],
           "vix6m": float(v6.iloc[-1]) if len(v6) and v6.index[-1] >= j.index[-1] - pd.Timedelta(days=5) else None}
    now["pct"] = round(float((j["r"].iloc[:-1] < now["r"]).mean() * 100), 0)
    row = next((r for r in t["rows"] if r["k"] == now["b"]), None)
    path, path_asof = vix_path(today, implied)
    hist_vx = (row or {}).get("vx")
    out = {"now": now, "row": row, **t, "path": path, "path_asof": path_asof,
           "match": match(path, j.index[-1].date()),
           "hist_vix": round(now["vix"] * hist_vx, 2) if hist_vx else None}
    if write:
        lg = _load()
        resolve(lg, j["spx"])
        record(lg, j)
        _save(lg)
        out["stats"] = stats(lg)
    else:
        out["stats"] = stats(_load())
    return out
