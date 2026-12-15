"""私人當沖頁：trader/global/dashboard.html（檔案不進版控、不上公開網站）。設定了 TRADER_PUSH_KEY 時，同一頁也會上傳到
登入保護的 https://wallstreet-sentinel.pages.dev/me/trader（wsb/daytrade/cloud.py，2026-12-13），手機也能看。

內容：模式（模擬／真單、凱基主機）、四個市場今天的筆數與已實現損益、每日虧損還剩多少、累積成績（筆數、勝率、總損益、平均 R、
最大回落）與累積損益曲線、績效檢討（依市場、策略、時段、方向、出場原因拆開，wsb/daytrade/review.py）、持有中的部位、
委託單狀態、最新的交易計畫與時光機結果、平倉紀錄。
每次執行 python -m wsb.daytrade 的指令（以及盯盤每一輪）都會重新產生；頁面每 60 秒自己重新整理。"""
from __future__ import annotations

import html
from datetime import datetime
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from . import markets as M
from . import orders as O
from . import store as S

CSS = """
.viz-root{color-scheme:light;--surface-1:#fff;--surface-2:#f6f6f4;--line:#e4e4e0;--text-primary:#191919;--text-secondary:#666;
--series-1:#257de0;--good:#008a17;--bad:#d03b3c;--warn:#b26b00}
@media (prefers-color-scheme:dark){.viz-root{color-scheme:dark;--surface-1:#191919;--surface-2:#222;--line:#333;--text-primary:#efefef;
--text-secondary:#9c9c9c;--series-1:#338ced;--good:#0aac23;--bad:#eb6263;--warn:#d28e05}}
body{margin:0}.viz-root{background:var(--surface-1);color:var(--text-primary);font:14px/1.5 system-ui,"Microsoft JhengHei",sans-serif;
padding:20px;max-width:1100px;margin:auto}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}.muted{color:var(--text-secondary);font-size:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}
.card{background:var(--surface-2);border:1px solid var(--line);border-radius:8px;padding:12px}
.card h3{margin:0 0 6px;font-size:15px}.big{font-size:22px;font-weight:600}
.up{color:var(--good)}.dn{color:var(--bad)}.warn{color:var(--warn)}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:5px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th{color:var(--text-secondary);font-weight:500}td:first-child,th:first-child,td.l,th.l{text-align:left}
svg .ln{fill:none;stroke:var(--series-1);stroke-width:2}svg .base{stroke:var(--line);stroke-width:1}
svg .pt{fill:var(--series-1);stroke:var(--surface-2);stroke-width:2}svg .hit{fill:transparent}
svg text{fill:var(--text-secondary);font-size:10px}
.tip{position:fixed;pointer-events:none;background:var(--surface-1);border:1px solid var(--line);border-radius:6px;padding:4px 8px;font-size:12px;display:none}
.badge{display:inline-block;padding:0 6px;border-radius:4px;border:1px solid var(--line);font-size:12px}
"""
JS = """
const tip=document.querySelector('.tip');
document.querySelectorAll('svg .hit').forEach(h=>{h.addEventListener('mousemove',e=>{tip.textContent=h.dataset.t;tip.style.display='block';
tip.style.left=(e.clientX+12)+'px';tip.style.top=(e.clientY+12)+'px'});h.addEventListener('mouseleave',()=>tip.style.display='none')});
"""


def _e(x) -> str:
    return html.escape(str(x if x is not None else ""))


def _money(v: Optional[float], cur: str = "") -> str:
    if v is None:
        return "—"
    cls = "up" if v > 0 else "dn" if v < 0 else ""
    return f'<span class="{cls}">{v:+,.0f}</span>{(" " + cur) if cur else ""}'


def stats(closes: List[Dict], orders: Dict[str, Dict]) -> Dict:
    pnl = [c.get("pnl") or 0 for c in closes]
    rs = []
    for c in closes:
        ml = (orders.get(c["fp"]) or {}).get("max_loss")
        if ml:
            rs.append((c.get("pnl") or 0) / ml)
    eq, peak, dd = 0.0, 0.0, 0.0
    curve = []
    for c in closes:
        eq += c.get("pnl") or 0
        peak = max(peak, eq)
        dd = min(dd, eq - peak)
        curve.append((c["at"][:10], c["sym"], c.get("pnl") or 0, eq))
    return {"n": len(closes), "win": (sum(p > 0 for p in pnl) / len(pnl)) if pnl else None, "total": sum(pnl),
            "avg_r": (sum(rs) / len(rs)) if rs else None, "dd": dd, "curve": curve}


def curve_svg(curve: List[tuple], cur: str, w: int = 300, h: int = 104) -> str:
    if len(curve) < 2:
        return '<p class="muted">平倉兩筆以上才畫曲線。</p>'
    ys = [0.0] + [c[3] for c in curve]
    lo, hi = min(ys), max(ys)
    span = (hi - lo) or 1.0
    pad = 6

    def X(i):
        return pad + i * (w - 2 * pad) / (len(ys) - 1)

    top, bot = 18, 16                                      # room for the end label above and the baseline note below

    def Y(v):
        return top + (hi - v) * (h - top - bot) / span
    pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(ys))
    hits = "".join(f'<circle class="hit" cx="{X(i + 1):.1f}" cy="{Y(c[3]):.1f}" r="9" '
                   f'data-t="{_e(c[0])} {_e(c[1])}：{c[2]:+,.0f}，累積 {c[3]:+,.0f} {_e(cur)}"></circle>' for i, c in enumerate(curve))
    last = f'<circle class="pt" cx="{X(len(ys) - 1):.1f}" cy="{Y(ys[-1]):.1f}" r="4"></circle>'
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="累積損益曲線">'
            f'<line class="base" x1="{pad}" x2="{w - pad}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"></line>'
            f'<polyline class="ln" points="{pts}"></polyline>{last}{hits}'
            f'<text x="{pad}" y="{h - 2}">0 起算</text><text x="{w - pad}" y="10" text-anchor="end">{ys[-1]:+,.0f} {_e(cur)}</text></svg>')


def review_html(rv: Dict) -> str:
    from . import review as RV
    out = ["<h2>績效檢討</h2>"]
    out += [f"<p>・{_e(n)}</p>" for n in rv["notes"]]
    if not rv["n"]:
        return "".join(out)
    out.append('<div class="cards">')
    for key, zh in (("mk", "市場"), ("strategy", "策略"), ("bucket", "進場時段（當地時間）"), ("side", "方向"), ("why", "出場原因"), ("paper", "模擬／真單")):
        rows = "".join(f'<tr><td>{_e(RV.label(key, g["k"]))}</td><td>{g["n"]}</td><td>{_pct(g["win"])}</td>'
                       f'<td>{_r(g["avg_r"])}</td><td>{_r(g["avg_win_r"])}</td><td>{_r(g["avg_loss_r"])}</td></tr>' for g in rv["by"][key])
        out.append(f'<div class="card"><h3>依{zh}</h3><table><tr><th class="l">{zh}</th><th>筆數</th><th>勝率</th><th>平均</th>'
                   f'<th>平均賺</th><th>平均賠</th></tr>{rows}</table></div>')
    out.append('</div><p class="muted">R＝損益 ÷ 下單時算好的最大虧損（含成本）。少於 5 筆的組不下結論。每週六早上 9 點私訊一份本週檢討。</p>')
    return "".join(out)


def _pct(x) -> str:
    return "—" if x is None else f"{x:.0%}"


def _r(x) -> str:
    if x is None:
        return "—"
    return f'<span class="{"up" if x > 0 else "dn" if x < 0 else ""}">{x:+.2f}R</span>'


def render(now: Optional[datetime] = None, web: bool = False) -> str:
    cfg = S.config()
    orders_l = S.read("orders.json", []) or []
    orders = {o["fp"]: o for o in orders_l}
    risk = S.read("risk.json", {}) or {}
    fs = O.fills()
    opens = {f["fp"]: f for f in fs if f["kind"] == "open"}
    closes = [f for f in fs if f["kind"] == "close"]
    now = now or datetime.now(ZoneInfo("Asia/Taipei"))
    paper = cfg.get("paper", True)
    mode = ("模擬模式：不會送任何單" if paper else
            f"真單模式（台股送凱基{'正式' if cfg.get('kgi_env') == 'live' else '測試'}主機；港日美自己下單後記錄）")
    out = [f'<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta http-equiv="refresh" content="60">'
           f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>當沖工具包（私人）</title><style>{CSS}</style></head>'
           f'<body><div class="viz-root"><h1>當沖工具包</h1><p class="muted">{"私人頁面（登入保護，只有你看得到）" if web else "私人頁面，只在這台電腦"}。'
           f'更新於 {now:%Y-%m-%d %H:%M}（台北），'
           f'每 60 秒重新整理。<span class="badge {"" if paper else "warn"}">{_e(mode)}</span></p>']
    # ---- markets
    out.append("<h2>四個市場</h2><div class=\"cards\">")
    for k, m in M.MARKETS.items():
        c = S.mcfg(k, cfg)
        today = datetime.now(ZoneInfo(m.tz)).date().isoformat()
        z = O.realized(k, today)
        st = stats([x for x in closes if x["mk"] == k], orders)
        room = float(c["max_daily_loss"]) + min(z["pnl"], 0)
        win = "—" if st["win"] is None else f'{st["win"]:.0%}'
        avg = "—" if st["avg_r"] is None else f'{st["avg_r"]:+.2f}R'
        out.append(f'<div class="card"><h3>{m.zh}</h3>'
                   f'<div class="big">{_money(z["pnl"], m.currency)}</div><div class="muted">今天（{today}）已實現，含成本</div>'
                   f'<div>今天進場 {z["trades"]}／{c["max_trades_per_day"]} 筆；每日虧損還能承受 {room:,.0f} {m.currency}</div>'
                   f'<div class="muted">累積 {st["n"]} 筆，勝率 {win}，'
                   f'總損益 {_money(st["total"])}，平均 {avg}，'
                   f'最大回落 {st["dd"]:,.0f}</div>{curve_svg(st["curve"], m.currency)}</div>')
    out.append("</div>")
    # ---- performance review
    try:
        from . import review as RV
        out.append(review_html(RV.review(RV.trades(fs, orders))))
    except Exception as e:  # noqa: BLE001
        out.append(f'<p class="muted">績效檢討算不出來：{_e(e)}</p>')
    # ---- open positions
    closed_fp = {x["fp"] for x in closes}
    live = [(orders[fp], f) for fp, f in opens.items() if fp not in closed_fp and fp in orders]
    out.append("<h2>持有中</h2>")
    if live:
        out.append('<table><tr><th class="l">股票</th><th>方向</th><th>股數</th><th>進場</th><th>停損</th><th>停利</th><th>平倉時間</th>'
                   '<th>最多虧</th><th class="l">類型</th></tr>')
        for o, f in live:
            out.append(f'<tr><td>{_e(o["sym"])}</td><td>{"買進" if o["side"] == "buy" else "放空"}</td><td>{f["qty"]:,}</td>'
                       f'<td>{f["price"]:g}</td><td>{o["stop"]:g}</td><td>{o["target"]:g}</td><td>{_e(o["flat_by"])}</td>'
                       f'<td>{o["max_loss"]:,.0f} {_e(o["currency"])}</td><td class="l">{"模擬" if f.get("paper") else "真單"}</td></tr>')
        out.append("</table><p class=\"muted\">盯盤（python -m wsb.daytrade watch）要開著，停損停利才會自動執行。</p>")
    else:
        out.append('<p class="muted">沒有。</p>')
    # ---- orders
    out.append("<h2>委託單</h2>")
    if orders_l:
        out.append('<table><tr><th class="l">編號</th><th class="l">股票</th><th>日期</th><th>股數</th><th>進場</th><th>停損</th><th>停利</th>'
                   '<th>最多虧</th><th>報酬風險比</th><th class="l">狀態</th></tr>')
        for o in reversed(orders_l[-30:]):
            r = risk.get(o["fp"]) or {}
            state = ("已平倉" if o["fp"] in closed_fp else "持有中" if o["fp"] in opens else
                     "READY，等你確認" if r.get("verdict") == "PASS" else
                     "BLOCK：" + "；".join(x["check"] for x in r.get("checks") or [] if not x["ok"]) if r else "還沒跑風控")
            out.append(f'<tr><td class="l">{_e(o["fp"])}</td><td class="l">{_e(o["sym"])}</td><td>{_e(o["date"])}</td><td>{o["qty"]:,}</td>'
                       f'<td>{o["entry"]:g}</td><td>{o["stop"]:g}</td><td>{o["target"]:g}</td>'
                       f'<td>{o["max_loss"]:,.0f}</td><td>{o.get("rr_net")}</td><td class="l">{_e(state)}</td></tr>')
        out.append("</table>")
    else:
        out.append('<p class="muted">沒有。</p>')
    # ---- latest plan + time machine
    pl, tm = S.read("plan.json"), S.read("timemachine.json")
    out.append("<h2>最新的交易計畫與時光機</h2>")
    if pl:
        out.append(f'<p>{_e(pl["sym"])}（{_e(pl["date"])}）：{"買進" if pl["side"] == "buy" else "放空"} {pl["entry"]:g}，停損 {pl["stop"]:g}，'
                   f'停利 {pl["target"]:g}（{pl["target_r"]}R），{_e(pl["flat_by"])} 前平倉。</p>')
        if tm and (tm.get("plan") or {}).get("sym") == pl["sym"] and (tm.get("plan") or {}).get("date") == pl["date"]:
            s, h = tm["sim"], tm["history"]
            out.append(f'<p>重演 {s["replays"]:,} 次：先到停利 {s["target"]:.1%}、先到停損 {s["stop"]:.1%}、都沒碰到 {s["neither"]:.1%}；'
                       f'扣成本後平均 {s["avg_r_net"]:+.2f}R。歷史觸發 {h["fired"]} 次（停利 {h["target"]}、停損 {h["stop"]}、都沒碰到 {h["neither"]}）。</p>')
        else:
            out.append('<p class="muted">這個計畫還沒跑時光機。</p>')
    else:
        out.append('<p class="muted">還沒有。</p>')
    # ---- closed trades (the table view of the curves)
    out.append("<h2>平倉紀錄</h2>")
    if closes:
        out.append('<table><tr><th class="l">時間</th><th class="l">市場</th><th class="l">股票</th><th>股數</th><th>進場</th><th>出場</th>'
                   '<th>損益（含成本）</th><th class="l">類型</th></tr>')
        for c in reversed(closes[-100:]):
            o = opens.get(c["fp"]) or {}
            out.append(f'<tr><td class="l">{_e(c["at"][:16].replace("T", " "))}</td><td class="l">{M.get(c["mk"]).zh}</td>'
                       f'<td class="l">{_e(c["sym"])}</td><td>{c["qty"]:,}</td><td>{o.get("price", 0):g}</td><td>{c["price"]:g}</td>'
                       f'<td>{_money(c.get("pnl"), M.get(c["mk"]).currency)}</td><td class="l">{"模擬" if c.get("paper") else "真單"}'
                       f'{"（成交價待確認）" if c.get("pending_fill") else ""}</td></tr>')
        out.append("</table>")
    else:
        out.append('<p class="muted">還沒有。</p>')
    out.append('<p class="muted">不是投資建議。損益含估算的手續費與稅，以券商對帳單為準。</p><div class="tip"></div>'
               f"</div><script>{JS}</script></body></html>")
    return "".join(out)


def build() -> str:
    p = S.path("dashboard.html")
    tmp = p.with_suffix(".tmp")
    tmp.write_text(render(), encoding="utf-8")
    tmp.replace(p)
    try:                                           # 登入保護的網頁版（有設定 TRADER_PUSH_KEY 才送；沒變動不送）
        from . import cloud as CL
        CL.push()
    except Exception:  # noqa: BLE001
        pass
    return str(p)
