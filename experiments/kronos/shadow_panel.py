"""Aggregate-only shadow views. Keep the scoring data and simulated OHLC separate."""
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np

from lab import BASE, ROOT, HORIZONS
sys.path.insert(0, str(ROOT))
from wsb.data import kronos_shadow as KS  # noqa: E402


def market_summary(record, scores):
    result = {"asof": record["asof"], "made": record["created_utc"], "close": record["close"],
              "candles": simulated_bars(record),
              "next": record["future"][0], "horizons": {}}
    views = record["views"]
    for h in HORIZONS:
        j = h - 1
        row = {k: views["kronos"][k][j] for k in ("lo", "med", "hi", "risk")}
        row.update(due=record["future"][j], hist=views["hist"]["med"][j], vol=views["vol"]["med"][j],
                   n=0, mae=None, flat=None, coverage=None)
        if len(scores):
            group = scores.loc[scores.h == h]
            live = group[group.method == "kronos"]
            if len(live):
                row.update(n=len(live), mae=float(live.mae.mean()), coverage=float(live.coverage.mean()),
                           flat=float(group[group.method == "flat"].mae.mean()))
        result["horizons"][str(h)] = row
    return result


def bars(values, limit):
    """Labelled, zero-centred medians on one scale. Never plot a made-up flat forecast as actual."""
    html = ""
    for label, v in values:
        width = abs(v) / limit * 49
        html += (f'<div class="compare"><span>{label}</span><div><i style="left:{50-width if v < 0 else 50:.3f}%;'
                 f'width:{width:.3f}%;background:{"#c46932" if v < 0 else "#1c739e"}"></i></div><b>{v:+.2%}</b></div>')
    return html


def summary_panel(symbol, market):
    panels = []
    limit = max(1e-9, *(abs(p[k]) for p in market["horizons"].values() for k in ("med", "hist", "vol")))
    for h in HORIZONS:
        p = market["horizons"][str(h)]
        comparison = bars([("Kronos", p["med"]), ("全部歷史", p["hist"]), ("相近波動", p["vol"])], limit)
        panels.append(f'<section><h3>{h} 個交易日 <small>到期 {p["due"]}</small></h3>'
                      f'{comparison}<div class="range">P10–P90　{p["lo"]:+.2%} ～ {p["hi"]:+.2%}</div>'
                      f'<div class="risk">期間曾跌 ≥5% 的路徑占比 <b>{p["risk"]:.1%}</b></div>'
                      f'<div class="track"><i style="width:{p["risk"]:.3%}"></i></div></section>')
    check = KS.next_check(symbol, market)
    return (f'<div class="asof">以 {market["asof"]} 收盤為起點 · {market["close"]:,.2f} 點'
            f'<span data-check="{int(check.timestamp())}" hidden>　⚠ 等待更新，目前顯示上期預測</span></div>'
            '<p class="caption">同期限的期末報酬中位數。中央是 0，左負右正。兩個期限共用刻度。</p>'
            '<div class="grid">' + ''.join(panels) + '</div>')


def simulated_bars(rec):
    bars = rec.get("candles")
    if bars is None:
        path = BASE / "chart" / rec["symbol"] / (rec["asof"] + ".json")
        if not path.exists():
            return None
        bars = json.loads(path.read_text(encoding="utf-8"))["candles"]
    return bars


def candle_chart(rec, table):
    bars = simulated_bars(rec)
    if bars is None:
        return ""
    if len(bars) != 12:
        raise ValueError("Incomplete OHLC forecast")
    points = [rec["close"]]
    for i, bar in enumerate(bars):
        if bar is not None:
            if (len(bar) != 4 or not np.isfinite(bar).all() or min(bar) <= 0 or bar[1] != max(bar) or bar[2] != min(bar)
                    or not np.isclose(bar[3] / rec["close"] - 1, rec["views"]["kronos"]["med"][i], rtol=1e-7)):
                raise ValueError("Candle differs from frozen forecast")
            points.extend(bar)
    low, high = min(points), max(points)
    pad = max((high - low) * .09, rec["close"] * .0005)
    low, high = low - pad, high + pad

    def y(v):
        return 214 - 188 * (v - low) / (high - low)

    parts = ['<svg class="candles" viewBox="0 0 756 260" role="img" aria-label="未來十二個交易日的模擬開高低收中位數">']
    for value in np.linspace(low, high, 5):
        parts.append(f'<path d="M82 {y(value):.1f}H748" stroke="#e0e7ef"/><text x="76" y="{y(value)+4:.1f}" text-anchor="end">{value:,.1f}</text>')
    ref = y(rec["close"])
    parts.append(f'<path d="M82 {ref:.1f}H748" stroke="#657990" stroke-dasharray="5 4"/>')
    rows = []
    for i, (day, b) in enumerate(zip(rec["future"], bars)):
        x = 108 + i * 55
        if i in (4, 11):
            parts.append(f'<rect x="{x-24}" y="19" width="48" height="203" rx="6" fill="#196ac3" opacity=".07"/>'
                         f'<text x="{x}" y="14" text-anchor="middle">第 {i+1} 日</text>')
        parts.append(f'<text x="{x}" y="244" text-anchor="middle">{day[5:]}</text>')
        if b is None:
            rows.append([day] + ["—"] * 4)
            continue
        o, h, l, c = b
        color = "#b8453f" if c >= o else "#007965"
        title = f"{day}　開 {o:,.2f}　高 {h:,.2f}　低 {l:,.2f}　收 {c:,.2f}"
        parts.append(f'<g><title>{title}</title><path stroke="{color}" stroke-width="2" d="M{x} {y(h):.2f}V{y(l):.2f}"/>'
                     f'<rect x="{x-11}" y="{min(y(o), y(c)):.2f}" width="22" height="{max(1, abs(y(o)-y(c))):.2f}" fill="{color}"/></g>')
        rows.append([day] + [f"{v:,.2f}" for v in b])
    return (f'<h3>{KS.MARKETS[rec["symbol"]]} · 模擬日 K <small>第 5、12 日以淡藍標示</small></h3>'
            '<p class="caption">64 條路徑逐日分別取開、高、低、收的中位數。紅色為收高於或等於開，綠色為收低於開，虛線是起點收盤。'
            '圖中並非實際行情，四個中位數也未必來自同一條路徑。缺少有效高低價時留白。</p>'
            '<div class="scroll">' + ''.join(parts) + '</svg></div>'
            '<details><summary>查看模擬開高低收（點）</summary>' + table(["交易日", "開", "高", "低", "收"], rows)
            + '</details>')


STYLE = """
header{align-items:flex-start}.live{scroll-margin-top:12px}nav a.k-link{background:#175b9c;color:white;border-color:#175b9c}h1{margin:0 0 4px}nav a{border:1px solid #dce4ed}
.links{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin:14px 0}
.links .caption{margin:0}.method .note{margin:0 0 12px}.warning summary{color:#84440e}
.warning p{margin:8px 0 0}.metric{display:block;position:relative;z-index:0;padding:2px 0 2px 6px}
.metric:before{content:'';position:absolute;inset:0 auto 0 0;background:#deebf7;width:var(--pct);border-radius:2px;z-index:-1}
@media(max-width:580px){header{gap:10px}nav a{padding:4px 8px;font-size:13px}.warning{padding:10px 12px;font-size:14px}h2{margin-top:18px}}
.compare,.risk{display:grid;grid-template-columns:88px 1fr 76px;align-items:center;gap:6px;margin:8px 0;font-size:14px}
.compare div,.track{position:relative;height:10px;border-radius:3px;background:#ebf0f5}
.compare div:after{content:'';position:absolute;left:50%;height:16px;top:-3px;border-left:1px solid #7d90a3}
.compare i,.track i{display:block;position:absolute;height:100%;border-radius:2px}
.track i{background:#b47029}.compare b{text-align:right}.risk{display:flex;justify-content:space-between}
.range{border-top:1px solid #e3eaf1;margin-top:12px;padding-top:10px;color:#304e68}
.asof{font-weight:600;margin-bottom:3px}.asof span{color:#954d09}.candles{min-width:620px}
.live{margin-top:16px}.live h3:not(:first-child){margin-top:20px}.compare:first-of-type{font-weight:650}
"""
CLOCK = """<script>
function checkShadow(){document.querySelectorAll('[data-check]').forEach(function(t){
 t.hidden=Date.now()<Number(t.dataset.check)*1000;
});}checkShadow();setInterval(checkShadow,60000);
</script>"""


def made_at(markets):
    return max(datetime.fromisoformat(m["made"]) for m in markets.values()).astimezone(
        ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M")
