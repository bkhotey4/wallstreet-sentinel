"""內部人集體買進＋庫藏股窗口（2026-12-21，SK 選「19 項分批做」的第 8 項）。

1. 內部人集體買進：「全市場申報雷達」已經讀了全部美股的 Form 4（earn_radar.json 的 ins，近 30 天）。這裡把同一家公司
   30 天內「不同的內部人在公開市場自己掏錢買（交易代號 P、不是事先排定的 10b5-1 計畫）」合起來：
   3 人以上、或 2 人以上而且有執行長／財務長／董事長，就算集體買進。賣出很常是為了繳稅或分散，買進只有一個理由。
   每次訊號記帳（econ_insider_log.json），之後 1／3／6 個月用雅虎日線算「比標普 500 多賺多少」，網站自己打分數。
   另算全市場「買的人數 ÷ 賣的人數」，每天記一筆，之後才看得出現在算高還是低。
2. 庫藏股窗口：美國公司通常在財報前約 5 週到財報後 2 天不能自己買回股票（常見估法，各公司規定不同）。
   用財報日曆（earn_days.json）估「今天標普 500 有多少權重在禁止期」，以及接下來 8 週每天的比例；
   禁止期比例高的時候，市場少一個固定的買家。買回金額用 SEC 申報的最近四季「買回普通股支出」（有讀到的公司）。
統計描述，不是買賣建議。
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from ..config import DATA_DIR

LOG_FILE = DATA_DIR / "econ_insider_log.json"
TOP_SEAT = re.compile(r"chief executive|\bceo\b|chief financial|\bcfo\b|chair", re.I)
BLACK_PRE, BLACK_POST = 35, 2
MIN_USD = 100_000                 # a cluster of token $5k buys is noise
HZ = ((21, "1 個月"), (63, "3 個月"), (126, "6 個月"))


# ------------------------------------------------------------ insider clusters
def clusters(ins: Dict[str, Dict], today: date, days: int = 30) -> Dict:
    lo = (today - timedelta(days=days)).isoformat()
    by: Dict[int, List[Dict]] = {}
    buyers_all, sellers_all = set(), set()
    for r in (ins or {}).values():
        r = {**r, "date": (r.get("date") or "")[:10]}           # cached rows from before 12-26 may read 「2026-12-18-05:00」
        if r["date"] < lo:
            continue
        by.setdefault(r["cik"], []).append(r)
        if r.get("buy") and not r.get("plan"):
            buyers_all.add((r["cik"], r["owner"]))
        if r.get("sell"):
            sellers_all.add((r["cik"], r["owner"]))
    out = []
    for c, rs in by.items():
        b: Dict[str, Dict] = {}
        for r in rs:
            if r.get("buy") and not r.get("plan"):
                x = b.setdefault(r["owner"], {"usd": 0.0, "title": r.get("title") or "", "last": ""})
                x["usd"] += float(r["buy"])
                x["last"] = max(x["last"], r.get("date") or "")
        top = any(TOP_SEAT.search(v["title"]) for v in b.values())
        if (len(b) >= 3 or (len(b) >= 2 and top)) and sum(v["usd"] for v in b.values()) >= MIN_USD:
            rs.sort(key=lambda r: r.get("date") or "", reverse=True)
            out.append({"cik": c, "sym": rs[0]["sym"], "name": rs[0]["name"], "n": len(b), "top": top,
                        "usd": sum(v["usd"] for v in b.values()), "first": min(v["last"] for v in b.values()),
                        "last": max(v["last"] for v in b.values()), "who": sorted(b.items(), key=lambda kv: -kv[1]["usd"])[:4],
                        "sell": sum(float(r.get("sell") or 0) for r in rs), "url": rs[0].get("url")})
    out.sort(key=lambda x: (-x["n"], -x["usd"]))
    return {"rows": out, "buyers": len(buyers_all), "sellers": len(sellers_all),
            "ratio": len(buyers_all) / len(sellers_all) if sellers_all else None, "days": days}


def load_log() -> Dict:
    try:
        return json.loads(LOG_FILE.read_text(encoding="utf-8")) if LOG_FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def _save_log(lg: Dict) -> None:
    tmp = LOG_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(lg), encoding="utf-8")
    os.replace(tmp, LOG_FILE)


async def _closes(sym: str) -> Optional[List]:
    from ..data import http
    js = await http.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1y&interval=1d", timeout=15, retries=1)
    r = ((js or {}).get("chart") or {}).get("result") or []
    if not r:
        return None
    ts = r[0].get("timestamp") or []
    cl = ((r[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    return [(date.fromtimestamp(t).isoformat(), c) for t, c in zip(ts, cl) if c]


def _fwd(rows: List, day: str, n: int) -> Optional[Tuple[float, float]]:
    i = next((k for k, (d, _c) in enumerate(rows) if d > day), None)       # first close AFTER the logged day
    if i is None or i == 0 or i + n >= len(rows):
        return None
    return rows[i - 1][1], rows[i + n - 1][1]


async def refresh(radar: Optional[Dict], today: date, budget_s: float = 20) -> Dict:
    """Log new clusters, then score logged ones whose 1/3/6-month window has passed (Yahoo daily closes, a few a build)."""
    import time as _t
    t0 = _t.time()
    lg = load_log()
    cl = clusters((radar or {}).get("ins") or {}, today)
    ev = lg.setdefault("ev", {})
    for e in ev.values():                                       # 12-26: one 「2026-12-18-05:00」 stopped the whole log every build
        e["day"] = str(e.get("day") or "")[:10]
    for r in cl["rows"]:
        k = f'{r["sym"]}|{r["first"][:7]}'
        if k not in ev:
            ev[k] = {"sym": r["sym"], "day": r["last"], "n": r["n"], "usd": r["usd"], "top": r["top"], "done": {}}
    lg.setdefault("ratio", {})[today.isoformat()] = [cl["buyers"], cl["sellers"]]
    spx = None
    todo = [e for e in ev.values() if any(str(n) not in e["done"] and (today - date.fromisoformat(e["day"])).days >= n * 1.45 + 3
                                          for n, _l in HZ)]
    for e in todo[:8]:
        if _t.time() - t0 > budget_s:
            break
        try:
            spx = spx or await _closes("^GSPC")
            a = await _closes(e["sym"])
        except Exception:  # noqa: BLE001
            continue
        if not a or not spx:
            continue
        for n, _l in HZ:
            if str(n) in e["done"]:
                continue
            x, y = _fwd(a, e["day"], n), _fwd(spx, e["day"], n)
            if x and y:
                e["done"][str(n)] = (x[1] / x[0] - 1) - (y[1] / y[0] - 1)
    _save_log(lg)
    return lg


def score_log(lg: Dict) -> Dict:
    out = {}
    for n, lab in HZ:
        v = [e["done"][str(n)] for e in (lg.get("ev") or {}).values() if str(n) in (e.get("done") or {})]
        out[n] = {"n": len(v), "avg": sum(v) / len(v) if v else None, "win": sum(1 for x in v if x > 0) / len(v) if v else None, "lab": lab}
    return out


# ------------------------------------------------------------ buyback blackout
def next_reports(earn_days: Dict[str, Dict], today: date) -> Dict[str, Dict]:
    """sym → {"next": date, "est": bool, "last": date|None} from the earnings calendar (past + future rows)."""
    seen: Dict[str, List[str]] = {}
    for d, v in (earn_days or {}).items():
        for r in (v or {}).get("rows") or []:
            seen.setdefault(r["sym"].upper().replace(".", "-"), []).append(d)
    out = {}
    t = today.isoformat()
    for s, ds in seen.items():
        ds = sorted(set(ds))
        fut = [d for d in ds if d >= t]
        past = [d for d in ds if d < t]
        if fut:
            out[s] = {"next": date.fromisoformat(fut[0]), "est": False, "last": date.fromisoformat(past[-1]) if past else None}
        elif past:
            nx = date.fromisoformat(past[-1]) + timedelta(days=91)
            while nx < today - timedelta(days=BLACK_POST):
                nx += timedelta(days=91)
            out[s] = {"next": nx, "est": True, "last": date.fromisoformat(past[-1])}
    return out


def in_blackout(day: date, rep: Dict) -> bool:
    for e in (rep.get("last"), rep.get("next")):
        if e and e - timedelta(days=BLACK_PRE) <= day <= e + timedelta(days=BLACK_POST):
            return True
    return False


def blackout(weights: Dict[str, float], earn_days: Dict[str, Dict], today: date, weeks: int = 8) -> Optional[Dict]:
    rep = next_reports(earn_days, today)
    w = {k.upper().replace(".", "-"): float(v) for k, v in (weights or {}).items()}
    cov = {s: x for s, x in w.items() if s in rep}
    tot = sum(cov.values())
    if not cov or tot < 50:
        return None
    path = []
    for i in range(0, weeks * 7 + 1):
        d = today + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        share = sum(x for s, x in cov.items() if in_blackout(d, rep[s])) / tot
        path.append((d.isoformat(), share))
    now = path[0][1] if path else None
    peak = max(path, key=lambda x: x[1]) if path else None
    low = min(path, key=lambda x: x[1]) if path else None
    est = sum(x for s, x in cov.items() if rep[s]["est"]) / tot
    open_big = [s for s in sorted(cov, key=lambda s: -cov[s])[:25] if not in_blackout(today, rep[s])]
    return {"now": now, "path": path, "peak": peak, "low": low, "cov": tot, "est_share": est, "open_big": open_big[:10],
            "shut_big": [s for s in sorted(cov, key=lambda s: -cov[s])[:25] if in_blackout(today, rep[s])][:10]}


def buybacks(fund: Dict[str, Dict], mcap: Dict[str, float], members: Optional[set] = None) -> Dict:
    rows = []
    for s, rec in (fund or {}).items():
        p = (rec or {}).get("p") or {}
        bb = (p.get("buyback") or {}).get("v")
        if not bb or bb <= 0 or (members is not None and s not in members):
            continue
        mc = mcap.get(s)
        rows.append({"sym": s, "bb": float(bb), "prev": (p.get("buyback") or {}).get("prev"), "mcap": mc, "yield": bb / mc if mc else None})
    rows.sort(key=lambda r: -r["bb"])
    tot = sum(r["bb"] for r in rows)
    prev = sum(float(r["prev"]) for r in rows if r.get("prev"))
    return {"rows": rows, "total": tot, "prev": prev if prev else None, "n": len(rows)}
