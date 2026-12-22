"""每週最有把握：本站所有模型裡，這週「比歷史平均更有把握」最多的一句預測（2026-12-21，SK 選「19 項分批做」的第 19 項）。

不用 AI、也不自己編機率：候選句子全部來自已經有歷史驗證的模型——
* 本站總預測（標普 500、台股 3／12 個月收在哪個區間；10 年債 3 個月後高或低）：機率＝合成機率，基準＝一律報歷史平均。
* 中國信用脈衝：只取兩半樣本方向一致的關係，機率＝過去同一狀態之後上漲的比例，基準＝全部期間上漲的比例。
* 墮落天使：Baa 利差 12 個月內擴大 ≥ 0.5 個百分點，同樣位置的月份 vs 全部月份。
每句算「比基準多幾個百分點」，選把握度 ≥ 60% 裡多最多的一句（沒有就選比基準多最多的）。
每週一（台北時間）記一句，不再改；到期自動用實際價格對答案，累積命中率與 Brier 分數（跟「一律報基準」比）。
統計描述，不是買賣建議。
"""
from __future__ import annotations

import json
import os
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional

import pandas as pd

from ..config import DATA_DIR

LOG_FILE = DATA_DIR / "econ_weekly_call.json"
MIN_P = 0.60
ZH3 = {"bear": "悲觀區", "base": "中間區", "bull": "樂觀區"}


def _rng(t: Dict, c: str) -> str:
    lo, hi = t["lo"] * 100, t["hi"] * 100
    return {"bear": f"跌超過 {abs(lo):.0f}%", "base": f"漲跌在 ±{hi:.0f}% 以內", "bull": f"漲超過 {hi:.0f}%"}[c]


def candidates(ens: Optional[Dict], cc: Optional[Dict], fa: Optional[Dict], today: date) -> List[Dict]:
    out: List[Dict] = []
    for t in (ens or {}).get("targets") or []:
        due = (date.fromisoformat(t["ref_day"]) + timedelta(days=t["h"])).isoformat()
        if t["kind"] == "3":
            base = (t["legs"] or {}).get("base") or {}
            for c in ("bear", "base", "bull"):
                if c not in base:
                    continue
                p, b = float(t["ens"][c]), float(base[c])
                out.append({"src": "本站總預測", "text": f'{t["name"]} {t["hz"]}後{_rng(t, c)}', "p": p, "base": b,
                            "res": {"type": "cls", "sym": t["sym"], "ref": t["ref"], "lo": t["lo"], "hi": t["hi"], "in": [c], "due": due}})
                if c != "base":
                    out.append({"src": "本站總預測", "text": f'{t["name"]} {t["hz"]}後不會{_rng(t, c)}', "p": 1 - p, "base": 1 - b,
                                "res": {"type": "cls", "sym": t["sym"], "ref": t["ref"], "lo": t["lo"], "hi": t["hi"],
                                        "in": [x for x in ("bear", "base", "bull") if x != c], "due": due}})
        else:
            b = (t["legs"] or {}).get("base")
            if b is None:
                continue
            p = float(t["ens"])
            for up, word in ((True, "比現在高"), (False, "比現在低")):
                out.append({"src": "本站總預測", "text": f'{t["name"]} {t["hz"]}後{word}（現在 {t["ref"]:.2f}%）',
                            "p": p if up else 1 - p, "base": float(b) if up else 1 - float(b),
                            "res": {"type": "dir", "sym": t["sym"], "fred": True, "ref": t["ref"], "up": up, "due": due}})
    if cc:
        for r in cc.get("rows") or []:
            if r["h"] != 12 or not r["stable"] or r.get("same_win") is None or r.get("all_win") is None:
                continue
            due = (today + timedelta(days=365)).isoformat()
            for up, word in ((True, "比現在高"), (False, "比現在低")):
                p = r["same_win"] if up else 1 - r["same_win"]
                b = r["all_win"] if up else 1 - r["all_win"]
                out.append({"src": "中國信用脈衝", "text": f'{r["zh"]} 12 個月後{word}', "p": p, "base": b, "n": r["n_same"],
                            "res": {"type": "dir", "sym": r["sym"], "fred": r.get("src") == "fred", "ref": None, "up": up, "due": due}})
    if fa:
        b = fa.get("baa") or {}
        nb, al = b.get("near") or {}, b.get("all") or {}
        if nb.get("wide12") is not None and al.get("wide12") is not None:
            due = (today + timedelta(days=365)).isoformat()
            for yes in (True, False):
                out.append({"src": "墮落天使風險", "text": f'Baa 公司債利差 12 個月內{"會" if yes else "不會"}擴大 0.5 個百分點以上（現在 {b["now"]:.2f}）',
                            "p": nb["wide12"] if yes else 1 - nb["wide12"], "base": al["wide12"] if yes else 1 - al["wide12"], "n": nb.get("n"),
                            "res": {"type": "widen", "sid": "BAA10Y", "ref": b["now"], "thr": 0.5, "yes": yes, "due": due}})
    for c in out:
        c["edge"] = c["p"] - c["base"]
    return out


def pick(cands: List[Dict]) -> Optional[Dict]:
    ok = [c for c in cands if c["p"] >= MIN_P and c["edge"] > 0 and c.get("n", 30) >= 20]
    pool = ok or [c for c in cands if c["edge"] > 0 and c.get("n", 30) >= 20]
    return max(pool, key=lambda c: (c["edge"], c["p"])) if pool else None


def week_key(today: date) -> str:
    return (today - timedelta(days=today.weekday())).isoformat()


def load() -> Dict:
    try:
        return json.loads(LOG_FILE.read_text(encoding="utf-8")) if LOG_FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def _save(lg: Dict) -> None:
    tmp = LOG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(lg, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, LOG_FILE)


def _val(series: Optional[pd.Series], day: str, after: bool = False) -> Optional[float]:
    if series is None or not len(series):
        return None
    s = series.dropna()
    x = s[s.index > pd.Timestamp(day)] if after else s[s.index <= pd.Timestamp(day)]
    if not len(x):
        return None
    return float(x.iloc[0] if after else x.iloc[-1])


def record(lg: Dict, call: Optional[Dict], today: date, px: Callable, get: Callable) -> Dict:
    wk = week_key(today)
    if call and wk not in lg and call["res"]["due"] > today.isoformat():
        res = dict(call["res"])
        if res.get("ref") is None:
            res["ref"] = _val(get(res["sym"]) if res.get("fred") else px(res["sym"]), today.isoformat())
        if res.get("ref") is not None:
            lg[wk] = {"day": today.isoformat(), "text": call["text"], "src": call["src"], "p": round(call["p"], 4),
                      "base": round(call["base"], 4), "res": res, "hit": None}
    return lg


def resolve(lg: Dict, today: date, px: Callable, get: Callable) -> Dict:
    from .ensemble_fc import cls_of
    for e in lg.values():
        if e.get("hit") is not None:
            continue
        r = e["res"]
        if r["type"] == "widen":
            s = get(r["sid"])
            if s is None:
                continue
            s = s.dropna()
            w = s[(s.index > pd.Timestamp(e["day"])) & (s.index <= pd.Timestamp(r["due"]))]
            happened = bool(len(w) and float(w.max()) >= r["ref"] + r["thr"])
            if happened or (r["due"] < today.isoformat() and len(w)):
                e["hit"] = int(happened == r["yes"])
                e["end"] = today.isoformat()
            continue
        if r["due"] >= today.isoformat():
            continue
        s = get(r["sym"]) if r.get("fred") else px(r["sym"])
        v = _val(s, r["due"])
        if v is None:
            continue
        if r["type"] == "cls":
            e["hit"] = int(cls_of(v / r["ref"] - 1, r["lo"], r["hi"]) in r["in"])
        else:
            e["hit"] = int((v > r["ref"]) == r["up"])
        e["end"] = v
    return lg


def stats(lg: Dict) -> Dict:
    done = [e for e in lg.values() if e.get("hit") is not None]
    out = {"n": len(done), "pending": sum(1 for e in lg.values() if e.get("hit") is None)}
    if done:
        out.update({"hits": sum(e["hit"] for e in done), "p_avg": sum(e["p"] for e in done) / len(done),
                    "brier": sum((e["p"] - e["hit"]) ** 2 for e in done) / len(done),
                    "brier_base": sum((e["base"] - e["hit"]) ** 2 for e in done) / len(done)})
    return out


def run(ens, cc, fa, today: date, px: Callable, get: Callable) -> Dict:
    cands = candidates(ens, cc, fa, today)
    call = pick(cands)
    lg = load()
    lg = resolve(record(lg, call, today, px, get), today, px, get)
    _save(lg)
    cands.sort(key=lambda c: -c["edge"])
    return {"call": call, "this_week": lg.get(week_key(today)), "cands": cands[:8], "log": lg, "stats": stats(lg)}
