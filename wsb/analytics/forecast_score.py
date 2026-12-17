"""一個月預判的程式對答案、機率校準與三方對照（2026-12-08，使用者：「1～10 都做」，第 2、3 項）。

* 程式對答案（auto_score）：預判裡大多是「某資產在某天收在 A 到 B 之間」「利差維持在 X% 以下」這種題目，答案就在行情
  與 FRED 裡。題目有 `auto` 欄位（routine 之後會寫）就照它；沒有就從題目文字讀出資產、區間和日期（只認得下面 INSTR
  這幾種資產，認不出來的不碰，留給 routine 自己對答案）。已經有 result 的題目永遠不改。
* 機率校準（calibration）：把已對答案的題目依「當時估的機率」分組，看每組實際命中率；再看沒命中的題目是落在區間上方
  還是下方（系統性偏差）。這些回饋寫進 forecast_feedback.json，下一次預判的提示詞先讀它再下判斷（第 2 項）。
* 三方對照（three_way）：同一題同時列 AI 的機率、市場定價算出的機率（選擇權隱含波動率：標普用 VIX、原油用 OVX、美債用
  MOVE；聯準會題目用聯邦基金期貨）、量化模型的機率（過去 10 年同樣天數的實際漲跌分布套在今天的價位上）。每一題第一次
  看到時記下三方當時的機率（data_cache/econ_forecast_3way.json），到期後各自算 Brier 分數，回答「AI 有沒有贏過市場」。

描述與檢討用，不是預測保證，也不是買賣建議。"""
from __future__ import annotations

import json
import math
import os
import re
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# 題目文字 → (資料來源, 代號, 單位)。順序重要：先比對較長、較特定的名稱。
#   unit "pct" = 價格（對數報酬、對數常態）；"bp" = 殖利率／利差（以百分點計，常態、以 bp 變動）
INSTR: List[Tuple[str, str, str, str, str]] = [
    (r"2\s*年期(?:美債)?殖利率|DGS2\b", "fred", "DGS2", "bp", "2 年期殖利率"),
    (r"10\s*年期(?:美債)?殖利率|DGS10\b", "fred", "DGS10", "bp", "10 年期殖利率"),
    (r"高收益債?利差|垃圾債利差|(?<![一-鿿])利差", "fred", "BAMLH0A0HYM2", "bp", "高收益債利差"),
    (r"標普\s*500|S&P\s*500|\^GSPC", "px", "^GSPC", "pct", "標普 500"),
    (r"VIX|恐慌指數", "px", "^VIX", "pct", "VIX"),
    (r"WTI|西德州|CL=F", "px", "CL=F", "pct", "WTI 原油"),
    (r"黃金|GC=F", "px", "GC=F", "pct", "黃金"),
    (r"美元指數|DXY|DX-Y", "px", "DX-Y.NYB", "pct", "美元指數"),
]
# 這些是經濟數據或央行決議，不是收盤價：程式不從文字猜（聯準會另外處理）
NOT_LEVEL = re.compile(r"CPI|PCE|非農|失業率|就業|GDP|PPI|零售|物價|聯準會|升息|降息|FOMC|點陣圖")
NUM = r"[−\-+]?\d[\d,]*(?:\.\d+)?"
BETWEEN = re.compile(rf"(?:在|介於|落在|回到)\s*({NUM})\s*%?\s*(?:美元|點)?\s*(?:到|至|～|~|和|與|-)\s*({NUM})\s*%?")
BELOW = re.compile(rf"(?:維持在|在|低於|不超過)?\s*({NUM})\s*%?\s*(?:美元|點)?\s*以下")
ABOVE = re.compile(rf"(?:維持在|在|高於)?\s*({NUM})\s*%?\s*(?:美元|點)?\s*以上")
# 市場隱含波動率：資產 → (波動率代號, 單位)。MOVE 是美債選擇權隱含的年化 bp 波動。
IMPLIED = {"^GSPC": ("^VIX", "pct"), "CL=F": ("^OVX", "pct"), "DGS10": ("^MOVE", "bp"), "DGS2": ("^MOVE", "bp")}
# 有整條選擇權曲線可用的資產（wsb.analytics.implied_dist，Cboe 報價）：資產 → (Cboe 代號, 來源說明)
CURVES = {"^GSPC": ("_SPX", "標普選擇權整條曲線"), "^VIX": ("_VIX", "VIX 選擇權整條曲線")}
BINS = ((0, 55), (55, 65), (65, 75), (75, 85), (85, 101))
MIN_CAL = 5            # 一組少於 5 題只列次數，不下結論


def _f(x: str) -> float:
    return float(x.replace(",", "").replace("−", "-"))


def _key(c: Dict) -> str:
    return f'{c.get("by")}|{str(c.get("call") or "")[:60]}'


def parse(c: Dict) -> Optional[Dict]:
    """A call → {src, id, unit, zh, kind: between|below|above, lo, hi, date} or None when it is not a plain level call."""
    a = c.get("auto")
    if isinstance(a, dict) and a.get("id") and a.get("src") in ("px", "fred"):
        try:
            lo = None if a.get("lo") is None else float(a["lo"])
            hi = None if a.get("hi") is None else float(a["hi"])
        except (TypeError, ValueError):
            return None
        kind = "between" if lo is not None and hi is not None else "below" if hi is not None else "above" if lo is not None else None
        unit = next((u for _p, s, i, u, _z in INSTR if i == a["id"]), "bp" if a["src"] == "fred" else "pct")
        zh = next((z for _p, s, i, _u, z in INSTR if i == a["id"]), str(a["id"]))
        d = str(a.get("date") or c.get("by") or "")[:10]
        return {"src": a["src"], "id": a["id"], "unit": unit, "zh": zh, "kind": kind, "lo": lo, "hi": hi, "date": d} if kind and d else None
    text = f'{c.get("name") or ""} {c.get("call") or ""}'
    if NOT_LEVEL.search(text):
        return None
    hit = next(((s, i, u, z) for p, s, i, u, z in INSTR if re.search(p, text)), None)
    by = str(c.get("by") or "")[:10]
    if not hit or not re.match(r"\d{4}-\d{2}-\d{2}$", by):
        return None
    call = str(c.get("call") or "")
    m = BETWEEN.search(call)
    if m:
        lo, hi = sorted((_f(m.group(1)), _f(m.group(2))))
        return {"src": hit[0], "id": hit[1], "unit": hit[2], "zh": hit[3], "kind": "between", "lo": lo, "hi": hi, "date": by}
    m = BELOW.search(call)
    if m:
        return {"src": hit[0], "id": hit[1], "unit": hit[2], "zh": hit[3], "kind": "below", "lo": None, "hi": _f(m.group(1)), "date": by}
    m = ABOVE.search(call)
    if m:
        return {"src": hit[0], "id": hit[1], "unit": hit[2], "zh": hit[3], "kind": "above", "lo": _f(m.group(1)), "hi": None, "date": by}
    return None


def inside(spec: Dict, v: float) -> bool:
    lo, hi = spec.get("lo"), spec.get("hi")
    return (lo is None or v >= lo - 1e-9) and (hi is None or v <= hi + 1e-9)


def _series(spec: Dict, market, fred) -> pd.Series:
    try:
        s = market.series(spec["id"]) if spec["src"] == "px" else fred.get(spec["id"])
    except Exception:  # noqa: BLE001
        return pd.Series(dtype=float)
    return s.dropna() if s is not None else pd.Series(dtype=float)


def actual(spec: Dict, market, fred) -> Optional[Tuple[float, str]]:
    """The close on the call's date; if that day had no session (weekend / holiday), the last close before it — but only
    once the series already has a later row or is dated that day, so a lagging source never scores early."""
    s = _series(spec, market, fred)
    if s.empty:
        return None
    t = pd.Timestamp(spec["date"])
    if s.index.max() < t:
        return None
    on = s[s.index <= t]
    if on.empty or (t - on.index[-1]).days > 4:
        return None
    return float(on.iloc[-1]), on.index[-1].strftime("%Y-%m-%d")


def _fmt(spec: Dict, v: float) -> str:
    return f"{v:.2f}%" if spec["unit"] == "bp" else f"{v:,.2f}"


def auto_score(calls: List[Dict], market, fred, today: Optional[date] = None) -> List[Dict]:
    """Copies of the calls with `result` filled for past-due level calls the routine has not scored yet."""
    today = today or date.today()
    out = []
    for c in calls:
        c = dict(c)
        if not c.get("result") and str(c.get("by") or "9999") < today.isoformat():
            spec = parse(c)
            got = actual(spec, market, fred) if spec else None
            if got:
                v, d = got
                c["result"] = "對" if inside(spec, v) else "錯"
                c["note"] = f"程式自動對答案：{spec['zh']} {d} 收 {_fmt(spec, v)}。"
                c["auto_scored"] = True
        out.append(c)
    return out


def side(c: Dict, market, fred) -> Optional[str]:
    """For a missed level call: did the outcome land above or below the range?"""
    spec = parse(c)
    got = actual(spec, market, fred) if spec else None
    if not got:
        return None
    v = got[0]
    if spec.get("hi") is not None and v > spec["hi"]:
        return "above"
    if spec.get("lo") is not None and v < spec["lo"]:
        return "below"
    return None


def calibration(calls: List[Dict], market=None, fred=None) -> Dict:
    done = [c for c in calls if c.get("result") in ("對", "錯") and c.get("prob") is not None]
    bins = []
    for lo, hi in BINS:
        xs = [c for c in done if lo <= float(c["prob"]) < hi]
        if not xs:
            continue
        hit = sum(c["result"] == "對" for c in xs) / len(xs)
        avg = float(np.mean([float(c["prob"]) for c in xs])) / 100
        bins.append({"lo": lo, "hi": min(hi, 100), "n": len(xs), "avg_prob": round(avg, 3), "hit": round(hit, 3),
                     "gap": round(hit - avg, 3), "enough": len(xs) >= MIN_CAL})
    brier = float(np.mean([(float(c["prob"]) / 100 - (c["result"] == "對")) ** 2 for c in done])) if done else None
    by_asset: Dict[str, Dict] = {}
    if market is not None:
        for c in done:
            spec = parse(c)
            if not spec:
                continue
            r = by_asset.setdefault(spec["zh"], {"n": 0, "hit": 0, "above": 0, "below": 0, "prob": []})
            r["n"] += 1
            r["prob"].append(float(c["prob"]))
            if c["result"] == "對":
                r["hit"] += 1
            else:
                sd = side(c, market, fred)
                if sd:
                    r[sd] += 1
        for r in by_asset.values():
            r["avg_prob"] = round(float(np.mean(r.pop("prob"))), 1)
    n = len(done)
    hit = sum(c["result"] == "對" for c in done)
    avg = float(np.mean([float(c["prob"]) for c in done])) if done else None
    return {"n": n, "hits": hit, "hit_rate": round(hit / n, 3) if n else None, "avg_prob": None if avg is None else round(avg, 1),
            "brier": None if brier is None else round(brier, 3), "bins": bins, "by_asset": by_asset,
            "auto_n": sum(1 for c in done if c.get("auto_scored"))}


def lessons(cal: Dict) -> List[str]:
    """Plain-language corrections the next forecast should apply (fed to the routine through forecast_feedback.json)."""
    out = []
    if cal.get("n", 0) < MIN_CAL:
        out.append(f"已對答案的題目只有 {cal.get('n', 0)} 題，樣本太少，還不能判斷機率是否估得太高或太低；先維持誠實的歷史波動幅度。")
        return out
    gap = cal["hit_rate"] - cal["avg_prob"] / 100
    if gap <= -0.10:
        out.append(f"整體太有自信：平均估 {cal['avg_prob']:.0f}%，實際只對 {cal['hit_rate'] * 100:.0f}%。同樣的機率要把區間放寬，或維持區間但把機率調低。")
    elif gap >= 0.10:
        out.append(f"整體太保守：平均估 {cal['avg_prob']:.0f}%，實際對了 {cal['hit_rate'] * 100:.0f}%。區間可以收窄一點，或把機率調高。")
    else:
        out.append(f"整體機率大致準確：平均估 {cal['avg_prob']:.0f}%，實際 {cal['hit_rate'] * 100:.0f}%。")
    for b in cal["bins"]:
        if b["enough"] and abs(b["gap"]) >= 0.15:
            out.append(f"估 {b['lo']}～{b['hi'] - 1}% 的 {b['n']} 題實際命中 {b['hit'] * 100:.0f}%（平均估 {b['avg_prob'] * 100:.0f}%）：這一區"
                       + ("估得太高。" if b["gap"] < 0 else "估得太低。"))
    for name, r in (cal.get("by_asset") or {}).items():
        miss = r["n"] - r["hit"]
        if r["n"] >= 3 and miss >= 2:
            if r["above"] >= 2 and r["above"] >= 2 * r["below"]:
                out.append(f"{name}：{r['n']} 題錯 {miss} 題，其中 {r['above']} 次實際落在區間上方，區間中心偏低，下次往上移。")
            elif r["below"] >= 2 and r["below"] >= 2 * r["above"]:
                out.append(f"{name}：{r['n']} 題錯 {miss} 題，其中 {r['below']} 次實際落在區間下方，區間中心偏高，下次往下移。")
            elif miss / r["n"] > 1 - r["avg_prob"] / 100 + 0.15:
                out.append(f"{name}：{r['n']} 題錯 {miss} 題，上下都有，區間太窄，下次放寬。")
    return out


# ───────────────────────── 三方對照 ─────────────────────────
def _norm_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _sessions(start: date, end: date) -> int:
    return max(1, int(np.busday_count(start, end)))


def prob_implied(spec: Dict, level: float, vol: float, days: int) -> Optional[float]:
    """P(range) from an implied vol, zero drift. pct: lognormal with vol in % a year; bp: normal with vol in bp a year."""
    if not (vol and vol > 0 and days > 0 and level and level > 0):
        return None
    t = days / 252
    if spec["unit"] == "pct":
        sd = vol / 100 * math.sqrt(t)
        f = lambda x: _norm_cdf((math.log(x / level) + 0.5 * sd * sd) / sd) if x and x > 0 else 0.0   # noqa: E731
    else:
        sd = vol / 100 * math.sqrt(t)              # bp a year → percentage points over the horizon
        f = lambda x: _norm_cdf((x - level) / sd)  # noqa: E731
    lo = 0.0 if spec.get("lo") is None else f(spec["lo"])
    hi = 1.0 if spec.get("hi") is None else f(spec["hi"])
    return max(0.0, min(1.0, hi - lo))


def prob_hist(spec: Dict, s: pd.Series, days: int, years: int = 10) -> Optional[float]:
    """Share of past `days`-session moves (last `years` years, overlapping windows) that would land the level in range."""
    s = s.dropna()
    if len(s) < 300 or days <= 0:
        return None
    s = s[s.index >= s.index[-1] - pd.DateOffset(years=years)]
    lv = float(s.iloc[-1])
    if spec["unit"] == "pct":
        ch = np.log(s / s.shift(days)).dropna()
        ends = lv * np.exp(ch.values)
    else:
        ch = (s - s.shift(days)).dropna()
        ends = lv + ch.values
    if len(ends) < 100:
        return None
    ok = np.ones(len(ends), dtype=bool)
    if spec.get("lo") is not None:
        ok &= ends >= spec["lo"]
    if spec.get("hi") is not None:
        ok &= ends <= spec["hi"]
    return float(ok.mean())


FED_HIKE = re.compile(r"升(?:息)?\s*(\d|一|二|兩)?\s*碼")
FED_CUT = re.compile(r"降(?:息)?\s*(\d|一|二|兩)?\s*碼")
CN = {"一": 1, "二": 2, "兩": 2}


def fed_outcome(c: Dict) -> Optional[Tuple[str, int, bool]]:
    """A Fed-decision call → (meeting date, change in bp, negated) — e.g. 「12/9 聯準會不會一次升 2 碼」 = (12-09, 50, True)."""
    text = str(c.get("call") or "")
    if "聯準會" not in text and "FOMC" not in text:
        return None
    neg = bool(re.search(r"不會|不升息|不降息", text)) and "維持" not in text
    if re.search(r"維持(?:利率)?不變|不升息|按兵不動", text):
        bp, neg = 0, False
    else:
        m = FED_HIKE.search(text) or FED_CUT.search(text)
        if not m:
            return None
        g = m.group(1)
        n = 1 if not g else CN[g] if g in CN else int(g)
        bp = 25 * n * (1 if m.re is FED_HIKE else -1)
    return str(c.get("by") or "")[:10], bp, neg


def prob_fed(c: Dict, fedwatch: Dict) -> Optional[float]:
    fo = fed_outcome(c)
    if not fo or not (fedwatch or {}).get("available"):
        return None
    day, bp, neg = fo
    m = next((x for x in fedwatch.get("meetings") or [] if x.get("date") == day), None)
    if not m:
        return None
    p = sum(float(v) for k, v in (m.get("probs") or {}).items() if int(float(k)) == bp)
    return 1 - p if neg else p


def three_way(c: Dict, market, fred, fedwatch: Optional[Dict] = None, today: Optional[date] = None) -> Dict:
    """AI / market-implied / historical-model probabilities for one call, as of today (None where a source has no view)."""
    today = today or date.today()
    out = {"ai": None if c.get("prob") is None else float(c["prob"]) / 100, "mkt": None, "model": None, "mkt_src": None}
    fp = prob_fed(c, fedwatch or {})
    if fp is not None:
        out.update(mkt=round(fp, 3), mkt_src="聯邦基金期貨")
        return out
    spec = parse(c)
    if not spec:
        return out
    try:
        end = date.fromisoformat(spec["date"])
    except ValueError:
        return out
    if end <= today:
        return out
    days = _sessions(today, end)
    s = _series(spec, market, fred)
    if s.empty:
        return out
    out["model"] = None if (p := prob_hist(spec, s, days)) is None else round(p, 3)
    curve = CURVES.get(spec["id"])                    # 12-17: whole option curve (skew included) when an expiry is ≤ 3 days off
    if curve:
        try:
            from . import implied_dist as IDS
            r = IDS.prob_range(curve[0], spec.get("lo"), spec.get("hi"), end)
        except Exception:  # noqa: BLE001
            r = None
        if r is not None:
            out.update(mkt=round(r[0], 3), mkt_src=f"{curve[1]}（{r[1][5:].replace('-', '/')} 到期）")
            return out
    iv = IMPLIED.get(spec["id"])
    if iv and market is not None:
        try:
            v = market.series(iv[0]).dropna()
        except Exception:  # noqa: BLE001
            v = pd.Series(dtype=float)
        if len(v):
            p = prob_implied(spec, float(s.iloc[-1]), float(v.iloc[-1]), days)
            if p is not None:
                out.update(mkt=round(p, 3), mkt_src={"^VIX": "VIX 選擇權", "^OVX": "OVX 原油選擇權", "^MOVE": "MOVE 美債選擇權"}[iv[0]])
    return out


def _log_file():
    from ..config import DATA_DIR
    return DATA_DIR / "econ_forecast_3way.json"


def load_log() -> Dict[str, Dict]:
    f = _log_file()
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception:  # noqa: BLE001
        return {}


def update_log(calls: List[Dict], market, fred, fedwatch: Optional[Dict] = None, today: Optional[date] = None,
               save: bool = True) -> Dict[str, Dict]:
    """Freeze each source's probability the first time a live call is seen; add the outcome once the call is scored."""
    today = today or date.today()
    log = load_log()
    for c in calls:
        k = _key(c)
        rec = log.get(k)
        if rec is None and not c.get("result") and str(c.get("by") or "0") >= today.isoformat():
            tw = three_way(c, market, fred, fedwatch, today)
            log[k] = {"seen": today.isoformat(), "name": c.get("name"), "by": c.get("by"), **tw}
            rec = log[k]
        if rec is not None and c.get("result") in ("對", "錯") and rec.get("hit") is None:
            rec["hit"] = c["result"] == "對"
    cut = (today - timedelta(days=400)).isoformat()
    log = {k: v for k, v in log.items() if str(v.get("by") or "") >= cut}
    if save:
        try:
            f = _log_file()
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(log, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
        except Exception:  # noqa: BLE001
            pass
    return log


def scoreboard(log: Dict[str, Dict]) -> Dict:
    """Brier score of each source over the same resolved calls (only calls where that source had a view)."""
    out = {}
    for src in ("ai", "mkt", "model"):
        xs = [(float(r[src]), bool(r["hit"])) for r in log.values() if r.get("hit") is not None and r.get(src) is not None]
        out[src] = {"n": len(xs), "brier": round(float(np.mean([(p - h) ** 2 for p, h in xs])), 3) if xs else None}
    both = [r for r in log.values() if r.get("hit") is not None and r.get("ai") is not None and r.get("mkt") is not None]
    if both:
        ai = float(np.mean([(r["ai"] - r["hit"]) ** 2 for r in both]))
        mk = float(np.mean([(r["mkt"] - r["hit"]) ** 2 for r in both]))
        out["head"] = {"n": len(both), "ai": round(ai, 3), "mkt": round(mk, 3)}
    return out


def feedback(calls: List[Dict], market, fred, fedwatch: Optional[Dict] = None, today: Optional[date] = None) -> Dict:
    """Everything the next forecast routine should read first (published as forecast_feedback.json)."""
    today = today or date.today()
    scored = auto_score(calls, market, fred, today)
    cal = calibration(scored, market, fred)
    log = update_log(scored, market, fred, fedwatch, today)
    live = []
    for c in scored:
        if c.get("result") or str(c.get("by") or "0") < today.isoformat():
            continue
        tw = three_way(c, market, fred, fedwatch, today)
        gap = None
        others = [x for x in (tw["mkt"], tw["model"]) if x is not None]
        if tw["ai"] is not None and others:
            gap = round(tw["ai"] - float(np.mean(others)), 3)
        live.append({"name": c.get("name"), "call": c.get("call"), "by": c.get("by"), **tw, "gap": gap})
    auto = [{"name": c.get("name"), "call": c.get("call"), "by": c.get("by"), "result": c["result"], "note": c["note"]}
            for c in scored if c.get("auto_scored")]
    return {"asof": today.isoformat(), "calibration": cal, "lessons": lessons(cal), "auto_scored": auto, "live": live,
            "scoreboard": scoreboard(log),
            "how": "calibration 用已對答案的題目（routine 自己對的＋程式自動對的）。live 是還沒到期的題目，mkt＝選擇權或期貨定價換算的機率，"
                   "model＝過去 10 年同樣天數的實際漲跌分布套在今天的價位，gap＝AI 機率減另外兩方平均。"}
