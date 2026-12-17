"""多空情境劇本：標普 500 與台股加權指數，3 個月與 12 個月後收在「悲觀／基本／樂觀」三個區間的機率（2026-12-17，SK 選 A～D 的 B）。

三個區間（簡單報酬，從今天的收盤算）：
  3 個月：悲觀 ≤ −10%、樂觀 ≥ +10%，中間是基本；12 個月：悲觀 ≤ −15%、樂觀 ≥ +15%。
三條獨立的「腿」，各自算一次，再等權平均成「本站綜合」（透明的平均，不是擬合出來的模型）：
  1. 市場：選擇權整條曲線（wsb.analytics.implied_dist，只有標普；台指選擇權只有近月，12 個月沒有）。風險中性，含保險費。
  2. 歷史（波動相近）：過去 20 年任一天起算、同樣交易日數後的實際報酬，只取當時 20 日實際波動跟今天在同一個五分位的日子
     （12 個月的同一個五分位不到 5 段不重疊期間，放寬到上下相鄰的五分位）。
  3. 本站壓力指數：壓力指數（SSI）跟今天在同一區（設定檔 crash_odds.buckets）的日子，之後同樣天數的實際報酬
     （台股也用同一個全球壓力指數）。一區裡不重疊的期間少於 5 段就不算，不硬湊。
每個情境的「典型落點」＝全部歷史裡落在那個區間的報酬中位數，換成指數點位。
翻轉條件：壓力指數移到上一區／下一區、20 日波動移到上一個／下一個五分位時，悲觀機率會變成多少（同一套歷史算的）。
每天記一筆，到期用實際收盤對答案（三類 Brier 分數，跟「一律報歷史平均」比）。統計描述，不是預測，也不是買賣建議。"""
from __future__ import annotations

import json
import logging
import math
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from ..config import DATA_DIR, SETTINGS

log = logging.getLogger(__name__)
LOG_FILE = DATA_DIR / "econ_scenario_log.json"         # econ_* is kept by the site workflow's cache
HZ: Dict[int, Tuple[int, float, float, str]] = {91: (63, -0.10, 0.10, "3 個月"), 365: (252, -0.15, 0.15, "12 個月")}
IDX: List[Tuple[str, Optional[str], str]] = [("^GSPC", "_SPX", "標普 500"), ("^TWII", None, "台股加權指數")]
CLS = ("bear", "base", "bull")
ZH = {"bear": "悲觀", "base": "基本", "bull": "樂觀"}
MIN_EFF = 5                                             # independent (non-overlapping) windows a conditional cell needs
YEARS = 20
KEEP_DAYS = 2 * 365 + 30


def fwd(close: pd.Series, sessions: int) -> pd.Series:
    """Simple return from each day's close to the close `sessions` later (NaN where the window is not finished)."""
    s = close.dropna()
    s = s[s > 0]
    return (s.shift(-sessions) / s - 1).dropna()


def zone(r, lo: float, hi: float) -> Dict[str, float]:
    a = np.asarray(r, dtype=float)
    if not len(a):
        return {}
    bear, bull = float((a <= lo).mean()), float((a >= hi).mean())
    return {"bear": bear, "base": 1 - bear - bull, "bull": bull}


def rv20(close: pd.Series) -> pd.Series:
    return np.log(close / close.shift(1)).rolling(20).std() * math.sqrt(252)


def hist_leg(close: pd.Series, sessions: int, lo: float, hi: float, years: int = YEARS) -> Optional[Dict]:
    s = close.dropna()
    if len(s) < 500:
        return None
    s = s[s.index >= s.index[-1] - pd.DateOffset(years=years)]
    r = fwd(s, sessions)
    vol = rv20(s)
    edges = np.nanpercentile(vol.dropna(), [20, 40, 60, 80])
    now = float(vol.iloc[-1])
    b_now = int(np.searchsorted(edges, now))
    vb = vol.reindex(r.index).dropna().map(lambda x: int(np.searchsorted(edges, x)))

    def cell(b: int, w: int = 0) -> Optional[Dict]:
        rr = r.reindex(vb[(vb >= b - w) & (vb <= b + w)].index).dropna()
        if len(rr) / sessions < MIN_EFF:
            return None
        return {**zone(rr, lo, hi), "n_eff": round(len(rr) / sessions, 1), **({"wide": True} if w else {})}
    med = {}
    for c, m in (("bear", r <= lo), ("base", (r > lo) & (r < hi)), ("bull", r >= hi)):
        med[c] = float(r[m].median()) if m.sum() else None
    edges_pct = [round(float(e) * 100, 1) for e in edges]
    # 12 months: one quintile of 20 years is ~4 independent years, under MIN_EFF, so widen to the neighbouring quintiles
    return {"all": zone(r, lo, hi), "same": cell(b_now) or cell(b_now, 1), "up": cell(b_now + 1) if b_now < 4 else None,
            "down": cell(b_now - 1) if b_now > 0 else None, "med": med, "vol": round(now * 100, 1), "q": b_now,
            "edges": edges_pct, "n_eff": round(len(r) / sessions, 1)}


def ssi_leg(close: pd.Series, ssi: pd.Series, now: float, sessions: int, lo: float, hi: float) -> Optional[Dict]:
    if ssi is None or close is None:
        return None
    edges = list(SETTINGS.get("crash_odds", {}).get("buckets", [0, 35, 55, 70, 85, 101]))
    df = pd.DataFrame({"r": fwd(close, sessions)}).join(ssi.dropna().rename("ssi"), how="inner").dropna()
    if len(df) < 500:
        return None
    i = int(np.digitize([now], edges)[0] - 1)
    i = min(max(i, 0), len(edges) - 2)

    def cell(j: int) -> Optional[Dict]:
        if j < 0 or j > len(edges) - 2:
            return None
        m = (df["ssi"] >= edges[j]) & (df["ssi"] < edges[j + 1])
        if m.sum() / sessions < MIN_EFF:
            return None
        return {**zone(df.loc[m, "r"], lo, hi), "n_eff": round(m.sum() / sessions, 1), "lo": edges[j], "hi": min(edges[j + 1], 100)}
    return {"same": cell(i), "up": cell(i + 1), "down": cell(i - 1), "ssi": round(float(now), 1),
            "zone": f"{edges[i]}–{min(edges[i + 1], 100)}", "since": df.index[0].strftime("%Y-%m")}


def blend(legs: Dict[str, Optional[Dict]]) -> Optional[Dict[str, float]]:
    xs = [v for v in legs.values() if v and all(k in v for k in CLS)]
    if not xs:
        return None
    out = {c: float(np.mean([x[c] for x in xs])) for c in CLS}
    t = sum(out.values())
    return {c: out[c] / t for c in CLS} if t > 0 else None


def _series(eng, sym: str) -> pd.Series:
    m = getattr(eng, "market", None)
    try:
        return m.series(sym).dropna() if m is not None else pd.Series(dtype=float)
    except Exception:  # noqa: BLE001
        return pd.Series(dtype=float)


def _ssi(eng) -> Tuple[Optional[pd.Series], Optional[float]]:
    st = getattr(eng, "stress", None)
    if st is None:
        return None, None
    try:
        from .stress import ref_history
        h = ref_history(st, 500)
    except Exception:  # noqa: BLE001
        h = getattr(st, "history", None)
    sc = getattr(st, "score", None)
    return h, (float(sc) if sc is not None else None)


def _recession(eng) -> Optional[float]:
    for h in ((getattr(eng, "outlook", None) or {}).get("horizons") or []):
        if h.get("months") == 12 and h.get("prob") is not None:
            return float(h["prob"])
    return None


def build(eng, today: Optional[date] = None, implied: Optional[Dict] = None) -> Optional[Dict]:
    today = today or date.today()
    ssi_h, ssi_now = _ssi(eng)
    rows = []
    for sym, opt, name in IDX:
        close = _series(eng, sym)
        if len(close) < 500:
            continue
        ref = float(close.iloc[-1])
        for days, (sessions, lo, hi, hz) in HZ.items():
            h = hist_leg(close, sessions, lo, hi)
            if not h:
                continue
            m = None
            if opt:
                try:
                    from . import implied_dist as ID
                    m = ID.zone_odds(opt, days, lo, hi, today, implied)
                except Exception:  # noqa: BLE001
                    m = None
            sl = ssi_leg(close, ssi_h, ssi_now, sessions, lo, hi) if ssi_now is not None else None
            legs = {"mkt": m, "hist": h.get("same"), "model": (sl or {}).get("same")}
            b = blend(legs)
            if not b:
                continue
            flips = []
            if sl:
                for k, word in (("up", "升到"), ("down", "降到")):
                    c = sl.get(k)
                    if c:
                        edge = c["lo"] if k == "up" else c["hi"]
                        flips.append({"what": f"壓力指數{word} {edge:g}{'以上' if k == 'up' else '以下'}（現在 {sl['ssi']:.0f}）",
                                      "bear": c["bear"], "bull": c["bull"], "now": sl["same"]["bear"] if sl.get("same") else None})
            for k, word in (("up", "升"), ("down", "降")):
                c = h.get(k)
                if c:
                    qi = h["q"] + (1 if k == "up" else -1)
                    edge = h["edges"][qi - 1] if k == "up" else h["edges"][h["q"] - 1]
                    flips.append({"what": f"20 日波動{word}到年化 {edge:.0f}%{'以上' if k == 'up' else '以下'}（現在 {h['vol']:.0f}%）",
                                  "bear": c["bear"], "bull": c["bull"], "now": (h.get("same") or {}).get("bear")})
            lv = {c: (ref * (1 + h["med"][c]) if h["med"].get(c) is not None else None) for c in CLS}
            rows.append({"sym": sym, "name": name, "h": days, "hz": hz, "lo": lo, "hi": hi, "ref": ref,
                         "ref_day": close.index[-1].strftime("%Y-%m-%d"), "legs": legs, "blend": b, "base_rate": h["all"],
                         "med": h["med"], "lv": lv, "flips": flips, "vol": h["vol"],
                         "ssi": (sl or {}).get("ssi"), "zone": (sl or {}).get("zone"), "mkt_day": (m or {}).get("day")})
    if not rows:
        return None
    return {"rows": rows, "rec": _recession(eng), "asof": today.isoformat()}


# ---------------------------------------------------------------- ledger and scoring
def _load(path) -> Dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def update_log(v: Dict, today: date) -> Dict:
    """One row per (index close day, index, horizon): the blend, each leg and the all-history base rate."""
    lg = _load(LOG_FILE)
    rows = {(r["d"], r["sym"], r["h"]): r for r in lg.get("rows") or []}
    for r in v.get("rows") or []:
        rows[(r["ref_day"], r["sym"], r["h"])] = {
            "d": r["ref_day"], "sym": r["sym"], "h": r["h"], "ref": round(r["ref"], 2), "lo": r["lo"], "hi": r["hi"],
            "due": (date.fromisoformat(r["ref_day"]) + timedelta(days=r["h"])).isoformat(),
            "p": {k: ({c: round(x[c], 4) for c in CLS} if x else None) for k, x in {**r["legs"], "blend": r["blend"], "base": r["base_rate"]}.items()}}
    cut = (today - timedelta(days=KEEP_DAYS)).isoformat()
    lg["rows"] = sorted((r for r in rows.values() if r["d"] >= cut), key=lambda r: (r["d"], r["sym"], r["h"]))
    try:
        tmp = LOG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(lg, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(LOG_FILE)
    except OSError as e:
        log.warning("scenario log not saved: %s", e)
    return lg


def brier(p: Dict[str, float], out: str) -> float:
    return float(sum((p[c] - (1.0 if c == out else 0.0)) ** 2 for c in CLS))


def score(lg: Dict, closes: Dict[str, pd.Series], today: date) -> Dict[str, Dict]:
    """Matured rows: outcome class from the close on (or just before) the due day; Brier of each source, top-call hits,
    and how often the most common class happened (the 'always say the usual' baseline for hits)."""
    out: Dict[str, Dict] = {}
    for r in lg.get("rows") or []:
        if r["due"] >= today.isoformat():
            continue
        s = closes.get(r["sym"])
        if s is None or not len(s):
            continue
        v = s[s.index.normalize() <= pd.Timestamp(r["due"])]
        if not len(v) or (pd.Timestamp(r["due"]) - v.index[-1].normalize()).days > 5:
            continue
        ret = float(v.iloc[-1]) / r["ref"] - 1
        cls = "bear" if ret <= r["lo"] else "bull" if ret >= r["hi"] else "base"
        k = f'{r["sym"]}:{r["h"]}'
        o = out.setdefault(k, {"n": 0, "top_hits": 0, "cls": {c: 0 for c in CLS}, "brier": {}, "last": None})
        o["n"] += 1
        o["cls"][cls] += 1
        o["last"] = r["due"]
        b = r["p"].get("blend")
        if b:
            o["top_hits"] += int(max(CLS, key=lambda c: b[c]) == cls)
        for src, p in r["p"].items():
            if p:
                o["brier"].setdefault(src, []).append(brier(p, cls))
    for o in out.values():
        o["brier"] = {k: round(float(np.mean(x)), 3) for k, x in o["brier"].items()}
        o["common"] = max(o["cls"].values()) if o["n"] else 0
    return out


def view(eng, today: Optional[date] = None) -> Optional[Dict]:
    today = today or date.today()
    v = build(eng, today)
    if not v:
        return None
    lg = update_log(v, today)
    v["score"] = score(lg, {sym: _series(eng, sym) for sym, _o, _n in IDX}, today)
    v["days_logged"] = len({r["d"] for r in lg.get("rows") or []})
    return v
