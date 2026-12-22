"""本站總預測：把各個模型合成一個機率，成績好的模型說話比較大聲（2026-12-21，SK 選「19 項分批做」的第 2 項）。

目標（跟多空情境劇本同一套區間）：標普 500、台股加權指數 3 個月（±10%）與 12 個月（±15%）後收在悲觀／基本／樂觀；
10 年期美債殖利率 3 個月後比現在高還是低。

各方（腿）：
  股市  市場（選擇權整條曲線，只有標普）、歷史（波動相近）、本站壓力指數、歷史相似期（analog_fc）、一律報歷史平均。
  10 年債  歷史相似期、合理殖利率模型（偏離跟今天相近的月份）、一律報歷史平均。
權重怎麼來：2006 年以來每個月底，用「當時已知」的資料把每一方重算一次（walk-forward），找出合起來 Brier 分數最低的比例
（每 5% 一格窮舉），再往「平均分配」拉一半，避免照著過去過度擬合。選擇權那一方沒有歷史可以重算，固定分到平均的一份。
上線後每天記一筆，到期用實際收盤對答案；某個目標累積 60 筆到期紀錄後，改用上線後的真實成績重算權重。
統計描述，不是買賣建議。"""
from __future__ import annotations

import itertools
import json
import logging
import time
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from ..config import DATA_DIR
from . import analog_fc as AF
from . import scenarios as SC
from . import ust_fair as UF

log = logging.getLogger(__name__)
LOG_FILE = DATA_DIR / "econ_ensemble_log.json"     # econ_* is kept by the site workflow's cache
W_FILE = DATA_DIR / "econ_ensemble_w.json"
W_MAX_AGE_D = 7
LIVE_MIN = 60
SHRINK = 0.5
STEP = 0.05
CLS = SC.CLS
EQ = (("^GSPC", "spx", "標普 500"), ("^TWII", "twii", "台股加權指數"))
LEG_ZH = {"mkt": "選擇權", "hist": "歷史（波動相近）", "model": "本站壓力指數", "analog": "歷史相似期", "base": "一律報歷史平均",
          "fair": "合理殖利率模型"}
KEEP_DAYS = 2 * 365 + 30
_MEMO: Dict = {}


# ---------------------------------------------------------------- scoring helpers
def brier3(p: Dict[str, float], out: str) -> float:
    return float(sum((p[c] - (1.0 if c == out else 0.0)) ** 2 for c in CLS))


def brier2(p: float, up: bool) -> float:
    return 2 * (p - (1.0 if up else 0.0)) ** 2           # both classes, same scale as brier3


def cls_of(r: float, lo: float, hi: float) -> str:
    return "bear" if r <= lo else "bull" if r >= hi else "base"


def mix3(legs: Dict[str, Optional[Dict]], w: Dict[str, float]) -> Optional[Dict[str, float]]:
    use = {k: v for k, v in legs.items() if v and all(c in v for c in CLS) and w.get(k, 0) > 0}
    if not use:
        return None
    t = sum(w[k] for k in use)
    out = {c: sum(w[k] * use[k][c] for k in use) / t for c in CLS}
    s = sum(out.values())
    return {c: out[c] / s for c in CLS}


def mix2(legs: Dict[str, Optional[float]], w: Dict[str, float]) -> Optional[float]:
    use = {k: v for k, v in legs.items() if v is not None and w.get(k, 0) > 0}
    if not use:
        return None
    t = sum(w[k] for k in use)
    return sum(w[k] * use[k] for k in use) / t


def simplex(n: int, step: float = STEP):
    m = int(round(1 / step))
    for c in itertools.product(range(m + 1), repeat=n - 1):
        if sum(c) <= m:
            yield [x / m for x in c] + [(m - sum(c)) / m]


def stack(rows: List[Dict], legs: List[str], kind: str = "3") -> Dict:
    """Weights (summing to 1) that minimise the mean Brier of the mix on `rows` (each {leg: probs, 'y': outcome}),
    shrunk halfway to equal weights.  Also each leg's own Brier and the mix's, for the card."""
    rows = [r for r in rows if all(r.get(k) is not None for k in legs)]
    if len(rows) < 24 or not legs:
        eq = {k: 1 / len(legs) for k in legs} if legs else {}
        return {"w": eq, "n": len(rows), "own": {}, "mix": None, "fitted": False}
    f = brier3 if kind == "3" else brier2
    P = {k: [r[k] for r in rows] for k in legs}
    Y = [r["y"] for r in rows]
    own = {k: float(np.mean([f(p, y) for p, y in zip(P[k], Y)])) for k in legs}
    best, best_w = None, None
    for wv in simplex(len(legs)):
        w = dict(zip(legs, wv))
        if kind == "3":
            s = np.mean([f({c: sum(w[k] * P[k][i][c] for k in legs) for c in CLS}, Y[i]) for i in range(len(rows))])
        else:
            s = np.mean([f(sum(w[k] * P[k][i] for k in legs), Y[i]) for i in range(len(rows))])
        if best is None or s < best - 1e-12:
            best, best_w = s, w
    eq = 1 / len(legs)
    w = {k: (1 - SHRINK) * best_w[k] + SHRINK * eq for k in legs}
    if kind == "3":
        mixed = float(np.mean([f({c: sum(w[k] * P[k][i][c] for k in legs) for c in CLS}, Y[i]) for i in range(len(rows))]))
    else:
        mixed = float(np.mean([f(sum(w[k] * P[k][i] for k in legs), Y[i]) for i in range(len(rows))]))
    return {"w": w, "n": len(rows), "own": {k: round(v, 4) for k, v in own.items()}, "mix": round(mixed, 4),
            "best_raw": round(float(best), 4), "fitted": True, "since": None}


# ---------------------------------------------------------------- walk-forward rows for the equity legs
def _ssi(eng) -> Tuple[Optional[pd.Series], Optional[float]]:
    try:
        return SC._ssi(eng)
    except Exception:  # noqa: BLE001
        return None, None


def eq_backtest(close: pd.Series, ssi: Optional[pd.Series], an_rows: List[Dict], days: int) -> List[Dict]:
    """Month-end rows since 2006: hist / SSI legs recomputed from the data before t, the analog leg from analog_fc's
    walk-forward, the base rate = the hist leg's all-history share, and the realised class."""
    sessions, lo, hi, _hz = SC.HZ[days]
    s = close.dropna()
    out = []
    by_t = {r["t"]: r for r in an_rows}
    for t, ar in sorted(by_t.items()):
        c = s[s.index <= t]
        if len(c) < 600:
            continue
        p = s.index.searchsorted(t, side="right") - 1
        if p + sessions >= len(s):
            continue
        y = cls_of(float(s.iloc[p + sessions] / s.iloc[p] - 1), lo, hi)
        h = SC.hist_leg(c, sessions, lo, hi)
        row = {"t": t, "y": y, "analog": ar.get("p3"), "hist": (h or {}).get("same"), "base": (h or {}).get("all")}
        if ssi is not None and len(ssi.dropna()):
            ss = ssi.dropna()
            ss = ss[ss.index <= t]
            if len(ss) > 500:
                sl = SC.ssi_leg(c, ss, float(ss.iloc[-1]), sessions, lo, hi)
                row["model"] = (sl or {}).get("same")
        for k in ("analog", "hist", "base", "model"):
            v = row.get(k)
            if v is not None:
                row[k] = {cc: float(v[cc]) for cc in CLS}
        out.append(row)
    return out


def y10_backtest(an_rows: List[Dict], w: pd.DataFrame) -> List[Dict]:
    """10-year 3-month direction rows: analog P(up), fair-value P(up) from earlier months with a similar gap, base."""
    out = []
    if w is None or not len(w):
        return out
    w = w.dropna(subset=["gap"])
    chg = w["y10"].shift(-3) - w["y10"]
    for r in an_rows:
        t = r["t"]
        if t not in w.index:
            continue
        past = w[w.index <= t - pd.DateOffset(months=3)].copy()
        past["chg"] = chg.reindex(past.index)
        past = past.dropna(subset=["chg"])
        if len(past) < 24:
            continue
        g = float(w.loc[t, "gap"])
        sim = past[(past["gap"] - g).abs() <= 0.25]
        fair = float(((sim["chg"] > 0).sum() + 10 * (past["chg"] > 0).mean()) / (len(sim) + 10))
        out.append({"t": t, "y": r["y"] > 0, "analog": r["p"], "fair": fair, "base": r["b"]})
    return out


# ---------------------------------------------------------------- weights (cached a week)
def _load(path) -> Dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save(path, obj) -> None:
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        log.warning("%s not saved: %s", path.name, e)


def weights(eng, an: Dict, ust: Optional[Dict], today: date, force: bool = False) -> Dict:
    cache = _load(W_FILE)
    if not force and cache.get("d") and (today - date.fromisoformat(cache["d"])).days < W_MAX_AGE_D and cache.get("t"):
        return cache
    full = AF.build(eng, today=today, wf=True) or {}      # the analog walk-forward (~8 s) only runs with the weekly refit
    rows = full.get("_wf_rows") or {}
    ssi, _now = _ssi(eng)
    out: Dict = {"d": today.isoformat(), "t": {}, "an_wf": full.get("wf") or {}}
    for sym, key, _zh in EQ:
        close = AF._get_funcs(eng)[1](sym) if eng is not None else None
        if close is None or len(close.dropna()) < 2000:
            continue
        for days in SC.HZ:
            ar = rows.get(f"{key}:{days}") or []
            bt = eq_backtest(close, ssi, ar, days)
            legs = [k for k in ("hist", "model", "analog", "base") if sum(1 for r in bt if r.get(k)) >= 0.8 * max(len(bt), 1)]
            st = stack(bt, legs, "3")
            st["since"] = bt[0]["t"].strftime("%Y-%m") if bt else None
            out["t"][f"{sym}:{days}"] = st
    if ust and ust.get("hist") is not None:
        bt = y10_backtest(rows.get("y10:91") or [], ust["hist"])
        st = stack(bt, ["analog", "fair", "base"], "2")
        st["since"] = bt[0]["t"].strftime("%Y-%m") if bt else None
        out["t"]["DGS10:91"] = st
    _save(W_FILE, out)
    return out


def with_mkt(w: Dict[str, float], has_mkt: bool) -> Dict[str, float]:
    """The option leg has no history to test: it gets an equal share, the tested legs keep their proportions."""
    if not has_mkt:
        return dict(w)
    n = len(w) + 1
    return {**{k: v * (n - 1) / n for k, v in w.items()}, "mkt": 1 / n}


# ---------------------------------------------------------------- live ledger
def update_log(v: Dict, today: date) -> Dict:
    lg = _load(LOG_FILE)
    rows = {(r["d"], r["k"]): r for r in lg.get("rows") or []}
    for t in v.get("targets") or []:
        rows[(t["ref_day"], t["k"])] = {"d": t["ref_day"], "k": t["k"], "ref": round(t["ref"], 4), "h": t["h"],
                                        "due": (date.fromisoformat(t["ref_day"]) + timedelta(days=t["h"])).isoformat(),
                                        "lo": t.get("lo"), "hi": t.get("hi"), "kind": t["kind"],
                                        "p": {k: (({c: round(x[c], 4) for c in CLS} if isinstance(x, dict) else round(x, 4)) if x is not None else None)
                                              for k, x in {**t["legs"], "ens": t["ens"]}.items()}}
    cut = (today - timedelta(days=KEEP_DAYS)).isoformat()
    lg["rows"] = sorted((r for r in rows.values() if r["d"] >= cut), key=lambda r: (r["d"], r["k"]))
    _save(LOG_FILE, lg)
    return lg


def score(lg: Dict, series: Dict[str, pd.Series], today: date) -> Dict[str, Dict]:
    out: Dict[str, Dict] = {}
    for r in lg.get("rows") or []:
        if r["due"] >= today.isoformat():
            continue
        sym = r["k"].split(":")[0]
        s = series.get(sym)
        if s is None or not len(s):
            continue
        v = s[s.index.normalize() <= pd.Timestamp(r["due"])]
        if not len(v) or (pd.Timestamp(r["due"]) - v.index[-1].normalize()).days > 5:
            continue
        o = out.setdefault(r["k"], {"n": 0, "brier": {}, "hits": 0})
        o["n"] += 1
        if r["kind"] == "3":
            y = cls_of(float(v.iloc[-1]) / r["ref"] - 1, r["lo"], r["hi"])
            for k, p in r["p"].items():
                if p:
                    o["brier"].setdefault(k, []).append(brier3(p, y))
            e = r["p"].get("ens")
            if e:
                o["hits"] += int(max(CLS, key=lambda c: e[c]) == y)
        else:
            up = float(v.iloc[-1]) > r["ref"]
            for k, p in r["p"].items():
                if p is not None:
                    o["brier"].setdefault(k, []).append(brier2(p, up))
            e = r["p"].get("ens")
            if e is not None:
                o["hits"] += int((e >= 0.5) == up)
    for o in out.values():
        o["brier"] = {k: round(float(np.mean(x)), 4) for k, x in o["brier"].items()}
    return out


def live_weights(lg: Dict, series: Dict[str, pd.Series], today: date, key: str, legs: List[str], kind: str) -> Optional[Dict]:
    """After LIVE_MIN matured rows for a target: stack on the live rows (the option leg included)."""
    rows = []
    for r in lg.get("rows") or []:
        if r["k"] != key or r["due"] >= today.isoformat():
            continue
        s = series.get(key.split(":")[0])
        if s is None:
            continue
        v = s[s.index.normalize() <= pd.Timestamp(r["due"])]
        if not len(v):
            continue
        ret = float(v.iloc[-1]) / r["ref"] - 1
        y = cls_of(ret, r["lo"], r["hi"]) if kind == "3" else ret > 0
        rows.append({**{k: r["p"].get(k) for k in legs}, "y": y})
    if len(rows) < LIVE_MIN:
        return None
    st = stack(rows, legs, kind)
    return st if st.get("fitted") else None


# ---------------------------------------------------------------- the view
def _analog(eng, today: date) -> Optional[Dict]:
    m = getattr(eng, "market", None)
    key = ("an", today.isoformat(), id(eng), len(m.series("^GSPC")) if m is not None else 0)
    if key not in _MEMO:
        _MEMO.clear()
        _MEMO[key] = AF.build(eng, today=today, wf=False)
    return _MEMO[key]


def analog_view(eng, today: Optional[date] = None) -> Optional[Dict]:
    """The analog card: today's analogs + the walk-forward score kept with the weekly weights."""
    today = today or date.today()
    v = _analog(eng, today)
    if not v:
        return None
    w = _load(W_FILE)
    return {**v, "wf": w.get("an_wf") or {}, "wf_day": w.get("d")}


def build(eng, today: Optional[date] = None) -> Optional[Dict]:
    today = today or date.today()
    an = _analog(eng, today)
    if not an:
        return None
    try:
        ust = UF.build(eng, today=today)
    except Exception as e:  # noqa: BLE001
        log.warning("ust_fair failed: %s", e)
        ust = None
    try:
        sc = SC.build(eng, today)
    except Exception as e:  # noqa: BLE001
        log.warning("scenarios failed: %s", e)
        sc = None
    W = weights(eng, an, ust, today)
    _get, px = AF._get_funcs(eng)
    series = {sym: px(sym) for sym, _k, _z in EQ}
    fr = getattr(eng, "fred", None)
    series["DGS10"] = fr.get("DGS10") if fr is not None else None
    lg = _load(LOG_FILE)
    targets = []
    for r in (sc or {}).get("rows") or []:
        k = f'{r["sym"]}:{r["h"]}'
        akey = f'{[e[1] for e in EQ if e[0] == r["sym"]][0]}:{r["h"]}'
        legs = {"mkt": r["legs"].get("mkt"), "hist": r["legs"].get("hist"), "model": r["legs"].get("model"),
                "analog": (an.get("stats") or {}).get(akey, {}).get("cls"), "base": r.get("base_rate")}
        bt = (W.get("t") or {}).get(k) or {}
        lw = live_weights(lg, series, today, k, [x for x in legs if legs[x]], "3")
        if lw:
            w, wsrc = lw["w"], "live"
        else:
            w = with_mkt(bt.get("w") or {}, bool(legs.get("mkt")))
            wsrc = "backtest" if bt.get("fitted") else "equal"
            if not w:
                w = {x: 1.0 for x in legs if legs[x]}
        ens = mix3(legs, w)
        if not ens:
            continue
        targets.append({"k": k, "sym": r["sym"], "name": r["name"], "h": r["h"], "hz": r["hz"], "lo": r["lo"], "hi": r["hi"],
                        "ref": r["ref"], "ref_day": r["ref_day"], "kind": "3", "legs": legs, "w": w, "wsrc": wsrc, "bt": bt,
                        "ens": ens, "lv": r.get("lv")})
    # 10-year, 3 months: up or down
    s10 = (an.get("stats") or {}).get("y10:91")
    if s10 and ust:
        legs2 = {"analog": s10.get("up"), "fair": UF.p_up(ust, 3), "base": s10.get("base_up")}
        bt = (W.get("t") or {}).get("DGS10:91") or {}
        lw = live_weights(lg, series, today, "DGS10:91", [x for x in legs2 if legs2[x] is not None], "2")
        w = lw["w"] if lw else (bt.get("w") or {x: 1.0 for x in legs2})
        e = mix2(legs2, w)
        if e is not None:
            targets.append({"k": "DGS10:91", "sym": "DGS10", "name": "10 年期美債殖利率", "h": 91, "hz": "3 個月",
                            "ref": ust["y10"], "ref_day": ust["y10_day"], "kind": "2", "legs": legs2, "w": w,
                            "wsrc": "live" if lw else "backtest" if bt.get("fitted") else "equal", "bt": bt, "ens": e})
    if not targets:
        return None
    lg = update_log({"targets": targets}, today)
    return {"asof": today.isoformat(), "targets": targets, "score": score(lg, series, today),
            "days_logged": max([sum(1 for r in lg.get("rows") or [] if r["k"] == t["k"]) for t in targets] or [0]), "rec": (sc or {}).get("rec"), "w_day": W.get("d"),
            "ust": {k: ust[k] for k in ("y10", "fair", "gap")} if ust else None}
