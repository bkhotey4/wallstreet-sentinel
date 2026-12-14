"""台指選擇權各履約價未平倉與「最大痛點」（2026-12-14，台股覆蓋清單最後一項「缺」）。

來源：臺灣期貨交易所 OpenAPI「選擇權每日交易行情」https://openapi.taifex.com.tw/v1/DailyMarketReportOpt
（JSON，每個契約、月份、履約價、買賣權一列，含 OpenInterest；只有最近一個交易日）。
只取臺指選擇權 TXO、一般交易時段、最近一個「月」契約（六碼月份，不含週選 W/F 碼）。
最大痛點＝若在該履約價結算，所有買方（買權＋賣權）拿到的履約價值合計最少的那一個履約價；這是計算結果，不是預測。
雲端可能連不到期交所，所以和 tw_chips 一樣由電腦端接力寫 research_feed/tw_opt_strikes_seed.json。"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR

log = logging.getLogger(__name__)
URL = "https://openapi.taifex.com.tw/v1/DailyMarketReportOpt"
FILE = DATA_DIR / "econ_tw_opt_strikes.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_opt_strikes_seed.json"
UA = {"User-Agent": "Mozilla/5.0 (WallStreet Sentinel research site)", "Accept": "application/json"}
TTL = 6 * 3600
CONTRACT = "TXO"
SESSION = "一般"


def _num(x) -> Optional[float]:
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def settle_day(month: str) -> date:
    """臺指選擇權月契約最後交易日＝交割月份第三個星期三（期交所契約規格；遇假日順延，這裡不處理假日）。"""
    y, m = int(month[:4]), int(month[4:6])
    d = date(y, m, 1)
    first_wed = d + timedelta(days=(2 - d.weekday()) % 7)
    return first_wed + timedelta(days=14)


def parse(rows: List[Dict]) -> Optional[Dict]:
    """{'day': 'YYYY-MM-DD', 'contract': 'YYYYMM', 'settle': 'YYYY-MM-DD', 'strikes': [[履約價, 買權未平倉, 賣權未平倉], ...]}"""
    tx = [r for r in rows or [] if r.get("Contract") == CONTRACT and r.get("TradingSession") == SESSION
          and re.fullmatch(r"\d{6}", str(r.get("ContractMonth(Week)") or "").strip())]
    if not tx:
        return None
    day = max(str(r.get("Date") or "") for r in tx)
    tx = [r for r in tx if str(r.get("Date")) == day]
    front = min(str(r["ContractMonth(Week)"]).strip() for r in tx)
    by: Dict[float, List[float]] = {}
    for r in tx:
        if str(r["ContractMonth(Week)"]).strip() != front:
            continue
        k, oi = _num(r.get("StrikePrice")), _num(r.get("OpenInterest"))
        if k is None or oi is None:
            continue
        side = 0 if "買" in str(r.get("CallPut")) else 1 if "賣" in str(r.get("CallPut")) else None
        if side is None:
            continue
        by.setdefault(k, [0.0, 0.0])[side] += oi
    if not by or not re.fullmatch(r"\d{8}", day):
        return None
    return {"day": f"{day[:4]}-{day[4:6]}-{day[6:]}", "contract": front, "settle": settle_day(front).isoformat(),
            "strikes": [[k, c, p] for k, (c, p) in sorted(by.items())]}


def max_pain(strikes: List[List[float]]) -> Optional[float]:
    """The strike where the total intrinsic value owed to all call and put holders is smallest."""
    live = [s for s in strikes if s[1] or s[2]]
    if not live:
        return None
    def owed(x: float) -> float:
        return sum(c * max(0.0, x - k) + p * max(0.0, k - x) for k, c, p in live)
    return min((s[0] for s in live), key=lambda x: (owed(x), x))


def view(d: Optional[Dict]) -> Optional[Dict]:
    if not d or not d.get("strikes"):
        return None
    st = d["strikes"]
    c_tot, p_tot = sum(s[1] for s in st), sum(s[2] for s in st)
    if not c_tot or not p_tot:
        return None
    top_c = max(st, key=lambda s: s[1])
    top_p = max(st, key=lambda s: s[2])
    return {"day": d["day"], "contract": d["contract"], "settle": d.get("settle"), "pain": max_pain(st),
            "call_k": top_c[0], "call_oi": top_c[1], "put_k": top_p[0], "put_oi": top_p[2],
            "c_tot": c_tot, "p_tot": p_tot}


def line(v: Optional[Dict]) -> str:
    """One plain paragraph for the 籌碼頁 (facts; what people usually read into them is labelled as such)."""
    if not v or v.get("pain") is None:
        return ""
    m = f"{v['contract'][:4]} 年 {int(v['contract'][4:])} 月"
    return (f"台指選擇權 {m}契約（{v['settle'][5:].replace('-', '/')} 結算）各履約價未平倉（{v['day'][5:].replace('-', '/')} 收盤）："
            f"買權最多在 {v['call_k']:,.0f} 點（{v['call_oi']:,.0f} 口）、賣權最多在 {v['put_k']:,.0f} 點（{v['put_oi']:,.0f} 口）；"
            f"「最大痛點」{v['pain']:,.0f} 點（若在這裡結算，買方拿回的錢合計最少）。"
            "交易員常把買權大量未平倉的履約價當上方壓力、賣權的當下方支撐，結算前指數有時會往最大痛點靠，但這只是常見說法，不是預測。"
            f"（來源：期交所選擇權每日行情；買權合計 {v['c_tot']:,.0f} 口、賣權 {v['p_tot']:,.0f} 口）")


def _fetch() -> List[Dict]:
    import requests
    r = requests.get(URL, headers=UA, timeout=60)
    r.raise_for_status()
    return json.loads(r.content.decode("utf-8-sig"))


def _load(p: Path) -> Dict:
    try:
        return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}
    except (OSError, ValueError):
        return {}


def refresh(force: bool = False, fetch=None) -> Dict:
    d = _load(FILE)
    if not force and time.time() - float(d.get("ts") or 0) < TTL and d.get("strikes"):
        return with_seed(d)
    try:
        p = parse((fetch or _fetch)())
    except Exception as e:  # noqa: BLE001
        log.info("TAIFEX options by strike: %s", e)
        p = None
    if p:
        d = {**p, "ts": time.time(), "fetched": time.strftime("%Y-%m-%d %H:%M")}
        try:
            FILE.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        except OSError:
            pass
    return with_seed(d)


def with_seed(d: Dict) -> Dict:
    s = _load(SEED)
    if s.get("strikes") and str(s.get("day") or "") > str(d.get("day") or ""):
        return s
    return d


def load() -> Dict:
    return with_seed(_load(FILE))


def write_seed(path=SEED) -> Dict:
    d = refresh()
    if d.get("strikes"):
        Path(path).write_text(json.dumps({k: d[k] for k in ("day", "contract", "settle", "strikes", "fetched") if k in d},
                                         ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return d
