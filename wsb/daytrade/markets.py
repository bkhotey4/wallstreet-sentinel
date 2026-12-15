"""四個市場的交易規則：時段（含午休）、5 分 K 的格子、假日、跳動單位、漲跌幅限制、每手股數、交易成本。

數字來源（2026-12 查）：
  台股  09:00–13:30（13:25 起收盤集合競價）；跳動單位 0.01／0.05／0.1／0.5／1／5；漲跌幅 ±10%；整股 1 張＝1,000 股，盤中零股可 1 股；
        手續費 0.1425%（可設折扣與最低 20 元）；證交稅賣出 0.3%，現股當沖 0.15%（減半實施到 2027-12-31）。
  港股  09:30–12:00、13:00–16:00（16:00–16:10 收市競價）；港交所價位表；沒有漲跌停（只有市場波動調節機制）；每手股數各股不同；
        印花稅買賣各 0.1%（不足 1 元以 1 元計）、交易費 0.00565%、證監會徵費 0.0027%、會財局徵費 0.00015%、佣金可設。
  日股  09:00–11:30、12:30–15:30（2024-11 起延長，15:25 起收盤競價）；一般跳動單位表（TOPIX100 成分股較細，這裡用一般表，偏保守）；
        依前日收盤的每日值幅限制表；1 單元＝100 股；網路券商多數免手續費（可設）。
  美股  09:30–16:00；1 美元以上跳動 0.01；沒有漲跌停（只有個股熔斷 LULD）；1 股；Alpaca 免佣金，賣出另有 SEC 規費（可設）。
假日用 python-holidays 的交易所行事曆（XTAI／XHKG／XJPX／XNYS）。港股聖誕前夕、除夕、農曆除夕只開半天，這裡只在風控提醒。
成本與規則是估算，實際以券商對帳單為準。"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Market:
    key: str
    zh: str
    tz: str
    sessions: Tuple[Tuple[time, time], ...]   # continuous-trading sessions (closing auction left out)
    close: time                                # official close (auction end)
    currency: str
    lot: int
    hol: str                                   # python-holidays financial calendar
    flat_by: time                              # default: be flat before the closing auction
    first_entry: time                          # no entries before (the opening range needs time to form)
    last_entry: time


MARKETS: Dict[str, Market] = {
    "us": Market("us", "美股", "America/New_York", ((time(9, 30), time(16, 0)),), time(16, 0), "USD", 1, "XNYS",
                 time(15, 55), time(9, 45), time(15, 30)),
    "tw": Market("tw", "台股", "Asia/Taipei", ((time(9, 0), time(13, 25)),), time(13, 30), "TWD", 1000, "XTAI",
                 time(13, 20), time(9, 15), time(13, 0)),
    "hk": Market("hk", "港股", "Asia/Hong_Kong", ((time(9, 30), time(12, 0)), (time(13, 0), time(16, 0))), time(16, 10), "HKD", 0,
                 "XHKG", time(15, 50), time(9, 45), time(15, 30)),
    "jp": Market("jp", "日股", "Asia/Tokyo", ((time(9, 0), time(11, 30)), (time(12, 30), time(15, 25))), time(15, 30), "JPY", 100,
                 "XJPX", time(15, 20), time(9, 15), time(15, 0)),
}
ALIASES = {"台股": "tw", "taiwan": "tw", "港股": "hk", "hongkong": "hk", "日股": "jp", "japan": "jp", "美股": "us", "usa": "us"}


def get(mk: str) -> Market:
    k = ALIASES.get(str(mk).lower(), str(mk).lower())
    if k not in MARKETS:
        raise ValueError(f"不認得的市場：{mk}（可用 us、tw、hk、jp）")
    return MARKETS[k]


def market_of(sym: str) -> str:
    s = sym.upper()
    if s.endswith((".TW", ".TWO")):
        return "tw"
    if s.endswith(".HK"):
        return "hk"
    if s.endswith(".T"):
        return "jp"
    return "us"


def normalize(sym: str, mk: Optional[str] = None) -> str:
    """'2330' + tw → 2330.TW · '700' + hk → 0700.HK · '7203' + jp → 7203.T; anything with a suffix is kept."""
    s = sym.strip().upper()
    if "." in s and not s.endswith("."):
        return s
    k = get(mk).key if mk else "us"
    if k == "tw" and s[:1].isdigit():
        return s + ".TW"
    if k == "hk" and s.isdigit():
        return f"{int(s):04d}.HK"
    if k == "jp" and s[:1].isdigit():
        return s + ".T"
    return s


# ------------------------------------------------------------------ calendar
def is_trading_day(mk: str, d: date) -> bool:
    if d.weekday() >= 5:
        return False
    try:
        import holidays
        return d not in holidays.financial_holidays(get(mk).hol, years=d.year)
    except Exception:  # noqa: BLE001   (no python-holidays: weekends only)
        return True


def hk_half_day(d: date) -> bool:
    """Christmas Eve, New Year's Eve, and the eve of Lunar New Year (the weekday before the first XHKG holiday in Jan/Feb)."""
    if (d.month, d.day) in ((12, 24), (12, 31)):
        return True
    try:
        import holidays
        hol = sorted(x for x in holidays.financial_holidays("XHKG", years=d.year) if x.month in (1, 2) and x != date(d.year, 1, 1))
        if hol:
            eve = hol[0] - timedelta(days=1)
            while eve.weekday() >= 5:
                eve -= timedelta(days=1)
            return d == eve
    except Exception:  # noqa: BLE001
        pass
    return False


def now_local(mk: str, now: Optional[datetime] = None) -> datetime:
    tz = ZoneInfo(get(mk).tz)
    return (now or datetime.now(tz)).astimezone(tz)


def mins(t: time) -> int:
    return t.hour * 60 + t.minute


def hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def slots(mk: str, bar: int = 5) -> List[int]:
    """Start minute (local) of every continuous-session bar, lunch break skipped.  us 78 · tw 53 · hk 66 · jp 65."""
    out: List[int] = []
    for a, b in get(mk).sessions:
        out += list(range(mins(a), mins(b), bar))
    return out


def slot_of(mk: str, minute: int, bar: int = 5) -> Optional[int]:
    s = slots(mk, bar)
    try:
        return s.index(minute)
    except ValueError:
        return None


def in_session(mk: str, minute: int) -> bool:
    return any(mins(a) <= minute < mins(b) for a, b in get(mk).sessions)


# ------------------------------------------------------------------ ticks and limits
HK_SPREAD = [(0.25, 0.001), (0.5, 0.005), (10, 0.01), (20, 0.02), (100, 0.05), (200, 0.1), (500, 0.2), (1000, 0.5), (2000, 1),
             (5000, 2), (math.inf, 5)]
TW_TICK = [(10, 0.01), (50, 0.05), (100, 0.1), (500, 0.5), (1000, 1), (math.inf, 5)]
JP_TICK = [(3000, 1), (5000, 5), (30000, 10), (50000, 50), (300000, 100), (500000, 500), (3000000, 1000), (math.inf, 5000)]
JP_LIMIT = [(100, 30), (200, 50), (500, 80), (700, 100), (1000, 150), (1500, 300), (2000, 400), (3000, 500), (5000, 700),
            (7000, 1000), (10000, 1500), (15000, 3000), (20000, 4000), (30000, 5000), (50000, 7000), (70000, 10000),
            (100000, 15000), (150000, 30000), (200000, 40000), (300000, 50000), (500000, 70000), (700000, 100000),
            (1000000, 150000), (math.inf, 300000)]


def tick(mk: str, price: float) -> float:
    k = get(mk).key
    if k == "us":
        return 0.01 if price >= 1 else 0.0001
    table = {"tw": TW_TICK, "hk": HK_SPREAD, "jp": JP_TICK}[k]
    for top, t in table:
        if price < top or (k in ("hk", "jp") and price <= top):
            return t
    return table[-1][1]


def round_tick(mk: str, price: float, how: str = "near") -> float:
    """Round to the market's tick: 'down', 'up' or 'near'.  Works on the tick at that price level."""
    t = tick(mk, price)
    q = price / t
    n = math.floor(q + 1e-9) if how == "down" else math.ceil(q - 1e-9) if how == "up" else round(q)
    dec = max(0, -int(math.floor(math.log10(t)))) if t < 1 else 0
    return round(n * t, dec + 1)


def limits(mk: str, prev_close: Optional[float]) -> Optional[Tuple[float, float]]:
    """(limit down, limit up) for the day, or None where the market has no daily limit (us, hk)."""
    if not prev_close:
        return None
    k = get(mk).key
    if k == "tw":
        return round_tick(k, prev_close * 0.9, "up"), round_tick(k, prev_close * 1.1, "down")
    if k == "jp":
        w = next(v for top, v in JP_LIMIT if prev_close < top)
        return max(prev_close - w, 1.0), prev_close + w
    return None


# ------------------------------------------------------------------ lots and costs
def lot(mk: str, sym: str, cfg: Optional[Dict] = None, hk_lots: Optional[Dict[str, int]] = None) -> int:
    """Shares per order unit.  tw: 1,000 (or 1 with odd_lot) · jp: 100 · us: 1 · hk: the stock's board lot (HKEX list)."""
    m, c = get(mk), (cfg or {})
    if m.key == "tw":
        return 1 if c.get("odd_lot") else 1000
    if m.key == "hk":
        lots = dict(c.get("lots") or {})
        lots.update(hk_lots or {})
        n = lots.get(sym) or lots.get(sym.replace(".HK", ""))
        if not n:
            raise ValueError(f"{sym} 每手股數不明：請在設定的 markets.hk.lots 填上（港交所證券名單有），或先讓網站更新全市場名單")
        return int(n)
    return m.lot


def fees(mk: str, side: str, price: float, qty: int, cfg: Optional[Dict] = None, daytrade: bool = True) -> float:
    """Fees and taxes for one side, in the market's currency (estimates)."""
    k, c = get(mk).key, (cfg or {})
    amt = price * qty
    if amt <= 0:
        return 0.0
    if k == "tw":
        fee = max(amt * 0.001425 * float(c.get("commission_discount", 1.0)), float(c.get("min_fee", 20)))
        fee = math.floor(fee)
        tax = math.floor(amt * (0.0015 if daytrade else 0.003)) if side == "sell" else 0
        return float(fee + tax)
    if k == "hk":
        stamp = math.ceil(amt * 0.001)
        levies = amt * (0.0000565 + 0.000027 + 0.0000015)
        comm = max(amt * float(c.get("commission_pct", 0.03)) / 100, float(c.get("min_commission", 3)))
        settle = min(max(amt * 0.00002, 2), 100)
        return round(stamp + levies + comm + settle, 2)
    if k == "jp":
        return round(max(amt * float(c.get("commission_pct", 0.0)) / 100, float(c.get("min_commission", 0))), 0)
    comm = float(c.get("commission_per_order", 0.0))
    sec = amt * float(c.get("sec_fee_rate", 0.0000278)) if side == "sell" else 0.0
    return round(comm + sec, 2)


def round_trip(mk: str, entry: float, exit_px: float, qty: int, cfg: Optional[Dict] = None, short: bool = False) -> float:
    buy, sell = (exit_px, entry) if short else (entry, exit_px)
    return fees(mk, "buy", buy, qty, cfg) + fees(mk, "sell", sell, qty, cfg)
