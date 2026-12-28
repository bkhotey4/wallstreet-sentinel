"""Render only the reviewed public schema. No inference or forecast writes in the web process."""
from pathlib import Path

from tools.sitekit import T
from wsb.data import kronos_shadow as KS

PUBLISHED = KS.PUBLISHED
FILES = {"report.html": "index.html", "scores.csv": "scores.csv", "shadow.json": "shadow.json"}


def available():
    return all((PUBLISHED / name).is_file() for name in FILES) and KS.load(PUBLISHED) is not None


def _official(eng, symbol):
    # The official card already ran. Read its cached display data without invoking the ensemble again.
    memo = getattr(eng, "_fc_memo", None)
    targets = ((memo[1] or {}).get("targets") or []) if memo else []
    lines = []
    for t in targets:
        if t.get("kind") != "3" or t.get("sym") != "^" + symbol or t.get("h") not in (91, 365):
            continue
        e = t["ens"]
        months = 3 if t["h"] == 91 else 12
        parts = "".join(f'<i style="width:{float(e[k]):.3%}"></i>' for k in ("bear", "base", "bull"))
        labels = T(f'{months} 個月　悲觀 {e["bear"]:.0%} · 基本 {e["base"]:.0%} · 樂觀 {e["bull"]:.0%}',
                   f'{months}m　Bear {e["bear"]:.0%} · Base {e["base"]:.0%} · Bull {e["bull"]:.0%}')
        lines.append(f'<div class="ks-off">{labels}<div aria-hidden="true">{parts}</div></div>')
    if not lines:
        return ""
    return '<small>' + T("正式預測 · 期限不同，僅供對照", "House forecast · different horizons") + '</small>' + "".join(lines)


def _candles(symbol, m):
    """A compact, date-anchored preview on the forecast page. All prices are model medians."""
    bars = m["candles"]
    prices = [m["close"]] + [p for b in bars if b for p in b]
    low, high = min(prices), max(prices)

    def y(v):
        return 98 - (v - low) * 82 / max(high - low, 1e-8)

    ref = y(m["close"])
    svg = [f'<svg viewBox="0 0 340 125" role="img" aria-label="{symbol} · 12 simulated candles">'
           f'<path d="M5 {ref:.2f}H335" stroke="currentColor" opacity=".5" stroke-dasharray="4 4"/>']
    for i, b in enumerate(bars, 1):
        x = 16 + 28 * (i - 1)
        if i in (5, 12):
            svg.append(f'<rect x="{x-12}" y="7" width="24" height="97" rx="4" fill="#6295dc" opacity=".16"/>')
        if i in (1, 5, 12):
            svg.append(f'<text x="{x}" y="120" fill="currentColor" font-size="12" text-anchor="middle">D{i}</text>')
        if not b:
            continue
        o, h, l, c = b
        color = "#db5450" if c >= o else "#169983"
        svg.append(f'<g><title>D{i}　O {o:,.2f}　H {h:,.2f}　L {l:,.2f}　C {c:,.2f}</title>'
                   f'<path d="M{x} {y(h):.2f}V{y(l):.2f}" stroke="{color}" stroke-width="1.5"/>'
                   f'<rect x="{x-6}" y="{min(y(o),y(c)):.2f}" width="12" height="{max(1,abs(y(c)-y(o))):.2f}" fill="{color}"/></g>')
    label = T("未來 12 日模擬 K 線 · 放大查看 ↗", "12 simulated candles · Open chart ↗")
    return (f'<a class="ks-chart" href="./kronos/#{symbol}-candles">{label}' + "".join(svg) + '</svg></a>'
            + '<small>' + T("紅漲綠跌 · 虛線為起點收盤", "Red up, green down · dashed line is the starting close") + '</small>')


def banner(eng=None):
    data = KS.load(PUBLISHED)
    if not data or not available():
        return ""
    cards = []
    for symbol, m in data["markets"].items():
        name = T(KS.MARKETS[symbol], "TAIEX" if symbol == "TWII" else "S&P 500")
        title = f'<a href="./kronos/#{symbol}"><b>{name} ↗</b></a>　{m["asof"]} · {m["close"]:,.2f}'
        if KS.pending(symbol, m):
            title += "　⚠ " + T("等待新收盤資料", "Awaiting update")
        rows = []
        for h in KS.HORIZONS:
            p = m["horizons"][str(h)]
            rows.append(f'<div><b>{T(f"{h} 日", f"{h}d")}　{p["med"]:+.2%}</b><br>'
                        f'<small>P10–P90　{p["lo"]:+.2%} ～ {p["hi"]:+.2%}</small></div>')
        cards.append(f'<div class="ks-market">{title}{_candles(symbol, m)}<div class="ks-grid">{"".join(rows)}</div>{_official(eng, symbol)}</div>')
    css = """<style>
#kronos-lab .ks-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,325px),1fr));gap:12px;margin:12px 0}
#kronos-lab .ks-market{border:1px solid var(--grid);border-radius:10px;padding:14px;font-variant-numeric:tabular-nums}
#kronos-lab .ks-chart{display:block;font-size:14px;font-weight:600;margin-top:10px}
#kronos-lab .ks-chart svg{display:block;width:100%;margin:0 auto;max-width:440px;height:auto;color:var(--mu)}
#kronos-lab .ks-market .ks-grid{grid-template-columns:repeat(auto-fit,minmax(min(100%,174px),1fr))}
#kronos-lab small{color:var(--mu)}#kronos-lab .ks-off{margin:8px 0;font-size:13px}
#kronos-lab .ks-off div{display:flex;height:7px;border-radius:6px;overflow:hidden;margin-top:5px}
#kronos-lab .ks-off i{background:#bd744a}#kronos-lab .ks-off i+i{background:#849aae}#kronos-lab .ks-off i+i+i{background:#20897b}
</style>"""
    from tools.site_stock_calendar import form
    return ('<aside class="card wide" id="kronos-lab">' + css
            + '<a href="./kronos/"><b>' + T("Kronos 影子預測 ↗", "Kronos shadow forecasts ↗") + '</b></a>　'
            + T("正式權重 0% · 不觸發警報", "0% weight · no alerts")
            + '　<a href="./kronos/stocks/#compare">' + T("台、美、港、日個股比較圖 ↗", "Compare TW/US/HK/JP stocks ↗") + '</a>'
            + form("./kronos/stocks/", T("四市場個股代號", "TW/US/HK/JP ticker"), T("查個股模擬 K 線", "View stock candles"))
            + '<div class="ks-grid">' + "".join(cards)
            + '</div><small>' + T("上方數字為收盤報酬中位數。模擬區間曾低估波動。點選指數查看模擬日 K、基準比較及逐日成績。",
                                  "Median returns and simulated ranges. Ranges have understated volatility. Open an index for candles and scores.")
            + '</small></aside>')


def publish(out: Path):
    from tools.site_stock_calendar import publish as publish_stocks
    dest = out / "kronos"
    publish_stocks(dest / "stocks")
    if not available():
        return
    dest.mkdir(exist_ok=True, parents=True)
    for name, output in FILES.items():
        data = (PUBLISHED / name).read_bytes()
        if name == "report.html":
            # Upgrade the query form on earlier index reports without regenerating any forecast.
            data = data.replace("台美個股代號".encode(), "台、美、港、日個股代號".encode())
            data = data.replace("2330、6488、NVDA、BRK.B".encode(), "2330、NVDA、0700.HK、7203.T".encode())
        (dest / output).write_bytes(data)
