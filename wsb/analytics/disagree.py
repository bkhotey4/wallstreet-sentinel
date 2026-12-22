"""分歧榜：市場和模型、或兩個市場，現在意見差最多的地方（2026-12-21，SK 選「19 項分批做」的第 4 項）。

不用 AI，全部是本站已經算好的數字互相比：
1. 本站總預測的各方（選擇權、歷史、壓力指數、歷史相似期、合理殖利率）對同一個目標的機率差多少，誰最悲觀、誰最樂觀。
   上線後每天的各方機率已經記在 econ_ensemble_log.json；到期後，在「分歧 ≥ 15 個百分點」的日子比較各方的 Brier，
   就知道吵架時誰比較常對。
2. 聯邦基金利率：期貨隱含 6 個月後的利率 vs 泰勒法則。
3. 10 年期美債：實際殖利率 vs 合理殖利率模型（偏離跟今天相近的月份，3 個月內往合理值靠近的比例）。
4. 股市恐慌 vs 債市恐慌：VIX 和 Baa 公司債利差各自在歷史的百分位（只用當時以前的資料），差很多時，
   過去 3 個月是誰往誰靠、標普 500 之後 3 個月表現。
統計描述，不是買賣建議。
"""
from __future__ import annotations

from datetime import date
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd

BIG = 0.15                 # legs this far apart (probability points) count as a real disagreement
GAP = 0.30                 # VIX vs credit percentile gap that counts as "disagreeing"
LEG_ZH = {"mkt": "選擇權", "hist": "歷史（波動相近）", "model": "本站壓力指數", "analog": "歷史相似期", "fair": "合理殖利率模型"}


def _exp_pct(m: pd.Series, min_n: int = 60) -> pd.Series:
    v = m.values
    return pd.Series([np.nan if i < min_n else float((v[:i] < v[i]).mean()) for i in range(len(v))], index=m.index)


# ------------------------------------------------------------ 1. the ensemble's legs
def legs_spread(t: Dict) -> Optional[Dict]:
    legs = {k: p for k, p in (t.get("legs") or {}).items() if k != "base" and p is not None}
    if len(legs) < 2:
        return None
    if t["kind"] == "3":
        best = None
        for c, zh in (("bear", "悲觀"), ("bull", "樂觀")):
            vals = {k: float(p[c]) for k, p in legs.items() if isinstance(p, dict) and p.get(c) is not None}
            if len(vals) < 2:
                continue
            hi, lo = max(vals, key=vals.get), min(vals, key=vals.get)
            x = {"cls": c, "cls_zh": zh, "hi": hi, "hi_p": vals[hi], "lo": lo, "lo_p": vals[lo], "spread": vals[hi] - vals[lo]}
            if best is None or x["spread"] > best["spread"]:
                best = x
        return best
    vals = {k: float(p) for k, p in legs.items()}
    hi, lo = max(vals, key=vals.get), min(vals, key=vals.get)
    return {"cls": "up", "cls_zh": "上升", "hi": hi, "hi_p": vals[hi], "lo": lo, "lo_p": vals[lo], "spread": vals[hi] - vals[lo]}


def legs_record(lg: Dict, series: Dict[str, pd.Series], today: date) -> Dict[str, Dict]:
    """Among matured log rows where legs disagreed by ≥ BIG: each leg's Brier (lower = closer)."""
    from .ensemble_fc import brier2, brier3, cls_of
    out: Dict[str, Dict] = {}
    for r in lg.get("rows") or []:
        if r["due"] >= today.isoformat():
            continue
        t = {"kind": r["kind"], "legs": {k: v for k, v in (r.get("p") or {}).items() if k != "ens"}}
        sp = legs_spread(t)
        if not sp or sp["spread"] < BIG:
            continue
        s = series.get(r["k"].split(":")[0])
        if s is None or not len(s):
            continue
        v = s[s.index.normalize() <= pd.Timestamp(r["due"])]
        if not len(v):
            continue
        o = out.setdefault(r["k"], {"n": 0, "brier": {}})
        o["n"] += 1
        for k, p in t["legs"].items():
            if p is None or k == "base":
                continue
            if r["kind"] == "3":
                o["brier"].setdefault(k, []).append(brier3(p, cls_of(float(v.iloc[-1]) / r["ref"] - 1, r["lo"], r["hi"])))
            else:
                o["brier"].setdefault(k, []).append(brier2(p, float(v.iloc[-1]) > r["ref"]))
    for o in out.values():
        o["brier"] = {k: float(np.mean(x)) for k, x in o["brier"].items()}
    return out


# ------------------------------------------------------------ 4. stock fear vs credit fear
def fear_gap(vix: pd.Series, baa: pd.Series, spx: pd.Series) -> Optional[Dict]:
    m = pd.concat([vix.resample("ME").mean(), baa.resample("ME").mean(), spx.resample("ME").last()], axis=1,
                  keys=["vix", "baa", "spx"]).dropna()
    if len(m) < 180:
        return None
    pv, pb = _exp_pct(m["vix"]), _exp_pct(m["baa"])
    d = pd.DataFrame({"pv": pv, "pb": pb, "spx": m["spx"]}).dropna()
    d["g"] = d["pv"] - d["pb"]
    d["dv"] = d["pv"].shift(-3) - d["pv"]
    d["db"] = d["pb"].shift(-3) - d["pb"]
    d["r3"] = d["spx"].shift(-3) / d["spx"] - 1
    now_v = float((m["vix"].values[:-1] < m["vix"].values[-1]).mean())
    now_b = float((m["baa"].values[:-1] < m["baa"].values[-1]).mean())
    gnow = now_v - now_b
    h = d.dropna()
    def grp(x: pd.DataFrame) -> Dict:
        if not len(x):
            return {"n": 0}
        # who closed the gap: the side whose percentile moved more in the other's direction
        vmove = (-np.sign(x["g"]) * x["dv"]).clip(lower=0)
        bmove = (np.sign(x["g"]) * x["db"]).clip(lower=0)
        return {"n": int(len(x)), "vix_moved": float((vmove > bmove).mean()), "r3": float(x["r3"].median()),
                "r3_up": float((x["r3"] > 0).mean())}
    calm_v = h[h["g"] <= -GAP]          # stocks calm, credit worried
    calm_b = h[h["g"] >= GAP]           # stocks worried, credit calm
    return {"vix": float(vix.dropna().iloc[-1]), "baa": float(baa.dropna().iloc[-1]), "pv": now_v, "pb": now_b, "gap": gnow,
            "since": int(m.index[0].year), "calm_v": grp(calm_v), "calm_b": grp(calm_b), "all": grp(h),
            "state": "calm_v" if gnow <= -GAP else "calm_b" if gnow >= GAP else "agree"}


# ------------------------------------------------------------ the board
def build(ens: Optional[Dict], tay: Optional[Dict], ust: Optional[Dict], px: Callable[[str], Optional[pd.Series]],
          get: Callable[[str], Optional[pd.Series]], lg: Optional[Dict] = None, today: Optional[date] = None) -> Optional[Dict]:
    today = today or date.today()
    items: List[Dict] = []
    for t in (ens or {}).get("targets") or []:
        sp = legs_spread(t)
        if sp:
            items.append({"kind": "legs", "name": f'{t["name"]} {t["hz"]}', "k": t["k"], "size": sp["spread"], **sp})
    if tay and tay.get("path"):
        six = [p for p in tay["path"] if p["ahead"] <= 7]
        far = six[-1] if six else tay["path"][0]
        rule = max(float(tay["rules"]["bal"]), 0.125)
        items.append({"kind": "taylor", "name": "聯邦基金利率", "size": abs(far["rate"] - rule) / 2.0, "mkt": far["rate"], "ym": far["ym"],
                      "rule": rule, "lo": float(tay["rule_lo"]), "hi": float(tay["rule_hi"]), "now": float(tay["i_now"])})
    if ust:
        r3 = (ust.get("revert") or {}).get(3) or {}
        items.append({"kind": "ust", "name": "10 年期美債殖利率", "size": abs(float(ust["gap"])) / 1.0, "y10": float(ust["y10"]),
                      "fair": float(ust["fair"]), "gap": float(ust["gap"]), "pct": ust.get("gap_pct"), "toward": r3.get("toward"),
                      "n_big": r3.get("n_big")})
    fg = None
    try:
        vix, baa, spx = px("^VIX"), get("BAA10Y"), px("^GSPC")
        if vix is not None and baa is not None and spx is not None:
            fg = fear_gap(vix.dropna(), baa.dropna(), spx.dropna())
    except Exception:  # noqa: BLE001
        fg = None
    if fg:
        items.append({"kind": "fear", "name": "股市恐慌 vs 債市恐慌", "size": abs(fg["gap"]) / GAP * BIG, **fg})
    if not items:
        return None
    rec = {}
    if lg:
        ser = {s: px(s) for s in ("^GSPC", "^TWII")}
        ser = {k: v.dropna() for k, v in ser.items() if v is not None}
        try:
            y10 = get("DGS10")
            if y10 is not None:
                ser["DGS10"] = y10.dropna()
                ser["^TNX"] = y10.dropna()
        except Exception:  # noqa: BLE001
            pass
        rec = legs_record(lg, ser, today)
    items.sort(key=lambda x: -x["size"])
    return {"items": items, "rec": rec, "asof": today.isoformat()}
