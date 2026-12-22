"""情境壓力測試：如果利率、油價、美元或恐慌指數突然大動，各市場歷史上通常跟著動多少（2026-12-21，SK 選「19 項分批做」的第 18 項）。

做法（全部用日收盤，2010 年起，每 21 個交易日取一段、不重疊）：
* 單一衝擊：美國 10 年期殖利率 +100bp、油價 +30%、美元指數 +5%、VIX 升到 40。每個資產對那個因子做迴歸，
  因子動那麼多時「歷史上平均會跟著動多少」，附八成區間（迴歸殘差的 10%～90%）。單一因子的係數已經包含
  「通常同時發生的其他事」（例如殖利率急升常伴隨股市下跌），所以不要把四個情境的數字加起來。
* 組合情境：停滯性通膨（殖利率 +75bp、油 +30%、美元 +3%、VIX +10）、衰退恐慌（殖利率 −75bp、油 −25%、美元 +4%、VIX +15）、
  軟著陸（殖利率 −25bp、油 −5%、美元 −2%、VIX −3）。用四個因子一起的多元迴歸。
* 歷史重播：2008 金融海嘯、2011 美債降評、2018 第四季、2020 疫情、2022 升息年，各市場在那段期間實際漲跌多少。
現在的 VIX 也會影響「VIX 升到 40」要升多少點（從現在算）。歷史關係會變，極端情境的樣本少。統計描述，不是買賣建議。
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

START = "2010-01-01"
STEP = 21
FACTORS: List[Tuple[str, str, bool]] = [("^TNX", "美國 10 年期殖利率", True), ("CL=F", "原油", False),
                                          ("DX-Y.NYB", "美元指數", False), ("^VIX", "VIX", True)]
ASSETS: List[Tuple[str, str]] = [("^GSPC", "標普 500"), ("^NDX", "那斯達克 100"), ("^RUT", "羅素 2000"), ("^SOX", "費城半導體"),
                                  ("^TWII", "台股加權"), ("2330.TW", "台積電"), ("^N225", "日經 225"), ("^HSI", "恆生"),
                                  ("XLF", "美國金融股"), ("XLE", "美國能源股"), ("XLU", "美國公用事業"), ("XLRE", "美國不動產"),
                                  ("TLT", "美國長債 ETF"), ("HYG", "高收益債 ETF"), ("GC=F", "黃金"), ("BTC-USD", "比特幣"), ("TWD=X", "美元兌台幣")]
SINGLE = [("rate", "10 年期殖利率 +100bp", {"^TNX": 1.00}), ("oil", "油價 +30%", {"CL=F": np.log(1.30)}),
          ("usd", "美元指數 +5%", {"DX-Y.NYB": np.log(1.05)}), ("vix", "VIX 升到 40", {"^VIX": None})]
COMBO = [("stag", "停滯性通膨", {"^TNX": 0.75, "CL=F": np.log(1.30), "DX-Y.NYB": np.log(1.03), "^VIX": 10.0}),
         ("recess", "衰退恐慌", {"^TNX": -0.75, "CL=F": np.log(0.75), "DX-Y.NYB": np.log(1.04), "^VIX": 15.0}),
         ("soft", "軟著陸", {"^TNX": -0.25, "CL=F": np.log(0.95), "DX-Y.NYB": np.log(0.98), "^VIX": -3.0})]
EPISODES = [("2008 金融海嘯", "2008-09-12", "2009-03-09"), ("2011 美債降評", "2011-07-22", "2011-10-03"),
            ("2018 第四季", "2018-09-20", "2018-12-24"), ("2020 疫情", "2020-02-19", "2020-03-23"), ("2022 升息年", "2022-01-03", "2022-10-12")]


def _chg(s: pd.Series, level: bool) -> pd.Series:
    s = s.dropna()
    s = s[s.index >= START]
    if level:
        return s.diff(STEP)
    s = s.where(s > 0)
    return np.log(s / s.shift(STEP))


def frame(px: Callable[[str], Optional[pd.Series]]) -> Optional[pd.DataFrame]:
    cols = {}
    spx = px("^GSPC")
    if spx is None or len(spx.dropna()) < 1000:
        return None
    idx = spx.dropna()
    idx = idx[idx.index >= START].index
    for sym, _zh, level in FACTORS:
        s = px(sym)
        if s is None:
            return None
        cols[sym] = _chg(s.dropna().reindex(idx, method="ffill"), level)
    for sym, _zh in ASSETS:
        s = px(sym)
        if s is not None and len(s.dropna()) > 500:
            cols["A:" + sym] = _chg(s.dropna().reindex(idx, method="ffill", limit=5), False)
    d = pd.DataFrame(cols).iloc[STEP::STEP]
    return d


def build(px: Callable[[str], Optional[pd.Series]]) -> Optional[Dict]:
    d = frame(px)
    if d is None:
        return None
    fx = [f for f, _z, _l in FACTORS]
    vix = px("^VIX")
    vix_now = float(vix.dropna().iloc[-1]) if vix is not None else 20.0
    shocks_single = []
    for key, zh, sh in SINGLE:
        sh = dict(sh)
        if key == "vix":
            sh["^VIX"] = max(0.0, 40.0 - vix_now)
        shocks_single.append((key, zh, sh))
    rows = []
    for sym, zh in ASSETS:
        c = "A:" + sym
        if c not in d.columns:
            continue
        sub = d[[c] + fx].dropna()
        if len(sub) < 60:
            continue
        y = sub[c].values
        r = {"sym": sym, "zh": zh, "n": len(sub), "single": {}, "combo": {}}
        for key, _zh, sh in shocks_single:
            f, mv = next(iter(sh.items()))
            x = sub[f].values
            b = np.polyfit(x, y, 1)
            res = y - np.polyval(b, x)
            mid = float(np.polyval(b, mv))
            corr = float(np.corrcoef(x, y)[0, 1])
            r["single"][key] = {"mid": mid, "lo": mid + float(np.percentile(res, 10)), "hi": mid + float(np.percentile(res, 90)), "r": corr}
        X = np.column_stack([np.ones(len(sub))] + [sub[f].values for f in fx])
        bb, *_ = np.linalg.lstsq(X, y, rcond=None)
        res = y - X @ bb
        for key, _zh, sh in COMBO:
            mid = float(bb[0] + sum(bb[i + 1] * sh.get(f, 0.0) for i, f in enumerate(fx)))
            r["combo"][key] = {"mid": mid, "lo": mid + float(np.percentile(res, 10)), "hi": mid + float(np.percentile(res, 90))}
        rows.append(r)
    eps = []
    for name, a, b in EPISODES:
        e = {"name": name, "a": a, "b": b, "mv": {}}
        for sym, _zh, _l in FACTORS + [(s, z, False) for s, z in ASSETS]:
            s = px(sym)
            if s is None:
                continue
            s = s.dropna()
            w = s[(s.index >= a) & (s.index <= b)]
            if len(w) < 5:
                continue
            lvl = sym in ("^TNX", "^VIX")
            e["mv"][sym] = float(w.iloc[-1] - w.iloc[0]) if lvl else float(w.iloc[-1] / w.iloc[0] - 1)
        eps.append(e)
    return {"rows": rows, "single": [(k, z) for k, z, _ in shocks_single], "combo": [(k, z) for k, z, _ in COMBO],
            "eps": eps, "vix_now": vix_now, "since": START[:4], "n": len(d)}
