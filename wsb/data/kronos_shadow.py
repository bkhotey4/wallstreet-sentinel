"""Read-only contract for Kronos. No model, bot, market feeds or portfolio dependencies."""
import json
import math
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
PUBLISHED = ROOT / "experiments" / "kronos" / "published"
MARKETS = {"TWII": "台灣加權", "GSPC": "標普 500"}
HORIZONS = (5, 12)
URL = "https://wallstreet-sentinel.pages.dev/kronos/"


def valid(data):
    """Reject unrecognised data and partial updates before use or export."""
    if (not isinstance(data, dict) or set(data) != {"schema", "mode", "weight", "markets"}
            or data["schema"] != 1 or data["mode"] != "shadow" or data["weight"] != 0
            or not isinstance(data["markets"], dict) or set(data["markets"]) != set(MARKETS)):
        return False

    def number(x):
        return type(x) in (int, float) and math.isfinite(x)

    try:
        for r in data["markets"].values():
            if set(r) != {"asof", "next", "close", "made", "horizons", "candles"} or not number(r["close"]) or r["close"] <= 0:
                return False
            asof, next_day = (date.fromisoformat(r[k]) for k in ("asof", "next"))
            if not asof < next_day or datetime.fromisoformat(r["made"]).tzinfo is None:
                return False
            bars = r["candles"]
            if not isinstance(bars, list) or len(bars) != 12 or not any(bars):
                return False
            for b in bars:
                if b is not None and (not isinstance(b, list) or len(b) != 4 or not all(number(x) for x in b)
                                      or min(b) <= 0 or b[1] != max(b) or b[2] != min(b)):
                    return False
            if set(r["horizons"]) != {"5", "12"}:
                return False
            prev, risk = next_day, 0
            for h in HORIZONS:
                p = r["horizons"][str(h)]
                if set(p) != {"due", "lo", "med", "hi", "risk", "hist", "vol", "n", "mae", "flat", "coverage"}:
                    return False
                due = date.fromisoformat(p["due"])
                if due <= prev or not all(number(p[k]) for k in ("lo", "med", "hi", "risk", "hist", "vol")):
                    return False
                if not (-1 < p["lo"] <= p["med"] <= p["hi"] and risk <= p["risk"] <= 1):
                    return False
                if bars[h-1] and not math.isclose(bars[h-1][3] / r["close"] - 1, p["med"], abs_tol=1e-8):
                    return False
                if type(p["n"]) is not int or p["n"] < 0:
                    return False
                for k in ("mae", "flat", "coverage"):
                    if p["n"] and not (number(p[k]) and p[k] >= 0 and (k != "coverage" or p[k] <= 100)):
                        return False
                    if not p["n"] and p[k] is not None:
                        return False
                prev, risk = due, p["risk"]
    except (ValueError, TypeError, KeyError, OverflowError):
        return False
    return True


def load(folder=PUBLISHED):
    try:
        raw = (folder / "shadow.json").read_bytes()
        if len(raw) <= 16384:
            data = json.loads(raw)
            if valid(data):
                return data
    except (OSError, ValueError, RecursionError):
        pass
    return None


def next_check(symbol, row):
    # A holiday or weekend does not make yesterday's forecast stale.
    zone, hour = ("Asia/Taipei", 14) if symbol == "TWII" else ("America/New_York", 17)
    return datetime.combine(date.fromisoformat(row["next"]), time(hour), ZoneInfo(zone))


def pending(symbol, row, now=None):
    return (now or datetime.now(timezone.utc)) >= next_check(symbol, row)


def comparison(row):
    """Same-session medians, independent of the 3 and 12 month official ensemble."""
    return f'歷史 {row["hist"]:+.2%} · 相近波動 {row["vol"]:+.2%}'


def format_market(symbol, row, now=None):
    waiting = pending(symbol, row, now)
    lines = [f'收盤 {row["asof"]} · {row["close"]:,.2f} 點' + (" · ⚠ 等待新資料，以下為舊預測" if waiting else "")]
    for h in HORIZONS:
        p = row["horizons"][str(h)]
        lines += [f'**{h} 日** · {p["due"]}　中位數 **{p["med"]:+.2%}**',
                  f'P10–P90　{p["lo"]:+.2%} ～ {p["hi"]:+.2%} ｜ 曾跌 ≥5%　{p["risk"]:.1%}',
                  comparison(p)]
        if p["n"]:
            lines.append(f'已到期 {p["n"]} 筆 · 平均誤差 {p["mae"]:.2f} 百分點 · 覆蓋 {p["coverage"]:.1f}%')
    if not any(p["n"] for p in row["horizons"].values()):
        lines.append("逐日預測尚未到期")
    lines.append(f"[查看 {MARKETS[symbol]} 模擬日 K]({URL}#{symbol}-candles)")
    return "\n".join(lines)
