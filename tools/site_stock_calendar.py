"""Generate only trading dates, without publishing the local calendar cache or reading credentials."""
import json
from datetime import date, timedelta
from pathlib import Path

STOCK = Path(__file__).resolve().parents[1] / "experiments" / "kronos" / "stocks"


def sessions(cache, us_days, year):
    dates = {"tw": [], "us": []}
    tw = cache.get("tw", {})
    # Two announced typhoon closures omitted from the annual calendar, as in the index lab.
    closed = {"2026-07-10", "2026-10-23"}
    for y in range(year - 1, year + 2):
        rows = tw.get(str(y), [])
        closed.update(r["date"] for r in rows if not r["open"])
        d = date(y, 1, 1)
        while d.year == y:
            k = d.isoformat()
            if d.weekday() < 5:
                if rows and k not in closed:
                    dates["tw"].append(k)
                if us_days and k not in us_days:
                    dates["us"].append(k)
            d += timedelta(days=1)
    return dates


def publish(dest):
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "worker.mjs", "engine.mjs", "market.mjs", "lookup.mjs", "tracking.mjs", "overlay.mjs", "compare.mjs", "watch.mjs", "screen.mjs",
                 "manifest.json", "LICENSE-Kronos.txt", "encode.onnx", "decode.onnx", "first.onnx", "second.onnx"):
        (dest / name).write_bytes((STOCK / name).read_bytes())
    (dest / "watch.json").write_bytes((STOCK.parent / "stock_watch.json").read_bytes())
    (dest / "sessions.json").write_text(json.dumps(active_calendar(), separators=(",", ":")), encoding="utf8")


def active_calendar():
    from wsb.data import exchange_cal as cal
    fallback = json.loads((STOCK / "sessions.json").read_text(encoding="utf8"))
    year = cal.tpe_today().year
    active = sessions(cal.load(), cal.us_holidays(year - 1, year + 1), year)
    for key in active:
        # Only take a continuous window including the previous 40 sessions and at least 12 future ones.
        days = active[key]
        today = cal.tpe_today().isoformat()
        if len(days) < 52 or days[40] > today or days[-13] <= today or any(
                (date.fromisoformat(b) - date.fromisoformat(a)).days > 30 for a, b in zip(days, days[1:])):
            active[key] = fallback[key]
    # Keep the checked-in HKEX and JPX schedules independent of TW and US holidays.
    return {**fallback, **active}



def form(action, label="台、美、港、日個股代號", button="查個股模擬 K 線"):
    return (f'<form method="get" action="{action}" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:16px 0">'
            f'<label for="ks-symbol"><b>{label}</b></label>'
            '<input name="symbol" id="ks-symbol" required maxlength="16" placeholder="2330、NVDA、0700.HK、7203.T" '
            'style="flex:1;min-width:min(100%,220px);border:1px solid #8ba1b6;border-radius:7px;padding:9px;font-size:16px">'
            '<button type="submit" style="border:none;border-radius:7px;background:#145ca9;color:white;'
            f'font:inherit;font-weight:600;cursor:pointer;padding:9px 15px">{button}</button></form>')
