"""上櫃（櫃買）熱度（2026-12-04，待辦 #210）：和上市同一組泡沫指標，小型股常比上市先過熱。

來源：證券櫃檯買賣中心新版網站的 JSON（www.tpex.org.tw/www/zh-tw/…?response=json）：
  * afterTrading/tradingIndex — 一個月的每日成交金額（仟元）與櫃買指數 → 離 200 日均線、20 日平均成交金額；
  * intraday/stat?type=Daily  — 當日沖銷買進成交金額占市場比重（和證交所 TWTB4U 同一個定義）；
  * margin/balance            — 上櫃股票融資金（仟元）今日餘額；
  * afterTrading/peQryDate    — 每檔本益比與股價淨值比 → 上櫃普通股中位數。
燈號規則與上市卡相同（wsb/data/tw_bubble：和自己的歷史比 z 分數，z ≥ 1 🟡、z ≥ 2 🔴，歷史少於 24 筆不亮燈）。
快取 data_cache/econ_tw_bubble_otc.json；雲端若被擋，電腦端接力寫 research_feed/tw_bubble_otc_seed.json。"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Dict, List, Optional, Tuple

from ..config import DATA_DIR
from . import tw_bubble as B

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_tw_bubble_otc.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_bubble_otc_seed.json"
BASE = "https://www.tpex.org.tw/www/zh-tw/"
U = {"fm": BASE + "afterTrading/tradingIndex?date={d}&response=json",
     "dt": BASE + "intraday/stat?date={d}&type=Daily&response=json",
     "mg": BASE + "margin/balance?date={d}&response=json",
     "val": BASE + "afterTrading/peQryDate?date={d}&response=json"}
PAGE = {"fm": "https://www.tpex.org.tw/zh-tw/mainboard/trading/info/daily-indices.html",
        "dt": "https://www.tpex.org.tw/zh-tw/mainboard/trading/day-trading/statistics.html",
        "mg": "https://www.tpex.org.tw/zh-tw/mainboard/trading/margin-trading/transactions.html",
        "val": "https://www.tpex.org.tw/zh-tw/mainboard/trading/info/pe-ratio.html"}
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
KINDS = ("fm", "fm_ts", "dt", "mg", "val")


def _roc(s) -> Optional[str]:
    try:
        y, m, d = str(s).strip().split("/")
        return date(int(y) + 1911, int(m), int(d)).isoformat()
    except (ValueError, TypeError):
        return None


def _f(x) -> Optional[float]:
    return B._f(str(x).replace("%", "")) if x is not None else None


def _table(js: Dict) -> Optional[Dict]:
    if not isinstance(js, dict) or str(js.get("stat") or "").lower() != "ok":
        return None
    t = (js.get("tables") or [None])[0]
    return t if isinstance(t, dict) else None


def parse_fm(js: Dict) -> List[List]:
    """tradingIndex month → [[YYYY-MM-DD, 成交金額(億元), 櫃買指數], ...]."""
    t = _table(js)
    out = []
    for r in (t or {}).get("data") or []:
        d, v, ix = _roc(r[0]), _f(r[2]), _f(r[4]) if len(r) > 4 else None
        if d and v is not None and ix is not None:
            out.append([d, round(v / 1e5, 1), ix])            # 仟元 → 億元
    return out


def parse_dt(js: Dict) -> Optional[float]:
    t = _table(js)
    if not t or not t.get("data"):
        return None
    f = t.get("fields") or []
    i = next((k for k, n in enumerate(f) if "買進成交金額占市場比重" in n), None)
    return _f(t["data"][0][i]) if i is not None else None


def parse_mg(js: Dict) -> Optional[float]:
    """margin/balance → 融資金今日餘額 (億元), from the summary row 「融資金(仟元)」 (column 資餘額)."""
    t = _table(js)
    if not t:
        return None
    f = t.get("fields") or []
    j = f.index("資餘額") if "資餘額" in f else 6
    for r in t.get("summary") or []:
        if any("融資金" in str(c) for c in r[:2]) and len(r) > j:
            v = _f(r[j])
            return round(v / 1e5, 1) if v is not None else None
    return None


def parse_val(js: Dict) -> Optional[Dict]:
    t = _table(js)
    if not t:
        return None
    f = t.get("fields") or []
    try:
        ic, ipe, ipb = f.index("股票代號"), f.index("本益比"), f.index("股價淨值比")
    except ValueError:
        return None
    pes, pbs = [], []
    for r in t.get("data") or []:
        code = str(r[ic]).strip()
        if not (code.isdigit() and len(code) == 4):
            continue
        pe, pb = _f(r[ipe]), _f(r[ipb])
        if pe and pe > 0:
            pes.append(pe)
        if pb and pb > 0:
            pbs.append(pb)
    if len(pes) < 200:
        return None
    return {"pe_med": round(median(pes), 2), "pb_med": round(median(pbs), 2) if pbs else None,
            "pe30": round(sum(p > 30 for p in pes) / len(pes) * 100, 1), "n": len(pes)}


def load() -> Dict:
    d, s = _read(FILE), _read(SEED)
    for k in KINDS:
        for kk, vv in (s.get(k) or {}).items():
            d.setdefault(k, {}).setdefault(kk, vv)
    return d


def _read(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def seed(d: Dict) -> Dict:
    return {k: d.get(k) or {} for k in KINDS}


def write_seed(path=None) -> int:
    path = path or SEED
    d = load()
    n = sum(len(m) for m in (d.get("fm") or {}).values())
    if n < 400:                                     # never overwrite the relay copy with a stub
        return n
    Path(path).write_text(json.dumps(seed(d), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return n


def plan(d: Dict, today: date, now: float) -> List[Tuple[str, str]]:
    """Same sampling as the listed card: 3 years of daily rows, weekly 當沖／融資, monthly valuation for 5 years."""
    todo: List[Tuple[str, str]] = []
    fm, fts = d.get("fm") or {}, d.get("fm_ts") or {}
    for ym in B.months_back(today, B.YEARS_FM):
        ts = float(fts.get(ym, 0))
        got_then = datetime.utcfromtimestamp(ts + 8 * 3600).strftime("%Y-%m") if ts else ""
        if ym not in fm or (got_then == ym and now - ts > B.FRESH):
            todo.append(("fm", ym))
    days = sorted({r[0] for m in fm.values() for r in m})
    if not days:
        return todo
    tried = d.get("tried") or {}

    def want(kind, keys):
        have = d.get(kind) or {}
        for k in keys:
            if k not in have and now - float(tried.get(f"{kind}:{k}", 0)) > 3600:
                todo.append((kind, k))
    latest = days[-1]
    for kind in ("dt", "mg", "val"):
        want(kind, [latest])
    want("dt", B.weekly(days, B.YEARS_WK, today))
    want("mg", B.weekly(days, B.YEARS_WK, today))
    want("val", B.monthly(days, B.YEARS_VAL, today))
    seen, out = set(), []
    for t in todo:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _get(url: str) -> Dict:
    import requests
    r = requests.get(url, headers=HDR, timeout=30)
    r.raise_for_status()
    return r.json()


def refresh(budget: int = 18, pause: float = 2.0, get=None, now: Optional[float] = None) -> Dict:
    if get is None and os.environ.get("WSB_OFFLINE"):
        return load()
    get = get or _get
    d = load()
    now = now or time.time()
    today = datetime.utcfromtimestamp(now + 8 * 3600).date()
    bad, got = [], 0
    for i, (kind, key) in enumerate(plan(d, today, now)[:budget]):
        if i and pause:
            time.sleep(pause)
        try:
            if kind == "fm":
                rows = parse_fm(get(U["fm"].format(d=key.replace("-", "/") + "/01")))
                if rows or key != today.strftime("%Y-%m"):
                    d.setdefault("fm", {})[key] = rows
                d.setdefault("fm_ts", {})[key] = now
            else:
                d.setdefault("tried", {})[f"{kind}:{key}"] = now
                v = {"dt": parse_dt, "mg": parse_mg, "val": parse_val}[kind](get(U[kind].format(d=key.replace("-", "/"))))
                if v is None:
                    raise ValueError("empty or new layout")
                d.setdefault(kind, {})[key] = v
            got += 1
        except Exception as e:  # noqa: BLE001
            bad.append(f"{kind} {key}: {e if str(e) else type(e).__name__}")
    if got:
        d["ts"] = now
    if bad:
        log.info("TPEx heat: %s", "; ".join(bad[:4]))
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass
    return d


def view_from(d: Dict) -> Dict:
    rows = sorted({tuple(r) for m in (d.get("fm") or {}).values() for r in m})
    inds: List[Dict] = []
    peak = None
    if rows:
        cut3 = (date.fromisoformat(rows[-1][0]) - timedelta(days=365 * 3)).isoformat()
        hi = max((r for r in rows if r[0] >= cut3), key=lambda r: r[2])
        peak = {"date": hi[0], "high": hi[2], "now": rows[-1][2], "now_date": rows[-1][0], "dd": round((rows[-1][2] / hi[2] - 1) * 100, 1)}
    if len(rows) >= 220:
        dates, ix, tv = [r[0] for r in rows], [r[2] for r in rows], [r[1] for r in rows]
        ext, t20 = [], []
        for i in range(len(rows)):
            if i >= 199:
                ext.append((dates[i], round((ix[i] / (sum(ix[i - 199:i + 1]) / 200) - 1) * 100, 2)))
            if i >= 19:
                t20.append((dates[i], round(sum(tv[i - 19:i + 1]) / 20, 0)))
        cut = (date.fromisoformat(dates[-1]) - timedelta(days=365 * 3)).isoformat()
        inds.append(B._ind("otc_ext", "櫃買指數離 200 日均線", "%", [x for x in ext if x[0] >= cut],
                           "中小型股漲得離長期平均多遠。", PAGE["fm"]))
        inds.append(B._ind("otc_turn", "上櫃成交熱度（20 日平均成交金額）", "億元", [x for x in t20 if x[0] >= cut],
                           "中小型股的交易熱度。", PAGE["fm"], dg=0))
    inds.append(B._ind("otc_dt", "上櫃當沖占成交金額比重", "%", list((d.get("dt") or {}).items()),
                       "上櫃的短線當沖比上市更集中。", PAGE["dt"]))
    inds.append(B._ind("otc_mg", "上櫃融資餘額", "億元", list((d.get("mg") or {}).items()),
                       "借錢買中小型股的總額。", PAGE["mg"], dg=0))
    val = d.get("val") or {}
    inds.append(B._ind("otc_pe", "上櫃股票本益比中位數", "倍", [(k, v.get("pe_med")) for k, v in val.items()],
                       "一般上櫃股票貴不貴。", PAGE["val"]))
    inds = [x for x in inds if x]
    scored = [x for x in inds if x["z"] is not None]
    return {"inds": inds, "scored": len(scored), "hot_n": sum(x["z"] >= B.YELLOW for x in scored),
            "red_n": sum(x["z"] >= B.RED for x in scored), "peak": peak, "ts": d.get("ts")}


def view() -> Dict:
    return view_from(load())


if __name__ == "__main__":                        # one-off backfill on the PC: python -m wsb.data.tw_bubble_otc
    logging.basicConfig(level=logging.INFO)
    for _ in range(40):
        d = refresh(budget=40, pause=2.0)
        left = plan(d, datetime.utcfromtimestamp(time.time() + 8 * 3600).date(), time.time())
        print(len(left), "left")
        if not left:
            break
