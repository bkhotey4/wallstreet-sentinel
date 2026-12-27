"""Build a portable, offline scorecard from frozen predictions without loading the model."""
import argparse
import json
from pathlib import Path
from html import escape

import numpy as np
import pandas as pd

from shadow_panel import CLOCK, STYLE, KS, candle_chart, made_at, market_summary, summary_panel
from lab import BASE, CACHE, NAMES, HORIZONS, HOLDOUT, STEPS, read_prices

MODELS = {"kronos": "Kronos-small", "flat": "收盤不變", "hist": "全部歷史", "vol": "相近波動"}


def realized(record, df):
    """Score only matched sessions. A rescheduled session requires explicit review."""
    anchor = pd.Timestamp(record["asof"])
    future = pd.DatetimeIndex(record["future"])
    if len(future) != STEPS or not future.is_monotonic_increasing or not future.is_unique or future[0] <= anchor:
        raise ValueError("Invalid session dates")
    if not np.isclose(df.at[anchor, "close"], record["close"], rtol=1e-7):
        raise ValueError("Anchor close differs from frozen record")
    actual = df.close.loc[df.index > anchor].iloc[:STEPS]
    if not actual.index.equals(future[future <= df.index[-1]]):
        raise ValueError("Trading dates changed or missing")
    return actual.to_numpy() / record["close"] - 1


def score(record, actual, h):
    if len(actual) < h:
        return []
    j = h - 1
    event = int(min(actual[:h]) <= -0.05)
    target = actual[j]
    out = []
    for method in MODELS:
        v = record["views"].get(method)
        med = 0.0 if method == "flat" else v["med"][j]
        row = dict(asof=record["asof"], symbol=record["symbol"], h=h, due=record["future"][j],
                   actual=target, predicted=med, hit5=event, method=method, mae=100*abs(med-target))
        if method != "flat":
            lo, hi, risk = v["lo"][j], v["hi"][j], v["risk"][j]
            if not lo <= med <= hi or not 0 <= risk <= 1:
                raise ValueError("Invalid quantiles or probability")
            row.update(lo=lo, hi=hi, risk=risk, coverage=100*int(lo <= target <= hi),
                       width=100*(hi-lo), interval=100*(hi-lo+10*max(lo-target, target-hi, 0)),
                       brier=(event-risk)**2)
        out.append(row)
    return out


def uncertainty(values):
    """Paired MAE differences. Circular blocks preserve local dependence, not every regime."""
    n = len(values)
    if n < 6:
        return "樣本不足"
    starts = np.random.default_rng(173).integers(n, size=(2000, (n+2)//3))
    idx = ((starts[:, :, None] + np.arange(3)) % n).reshape(2000, -1)[:, :n]
    lo, hi = np.quantile(np.asarray(values)[idx].mean(axis=1), [0.025, 0.975])
    return f"{lo:+.2f} ～ {hi:+.2f}"


def table(heads, rows):
    return ('<div class="scroll"><table><thead><tr>' + ''.join(f'<th>{h}</th>' for h in heads)
            + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td>{v}</td>' for v in row)
                                             + '</tr>' for row in rows) + '</tbody></table></div>')


def comparison(frame, h, daily):
    data = frame.loc[frame.h == h] if len(frame) else frame
    if not len(data):
        return f'<section><h3>第 {h} 個交易日</h3><p>尚無到期紀錄</p></section>'
    groups = data.groupby("method")
    metrics = ["mae", "coverage", "width", "interval", "brier"]
    stats = groups[metrics].mean()
    paired = data.pivot(index="asof", columns="method", values="mae").sort_index()
    event_count = int(groups.hit5.sum()["kronos"])
    n = len(paired)
    rows, bars = [], []
    for key, label in MODELS.items():
        r = stats.loc[key]
        bars.append(f'<div class="bar"><span>{label}</span><div><i class="{key}" style="width:{r.mae / max(stats.mae.max(), 0.001):.2%}"></i></div><b>{r.mae:.2f}</b></div>')
        values = [label, f"{r.mae:.2f}"]
        if key != "flat":
            values += [f"{r.coverage:.1f}%", f"{r.width:.2f}", f"{r.interval:.2f}", f"{r.brier:.4f}"]
        else:
            values += ["—"] * 4
        for i, k in enumerate(metrics, 1):
            if values[i] != "—":
                scale = 100 if k == "coverage" else max(float(stats[k].max()), 1e-9)
                values[i] = f'<span class="metric" style="--pct:{float(r[k])/scale:.2%}">{values[i]}</span>'
        rows.append(values)
    ci = ""
    if not daily:
        delta = paired.kronos - paired.flat
        ci = (f'<p class="caption">Kronos 誤差減去收盤不變的誤差為 {delta.mean():+.2f} 個百分點。'
              f'區塊重抽樣的 95% 範圍為 {uncertainty(delta)}。</p>')
    return (f'<section><h3>第 {h} 個交易日 <small>{n} 筆 · 期間跌 ≥5% 共 {event_count} 筆</small></h3>'
            + '<p class="caption">平均絕對誤差（百分點） · 越短越準。表內各欄獨立比較，覆蓋率以 100% 為滿格。</p>' + "".join(bars)
            + table(["預測方法", "誤差", "覆蓋率", "區間寬", "區間分數", "Brier"], rows) + ci + '</section>')


def panel(title, frame, daily=False):
    return (f'<h3 class="subtitle">{title}</h3><div class="grid">'
            + ''.join(comparison(frame, h, daily) for h in HORIZONS) + '</div>')


def forecast_chart(rec, df):
    history = df.close.loc[:rec["asof"]].iloc[-21:]
    actual = realized(rec, df)
    v = rec["views"]["kronos"]
    price = rec["close"]
    past = history.to_numpy() / price - 1
    n = len(past)-1
    combined = np.r_[past, actual, v["lo"], v["hi"]]
    bottom, top = combined.min(), combined.max()
    gap = max((top-bottom)*0.1, .003)
    bottom -= gap
    top += gap

    def x(i):
        return 64 + 654*i/(n+STEPS)

    def y(value):
        return 20 + 210*(top-value)/(top-bottom)

    def points(values, start):
        return [f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(values, start)]

    def stroke(values, start, colour, dash=""):
        return f'<polyline fill="none" points="{" ".join(points(values, start))}" stroke="{colour}" stroke-width="2.6" stroke-dasharray="{dash}"/>'

    svg = ['<svg viewBox="0 0 734 270" role="img" aria-label="最近 21 筆收盤，預測中位數、分位區間與已公布收盤">']
    for level in np.linspace(bottom, top, 5):
        svg.append(f'<path stroke="#d9e2e8" d="M64 {y(level)}H718"/><text x="57" y="{y(level)+5}" text-anchor="end">{level:+.1%}</text>')
    svg.append(f'<path stroke="#93a5b2" stroke-dasharray="4 4" d="M{x(n)} 18V230"/>')
    band = points([0, *v["lo"]], n) + points(v["hi"], n+1)[::-1]
    svg.append(f'<polygon fill="#cce0ff" points="{" ".join(band)}"/>')
    svg += [stroke(past, 0, "#283f55"), stroke([0, *v["med"]], n, "#165eb2", "6 3")]
    if len(actual):
        svg.append(stroke([0, *actual], n, "#bf520b"))
    for i, date in [(0, str(history.index[0].date())), (n, rec["asof"]), (n+5, rec["future"][4]), (n+12, rec["future"][-1])]:
        svg.append(f'<text x="{x(i)}" y="254" text-anchor="{"end" if i==n+12 else "middle"}">{date[5:]}</text>')
    svg.append('</svg>')
    values = []
    for j, day in enumerate(rec["future"]):
        h = j+1
        values.append([f'{h} · {day}', f'{v["lo"][j]:+.2%}', f'{v["med"][j]:+.2%}', f'{v["hi"][j]:+.2%}',
                       f'{v["risk"][j]:.1%}', f'{actual[j]:+.2%}' if h <= len(actual) else "待收盤"])
    headers = ["交易日", "P10", "中位數", "P90", "曾跌 ≥5%", "實際報酬"]
    return (f'<h3>預測起點 {rec["asof"]} <small>收盤 {price:,.2f} 點 · 64 條路徑</small></h3>'
            + '<p class="legend"><span>━ 實際歷史</span><span>┄ 預測中位數</span><span>▰ P10 至 P90</span><span>━ 到期實際</span></p>'
            + '<div class="scroll">' + ''.join(svg) + '</div>'
            + table(headers, [values[h-1] for h in HORIZONS])
            + '<details><summary>逐日預測和實際收盤報酬</summary>' + table(headers, values) + '</details>')


CSS = """
*{box-sizing:border-box}body{background:#f3f6fa;color:#152e45;margin:0;font:15px/1.65 system-ui,'Microsoft JhengHei',sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1170px;margin:auto;padding:30px 20px 48px}
header{display:flex;align-items:center;justify-content:space-between;gap:20px;flex-wrap:wrap;border-bottom:1px solid #d6dfe9;padding-bottom:12px}
h1,h2,h3,p{margin:0 0 10px}h1{font-size:28px}h2{font-size:23px;margin:30px 0 12px}h3{font-size:17px}header b,summary,a{color:#175b9c}header b{font-size:11px;letter-spacing:.14em}
nav{display:flex;gap:8px;flex-wrap:wrap}nav a{background:white;border-radius:7px;text-decoration:none;padding:6px 12px}
small,.caption,.legend{font-size:13px;color:#536b7d;font-weight:400}small{margin-left:7px;display:inline-block}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:14px}
section,.live,.method,details.group{background:white;border:1px solid #dce4ed;border-radius:14px;padding:18px;min-width:0}
.subtitle{margin:18px 0 8px}.bar{display:grid;grid-template-columns:97px 1fr 40px;gap:8px;align-items:center;margin:6px 0;font-size:13px}
.bar div,.bar i{background:#edf1f5;border-radius:4px;height:11px;display:block}.bar b{text-align:right}
.bar i{background:#8da2b6}.bar .kronos{background:#196ac3}.bar .flat{background:#137e72}
.scroll{overflow:auto}table{border-spacing:0;width:100%;font-size:13px;margin:12px 0;white-space:nowrap;text-align:right}td,th{padding:7px;border-bottom:1px solid #e7eef3}
td:first-child,th:first-child{text-align:left}th{font-weight:500;color:#536b7d;background:#f4f7fa}section tr:first-child td{color:#165eb2;font-weight:700}
details{margin-top:12px}summary{cursor:pointer;font-weight:600;font-size:14px}details.group{padding:12px 18px}
svg{display:block;width:100%;max-width:910px;min-width:520px;margin:auto}text{font:13px system-ui;fill:#435c6d}
.legend{display:flex;gap:14px;flex-wrap:wrap}.legend span:nth-child(2){color:#165eb2}.legend span:nth-child(3){color:#527db2}.legend span:last-child{color:#af4600}
.note,.warning{background:#e2effd;padding:13px 16px;border-left:3px solid #196ac3;margin:17px 0}.warning{background:#fff4df;border-color:#cf6f16}
.method{font-size:14px}.method p:last-child{margin-bottom:0}
@media(max-width:580px){main{padding:18px 10px}h1{font-size:23px}section,.live,.method,details.group{padding:12px}.bar{font-size:12px;grid-template-columns:86px 1fr 34px}small{display:block;margin:0}.legend{gap:6px 12px}}
"""


def market(symbol, warnings, scores, markets):
    df = read_prices(CACHE / (symbol + ".csv"))
    title = f'<h2 id="{symbol}">{NAMES[symbol]} <small>{symbol} · 行情至 {df.index[-1].date()}</small></h2>'
    results, live = {}, []
    for mode in ("backtest", "daily"):
        rows = []
        for path in sorted((BASE / mode / symbol).glob("*.json")):
            rec = json.loads(path.read_text(encoding="utf-8"))
            if rec["symbol"] != symbol or rec["asof"] != path.stem:
                raise ValueError("Mismatched record " + path.name)
            try:
                actual = realized(rec, df)
            except ValueError as exc:
                warnings.append(f"{symbol} {mode} {path.stem} 尚未計分，請核對行情與交易日。{exc}")
                continue
            if mode == "daily":
                live.append(rec)
            for h in HORIZONS:
                rows.extend(dict(mode=mode, **r) for r in score(rec, actual, h))
        scores.extend(rows)
        results[mode] = pd.DataFrame(rows)
    bt = results["backtest"]
    body = title
    if live:
        markets[symbol] = market_summary(live[-1], results["daily"])
        body += summary_panel(symbol, markets[symbol])
        body += f'<div class="live" id="{symbol}-candles">' + candle_chart(live[-1], table) + forecast_chart(live[-1], df) + '</div>'
    if len(bt):
        held = bt["asof"] >= HOLDOUT
        body += panel(f"保留期回測 · {HOLDOUT} 起算", bt[held])
        body += ('<details class="group"><summary>展開較早期間與全期回測</summary>'
                 + panel("較早期間 · 2024 年 7 月至 2025 年底起算", bt[~held])
                 + panel("全期 · 2024 年 7 月起算", bt) + '</details>')
    body += '<h3 class="subtitle">逐日封存 · 只計入當時留下的預測</h3>'
    if live:
        if len(live) > 1:
            body += '<details><summary>查看先前預測與實際走勢</summary>'
            for rec in live[-31:-1][::-1]:
                body += f'<details><summary>{rec["asof"]}</summary>{forecast_chart(rec, df)}</details>'
            body += '<p class="caption">顯示最近 30 筆舊圖，完整歷史保存在本機 JSON 與計分檔。</p></details>'
    else:
        body += '<p>還沒有可供核對的逐日預測。</p>'
    d = results["daily"]
    if len(d):
        body += panel("逐日到期成績 · 預測期間互有重疊", d, daily=True)
    else:
        body += '<p class="caption">逐日預測尚無可計分項目。</p>'
    return body


def build(errors=(), *, export=False):
    warnings = list(errors)
    scores = []
    markets = {}
    body = ""
    for s in NAMES:
        if (CACHE / (s + ".csv")).exists():
            body += market(s, warnings, scores, markets)
        else:
            warnings.append(s + " 缺少行情")
    snapshot = {"schema": 1, "mode": "shadow", "weight": 0, "markets": markets}
    stamp = made_at(markets) if markets else "—"
    page = f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kronos 影子預測｜台美指數</title><style>{CSS}{STYLE}</style>
<body><main><header><div><b>WALLSTREET SENTINEL　/　RESEARCH</b>
<h1>Kronos 影子預測</h1><div class="caption">最近封存於台北時間 {stamp} · 正式權重 0% · 不觸發警報</div></div>
<nav><a class="k-link" href="#TWII-candles">台股模擬日 K</a><a class="k-link" href="#GSPC-candles">美股模擬日 K</a><a href="#method">計分方式</a></nav></header>
"""
    if export:
        if warnings or not scores or not KS.valid(snapshot):
            raise ValueError("Resolve missing forecasts or warnings before publishing")
        from tools.site_stock_calendar import form
        page += form("./stocks/")
        # An exported report can also be opened directly from disk, outside the built site.
        page += ('<script>if(location.protocol==="file:")document.getElementById("ks-symbol").form.action='
                 '"https://wallstreet-sentinel.pages.dev/kronos/stocks/";</script>')
        page += ('<div class="links"><nav><a href="../#forecast">← 回預測中心</a>'
                 '<a href="scores.csv" download>逐筆計分 CSV</a>'
                 '<a href="https://github.com/bkhotey4/wallstreet-sentinel/tree/main/experiments/kronos">實驗程式與版本</a></nav>'
                 '<p class="caption">Discord　/kronos 查指數，/kronos symbol:2330 查個股 · 指數收盤後更新，休市或失敗時保留前一版。</p></div>')
    if scores:
        data = pd.DataFrame(scores)
        held = data[(data["mode"] == "backtest") & (data["asof"] >= HOLDOUT)]
        if len(held):
            means = held.groupby(["symbol", "h", "method"]).mae.mean().unstack()
            covered = held[held.method == "kronos"].groupby(["symbol", "h"]).coverage.mean()
            wins = int((means.kronos < means.flat).sum())
            page += (f'<details class="warning"><summary>模擬區間曾低估波動 · 保留期實際覆蓋 {covered.min():.1f}% 至 {covered.max():.1f}%</summary><p>從 {HOLDOUT} 起，{len(means)} 組市場與期限中，'
                     f'Kronos 有 {wins} 組的平均誤差低於收盤不變。模型中間 80% 的抽樣區間實際涵蓋了 '
                     f'{covered.min():.1f}% 至 {covered.max():.1f}% 的期末結果。樣本有限，請同時參考各組的筆數與誤差範圍。</p></details>')
    page += "".join(f'<p class="warning">{escape(w)}</p>' for w in warnings) + body
    page += """<h2 id="method">怎麼讀這份報告</h2><div class="method">
<p class="note">中間 80% 的模擬區間曾明顯低估波動，請勿把它當作保證範圍。回測中藍色為模型誤差，綠色為收盤不變基準，越小越好。再看區間分數與覆蓋率。歷史回測和事先封存的逐日預測分開計分。</p>
<p><b>資料和時間</b>　Yahoo Finance 兩個指數自 2016 年 12 月起的未調整開高低收。每次用 40 根日 K 抽樣 64 條未來 12 日收盤路徑，所有報酬相對起點收盤。圖上垂直虛線為預測起點。分位帶呈現模型樣本的中間 80%，實際覆蓋率須另外驗證。</p>
<p><b>基準</b>　收盤不變預測報酬為 0，僅參加點預測。另兩組用當時已走完的歷史 12 日路徑，一組全取，另一組挑選之前 20 日日報酬波動最接近的 252 次。每組採用各自的中位數與第 10 和 90 百分位。</p>
<p><b>誤差與區間</b>　誤差是期末報酬的平均絕對誤差。覆蓋率是期末落在區間內的比例。區間分數取區間寬度加上超出上下界的距離乘以 10，再求平均。誤差、寬度與區間分數都用百分點表示。區間分數越小越好。</p>
<p><b>風險事件</b>　從起點到第 5 或 12 個交易日，任一天收盤較起點下跌至少 5% 就算一次。Brier 為預測機率與事件結果（0 或 1）的平均平方差，越低越好。事件很少時無法可靠判斷優劣。</p>
<p><b>限制</b>　回測每 12 個交易日取一個起點，使用事後已知的交易日期。日期臨時異動可能影響結果。保留期依起點劃分，未用來調參。以相鄰 3 個起點為一區塊，循環重抽 2,000 次估計誤差差距。樣本小，且未獨立查證權重的訓練截止日。逐日紀錄使用當時日曆，遇日期不符暫停該筆計分。研究用途，無法保證未來報酬。</p>
<p><a href="https://github.com/shiyu-coder/Kronos">官方程式</a> · <a href="https://huggingface.co/NeoQuasar/Kronos-small">模型</a> · <a href="https://arxiv.org/abs/2508.02739">研究論文</a></p></div></main></body></html>"""
    page = page.replace("</body>", CLOCK + "</body>")
    target = KS.PUBLISHED if export is True else Path(export) if export else BASE
    target.mkdir(parents=True, exist_ok=True)
    if scores:
        tmp = target / "scores.tmp"
        data.to_csv(tmp, index=False, lineterminator="\n")
        tmp.replace(target / "scores.csv")
    if KS.valid(snapshot) and not warnings:
        tmp = target / "shadow.tmp"
        tmp.write_text(json.dumps(snapshot, allow_nan=False, separators=(",", ":")) + "\n", encoding="utf-8")
        tmp.replace(target / "shadow.json")
    tmp = target / "report.tmp"
    tmp.write_bytes(page.encode("utf-8"))
    tmp.replace(target / "report.html")
    print(target / "report.html")
    if len(warnings) > len(errors):
        raise ValueError("Incomplete market history or mismatched sessions. Check report.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", action="store_true", help="Prepare a public snapshot for review, without pushing")
    build(export=parser.parse_args().export)
