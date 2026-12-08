"""總經情蒐、判斷與預測補強（2026-12-08，使用者：「1～10 都做」）。全部是固定規則與走步樣本外測試，不是 AI 判讀。

* surprise：經濟驚奇指數（第 5 項）。每個數據「公布值減市場預期」除以該數據過去意外幅度的標準差，依「越高對景氣越好／
  通膨越熱」統一方向，再用 30 天半衰期加權平均過去 90 天，分成景氣與通膨兩條線。正值＝最近數據普遍好於（熱於）預期。
* highfreq：高頻景氣（第 6 項）：紐約聯準會每週經濟指數 WEI、TSA 機場安檢人數、初領失業金四週平均。
* cpi：CPI 公布前估算（第 8 項）：核心 CPI 月增用近 3 個月平均與上月住房分項；整體 CPI 再加上當月汽油零售價變動。
* tw_exports：台灣出口年增估算（第 8 項）：上月出口年增、上月外銷訂單動向指數、當月費城半導體年增。韓國出口快報
  （比台灣早兩三週）並列當作對照，不進模型。
* first_print：公布前估算的誤差，改用「第一次公布的數字」重新量（第 9 項），和用修正後歷史數字量的誤差並列。
* transitions：總經象限轉換機率（第 10 項）：用同一套象限規則回推過去每個月的象限，統計「現在這個象限，一個月、
  三個月後落在哪個象限」的歷史頻率，以及每個象限之後 3 個月標普 500 的中位數報酬。
* fed_text：褐皮書與 FOMC 會議紀錄的用詞次數變化（第 7 項）。
* predmkt：Kalshi／Polymarket 的群眾機率整理（第 4 項）。

描述與估算用，誤差都寫在頁面上；不是預測保證，也不是買賣建議。"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from . import nowcast as NC

GROWTH_KEYS = ("nfp", "retail", "ism_mfg", "ism_svc", "jolts", "claims", "gdp", "umich", "durable", "indpro")
INFL_KEYS = ("cpi", "pce", "ppi")
HALF_LIFE = 30.0
WINDOW = 90


# ───────────────────────── 5. 經濟驚奇指數 ─────────────────────────
def surprises(events: List[Dict]) -> List[Dict]:
    """Released events → standardized surprises {date, key, group, z, label, a, c}. Per key, z = diff / std of that key's
    past diffs (all history in the cache, at least 6), signed by the event's own direction (claims: lower = stronger)."""
    from .macro_events import EV
    rows = []
    for e in events:
        k = e.get("key")
        if k not in GROWTH_KEYS and k not in INFL_KEYS:
            continue
        prim = (e.get("rows") or [{}])[0]
        if prim.get("diff") is None:
            continue
        rows.append({"date": e["date"], "key": k, "diff": float(prim["diff"]) * EV[k]["hawk"], "label": prim.get("label"),
                     "zh": EV[k]["zh"], "a": prim.get("a"), "c": prim.get("c"), "group": "growth" if k in GROWTH_KEYS else "infl"})
    out = []
    for k in {r["key"] for r in rows}:
        xs = [r for r in rows if r["key"] == k]
        sd = float(np.std([r["diff"] for r in xs], ddof=1)) if len(xs) >= 6 else None
        if not sd:
            continue
        for r in xs:
            out.append({**r, "z": float(np.clip(r["diff"] / sd, -3, 3))})
    return sorted(out, key=lambda r: r["date"])


def surprise_index(sur: List[Dict], asof: date, group: str) -> Optional[Tuple[float, int]]:
    lo = (asof - timedelta(days=WINDOW)).isoformat()
    xs = [r for r in sur if r["group"] == group and lo < r["date"] <= asof.isoformat()]
    if len(xs) < 3:
        return None
    w = np.array([0.5 ** ((asof - date.fromisoformat(r["date"])).days / HALF_LIFE) for r in xs])
    return float(np.dot(w, [r["z"] for r in xs]) / w.sum()), len(xs)


def surprise(events: List[Dict], today: Optional[date] = None) -> Optional[Dict]:
    today = today or date.today()
    sur = surprises(events)
    if not sur:
        return None
    out: Dict = {"asof": today.isoformat(), "n": len(sur), "since": sur[0]["date"]}
    for g in ("growth", "infl"):
        now = surprise_index(sur, today, g)
        m1 = surprise_index(sur, today - timedelta(days=30), g)
        hist = []
        d = date.fromisoformat(sur[0]["date"]) + timedelta(days=WINDOW)
        while d <= today:
            v = surprise_index(sur, d, g)
            if v is not None:
                hist.append((d.isoformat(), round(v[0], 3)))
            d += timedelta(days=7)
        vals = [v for _d, v in hist]
        pct = (sum(v <= now[0] for v in vals) / len(vals) * 100) if now and len(vals) >= 20 else None
        out[g] = {"now": None if now is None else round(now[0], 2), "n": None if now is None else now[1],
                  "m1": None if m1 is None else round(m1[0], 2), "pct": None if pct is None else round(pct), "hist": hist}
    lo = (today - timedelta(days=45)).isoformat()
    recent = [r for r in sur if r["date"] >= lo]
    out["top"] = sorted(recent, key=lambda r: -abs(r["z"]))[:6]
    return out


def surprise_read(s: Dict) -> List[str]:
    def word(v, g):
        if v is None:
            return "樣本不足"
        if g == "growth":
            return "明顯好於預期" if v >= 0.5 else "略好於預期" if v >= 0.15 else "明顯差於預期" if v <= -0.5 else "略差於預期" if v <= -0.15 else "和預期差不多"
        return "明顯熱於預期" if v >= 0.5 else "略熱於預期" if v >= 0.15 else "明顯冷於預期" if v <= -0.5 else "略冷於預期" if v <= -0.15 else "和預期差不多"
    out = []
    for g, zh in (("growth", "景氣數據"), ("infl", "物價數據")):
        x = s.get(g) or {}
        if x.get("now") is None:
            continue
        chg = "" if x.get("m1") is None else f"，一個月前 {x['m1']:+.2f}（{'轉好' if g == 'growth' and x['now'] > x['m1'] else '轉差' if g == 'growth' else '升溫' if x['now'] > x['m1'] else '降溫'}）"
        out.append(f"{zh}最近 90 天{word(x['now'], g)}：指數 {x['now']:+.2f}（{x['n']} 筆數據）{chg}"
                   + (f"，在 {s['since'][:4]} 年以來排第 {x['pct']} 百分位" if x.get("pct") is not None else "") + "。")
    g, i = (s.get("growth") or {}).get("now"), (s.get("infl") or {}).get("now")
    if g is not None and i is not None:
        if g <= -0.15 and i >= 0.15:
            out.append("景氣差於預期、物價熱於預期同時出現：這是最讓聯準會為難的組合（類停滯性通膨的數據驚奇）。")
        elif g >= 0.15 and i <= -0.15:
            out.append("景氣好於預期、物價冷於預期：數據面最舒服的組合。")
    return out


# ───────────────────────── 6. 高頻景氣 ─────────────────────────
def _ser(d: Dict) -> pd.Series:
    if not d:
        return pd.Series(dtype=float)
    s = pd.Series(d, dtype=float)
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def highfreq(intel: Dict, nowcast: Dict) -> Dict:
    out: Dict = {}
    wei = _ser((intel.get("fred") or {}).get("WEI"))
    if len(wei) > 60:
        calm = wei[(wei.index < "2020-03-01") | (wei.index > "2021-06-30")]
        v = float(wei.iloc[-1])
        out["wei"] = {"v": round(v, 2), "date": wei.index[-1].strftime("%Y-%m-%d"),
                      "chg4": round(v - float(wei.iloc[-5]), 2) if len(wei) > 5 else None,
                      "chg13": round(v - float(wei.iloc[-14]), 2) if len(wei) > 14 else None,
                      "pct": round(float((calm <= v).mean() * 100)),
                      "since": calm.index[0].strftime("%Y"), "hist": [(t.strftime("%Y-%m-%d"), round(float(x), 2)) for t, x in wei.tail(156).items()]}
    tsa = _ser(intel.get("tsa"))
    if len(tsa) >= 14:
        last7 = tsa.tail(7)
        prior = [tsa.get(t - pd.Timedelta(days=364)) for t in last7.index]
        prior = [p for p in prior if p is not None and not pd.isna(p)]
        out["tsa"] = {"avg7": round(float(last7.mean())), "date": last7.index[-1].strftime("%Y-%m-%d"),
                      "yoy": round((float(last7.mean()) / float(np.mean(prior)) - 1) * 100, 1) if len(prior) == 7 else None,
                      "prev7": round(float(tsa.iloc[-14:-7].mean()))}
    ic = NC._s(nowcast, "ICSA") / 1000
    if len(ic) > 60:
        a4 = ic.rolling(4).mean().dropna()
        low = float(a4.tail(52).min())
        out["claims"] = {"avg4": round(float(a4.iloc[-1]), 1), "date": a4.index[-1].strftime("%Y-%m-%d"),
                         "low52": round(low, 1), "vs_low": round((float(a4.iloc[-1]) / low - 1) * 100, 1)}
    return out


def highfreq_read(h: Dict) -> List[str]:
    out = []
    w = h.get("wei")
    if w:
        out.append(f"每週經濟指數 WEI {w['v']:.2f}（{w['date'][5:]} 那週；可以看成「換算成 GDP 一年成長約 {w['v']:.1f}%」），"
                   + (f"四週前 {w['v'] - w['chg4']:.2f}、" if w.get("chg4") is not None else "")
                   + (f"一季前 {w['v'] - w['chg13']:.2f}。" if w.get("chg13") is not None else "")
                   + ("連續走低，景氣正在降溫。" if (w.get("chg4") or 0) < -0.3 and (w.get("chg13") or 0) < -0.5 else
                      "正在回升。" if (w.get("chg4") or 0) > 0.3 and (w.get("chg13") or 0) > 0.5 else ""))
    t = h.get("tsa")
    if t:
        out.append(f"機場安檢人數最近 7 天平均每天 {t['avg7'] / 1e4:,.0f} 萬人" + (f"，和去年同一週比 {t['yoy']:+.1f}%" if t.get("yoy") is not None else "")
                   + "（旅遊與服務消費的即時溫度計；假期落在不同週時會失真）。")
    c = h.get("claims")
    if c:
        out.append(f"初領失業金四週平均 {c['avg4']:.0f} 千人，比一年內最低點高 {c['vs_low']:.0f}%"
                   + ("：裁員明顯增加。" if c["vs_low"] >= 15 else "：還沒有明顯的裁員潮。" if c["vs_low"] < 8 else "。"))
    return out


# ───────────────────────── 8. CPI 公布前估算 ─────────────────────────
def _monthly_mean(s: pd.Series) -> Tuple[pd.Series, pd.Series]:
    if s.empty:
        return pd.Series(dtype=float), pd.Series(dtype=float)
    g = s.groupby(s.index.to_period("M"))
    m, n = g.mean(), g.size()
    m.index, n.index = m.index.to_timestamp(), n.index.to_timestamp()
    return m, n


def _cpi_X(nc: Dict, intel: Dict, kind: str) -> Tuple[pd.Series, pd.DataFrame, pd.Series]:
    col = "CPILFESL" if kind == "core" else "CPIAUCSL"
    lv = NC._s(nc, col)
    y = NC._mm(lv)
    core = NC._mm(NC._s(nc, "CPILFESL"))
    shelter = NC._mm(_ser((intel.get("fred") or {}).get("CUSR0000SAH1")))
    cols = {"core3": core.rolling(3).mean().shift(1), "shelter1": shelter.shift(1)}
    gas_n = pd.Series(dtype=float)
    if kind == "head":
        gas, gas_n = _monthly_mean(_ser((intel.get("fred") or {}).get("GASREGW")))
        cols["gas"] = (gas / gas.shift(1) - 1) * 100
    return lv, pd.concat([v.rename(k) for k, v in cols.items()], axis=1), gas_n


def cpi(nc: Dict, intel: Dict) -> Optional[Dict]:
    out: Dict = {}
    for kind, zh in (("core", "核心 CPI"), ("head", "整體 CPI")):
        lv, X, gas_n = _cpi_X(nc, intel, kind)
        if lv.empty or X.dropna().empty:
            continue
        y = NC._mm(lv)
        m = NC._model(y, X)
        if m is None:
            continue
        tgt = lv.index[-1] + pd.DateOffset(months=1)
        if kind == "core":
            core = NC._mm(lv)
            sh = NC._mm(_ser((intel.get("fred") or {}).get("CUSR0000SAH1")))
            x = pd.Series({"core3": float(core.iloc[-3:].mean()), "shelter1": float(sh.iloc[-1]) if len(sh) and sh.index[-1] == lv.index[-1] else np.nan})
        else:
            core = NC._mm(NC._s(nc, "CPILFESL"))
            sh = NC._mm(_ser((intel.get("fred") or {}).get("CUSR0000SAH1")))
            gas, _n = _monthly_mean(_ser((intel.get("fred") or {}).get("GASREGW")))
            gch = (gas / gas.shift(1) - 1) * 100
            x = pd.Series({"core3": float(core.iloc[-3:].mean()) if len(core) >= 3 else np.nan,
                           "shelter1": float(sh.iloc[-1]) if len(sh) and sh.index[-1] == lv.index[-1] else np.nan,
                           "gas": float(gch[tgt]) if tgt in gch.index else np.nan})
        if x.isna().any():
            continue
        mm = NC._pred(m["b"], x[X.columns])
        base = tgt - pd.DateOffset(months=12)
        yy = (float(lv.iloc[-1]) * (1 + mm / 100) / float(lv[base]) - 1) * 100 if base in lv.index else None
        rec = {"zh": zh, "month": tgt.strftime("%Y-%m"), "mm": round(mm, 3), "yy": None if yy is None else round(yy, 2),
               "rmse": round(m["rmse"], 3), "inputs": {k: round(float(v), 3) for k, v in x.items()}}
        if kind == "head":
            rec["gas_weeks"] = int(gas_n.get(tgt, 0)) if len(gas_n) else 0
        out[kind] = rec
    return out or None


# ───────────────────────── 9. 首次公布值的誤差 ─────────────────────────
def _wf(y: pd.Series, X: pd.DataFrame, n: int = NC.OOS_N, start: str = "2012-01-01") -> pd.Series:
    """Walk-forward predictions for the last n periods (fit only on what came before each)."""
    y, X = y[y.index >= start], X[X.index >= start]
    idx = [t for t in pd.concat([y, X], axis=1).dropna().index if not (NC.COVID[0] <= t.strftime("%Y-%m-%d") <= NC.COVID[1])][-n:]
    out = {}
    for t in idx:
        b = NC._fit(y[y.index < t], X[X.index < t])
        if b is not None:
            out[t] = NC._pred(b, X.loc[t])
    return pd.Series(out, dtype=float)


def _rmse(a: pd.Series, b: pd.Series) -> Tuple[Optional[float], int]:
    j = pd.concat([a.rename("a"), b.rename("b")], axis=1).dropna()
    return (float(np.sqrt(np.mean(np.square(j["a"] - j["b"])))) if len(j) >= 12 else None), len(j)


def first_print(nc: Dict, intel: Dict) -> List[Dict]:
    vint = intel.get("vint") or {}
    if not vint:
        return []
    def fp(sid):
        s = pd.Series(vint.get(sid) or {}, dtype=float)
        s.index = pd.to_datetime([k + "-01" for k in s.index]) if len(s) else s.index
        return s.sort_index()
    rows = []
    # payrolls: same regressors as wsb.analytics.nowcast.nfp
    pay, adp = NC._s(nc, "PAYEMS"), NC._s(nc, "ADPMNUSNERSA") / 1000
    if len(pay) and len(adp):
        y = pay.diff()
        cm, _n = NC._claims_month(nc)
        X = pd.concat([adp.diff().rename("adp"), cm.diff().rename("claims"), y.rolling(3).mean().shift(1).rename("lag")], axis=1)
        rows.append(("nfp", "非農新增（千人）", y, X, fp("PAYEMS"), "千人", 0))
    for kind, zh, ycol, xs in (("pce", "核心 PCE 月增（%）", "PCEPILFE", ("CPILFESL", "PPIFES")),):
        y = NC._mm(NC._s(nc, ycol))
        X = pd.concat([NC._mm(NC._s(nc, c)).rename(c) for c in xs], axis=1)
        rows.append((kind, zh, y, X, fp(ycol), "個百分點", 3))
    for kind, zh, sid in (("core", "核心 CPI 月增（%）", "CPILFESL"), ("head", "整體 CPI 月增（%）", "CPIAUCSL")):
        lv, X, _g = _cpi_X(nc, intel, kind)
        rows.append(("cpi_" + kind, zh, NC._mm(lv), X, fp(sid), "個百分點", 3))
    out = []
    for key, zh, y, X, first, unit, nd in rows:
        if y.dropna().empty or X.dropna().empty or first.empty:
            continue
        pred = _wf(y, X)
        rev, n1 = _rmse(y, pred)
        fst, n2 = _rmse(first, pred)
        if rev is None and fst is None:
            continue
        out.append({"key": key, "zh": zh, "rev": None if rev is None else round(rev, nd), "first": None if fst is None else round(fst, nd),
                    "n": min(n1, n2), "unit": unit,
                    "ratio": round(fst / rev, 2) if rev and fst else None})
    return out


# ───────────────────────── 8. 台灣出口估算 ─────────────────────────
def _ym(xs) -> pd.Series:
    if not xs:
        return pd.Series(dtype=float)
    s = pd.Series({pd.Timestamp(str(k)[:7] + "-01"): float(v) for k, v in xs if v is not None})
    return s.sort_index()


def tw_exports(tw: Dict, sox: pd.Series, korea: Optional[List[Dict]] = None) -> Optional[Dict]:
    ndc = (tw or {}).get("ndc") or {}
    ex, oi = _ym(ndc.get("exports")), _ym(ndc.get("orders_idx"))
    if len(ex) < 60 or sox is None or sox.dropna().empty:
        return None
    yy = (ex / ex.shift(12) - 1) * 100
    sm, _n = _monthly_mean(sox.dropna())
    soxy = (sm / sm.shift(12) - 1) * 100
    X = pd.concat([yy.shift(1).rename("lag"), oi.shift(1).rename("orders"), soxy.rename("sox")], axis=1)
    m = NC._model(yy, X)
    if m is None:
        X = X[["lag", "sox"]]
        m = NC._model(yy, X)
        if m is None:
            return None
    tgt = ex.index[-1] + pd.DateOffset(months=1)
    x = pd.Series({"lag": float(yy.iloc[-1]), "orders": float(oi[ex.index[-1]]) if ex.index[-1] in oi.index else np.nan,
                   "sox": float(soxy[tgt]) if tgt in soxy.index else np.nan})[X.columns]
    if x.isna().any():
        return None
    est = NC._pred(m["b"], x)
    out = {"month": tgt.strftime("%Y-%m"), "yy": round(est, 1), "rmse": round(m["rmse"], 1), "last": round(float(yy.iloc[-1]), 1),
           "last_month": ex.index[-1].strftime("%Y-%m"), "inputs": {k: round(float(v), 1) for k, v in x.items()}}
    for r in korea or []:                                        # Korea's flash exports for the same month: a cross-check only
        if str(r.get("key") or "").startswith(out["month"]) and r.get("yoy") is not None:
            out["korea"] = {"key": r["key"], "yoy": r.get("yoy"), "chip_yoy": r.get("chip_yoy")}
            break
    return out


# ───────────────────────── 10. 象限轉換機率 ─────────────────────────
def quad_history(market, fred, step: int = 21, max_n: int = 240) -> List[Dict]:
    from . import regime as RG
    raw = RG.raw_inputs(market, fred)
    try:
        spx = market.series("^GSPC").dropna()
    except Exception:  # noqa: BLE001
        spx = pd.Series(dtype=float)
    out = []
    for k in range(max_n):
        lag = k * step
        q = RG.quad_at(raw, lag)
        if q is None:
            break
        when = spx.index[-1 - lag] if len(spx) > lag else None
        out.append({**q, "date": None if when is None else when.strftime("%Y-%m-%d"), "lag": lag})
    return out[::-1]                                              # oldest first


def transitions(hist: List[Dict], market=None) -> Optional[Dict]:
    if len(hist) < 24:
        return None
    from .regime import QUADRANTS
    names = [v[0] for v in QUADRANTS.values()]
    seq = [h["quadrant"] for h in hist]
    cur = seq[-1]
    def mat(h):
        out = {}
        for a in names:
            idx = [i for i in range(len(seq) - h) if seq[i] == a]
            n = len(idx)
            out[a] = {"n": n, "p": {b: (sum(seq[i + h] == b for i in idx) / n if n else None) for b in names}}
        return out
    spx = None
    if market is not None:
        try:
            spx = market.series("^GSPC").dropna()
        except Exception:  # noqa: BLE001
            spx = None
    fwd = {}
    if spx is not None and len(spx):
        for a in names:
            rs = []
            for h in hist:
                if h["quadrant"] != a or not h.get("date"):
                    continue
                t = pd.Timestamp(h["date"])
                i = spx.index.searchsorted(t)
                if i + 63 < len(spx):
                    rs.append(float(spx.iloc[i + 63] / spx.iloc[i] - 1) * 100)
            fwd[a] = {"n": len(rs), "med": round(float(np.median(rs)), 1) if len(rs) >= 6 else None,
                      "up": round(sum(r > 0 for r in rs) / len(rs) * 100) if len(rs) >= 6 else None}
    run = 1
    for q in reversed(seq[:-1]):
        if q != cur:
            break
        run += 1
    stays = []                                              # how long a stay in the current quadrant usually lasts
    i = 0
    while i < len(seq):
        j = i
        while j + 1 < len(seq) and seq[j + 1] == seq[i]:
            j += 1
        if seq[i] == cur and j < len(seq) - 1:
            stays.append(j - i + 1)
        i = j + 1
    return {"current": cur, "run": run, "n": len(seq), "since": hist[0].get("date"), "m1": mat(1), "m3": mat(3), "fwd": fwd,
            "names": names, "stay_med": float(np.median(stays)) if len(stays) >= 3 else None, "stays": len(stays),
            "g": round(hist[-1]["growth_z"], 2), "i": round(hist[-1]["inflation_z"], 2)}


# ───────────────────────── 7. 褐皮書與會議紀錄 ─────────────────────────
def fed_text(intel: Dict) -> Dict:
    from ..data.macro_intel import BEIGE_WORDS, MINUTES_WORDS
    out = {}
    for part, fam in (("beige", BEIGE_WORDS), ("minutes", MINUTES_WORDS)):
        eds = intel.get(part) or {}
        keys = sorted(eds)
        if not keys:
            continue
        rows = [{"id": k, **{w: eds[k].get(w + "_per10k") for w in fam}, "words": eds[k].get("words")} for k in keys]
        last, prev = rows[-1], rows[:-1]
        moves = []
        for w, (zh, _rx) in fam.items():
            base = [r[w] for r in prev if r.get(w) is not None]
            if last.get(w) is None or len(base) < 2:
                continue
            avg = float(np.mean(base))
            moves.append({"w": w, "zh": zh, "now": last[w], "avg": round(avg, 1), "prev": prev[-1].get(w),
                          "chg": round(last[w] - avg, 1), "ratio": round(last[w] / avg, 2) if avg > 0 else None})
        out[part] = {"rows": rows, "moves": sorted(moves, key=lambda m: -abs(m["chg"])), "labels": {w: zh for w, (zh, _r) in fam.items()}}
    return out


def fed_text_read(ft: Dict) -> List[str]:
    out = []
    b = ft.get("beige")
    if b and b["moves"]:
        last = b["rows"][-1]["id"]
        mv = {m["w"]: m for m in b["moves"]}
        w, s = mv.get("weak"), mv.get("strong")
        if w and s:
            tone = "偏弱" if w["now"] > s["now"] else "偏強"
            out.append(f"{last[:4]} 年 {int(last[4:])} 月褐皮書：每萬字「放緩／轉弱」{w['now']:.0f} 次、「成長／轉強」{s['now']:.0f} 次，整體描述{tone}"
                       + (f"；轉弱字眼比前幾期平均{'多' if w['chg'] > 0 else '少'} {abs(w['chg']):.0f} 次。" if abs(w["chg"]) >= 3 else "。"))
        for m in b["moves"]:
            if m["w"] in ("uncertain", "tariff", "layoff", "prices", "recession") and m["ratio"] and (m["ratio"] >= 1.5 or m["ratio"] <= 0.6) and max(m["now"], m["avg"]) >= 2:
                out.append(f"褐皮書「{m['zh']}」每萬字 {m['now']:.1f} 次，前幾期平均 {m['avg']:.1f} 次（{'明顯增加' if m['ratio'] >= 1.5 else '明顯減少'}）。")
    mi = ft.get("minutes")
    if mi and mi["moves"]:
        last = mi["rows"][-1]["id"]
        mv = {m["w"]: m for m in mi["moves"]}
        h, d = mv.get("hawk"), mv.get("dove")
        if h and d:
            out.append(f"{last[:4]}/{last[4:6]}/{last[6:]} 會議的紀錄：偏緊字眼每萬字 {h['now']:.1f} 次（前幾次平均 {h['avg']:.1f}），"
                       f"偏鬆字眼 {d['now']:.1f} 次（平均 {d['avg']:.1f}）"
                       + ("，語氣比之前更偏緊。" if h["chg"] - d["chg"] >= 2 else "，語氣比之前更偏鬆。" if d["chg"] - h["chg"] >= 2 else "，語氣和之前差不多。"))
    return out


# ───────────────────────── 4. 預測市場 ─────────────────────────
def predmkt(intel: Dict, today: Optional[date] = None) -> Dict:
    today = today or date.today()
    ks = [m for m in intel.get("kalshi") or [] if not m.get("close") or m["close"] >= today.isoformat()]
    groups = []
    for label in dict.fromkeys(m["series"] for m in ks):
        xs = [m for m in ks if m["series"] == label]
        ev = min({m["event"] for m in xs}, key=lambda e: min(m["close"] or "9999" for m in xs if m["event"] == e))
        rows = sorted([m for m in xs if m["event"] == ev], key=lambda m: -m["p"])
        groups.append({"label": label, "event": ev, "close": rows[0].get("close"), "title": rows[0].get("title"), "rows": rows[:6]})
    poly = [m for m in intel.get("poly") or [] if not m.get("end") or m["end"] >= today.isoformat()]
    return {"kalshi": groups, "poly": poly[:12]}
