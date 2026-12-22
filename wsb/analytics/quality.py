"""財報品質分：Piotroski F 分數（體質變好還是變差，0～9）與 Beneish M 分數（財報有沒有「美化」的跡象）（2026-12-21，第 7 項）。

都用 SEC companyfacts（和「產業體檢」同一次下載，wsb/data/fundamentals.py），最近四季合計（TTM）對一年前的四季，資產負債表對一年前同一天。
Piotroski F（每項 1 分）：
  獲利  1 淨利 > 0  2 營業現金流 > 0  3 資產報酬率變高  4 營業現金流 > 淨利（獲利是真的收到錢）
  財務  5 長期負債 ÷ 資產變低  6 流動比率變高  7 沒有增發股票（流通股數沒變多）
  效率  8 毛利率變高  9 資產週轉率（營收 ÷ 資產）變高
  缺的項目不算分也不扣分，另外寫「9 項有幾項有資料」；少於 7 項就不給分數。
Beneish M（八個變數，原始係數；> −1.78 代表數字型態像過去被抓到做帳的公司）：
  應收帳款占營收、毛利率變差、資產品質、營收成長、折舊率、管銷費用率、槓桿、應計項目（淨利 − 營業現金流）÷ 資產。
  銀行、保險沒有毛利、流動資產這些科目，不算 M 分數。M 分數是篩檢工具，會誤判（高成長公司常被標出），只是提醒去看細節。
每月記一筆（分數＋當時股價），之後比較 F ≥ 7 和 F ≤ 3 兩組 6、12 個月後的報酬，網站自己打分數（econ_quality_log.json）。
統計描述，不是買賣建議。
"""
from __future__ import annotations

import json
import os
from datetime import date
from typing import Dict, List, Optional

from ..config import DATA_DIR

LOG_FILE = DATA_DIR / "econ_quality_log.json"
M_CUT = -1.78
COEF = {"dsri": 0.920, "gmi": 0.528, "aqi": 0.404, "sgi": 0.892, "depi": 0.115, "sgai": -0.172, "tata": 4.679, "lvgi": -0.327}


def _v(p: Dict, k: str, prev: bool = False) -> Optional[float]:
    x = p.get(k) or {}
    v = x.get("prev" if prev else "v")
    return float(v) if v is not None else None


def _div(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def _gm(p: Dict, prev: bool = False) -> Optional[float]:
    rev = _v(p, "rev", prev)
    gp = _v(p, "gp", prev)
    if gp is None:
        c = _v(p, "cogs", prev)
        gp = rev - c if rev is not None and c is not None else None
    return _div(gp, rev)


def _ltd(p: Dict, prev: bool = False) -> Optional[float]:
    for k in ("debt_nc", "debt"):
        v = _v(p, k, prev)
        if v is not None:
            return v
    return None


def piotroski(p: Dict) -> Dict:
    ni, ni0 = _v(p, "ni"), _v(p, "ni", True)
    ocf = _v(p, "ocf")
    ta, ta0 = _v(p, "assets"), _v(p, "assets", True)
    tests: Dict[str, Optional[bool]] = {}
    tests["淨利為正"] = None if ni is None else ni > 0
    tests["營業現金流為正"] = None if ocf is None else ocf > 0
    roa, roa0 = _div(ni, ta), _div(ni0, ta0)
    tests["資產報酬率變高"] = None if roa is None or roa0 is None else roa > roa0
    tests["現金流大於淨利"] = None if ocf is None or ni is None else ocf > ni
    lev, lev0 = _div(_ltd(p), ta), _div(_ltd(p, True), ta0)
    if lev is None and lev0 is None and ta is not None and ta0 is not None and not (p.get("debt_nc") or p.get("debt")):
        lev = lev0 = 0.0                                   # no long-term debt tagged at all: counts as not rising
    tests["長期負債比變低"] = None if lev is None or lev0 is None else lev <= lev0
    cr, cr0 = _div(_v(p, "cur_a"), _v(p, "cur_l")), _div(_v(p, "cur_a", True), _v(p, "cur_l", True))
    tests["流動比率變高"] = None if cr is None or cr0 is None else cr > cr0
    sh, sh0 = _v(p, "shares"), _v(p, "shares", True)
    tests["沒有增發股票"] = None if sh is None or sh0 is None else sh <= sh0 * 1.005
    gm, gm0 = _gm(p), _gm(p, True)
    tests["毛利率變高"] = None if gm is None or gm0 is None else gm > gm0
    at, at0 = _div(_v(p, "rev"), ta), _div(_v(p, "rev", True), ta0)
    tests["資產週轉率變高"] = None if at is None or at0 is None else at > at0
    have = [v for v in tests.values() if v is not None]
    score = sum(1 for v in have if v) if len(have) >= 7 else None
    return {"f": score, "n": len(have), "tests": tests}


def beneish(p: Dict) -> Optional[Dict]:
    rev, rev0 = _v(p, "rev"), _v(p, "rev", True)
    ar, ar0 = _v(p, "ar"), _v(p, "ar", True)
    ta, ta0 = _v(p, "assets"), _v(p, "assets", True)
    ca, ca0 = _v(p, "cur_a"), _v(p, "cur_a", True)
    ppe, ppe0 = _v(p, "ppe_net"), _v(p, "ppe_net", True)
    dep, dep0 = _v(p, "dep"), _v(p, "dep", True)
    sga, sga0 = _v(p, "sga"), _v(p, "sga", True)
    cl, cl0 = _v(p, "cur_l"), _v(p, "cur_l", True)
    ni, ocf = _v(p, "ni"), _v(p, "ocf")
    gm, gm0 = _gm(p), _gm(p, True)
    need = [rev, rev0, ar, ar0, ta, ta0, ca, ca0, gm, gm0, ni, ocf]
    if any(x is None for x in need) or rev <= 0 or rev0 <= 0 or gm <= 0:
        return None
    ppe, ppe0 = ppe or 0.0, ppe0 or 0.0
    v = {"dsri": _div(ar / rev, ar0 / rev0) if ar0 else None,
         "gmi": gm0 / gm,
         "aqi": _div(1 - (ca + ppe) / ta, 1 - (ca0 + ppe0) / ta0),
         "sgi": rev / rev0,
         "depi": _div(_div(dep0, dep0 + ppe0) if dep0 is not None else None, _div(dep, dep + ppe) if dep is not None else None),
         "sgai": _div(_div(sga, rev), _div(sga0, rev0)) if sga is not None and sga0 is not None else None,
         "lvgi": _div(((cl or 0) + (_ltd(p) or 0)) / ta, ((cl0 or 0) + (_ltd(p, True) or 0)) / ta0) if cl is not None and cl0 is not None else None,
         "tata": (ni - ocf) / ta}
    for k in ("depi", "sgai", "lvgi", "aqi", "dsri"):           # a missing ratio counts as "no change" (1), as in the usual screens
        if v[k] is None:
            v[k] = 1.0
    m = -4.84 + sum(COEF[k] * v[k] for k in COEF)
    drivers = sorted(((k, COEF[k] * (v[k] - (0.0 if k == "tata" else 1.0))) for k in COEF), key=lambda x: -x[1])[:2]
    return {"m": m, "flag": m > M_CUT, "v": v, "drivers": [k for k, x in drivers if x > 0]}


def score_all(cache: Dict[str, Dict], today: Optional[date] = None, max_age_days: int = 550,
              tmap: Optional[Dict] = None) -> List[Dict]:
    """Scores for every parsed company.  Skips filings older than `max_age_days` (foreign filers that stopped
    sending US-GAAP years ago) and keeps one ticker per SEC CIK (STRC / STRF are MSTR preferreds)."""
    today = today or date.today()
    best: Dict = {}
    for sym, rec in cache.items():
        p = (rec or {}).get("p")
        if not p or rec.get("pv", 0) < 3:
            continue
        try:
            if p.get("end") and (today - date.fromisoformat(str(p["end"])[:10])).days > max_age_days:
                continue
        except ValueError:
            pass
        key = rec.get("cik") or ((tmap or {}).get(sym) or {}).get("cik") or sym
        if key in best and (len(best[key]), best[key]) <= (len(sym), sym):
            continue
        best[key] = sym
    common: Dict = {}            # CIK → its first ticker in SEC's list, the common line (BTSG for the BTSGU units)
    for t, r in (tmap or {}).items():
        c = (r or {}).get("cik") if isinstance(r, dict) else None
        if c and c not in common:
            common[c] = t
    out = []
    for key, sym in best.items():
        p = cache[sym]["p"]
        f = piotroski(p)
        b = beneish(p)
        if f["f"] is None and b is None:
            continue
        show = common.get(key, sym) if isinstance(key, int) else sym
        out.append({"sym": show, "end": p.get("end"), "f": f["f"], "fn": f["n"], "tests": f["tests"], "m": b["m"] if b else None,
                    "mflag": bool(b and b["flag"]), "drivers": (b or {}).get("drivers") or []})
    out.sort(key=lambda r: (-(r["f"] if r["f"] is not None else -1), r["sym"]))
    return out


# ------------------------------------------------------------ ledger: does F-score pick better stocks here?
def load_log() -> Dict:
    try:
        return json.loads(LOG_FILE.read_text(encoding="utf-8")) if LOG_FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def update_log(rows: List[Dict], price, today: date) -> Dict:
    """One snapshot per month: {month: {sym: [f, m, px]}}.  `price(sym)` → latest close or None."""
    lg = load_log()
    key = today.strftime("%Y-%m")
    if key not in lg and rows:
        snap = {}
        for r in rows:
            px = price(r["sym"])
            if px:
                snap[r["sym"]] = [r["f"], r["m"], float(px)]
        if len(snap) >= 20:
            lg[key] = snap
            tmp = LOG_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(lg), encoding="utf-8")
            os.replace(tmp, LOG_FILE)
    return lg


def ledger_score(lg: Dict, price, today: date) -> List[Dict]:
    """For snapshots ≥ 6 / 12 months old: average return of F ≥ 7 vs F ≤ 3 (and M flagged vs not)."""
    out = []
    for mon, snap in sorted(lg.items()):
        y, m = int(mon[:4]), int(mon[5:7])
        age = (today.year - y) * 12 + today.month - m
        if age < 6:
            continue
        rets = {}
        for sym, (f, mm, px0) in snap.items():
            px = price(sym)
            if px and px0:
                rets[sym] = (f, mm, px / px0 - 1)
        hi = [r for f, _m, r in rets.values() if f is not None and f >= 7]
        lo = [r for f, _m, r in rets.values() if f is not None and f <= 3]
        if hi and lo:
            out.append({"month": mon, "age": age, "hi": sum(hi) / len(hi), "lo": sum(lo) / len(lo), "n_hi": len(hi), "n_lo": len(lo)})
    return out
