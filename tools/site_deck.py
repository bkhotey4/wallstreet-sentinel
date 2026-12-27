"""一週重點簡報（deck.html，2026-11-29，使用者：「希望是可以給朋友」「股市跟債市每天都有不一樣，如果一周做一次會失真吧」）。

給朋友看的獨立網頁簡報：手機左右滑、電腦用方向鍵，存成 PDF 時一張一頁。分兩層，所以不會失真：
  - 每次建置都重算（約 20 分鐘一次）：封面的「今天一句話」（最新一班口播）、「現在的數字」（總經儀表）、
    「週報之後又發生了什麼」（週報之後每一班口播的一句話）、下週行事曆（upcoming）、兩張圖（台股每日收盤、外資每月買賣超）。
  - 每週一次（有大事加特別版）：research_feed/deck.json 的故事頁，每頁標明是哪一週寫的。
deck.json 的來源連結可以寫 "card:卡片標題關鍵字"，建置時換成那張卡現在的 id（卡片 id 會隨位置變）；找不到就連首頁。
不放任何持股或個人資料。描述現況，不是預測，也不是投資建議。
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Dict, List, Optional

TPE = timezone(timedelta(hours=8))
SITE = "https://wallstreet-sentinel.pages.dev/"
FEED = Path(__file__).resolve().parents[1] / "research_feed"
NOW_SYMS = ("^TWII", "^GSPC", "^SOX", "^TNX", "TWD=X", "^VIX", "BZ=F", "GC=F")


def e(x) -> str:
    return escape(str(x if x is not None else ""))


def load_deck() -> Dict:
    try:
        return json.loads((FEED / "deck.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def card_ids(page_html: str) -> Dict[str, str]:
    """{card title text: section id} from the built page."""
    out = {}
    for m in re.finditer(r'<section id="([^"]+)"[^>]*>.*?<h2[^>]*>(.*?)</h2>', page_html or "", re.S):
        out[re.sub(r"<[^>]+>", "", m.group(2)).strip()] = m.group(1)
    return out


def resolve(url: str, ids: Dict[str, str]) -> str:
    if not str(url).startswith("card:"):
        return str(url)
    key = str(url)[5:]
    hit = next((i for t, i in ids.items() if key in t), None)
    return SITE + ("#" + hit if hit else "")


def _ts(s) -> Optional[float]:
    m = re.search(r"(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)", str(s or ""))
    if not m:
        return None
    return datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M").replace(tzinfo=TPE).timestamp()


def editions_after(voice: Dict, hist: List[Dict], since: Optional[float], n: int = 8) -> List[Dict]:
    """Voice editions written after the deck (newest first), so the deck says what changed since its story was written."""
    seen, out = set(), []
    for x in [voice] + list(hist or []):
        t = _ts(x.get("updated"))
        if t is None or x.get("updated") in seen or (since is not None and t <= since) or not x.get("one"):
            continue
        seen.add(x.get("updated"))
        out.append({"t": t, "updated": x.get("updated"), "edition": x.get("edition") or "", "one": x.get("one")})
    return sorted(out, key=lambda x: -x["t"])[:n]


# ------------------------------------------------------------------ charts (inline SVG, colors from the page tokens)
def bars_svg(items: List[tuple], unit: str, label_all: bool = True, w: int = 640, h: int = 230) -> str:
    """items: [(label, value)].  Bars from a zero line; positive up (var(--up)), negative down (var(--dn))."""
    if not items:
        return ""
    vals = [v for _, v in items]
    hi, lo = max(0.0, max(vals)), min(0.0, min(vals))
    span = (hi - lo) or 1.0
    top, bot, left = 22, h - 50, 8
    plot_h = bot - top
    zero = top + hi / span * plot_h
    bw = (w - left * 2) / len(items)
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart gc" role="img" aria-label="{e(unit)}">',
           f'<line x1="{left}" x2="{w - left}" y1="{zero:.1f}" y2="{zero:.1f}" class="zl"/>']
    big = {max(range(len(vals)), key=lambda i: vals[i]), min(range(len(vals)), key=lambda i: vals[i]), len(vals) - 1}
    for i, (lab, v) in enumerate(items):
        x = left + i * bw + bw * 0.18
        bh = abs(v) / span * plot_h
        y = zero - bh if v >= 0 else zero
        cls = "bu" if v >= 0 else "bd"
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw * 0.64:.1f}" height="{max(bh, 1):.1f}" rx="3" class="{cls}">'
                   f'<title>{e(lab)}：{v:+,.1f}{e(unit)}</title></rect>')
        if label_all or i in big:
            ty = y - 6 if v >= 0 else y + bh + 14
            out.append(f'<text x="{x + bw * 0.32:.1f}" y="{ty:.1f}" class="vl" text-anchor="middle">{v:+,.1f}</text>')
        out.append(f'<text x="{x + bw * 0.32:.1f}" y="{h - 6}" class="xl" text-anchor="middle">{e(lab)}</text>')
    out.append("</svg>")
    return "".join(out)


def tw_days_chart(rows: List[tuple], n: int = 10) -> str:
    """rows: [(date, turnover, close)] (tw_bubble 'fm').  Daily % change of the last n sessions."""
    rows = sorted(rows)[-(n + 1):]
    items = [(r[0][5:].replace("-", "/"), (r[2] / p[2] - 1) * 100) for p, r in zip(rows, rows[1:]) if p[2]]
    if not items:
        return ""
    last = rows[-1]
    return (bars_svg(items, "%") + f'<p class="cap">加權指數每日漲跌（%，紅＝漲、綠＝跌，台灣習慣），最新收盤 {last[2]:,.0f} 點（{e(last[0])}）。'
            '資料：臺灣證券交易所，每次網站更新重算。</p>')


def foreign_chart(fm: Dict[str, float], n: int = 12) -> str:
    ks = sorted(fm)[-n:]
    if not ks:
        return ""
    items = [(k[2:4] + "/" + k[5:], fm[k]) for k in ks]
    return (bars_svg(items, " 億元", label_all=False) + f'<p class="cap">外資每月買賣超（億元，紅＝買超、綠＝賣超），最新到 {e(ks[-1])}（當月可能還沒結束）。'
            '資料：臺灣證券交易所三大法人月報，每次網站更新補當月。</p>')


def week_bounds(week: str) -> tuple:
    """'2026-11-23～11-29' → ('2026-11-23', '2026-11-29')."""
    m = re.match(r"(\d{4})-(\d\d-\d\d)\D+(\d\d-\d\d)", str(week or ""))
    return (f"{m.group(1)}-{m.group(2)}", f"{m.group(1)}-{m.group(3)}") if m else (None, None)


class Px:
    """Price series from the build's engine: market history first (indices, ETFs, yields), then the stock universe."""
    def __init__(self, eng=None, series=None):
        self.eng, self._fn = eng, series

    def s(self, sym: str):
        import pandas as pd
        if self._fn:
            return self._fn(sym)
        for src in ("market", "stockprices"):
            try:
                x = getattr(self.eng, src).series(sym)
                if x is not None and len(x):
                    return x.dropna()
            except Exception:  # noqa: BLE001
                continue
        return pd.Series(dtype=float)


def week_chg(px: Px, sym: str, start: str, end: str) -> Optional[float]:
    """% change from the last close before `start` to the last close on or before `end`."""
    x = px.s(sym)
    if x is None or not len(x):
        return None
    idx = [str(d)[:10] for d in x.index]
    before = [v for d, v in zip(idx, x.values) if d < start]
    upto = [v for d, v in zip(idx, x.values) if d <= end]
    if not before or not upto or not before[-1]:
        return None
    return (float(upto[-1]) / float(before[-1]) - 1) * 100


def day_chg(px: Px, sym: str, day: str) -> Optional[float]:
    x = px.s(sym)
    if x is None or not len(x):
        return None
    pts = [(str(d)[:10], float(v)) for d, v in zip(x.index, x.values)]
    for i in range(1, len(pts)):
        if pts[i][0] == day and pts[i - 1][1]:
            return (pts[i][1] / pts[i - 1][1] - 1) * 100
    return None


def line_svg(series: List[tuple], w: int = 640, h: int = 230, unit: str = "", base100: bool = False) -> str:
    """series: [(label, [(date, value)], css class)].  Lines with the last value labelled at the right end."""
    series = [(lab, pts, c) for lab, pts, c in series if len(pts) >= 2]
    if not series:
        return ""
    if base100:
        series = [(lab, [(d, v / pts[0][1] * 100) for d, v in pts], c) for lab, pts, c in series]
    vals = [v for _, pts, _ in series for _, v in pts]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    dates = sorted({d for _, pts, _ in series for d, _ in pts})
    left, right, top, bot = 8, w - 92, 14, h - 28
    X = {d: left + i * (right - left) / max(1, len(dates) - 1) for i, d in enumerate(dates)}
    Y = lambda v: top + (hi - v) / (hi - lo) * (bot - top)  # noqa: E731
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img">']
    if base100:
        out.append(f'<line x1="{left}" x2="{right}" y1="{Y(100):.1f}" y2="{Y(100):.1f}" class="zl" stroke-dasharray="3 4"/>')
    labels = []
    for lab, pts, c in series:
        d = " ".join(f"{'M' if i == 0 else 'L'}{X[a]:.1f},{Y(v):.1f}" for i, (a, v) in enumerate(pts))
        out.append(f'<path d="{d}" class="ln {c}"/>')
        a, v = pts[-1]
        txt = f"{v - 100:+.0f}%" if base100 else f"{v:.2f}{unit}"
        out.append(f'<circle cx="{X[a]:.1f}" cy="{Y(v):.1f}" r="4" class="pt {c}"/>')
        labels.append([Y(v) + 4, X[a] + 8, c, f"{lab} {txt}"])
    labels.sort()
    for i in range(1, len(labels)):                     # keep end labels at least 15 px apart
        labels[i][0] = max(labels[i][0], labels[i - 1][0] + 15)
    for y, x, c, t in labels:
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" class="ll {c}">{e(t)}</text>')
    for d, anc in ((dates[0], "start"), (dates[len(dates) // 2], "middle"), (dates[-1], "end")):
        out.append(f'<text x="{X[d]:.1f}" y="{h - 8}" class="xl" text-anchor="{anc}">{e(d[5:].replace("-", "/"))}</text>')
    out.append("</svg>")
    return "".join(out)


def _pts(px: Px, sym: str, start: str, end: str) -> List[tuple]:
    x = px.s(sym)
    if x is None or not len(x):
        return []
    return [(str(d)[:10], float(v)) for d, v in zip(x.index, x.values) if start <= str(d)[:10] <= end and v == v]


def nvda_chart(px: Px, start: str, end: str) -> str:
    from datetime import date
    s0 = (date.fromisoformat(start) - timedelta(days=10)).isoformat()
    svg = line_svg([("輝達", _pts(px, "NVDA", s0, end), "c1"), ("費城半導體", _pts(px, "^SOX", s0, end), "c2")], base100=True)
    return (svg + f'<p class="cap">從 {e(s0[5:].replace("-", "/"))} 起算的漲跌（起點＝0%），每次網站更新重算。資料：Yahoo Finance。</p>') if svg else ""


def week_chart(px: Px, start: str, end: str) -> str:
    from datetime import date
    s0 = (date.fromisoformat(start) - timedelta(days=10)).isoformat()
    svg = line_svg([("輝達", _pts(px, "NVDA", s0, end), "c1"), ("台股", _pts(px, "^TWII", s0, end), "c2"),
                    ("標普 500", _pts(px, "^GSPC", s0, end), "c3")], base100=True)
    return (svg + f'<p class="cap">兩週走勢（{e(s0[5:].replace("-", "/"))} 起算＝0%），每次網站更新重算。資料：Yahoo Finance、臺灣證券交易所。</p>') if svg else ""


def yield_chart(px: Px, end: str) -> str:
    from datetime import date
    s0 = (date.fromisoformat(end) - timedelta(days=95)).isoformat()
    pts = _pts(px, "^TNX", s0, "9999")
    svg = line_svg([("10 年期", pts, "c1")], unit="%")
    return (svg + '<p class="cap">美國 10 年期公債殖利率（%），近 3 個月，到最新一天。資料：Yahoo Finance（^TNX）。</p>') if svg else ""


def margin_chart(mratio: Optional[Dict], floor: int, old: int = 130) -> str:
    """A scale from 100 % to 200 %: the old and new margin-call lines and the market-wide maintenance ratio now."""
    r = (mratio or {}).get("ratio")
    if not isinstance(r, (int, float)):
        return ""
    w, h, left, right = 640, 120, 20, 620
    X = lambda v: left + (min(max(v, 100), 200) - 100) / 100 * (right - left)  # noqa: E731
    d = str((mratio or {}).get("date") or "")
    dd = f"{d[4:6]}/{d[6:8]}" if len(d) == 8 else d
    return (f'<svg viewBox="0 0 {w} {h}" class="chart" role="img"><rect x="{left}" y="48" width="{right - left}" height="14" rx="7" class="track"/>'
            f'<rect x="{left}" y="48" width="{X(floor) - left:.1f}" height="14" rx="7" class="danger"/>'
            f'<line x1="{X(old):.1f}" x2="{X(old):.1f}" y1="36" y2="74" class="old"/><text x="{X(old):.1f}" y="92" class="xl" text-anchor="middle">舊追繳線 {old}%</text>'
            f'<line x1="{X(floor):.1f}" x2="{X(floor):.1f}" y1="30" y2="80" class="new"/><text x="{X(floor):.1f}" y="24" class="vl" text-anchor="end">現行追繳線 {floor}%</text>'
            f'<circle cx="{X(r):.1f}" cy="55" r="9" class="pt c1"/><text x="{X(r):.1f}" y="24" class="ll c1">大盤平均 {r:.0f}%（{e(dd)}）</text>'
            f'<text x="{left}" y="112" class="xl" text-anchor="start">100%</text><text x="{right}" y="112" class="xl" text-anchor="end">200%</text></svg>'
            f'<p class="cap">融資維持率＝融資買的股票市值 ÷ 借的錢。低於追繳線要補錢，補不出來券商會賣股。大盤平均 {r:.0f}% 是所有融資戶加總，'
            '個別戶頭差很多。資料：臺灣證券交易所，每次網站更新重算。</p>')


def nuclear_chart(step: int = 1) -> str:
    """The road from a referendum to electricity; `step` = how many boxes are done."""
    boxes = ["公投通過", "行政院訂計畫", "立法院修法與預算", "安全審查與興建", "開始發電"]
    w, bw, gap = 640, 112, 20
    out = [f'<svg viewBox="0 0 {w} 110" class="chart" role="img">']
    for i, b in enumerate(boxes):
        x = 6 + i * (bw + gap)
        done = i < step
        out.append(f'<rect x="{x}" y="22" width="{bw}" height="46" rx="10" class="{"box done" if done else "box"}"/>'
                   f'<text x="{x + bw / 2}" y="50" class="bx">{e(b)}</text>')
        if i < len(boxes) - 1:
            out.append(f'<text x="{x + bw + gap / 2}" y="50" class="xl" text-anchor="middle">›</text>')
    out.append(f'<text x="{6 + bw / 2}" y="90" class="ll c1" text-anchor="middle">現在在這裡</text><text x="{w - 6}" y="90" class="xl" text-anchor="end">通常要好幾年</text></svg>')
    return "".join(out) + '<p class="cap">示意圖：核電要經過這幾關才會發電；經濟部 11/28 只表示尊重、沒有給時間表。</p>'


def sectors_chart(px: Px, start: str, end: str) -> str:
    from wsb.analytics import sector_shock as SS
    items = []
    for sym, zh, _en, _kw in SS.SECTORS:
        v = week_chg(px, sym, start, end)
        if v is not None:
            items.append((zh, v, ""))
    items.sort(key=lambda t: -t[1])
    if not items:
        return ""
    return hbars(items, "這週漲跌") + (f'<p class="cap">美股各產業 ETF 這週（{e(start[5:].replace("-", "/"))}～{e(end[5:].replace("-", "/"))}）漲跌，'
                                     '紅漲綠跌。資料：Yahoo Finance。</p>')


def timeline_slide(days: List[Dict], px: Px, tw_rows: List[tuple], eds: List[Dict], deck_upd: str) -> str:
    """Each day of the week: what happened (deck.json) and how Taiwan and the S&P 500 closed (data)."""
    if not days:
        return ""
    twc = {}
    rows = sorted(tw_rows)
    for p_, r in zip(rows, rows[1:]):
        if p_[2]:
            twc[r[0]] = (r[2] / p_[2] - 1) * 100
    wd = "一二三四五六日"
    lis = []
    for x in days:
        d = str(x.get("d") or "")
        try:
            w_ = wd[datetime.fromisoformat(d).weekday()]
        except ValueError:
            w_ = ""
        chips = ""
        for lab, v in (("台股", twc.get(d)), ("標普", day_chg(px, "^GSPC", d))):
            if v is not None:
                chips += f'<span class="chip {"up" if v > 0 else "dn"}">{lab} {v:+.1f}%</span>'
        lis.append(f'<li><div class="tl-d"><b>{e(d[5:].replace("-", "/"))}</b> 週{w_}</div><div>{e(x.get("t"))}<div>{chips}</div></div></li>')
    after = ""
    if eds:
        after = ('<p class="small"><b>週報寫完之後（自動更新）</b></p><ul class="eds">'
                 + "".join(f'<li><span class="mu">{e(x["updated"])} {e(x["edition"])}</span><br>{e(x["one"])}</li>' for x in eds[:4]) + "</ul>")
    return _slide("這一週", "這一週的時間軸", "每天發生的一件大事，和當天台股、美股怎麼收；台北時間，美股是美東當天收盤。",
                  f'<ul class="tl">{"".join(lis)}</ul>{after}',
                  "同一週裡股市在輝達的人事、政府措施和利率之間來回拉扯，單看一天會以為方向很清楚，連起來看才知道是震盪。",
                  [{"name": "本站：每日深度研判", "url": "card:每日深度研判"}], live="漲跌每次網站更新重算")


def _first(t: str) -> str:
    t = str(t or "")
    i = t.find("。")
    return t[:i + 1] if i > 0 else t


def paths_svg(paths: List[Dict], w: int = 640) -> str:
    rows = [x for x in paths or [] if isinstance(x.get("prob"), (int, float)) and x.get("name")]
    if not rows:
        return ""
    h = 30 * len(rows) + 6
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img">']
    for i, x in enumerate(rows):
        y = 4 + i * 30
        bw = x["prob"] / 100 * 330
        out.append(f'<text x="250" y="{y + 18}" class="xl" text-anchor="end">{e(x["name"])}</text>'
                   f'<rect x="260" y="{y + 5}" width="{bw:.1f}" height="17" rx="4" class="{("p1", "p2", "p3")[i % 3]}"/>'
                   f'<text x="{272 + bw:.1f}" y="{y + 18}" class="vl" text-anchor="start">{x["prob"]:.0f}%</text>')
    out.append("</svg>")
    return "".join(out)


def _top_line(fus: Dict, ftw: Dict) -> str:
    bits = []
    for lab, f in (("美股", fus), ("台股", ftw)):
        ps = [x for x in f.get("paths") or [] if isinstance(x.get("prob"), (int, float))]
        if ps:
            t = max(ps, key=lambda x: x["prob"])
            bits.append(f"{lab}最可能是「{t['name']}」（{t['prob']:.0f}%）")
    return ("、".join(bits) + "。機率最高的劇本也常常不到一半，代表另外兩種情況加起來一樣可能；重點是知道每種劇本出現前會先看到什麼訊號。") if bits else ""


def outlook_slide(fus: Dict, ftw: Dict, ids: Dict[str, str]) -> str:
    """未來一個月的劇本：直接讀本站會打分數的一個月預判（排程每週更新），不另外手寫。"""
    if not (fus.get("paths") or ftw.get("paths")):
        return ""
    cols = []
    for lab, f in (("美股與美債（到 12 月中）", fus), ("台股（到 12/9 聯準會前）", ftw)):
        ps = f.get("paths") or []
        if not ps:
            continue
        cols.append(f'<h4>{lab}・{e(str(f.get("updated") or "")[:16])} 更新</h4>' + paths_svg(ps)
                    + "<ul>" + "".join(f'<li><b>{e(x.get("name"))}（{x.get("prob")}%）</b>：{e(_first(x.get("what")))}</li>' for x in ps) + "</ul>")
    left = cols[0] if len(cols) == 2 else ""
    body = cols[1] if len(cols) == 2 else "".join(cols)
    hyp = ftw.get("hypothesis") or {}
    if hyp.get("status"):
        body += (f'<p class="ahb"><b>檢驗一個假設：{e(hyp.get("name"))}</b>：{e(_first(hyp.get("status")))}'
                 + (f'<br><span class="small">支持：{e(_first((hyp.get("for") or [""])[0]))}　反對：{e(_first((hyp.get("against") or [""])[0]))}</span>' if hyp.get("for") else "")
                 + (f'<br><span class="small">要看：{e(_first(hyp.get("watch")))}</span>' if hyp.get("watch") else "") + "</p>")
    return _slide("往後看", "未來一個月可能怎麼走：三種劇本", "機率是本站的判斷，每週更新，到期會公開對答案；這是描述可能性，不是叫你做什麼。",
                  body, _top_line(fus, ftw),
                  [{"name": "本站：一個月後的總經", "url": "card:一個月後的總經"}, {"name": "本站：判斷成績單", "url": "card:全站預測成績單"}],
                  ids, live="機率每次網站更新讀最新一版", left=left)


def load_rev() -> Dict:
    """Latest month of 上市公司月營收 from the relay seed: {"ym": "2026-10", "rows": {code: [rev, rev_last_year, yoy %, name]}}."""
    try:
        m = json.loads((FEED / "tw_rev_seed.json").read_text(encoding="utf-8")).get("months") or {}
    except (OSError, ValueError):
        return {}
    if not m:
        return {}
    ym = max(m)
    return {"ym": ym, "rows": m[ym] or {}}


def hbars(rows: List[tuple], head_l: str = "", head_r: str = "") -> str:
    """HTML bar rows (name | two-sided bar | value | right column).  Real text, so it stays readable on a phone
    (2026-11-29: the SVG version shrank to ~6–9 px at phone width)."""
    if not rows:
        return ""
    mx = max(abs(v) for _, v, _ in rows) or 1
    out = ['<div class="hb">']
    if head_l or head_r:
        out.append(f'<div class="hbr hbh"><span></span><span>{e(head_l)}</span><span></span><span>{e(head_r)}</span></div>')
    for zh, v, right in rows:
        w = abs(v) / mx * 50
        side = "pos" if v >= 0 else "neg"
        out.append(f'<div class="hbr"><span class="hbn">{e(zh)}</span><span class="hbt"><i class="{side} {"bu" if v >= 0 else "bd"}" '
                   f'style="width:{w:.1f}%"></i></span><span class="hbv {"up" if v > 0 else "dn" if v < 0 else ""}">{v:+.1f}%</span>'
                   f'<span class="hbx">{e(right)}</span></div>')
    out.append("</div>")
    return "".join(out)


def group_chart(syms: List, px: "Px", start: str, end: str, rev: Dict) -> str:
    """One row per company: this week's share-price change, and the latest monthly revenue growth beside it, so the
    reader sees whether prices and the business moved together (2026-11-29: 「產業簡報」 per industry)."""
    rows = []
    for sym, zh in syms or []:
        v = week_chg(px, sym, start, end)
        code = str(sym).split(".")[0]
        r = (rev.get("rows") or {}).get(code) if str(sym).endswith(".TW") else None
        yoy = r[2] if isinstance(r, list) and len(r) > 2 and isinstance(r[2], (int, float)) else None
        if v is not None:
            rows.append((zh, v, "—" if yoy is None else f"{yoy:+.0f}%"))
    if not rows:
        return ""
    return (hbars(rows, "這週股價", f'{(rev.get("ym") or "")[5:].lstrip("0")} 月營收年增')
            + f'<p class="cap">股價：{e(start[5:].replace("-", "/"))}～{e(end[5:].replace("-", "/"))} 的週漲跌（紅漲綠跌）；'
              f'營收：公開資訊觀測站 {e(rev.get("ym") or "")} 月營收比去年同月。每次網站更新重算。</p>')


def horizons_slide(voice: Dict, ids: Dict[str, str]) -> str:
    """半年到一年：最新一班口播的 outlook.horizons（每天更新），不另外手寫。"""
    o = voice.get("outlook") or {}
    hz = o.get("horizons") or {}
    items = list(hz.items()) if isinstance(hz, dict) else [(x.get("name") or x.get("h") or "", x.get("text") or "") for x in hz if isinstance(x, dict)]
    items = [(k, v) for k, v in items if v]
    if not items:
        return ""
    body = "".join(f'<h4>{e(k)}</h4><p class="small" style="margin:0">{e(v)}</p>' for k, v in items)
    if o.get("change"):
        body += f'<p class="ahb"><b>什麼會讓這個看法改變</b>：{e(o["change"])}</p>'
    return _slide("往後看", "更長一點：一週、一到三個月、半年到一年", e(o.get("one") or "本站總經主持人最新一班的看法，事實和推論分開寫。"),
                  body, "", [{"name": f'本站：每日總經情勢（{voice.get("updated") or ""} {voice.get("edition") or ""}）', "url": "card:每日總經情勢"}],
                  ids, live="跟著最新一班口播更新")


def views_body(views: List[Dict], ids: Dict[str, str]) -> str:
    """Bull / bear cards: who, what, why, with the article read."""
    if not views:
        return ""
    cols = {}
    for v in views:
        cols.setdefault(v.get("side") or "中立", []).append(v)
    out = ['<div class="vw">']
    for side in ("看多", "看空", "中立"):
        if side not in cols:
            continue
        out.append(f'<div class="vc"><div class="vh {"up" if side == "看多" else "dn" if side == "看空" else ""}">{side}</div>')
        for v in cols[side]:
            src = v.get("src") or {}
            out.append(f'<div class="vi"><b>{e(v.get("who"))}</b>：{e(v.get("view"))}<div class="mu small">理由：{e(v.get("why"))}'
                       + (f' <a href="{e(resolve(src.get("url"), ids))}" target="_blank" rel="noopener">{e(src.get("name"))}</a>' if src.get("url") else "")
                       + "</div></div>")
        out.append("</div>")
    out.append("</div>")
    return "".join(out)


def industries_body(inds: List[Dict], px: Px, start: str, end: str, ids: Dict[str, str]) -> str:
    out = ['<div class="ind">']
    for x in inds or []:
        nums = []
        for sym, zh in x.get("syms") or []:
            v = week_chg(px, sym, start, end)
            if v is not None:
                nums.append(f'<span class="chip {"up" if v > 0 else "dn"}">{e(zh)} {v:+.1f}%</span>')
        src = x.get("src") or {}
        out.append(f'<div class="ii"><b>{e(x.get("name"))}</b>：{e(x.get("why"))}'
                   + (f'<div class="mu small">台灣供應鏈：{e(x.get("tw"))}</div>' if x.get("tw") else "")
                   + (f'<div>{"".join(nums)}</div>' if nums else "")
                   + (f'<div class="small"><a href="{e(resolve(src.get("url"), ids))}" target="_blank" rel="noopener">{e(src.get("name"))}</a></div>' if src.get("url") else "")
                   + "</div>")
    out.append("</div>")
    return "".join(out)


# ------------------------------------------------------------------ slides
def _fmt_row(r: Dict) -> tuple:
    if r.get("kind") == "pct":
        last = f'{r["last"]:,.2f}' if r["last"] < 1000 else f'{r["last"]:,.0f}'
        return last, f'{r["d1"]:+.1f}%', f'{r["d5"]:+.1f}%' if r.get("d5") is not None else "—"
    return f'{r["last"]:.2f}%', f'{r["d1"]:+.0f} 個基點', f'{r["d5"]:+.0f} 個基點' if r.get("d5") is not None else "—"


COLOR_SYMS = ("^TWII", "^GSPC", "^SOX")      # red/green only where up means prices rose; yields, FX, VIX, oil stay neutral


def _loud_txt(r: Dict) -> str:
    if r.get("sym") == "TWD=X":
        return f'新台幣{"升值" if r["d1"] < 0 else "貶值"} {abs(r["d1"]):.1f}%'
    return f'{r["zh"]}（{_fmt_row(r)[1]}）'


def now_slide(dash_rows: List[Dict], upd: str) -> str:
    rows = [r for s in NOW_SYMS for r in dash_rows if r.get("sym") == s and isinstance(r.get("last"), (int, float))]
    if not rows:
        return ""
    loud = [r for r in rows if isinstance(r.get("k"), (int, float)) and r["k"] >= 2]
    lead = ("最近一個交易日，" + "、".join(_loud_txt(r) for r in loud) + "，動得比平常一天大 2 倍以上。"
            if loud else "最近一個交易日，這幾個市場都在平常的波動範圍內。")
    tr = "".join(f'<tr><td>{e(r["zh"])}</td><td class="r">{a}</td>'
                 f'<td class="r {("up" if r["d1"] > 0 else "dn" if r["d1"] < 0 else "") if r["sym"] in COLOR_SYMS else ""}">{b}</td>'
                 f'<td class="r">{c}</td><td class="r mu">{e(r.get("date"))}</td></tr>' for r in rows for a, b, c in [_fmt_row(r)])
    return _slide("即時", "現在的數字", lead,
                  f'<div class="tw"><table><thead><tr><th>市場</th><th class="r">現在</th><th class="r">最近一天</th><th class="r">5 天</th><th class="r">日期</th></tr></thead>'
                  f'<tbody>{tr}</tbody></table></div>',
                  "股市看漲跌幅（紅漲綠跌）；殖利率看「基點」（1 個基點＝0.01 個百分點），殖利率上升代表借錢變貴；美元兌新台幣的數字變小代表新台幣升值。",
                  [{"name": "本站：每日總經情勢（總經儀表）", "url": SITE}], live=f"自動更新：{upd}")


def after_slide(eds: List[Dict], deck_upd: str) -> str:
    if eds:
        body = '<ul class="eds">' + "".join(f'<li><span class="mu">{e(x["updated"])} {e(x["edition"])}</span><br>{e(x["one"])}</li>' for x in eds) + "</ul>"
        lead = f"週報寫完（{deck_upd}）之後，又出了 {len(eds)} 班口播，最新的在最上面。"
    else:
        body = ""
        lead = f"週報寫完（{deck_upd}）之後，還沒有新的一班口播；後面的故事就是最新的解讀。"
    return _slide("即時", "週報之後又發生了什麼", lead, body, "口播每天有好幾班，沒有變動時不寫；完整文字稿和語音在網站首頁。",
                  [{"name": "本站：每日總經情勢", "url": SITE}], live="自動更新")


def cal_slide(items: List[Dict], n: int = 10) -> str:
    rows = [x for x in items or [] if x.get("kind") in ("macro", "earnings", "index", "ipo")][:n]
    if not rows:
        return ""
    lab = {"macro": "數據", "earnings": "財報", "index": "指數調整", "ipo": "新股"}
    tr = "".join(f'<tr><td class="nw">{e(str(x.get("tpe"))[5:].replace("-", "/"))}</td><td><span class="pill">{lab[x["kind"]]}</span> {e(x.get("zh"))}'
                 + ('<span class="mu">（日期未確認）</span>' if x.get("unconfirmed") else "") + "</td></tr>" for x in rows)
    return _slide("即時", "接下來 7 天的行事曆", "時間都是台北時間；美國的數據多半在台北晚上 9:30 或 11:00 公布。",
                  f'<div class="tw"><table><tbody>{tr}</tbody></table></div>',
                  "公布的當下市場常大動；本站會在公布後更新口播和卡片。",
                  [{"name": "本站：重大事件倒數", "url": SITE}], live="自動更新")


def _src(src: List[Dict], ids: Dict[str, str]) -> str:
    return "・".join(f'<a href="{e(resolve(s.get("url"), ids))}" target="_blank" rel="noopener">{e(s.get("name"))}</a>' for s in src or [] if s.get("url"))


def two(left: str, right: str) -> str:
    """Left/right layout (2026-11-29 使用者：「一周簡報能否用左右兩邊排版?」): stacks on a phone."""
    return f'<div class="two"><div class="lc">{left}</div><div class="rc">{right}</div></div>'


def _slide(kicker: str, title: str, one: str, body: str, sowhat: str, src: List[Dict], ids: Optional[Dict] = None, live: str = "",
           left: str = "") -> str:
    """With `left`, the slide is wide: header across, then the visual on the left and body + so-what on the right."""
    sw = f'<p class="sw"><b>這代表什麼</b>：{e(sowhat)}</p>' if sowhat else ""
    main = two(left, body + sw) if left else body + sw
    return (f'<section class="slide{" wide" if left else ""}"><div class="in"><div class="kick"><span>{e(kicker)}</span>'
            + (f'<span class="live">{e(live)}</span>' if live else "") + f'</div><h2>{e(title)}</h2>'
            f'<p class="one">{e(one)}</p>{main}'
            + (f'<p class="src">來源：{_src(src, ids or {})}</p>' if src else "") + "</div></section>")


def story_slide(s: Dict, week: str, charts: Dict[str, str], ids: Dict[str, str], px: Optional[Px] = None,
                bounds: tuple = (None, None), rev: Optional[Dict] = None) -> str:
    pts = "".join(f"<li>{e(p)}</li>" for p in s.get("points") or [])
    ch = s.get("chart") or []
    vis = "".join(charts.get(c, "") for c in ([ch] if isinstance(ch, str) else ch))
    if s.get("group") and px and bounds[0]:
        vis = group_chart(s["group"], px, bounds[0], bounds[1], rev or {}) + vis
    body = ""
    if pts:
        body += f'<h4>{e(s.get("points_title") or "發生了什麼")}</h4><ul>{pts}</ul>'
    if s.get("industries") and px and bounds[0]:
        body += industries_body(s["industries"], px, bounds[0], bounds[1], ids)
    if s.get("views"):
        body += f'<h4>{e(s.get("views_title") or "華爾街怎麼說")}</h4>' + views_body(s["views"], ids)
    if s.get("tw"):
        body += f'<p class="twb"><b>對台灣代表什麼</b>：{e(s["tw"])}</p>'
    if s.get("watch"):
        body += f'<p class="ahb"><b>下個月要看的指標</b>：{e(s["watch"])}</p>'
    if s.get("ahead"):
        body += f'<p class="ahb"><b>往後看</b>：{e(s["ahead"])}</p>'
    if s.get("views") and not vis:                  # a text-only slide (多空對照): views on the left, the rest on the right
        vb = f'<h4>{e(s.get("views_title") or "華爾街怎麼說")}</h4>' + views_body(s["views"], ids)
        if body.startswith(vb) or vb in body:
            body = body.replace(vb, "", 1)
            return _slide(f'{s.get("kicker") or "故事"}・{week} 週報', s.get("title"), s.get("one"), body, s.get("sowhat"), s.get("src"), ids,
                          left=vb) if body.strip() else _slide(f'{s.get("kicker") or "故事"}・{week} 週報', s.get("title"), s.get("one"), vb,
                                                               s.get("sowhat"), s.get("src"), ids)
    return _slide(f'{s.get("kicker") or "故事"}・{week} 週報', s.get("title"), s.get("one"), body, s.get("sowhat"), s.get("src"), ids,
                  left=vis)


# ---- 2026-11-29 使用者：「我朋友讀過經濟系」「討論的時候，我不可能拿整份網站跟他聊天」──
# the deck must carry the argument itself: a talk sheet (view, evidence, strongest counter, what flips it, questions),
# and analyst pages built live from macro_map.json (what is priced, cross-asset, positioning), so nothing needs the site.
ST_ZH = {1: ("壓力上升", "s1"), 0: ("持平", "s0"), -1: ("壓力下降", "sm")}
GROUPS = [
    ("rates", "利率與通膨：市場押聯準會怎麼走？", ["growth", "inflation", "rates", "treasury"]),
    ("cross", "跨資產與信用：價格在押景氣轉弱嗎？", ["pricing", "credit", "liquidity", "dollar"]),
    ("pos", "獲利、部位與產業：修正擴散到基本面了嗎？", ["earnings", "positioning", "ai", "energy", "china", "global", "taiwan"]),
]


def _pillars(mm: Dict) -> Dict[str, Dict]:
    return {p.get("key"): p for p in (mm or {}).get("pillars") or [] if p.get("key")}


def _fact(mm: Dict, *words: str) -> str:
    """First live fact (any pillar) containing a keyword, e.g. 期貨市場押 → the Fed path."""
    for w in words:
        for p in (mm or {}).get("pillars") or []:
            for f in p.get("facts") or []:
                if w in f:
                    return f
    return ""


def pillar_card(p: Dict) -> str:
    zh, cls = ST_ZH.get(p.get("state"), ("", "s0"))
    facts = "".join(f"<li>{e(f)}</li>" for f in p.get("facts") or [])
    return (f'<div class="pc"><div class="ph"><b>{e(p.get("zh"))}</b>' + (f'<span class="st {cls}">{zh}</span>' if zh else "")
            + f'</div><ul>{facts}</ul></div>')


def _mm_ts(mm: Dict) -> str:
    try:
        return datetime.fromtimestamp(float(mm.get("ts")), TPE).strftime("%m-%d %H:%M")
    except (TypeError, ValueError):
        return ""


def analyst_slides(mm: Dict, reads: Dict) -> List[str]:
    """Three live pages from macro_map.json: every pillar's numbers + its direction; the weekly-written read beside them."""
    pl = _pillars(mm)
    if not pl:
        return []
    ts = _mm_ts(mm)
    out = []
    for key, title, keys in GROUPS:
        ps = [pl[k] for k in keys if k in pl]
        if not ps:
            continue
        n = {v: sum(1 for p in ps if p.get("state") == v) for v in (1, 0, -1)}
        one = f"這 {len(ps)} 個面向裡，{n[1]} 個壓力上升、{n[0]} 個持平、{n[-1]} 個壓力下降。"
        if key == "rates" and _fact(mm, "期貨市場押"):
            one = _fact(mm, "期貨市場押").replace("期貨市場押", "期貨市場押聯準會") + "。"
        half = (len(ps) + 1) // 2
        left = "".join(pillar_card(p) for p in ps[:half])
        right = "".join(pillar_card(p) for p in ps[half:])
        rd = (reads or {}).get(key) or ""
        body = right + (f'<p class="sw"><b>怎麼讀</b>：{e(rd)}</p>' if rd else "")
        out.append(_slide(f"分析師視角・即時數字（{ts} 重算）", title, one, body, "", [], live="每次網站更新重算", left=left))
    return out


def regime_slide(mm: Dict, read: str) -> str:
    rg = (mm or {}).get("regime") or {}
    if not rg.get("name"):
        return ""
    cf = "".join(f'<div class="vi">{e(c)}</div>' for c in mm.get("conflicts") or [])
    wb = (f'<p class="small"><b class="up">壓力上升</b>：{e("、".join(mm.get("worse") or []) or "—")}<br>'
          f'<b class="dn">壓力下降</b>：{e("、".join(mm.get("better") or []) or "—")}</p>')
    ah = "".join(f'<tr><td class="nw">{e(str(a.get("tpe") or "")[5:16])}</td><td>{e(a.get("zh"))}</td><td class="mu">{e(a.get("pillar"))}</td></tr>'
                 for a in (mm.get("ahead") or [])[:8])
    right = ((f'<p class="sw"><b>怎麼讀</b>：{e(read)}</p>' if read else "") + wb
             + (f'<h4>接下來會檢驗這個判斷的數據（台北時間）</h4><div class="tw"><table>{ah}</table></div>' if ah else ""))
    left = f'<h4>數據之間的矛盾（爭論點）</h4><div class="vc">{cf}</div>' if cf else ""
    return _slide(f"分析師視角・總經階段（{_mm_ts(mm)} 重算）", f"現在是哪個階段：{rg['name']}", rg.get("why") or "", right, "", [],
                  live="每次網站更新重算", left=left)


def talk_text(th: Dict, mm: Dict) -> str:
    """Plain text of the talk sheet for the copy button (paste into LINE)."""
    rg = (mm or {}).get("regime") or {}
    lines = ["【一週簡報・五分鐘聊天小抄】", f"觀點：{th.get('view') or ''}"]
    if rg.get("name"):
        lines.append(f"總經階段：{rg['name']}（{rg.get('why') or ''}）")
    for t, k in (("支持的證據", "for"), ("最強的反方", "against"), ("什麼會讓看法改變", "flip"), ("可以討論的問題", "ask")):
        if th.get(k):
            lines.append(t + "：")
            lines += [f"・{x}" for x in th[k]]
    lines.append(SITE + "deck")
    return "\n".join(lines)


def talk_slide(deck: Dict, mm: Dict) -> str:
    th = deck.get("thesis") or {}
    if not th.get("view"):
        return ""
    def lst(k, cls=""):
        return f'<ul class="{cls}">' + "".join(f"<li>{e(x)}</li>" for x in th.get(k) or []) + "</ul>" if th.get(k) else ""
    left = (f'<h4>支持這個看法的證據</h4>{lst("for")}<h4>最強的反方</h4>{lst("against")}'
            f'<h4>什麼會讓我們改看法</h4>{lst("flip")}')
    live = "".join(f"<li>{e(f)}</li>" for f in (_fact(mm, "期貨市場押"), _fact(mm, "實質利率"), _fact(mm, "高收益債利差"),
                                                   _fact(mm, "上修"), _fact(mm, "資產管理人淨多單")) if f)
    rg = (mm or {}).get("regime") or {}
    right = ((f'<div class="today"><span class="mu">總經階段（即時，{e(_mm_ts(mm))}）</span><p>{e(rg.get("name"))}：{e(rg.get("why"))}</p></div>'
              if rg.get("name") else "")
             + (f'<h4>市場已經定價了什麼（即時）</h4><ul>{live}</ul>' if live else "")
             + (f'<h4>可以拿來和朋友討論的問題</h4>{lst("ask", "ask")}' if th.get("ask") else "")
             + f'<button class="cp" type="button" data-copy="{e(talk_text(th, mm))}">複製成文字（貼到 LINE）</button>')
    return _slide("五分鐘聊天小抄・只看這一頁也能聊", th.get("title") or "這週我們的看法", th["view"], right, "", [], left=left)


# ---- 2026-11-29 使用者：「還有 AI 泡沫跟何時入場，這個為何沒有納入？網頁很豐富，你可以納進去」──
# two live pages read from the site's own models (AI bubble timer, 台股泡沫燈, 台股進場環境, AI 視角看進場).  They describe the
# environment and what followed similar environments before; no personal timing (the models themselves say they cannot time).
def _plain(h: str) -> str:
    t = re.sub(r"<[^>]+>", "", h or "")
    return re.sub(r"\s+", " ", t.replace("一句話看懂：", "")).strip()


def lenses(eng) -> Dict:
    """Plain-text lines from the site's bubble and entry models, computed once per build."""
    out: Dict = {"bubble": {}, "entry": {}}
    try:
        from tools import site_ai as SAI
        b = SAI._bub(eng)
        if b.get("available"):
            out["bubble"]["us"] = _plain(SAI.bubble_line(b))
            emo, head = SAI.elephant_state(b)
            out["bubble"]["el"] = f"{emo} {head}" if head != "沒有資料" else ""
    except Exception:  # noqa: BLE001
        pass
    try:
        from tools import site_twbubble as STBB
        from wsb.data import tw_bubble as B
        v = STBB._v(eng)
        if v.get("inds"):
            out["bubble"]["tw"] = _plain(STBB.lead(v))
            out["bubble"]["tw_replay"] = _plain(STBB.replay_text(B.replay(B.load())))
            bl = _plain(STBB.breadth_line(STBB._breadth(), (v.get("peak") or {}).get("dd")))   # 11-29: revenue breadth (⑤)
            if bl:
                out["bubble"]["breadth"] = bl
            pk = v.get("peak") or {}
            if pk.get("dd") is not None and pk["dd"] <= -20:
                out["bubble"]["early"] = ("指數已從高點跌超過 20%：「泡沫 2027 下半年才破」和「已經在消風」是兩個不同假設；"
                                          "後者的判準是反彈站不回 200 日線、融資餘額持續下降、外資持續賣超，三樣同時成立幾個月。")
    except Exception:  # noqa: BLE001
        pass
    try:
        from tools import site_twregime as STRG
        v = STRG._v(eng)
        cur = v.get("cur") or {}
        if cur.get("each"):
            out["entry"]["tw"] = _plain(STRG.lead(v))
            out["entry"]["tw_items"] = [("🟢" if x["ok"] else "🔴" if x["ok"] is False else "⚪", STRG.NAMES[k], str(x.get("note") or ""))
                                        for k, x in cur["each"].items()]
            out["entry"]["tw_extra"] = [("🟢" if ok else "🔴", n, d) for n, ok, d in cur.get("extra") or []]
            out["entry"]["tw_verdict"] = STRG.verdict(v.get("bt") or {})
            out["entry"]["tw_fx"] = _plain(v.get("fx") or "")
    except Exception:  # noqa: BLE001
        pass
    try:
        from tools import site_entry as SE
        ai, cool, env = SE._ai(eng), SE._cool(eng), SE._env(eng)
        if ai.get("available") or cool.get("available"):
            out["entry"]["us"] = _plain(SE.headline(ai, cool, env))
            lines = []
            vl = SE._val_line(env.get("val"))
            if vl:
                lines.append(vl + "。")
            ph = env.get("phased")
            if ph:
                lines.append(f"一次投入 vs 分 12 個月投入：{ph['since']} 年以來 {ph['lump_win']:.0f}% 的時候一次投入 3 年後比較好（股市多數時候在漲），"
                             "但從 2000、2007 這種高點開始時分批明顯少虧——分批買的是「不後悔」，不是更高的報酬。")
            out["entry"]["us_lines"] = lines
    except Exception:  # noqa: BLE001
        pass
    return out


def bubble_slide(lz: Dict, read: str) -> str:
    b = (lz or {}).get("bubble") or {}
    if not (b.get("us") or b.get("tw")):
        return ""
    left = ((f'<h4>美國 AI 族群（歷史泡沫統計，1926 年起產業資料）</h4><p class="ahb">{e(b["us"])}</p>' if b.get("us") else "")
            + (f'<p class="small">期貨裡的長期大錢：{e(b["el"])}</p>' if b.get("el") else "")
            + '<p class="cap">方法：Greenwood、Shleifer &amp; You（2019）〈Bubbles for Fama〉——產業 2 年漲 ≥100% 算泡沫候選，之後從高點跌 ≥40% 算破裂。'
              '給的是「時間分布」，不是日期。</p>')
    right = ((f'<h4>台股熱度燈（證交所數據）</h4><p class="twb">{e(b["tw"])}</p>' if b.get("tw") else "")
             + (f'<p class="small">{e(b["tw_replay"])}</p>' if b.get("tw_replay") else "")
             + (f'<p class="small"><b>要先面對的事實</b>：{e(b["early"])}</p>' if b.get("early") else "")
             + (f'<p class="small"><b>基本面有沒有跟著轉弱</b>：{e(b["breadth"])}</p>' if b.get("breadth") else "")
             + (f'<p class="sw"><b>怎麼讀</b>：{e(read)}</p>' if read else ""))
    return _slide("AI 泡沫・即時（本站模型）", "AI 泡沫：現在在哪個階段？",
                  "泡沫的破裂時間沒有人能事先定到半年內；能做的是看現在符合歷史上哪一種情況，以及那種情況之後通常怎麼走。",
                  right, "", [], live="每次網站更新重算", left=left)


def entry_slide(lz: Dict, read: str) -> str:
    en = (lz or {}).get("entry") or {}
    if not (en.get("tw") or en.get("us")):
        return ""
    items = "".join(f'<li>{m} {e(n)}' + (f' <span class="mu small">{e(d)}</span>' if d else "") + "</li>" for m, n, d in en.get("tw_items") or [])
    extra = "".join(f'<li>{m} {e(n)} <span class="mu small">{e(d)}</span></li>' for m, n, d in en.get("tw_extra") or [])
    left = ((f'<h4>台股大環境（6 項可回測條件，1990 年代起）</h4><p class="twb">{e(en["tw"])}</p>' if en.get("tw") else "")
            + (f'<ul class="lines">{items}</ul>' if items else "")
            + (f'<h4>另外 5 項現況（歷史不夠長，不進回測）</h4><ul class="lines">{extra}</ul>' if extra else "")
            + (f'<p class="small"><b>這份清單準不準</b>：{e(en["tw_verdict"])}</p>' if en.get("tw_verdict") else ""))
    us = "".join(f"<li>{e(x)}</li>" for x in en.get("us_lines") or [])
    right = ((f'<h4>美股（AI 視角看進場）</h4><p class="ahb">{e(en["us"])}</p>' if en.get("us") else "")
             + (f"<ul>{us}</ul>" if us else "")
             + (f'<p class="small">{e(en["tw_fx"])}</p>' if en.get("tw_fx") else "")
             + (f'<p class="sw"><b>怎麼讀</b>：{e(read)}</p>' if read else ""))
    return _slide("入場環境・即時（本站模型）", "想進場的人在看什麼：大環境、價格、歷史",
                  "這頁描述的是「環境有利還是不利、歷史上類似環境之後怎麼走」，不是個人的時點；本站的時點模型目前都沒有比「平常」更準。",
                  right, "", [], live="每次網站更新重算", left=left)


def _guard(h: str) -> str:
    """Same banned-word rewrite as the site pages (sitekit.guard_safe); the routine-written deck.json and live model text pass here."""
    try:
        from tools.sitekit import guard_safe
        h = guard_safe(h)
    except Exception:  # noqa: BLE001
        pass
    try:                                                # 三大法人初版數字（12-27）
        from tools import flow_guard as FG
        return FG.fix_day(h, FG.final_days())
    except Exception:  # noqa: BLE001
        return h


def page(deck: Dict, voice: Dict, hist: List[Dict], dash_rows: List[Dict], dash_upd: str, upcoming: List[Dict],
         tw_rows: List[tuple], fm: Dict[str, float], page_html: str = "", built: Optional[datetime] = None,
         px: Optional[Px] = None, mratio: Optional[Dict] = None, floor: int = 120,
         fus: Optional[Dict] = None, ftw: Optional[Dict] = None, rev: Optional[Dict] = None,
         mm: Optional[Dict] = None, lz: Optional[Dict] = None) -> str:
    built = built or datetime.now(TPE)
    mm, lz = mm or {}, lz or {}
    ids = card_ids(page_html)
    px = px or Px()
    week, upd = deck.get("week") or "", deck.get("updated") or ""
    start, end = week_bounds(week)
    charts = {"tw_days": tw_days_chart(tw_rows), "foreign_months": foreign_chart(fm), "margin": margin_chart(mratio, floor),
              "nuclear": nuclear_chart(int(deck.get("nuclear_step") or 1))}
    if start:
        charts.update({"week": week_chart(px, start, end), "nvda": nvda_chart(px, start, end), "yield": yield_chart(px, end), "sectors": sectors_chart(px, start, end)})
    today = (f'<div class="today"><span class="mu">今天一句話（{e(voice.get("updated"))} {e(voice.get("edition"))}，自動更新）</span>'
             f'<p>{e(voice.get("one"))}</p></div>' if voice.get("one") else "")
    sumbox = ('<div class="sum">' + "".join(f'<p><b>{e(a)}</b>{e(b)}</p>' for a, b in (deck.get("summary") or [])) + "</div>"
              if deck.get("summary") else "")
    cchart = charts.get(deck.get("cover_chart") or "", "")
    cover = (f'<section class="slide cover{" wide" if cchart else ""}"><div class="in"><div class="kick"><span>WallStreet Sentinel・{e(deck.get("edition") or "週報")}</span>'
             f'<span>{e(week)}</span></div><h1>{e(deck.get("title"))}</h1><p class="one">{e(deck.get("one"))}</p>'
             + (two(sumbox + today, cchart) if cchart else sumbox + today)
             + '<p class="mu small">給朋友的一週重點。' + ('第 2 頁是五分鐘聊天小抄（觀點、證據、反方、討論題），只看那一頁也能聊；後面是即時的分析師數據頁和產業簡報。' if (deck.get("thesis") or {}).get("view") else '每一頁回答一個問題——發生了什麼、華爾街怎麼說、對台灣代表什麼。')
             + '圖和數字每次網站更新都會重算；解讀是當週寫的。手機左右滑，電腦按 ← →。</p></div></section>')
    eds = editions_after(voice, hist, _ts(upd))
    tl = timeline_slide(deck.get("days") or [], px, tw_rows, eds, upd)
    reads = deck.get("reads") or {}
    slides = [cover, talk_slide(deck, mm), tl or after_slide(eds, upd)] + analyst_slides(mm, reads) + [regime_slide(mm, reads.get("regime") or ""), bubble_slide(lz, reads.get("bubble") or ""),
                                                                                         entry_slide(lz, reads.get("entry") or "")]
    rev = rev if rev is not None else load_rev()
    slides += [story_slide(s, week, charts, ids, px, (start, end), rev) for s in deck.get("slides") or []]
    slides.append(outlook_slide(fus or {}, ftw or {}, ids))
    slides.append(horizons_slide(voice, ids))
    slides.append(now_slide(dash_rows, dash_upd))
    slides.append(cal_slide(upcoming))
    slides.append('<section class="slide"><div class="in"><div class="kick"><span>最後</span></div><h2>關於這份簡報</h2>'
                  f'<p class="one">這份簡報本身就是完整的論點；想查單一數字的來源與歷史，再到網站：<a href="{SITE}">{SITE}</a></p>'
                  '<ul><li>描述現況和歷史統計，不是預測，也不是投資建議。</li><li>本站的判斷錯了也會留著，見「判斷成績單」。'
                  + (f'這週：{e(deck.get("misses"))}' if deck.get("misses") else "") + '</li>'
                  f'<li>這份週報寫於 {e(upd)}；即時的頁面最後重算於 {built:%Y-%m-%d %H:%M} 台北。</li></ul></div></section>')
    slides = [s for s in slides if s]
    dots = "".join(f'<i data-i="{i}"></i>' for i in range(len(slides)))
    return (f'<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<title>一週重點簡報｜WallStreet Sentinel</title><meta name="description" content="{e(deck.get("one"))}">'
            f'<meta property="og:title" content="一週重點：{e(deck.get("title"))}"><meta property="og:description" content="{e(deck.get("one"))}">'
            f'<meta property="og:image" content="{SITE}deck-og.png?w={e(start or "")}"><meta property="og:image:width" content="1200">'
            f'<meta property="og:image:height" content="630"><meta name="twitter:card" content="summary_large_image">'
            f'<style>{CSS}</style></head><body><header class="hd"><a href="{SITE}" class="brand">WallStreet Sentinel</a>'
            f'<span class="ctr"><b id="n">1</b> / {len(slides)}</span><button id="pv" aria-label="上一張">‹</button><button id="nx" aria-label="下一張">›</button></header>'
            f'<main id="deck">{_guard("".join(slides))}</main><nav class="dots">{dots}</nav><script>{JS}</script></body></html>')


CSS = """
:root{color-scheme:dark;--bg:#0a0b0d;--card:#141518;--bd:rgba(255,255,255,.1);--tx:#f2f2f0;--tx2:#c3c2b7;--mu:#8f8d86;--up:#e5484d;--dn:#2fbf71;--c1:#3987e5;--c2:#e08a2c;--c3:#a78bfa;--ac:#3987e5;--wash:rgba(57,135,229,.13);--zl:#4a4945}
@media (prefers-color-scheme:light){:root:not([data-theme="dark"]){color-scheme:light;--bg:#f4f4f1;--card:#fcfcfb;--bd:rgba(11,11,11,.1);--tx:#0b0b0b;--tx2:#52514e;--mu:#6f6d67;--up:#c9302c;--dn:#127a3e;--c1:#2a78d6;--c2:#b8651a;--c3:#7c5cd6;--ac:#2a78d6;--wash:rgba(42,120,214,.1);--zl:#c3c2b7}}
:root[data-theme="light"]{color-scheme:light;--bg:#f4f4f1;--card:#fcfcfb;--bd:rgba(11,11,11,.1);--tx:#0b0b0b;--tx2:#52514e;--mu:#6f6d67;--up:#c9302c;--dn:#127a3e;--c1:#2a78d6;--c2:#b8651a;--c3:#7c5cd6;--ac:#2a78d6;--wash:rgba(42,120,214,.1);--zl:#c3c2b7}
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--tx);font:16px/1.6 system-ui,-apple-system,"Segoe UI","Noto Sans TC","Microsoft JhengHei",sans-serif;overflow:hidden}
a{color:var(--ac)}.mu{color:var(--mu)}.small{font-size:13px}.up{color:var(--up)}.dn{color:var(--dn)}.r{text-align:right}.nw{white-space:nowrap}
.hd{position:fixed;top:0;left:0;right:0;z-index:5;display:flex;align-items:center;gap:10px;padding:10px max(16px,env(safe-area-inset-right)) 10px max(16px,env(safe-area-inset-left));padding-top:calc(10px + env(safe-area-inset-top));background:var(--bg);border-bottom:1px solid var(--bd)}
.brand{font-weight:800;letter-spacing:.06em;font-size:13px;color:var(--tx);text-decoration:none;margin-right:auto}
.hd button{background:var(--card);color:var(--tx);border:1px solid var(--bd);border-radius:8px;width:38px;height:34px;font-size:20px;cursor:pointer}
.ctr{font-size:13px;color:var(--mu)}
#deck{display:flex;height:100%;overflow-x:auto;overflow-y:hidden;scroll-snap-type:x mandatory;scrollbar-width:none}#deck::-webkit-scrollbar{display:none}
.slide{flex:0 0 100%;height:100%;scroll-snap-align:start;overflow-y:auto;padding:calc(70px + env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) 56px max(16px,env(safe-area-inset-left))}
.in{max-width:820px;margin:0 auto;display:flex;flex-direction:column;gap:14px}.slide.wide .in{max-width:1200px}
.two{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,1fr);gap:28px;align-items:start}
.lc,.rc{display:flex;flex-direction:column;gap:12px;min-width:0}.two .lc{position:sticky;top:0}
@media (max-width:880px){.two{grid-template-columns:minmax(0,1fr);gap:14px}.two .lc{position:static}}
@media (max-width:600px){.chart.gc .xl,.chart.gc .vl{font-size:17px}.hb{font-size:13px}.hbr{grid-template-columns:minmax(56px,5.5em) minmax(0,1fr) 4em 4.2em;gap:6px}}
.two .vw{grid-template-columns:minmax(0,1fr)}.two .ind{grid-template-columns:minmax(0,1fr)}
.kick{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;font-size:12px;letter-spacing:.08em;color:var(--ac);font-weight:700}
.live{color:var(--up);font-weight:600;letter-spacing:0}
h1{font-size:clamp(26px,5vw,40px);line-height:1.25;margin:4px 0;text-wrap:balance}h2{font-size:clamp(22px,4vw,30px);line-height:1.3;margin:0;text-wrap:balance}
.one{font-size:clamp(17px,2.4vw,20px);font-weight:600;margin:0;color:var(--tx)}
ul{margin:0;padding-left:1.2em;display:flex;flex-direction:column;gap:6px;color:var(--tx2)}
.sw{margin:0;padding:12px 14px;border-radius:10px;background:var(--wash);color:var(--tx)}
.src{margin:0;font-size:13px;color:var(--mu)}
.today{border:1px solid var(--bd);border-radius:12px;padding:12px 14px;background:var(--card)}.today p{margin:4px 0 0;font-size:18px;font-weight:600}
.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:15px}td,th{padding:7px 8px;border-bottom:1px solid var(--bd);text-align:left}th{font-size:12px;color:var(--mu);font-weight:600}
.pill{display:inline-block;font-size:12px;padding:1px 8px;border-radius:99px;background:var(--wash);color:var(--ac);margin-right:4px}
.eds{list-style:none;padding:0}.eds li{border-left:3px solid var(--ac);padding:4px 0 4px 10px;color:var(--tx)}
.chart{width:100%;height:auto;max-width:100%}.chart .zl{stroke:var(--zl);stroke-width:1}.chart .bu{fill:var(--up)}.chart .bd{fill:var(--dn)}
.chart .vl,.chart .xl{fill:var(--tx2);font-size:12px}
.hb{display:flex;flex-direction:column;gap:5px;font-size:14px}.hbr{display:grid;grid-template-columns:minmax(64px,7.5em) minmax(0,1fr) 4.4em 4.6em;align-items:center;gap:8px}
.hbh{font-size:12px;color:var(--mu)}.hbh span:nth-child(2){text-align:center}.hbh span:nth-child(4){text-align:right}
.hbn{text-align:right;color:var(--tx2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.hbv{font-weight:700;text-align:right}.hbx{text-align:right;color:var(--tx2)}
.hbt{position:relative;height:16px;background:linear-gradient(var(--bd),var(--bd)) center/1px 100% no-repeat}
.hbt i{position:absolute;top:2px;height:12px;border-radius:3px}.hbt i.pos{left:50%}.hbt i.neg{right:50%}.hbt i.bu{background:var(--up)}.hbt i.bd{background:var(--dn)}.chart .xl{fill:var(--mu)}.cap{margin:0;font-size:13px;color:var(--mu)}
.dots{position:fixed;bottom:calc(14px + env(safe-area-inset-bottom));left:0;right:0;display:flex;justify-content:center;gap:6px;pointer-events:none}
.dots i{width:7px;height:7px;border-radius:50%;background:var(--bd)}.dots i.on{background:var(--ac)}
.chart .ln{fill:none;stroke-width:2.2}.chart .ln.c1{stroke:var(--c1)}.chart .ln.c2{stroke:var(--c2)}.chart .ln.c3{stroke:var(--c3)}.chart .pt.c3{fill:var(--c3)}.chart .ll.c3{fill:var(--c3)}.chart .pt.c1{fill:var(--c1)}.chart .pt.c2{fill:var(--c2)}
.chart .ll{font-size:12px;font-weight:700}.chart .ll.c1{fill:var(--c1)}.chart .ll.c2{fill:var(--c2)}.chart .track{fill:var(--bd)}.chart .old{stroke:var(--mu);stroke-width:2;stroke-dasharray:3 3}
.chart .danger{fill:var(--c2);opacity:.75}.chart .new{stroke:var(--tx);stroke-width:2.5}.chart .box{fill:var(--card);stroke:var(--bd);stroke-width:1.5}.chart .box.done{fill:var(--wash);stroke:var(--c1)}.chart .bx{fill:var(--tx);font-size:13px;text-anchor:middle;font-weight:600}
.tl{list-style:none;padding:0;gap:0}.tl li{display:grid;grid-template-columns:88px 1fr;gap:10px;padding:8px 0;border-bottom:1px solid var(--bd);color:var(--tx)}.tl-d{color:var(--mu);font-size:13px}.tl-d b{color:var(--tx);font-size:15px}
h4{margin:4px 0 -4px;font-size:13px;letter-spacing:.06em;color:var(--mu)}
.ahb{margin:0;padding:12px 14px;border-radius:10px;border-left:4px solid var(--c1);background:var(--card);color:var(--tx)}
.chart .p1{fill:var(--c1)}.chart .p2{fill:var(--c2)}.chart .p3{fill:var(--c3)}
.sum{display:flex;flex-direction:column;gap:6px;border:1px solid var(--bd);border-radius:12px;padding:12px 14px;background:var(--card)}
.sum p{margin:0}.sum b{color:var(--c1);margin-right:8px}
.twb{margin:0;padding:12px 14px;border-radius:10px;border-left:4px solid var(--c2);background:var(--card);color:var(--tx)}
.chip{display:inline-block;font-size:12px;padding:1px 8px;border-radius:99px;border:1px solid var(--bd);margin:4px 6px 0 0;font-weight:600}
.vw{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}.vc{display:flex;flex-direction:column;gap:8px}.vh{font-weight:800;font-size:14px}
.vi{border:1px solid var(--bd);border-radius:10px;padding:10px 12px;background:var(--card);font-size:15px}
.pc{border:1px solid var(--bd);border-radius:10px;padding:10px 12px;background:var(--card);font-size:14.5px}.pc ul{gap:4px;margin-top:6px}
.ph{display:flex;justify-content:space-between;gap:8px;align-items:center}.st{font-size:12px;padding:1px 8px;border-radius:99px;border:1px solid var(--bd);white-space:nowrap}
.st.s1{color:var(--c2);border-color:var(--c2)}.st.sm{color:var(--c1);border-color:var(--c1)}.st.s0{color:var(--mu)}
ul.lines{list-style:none;padding-left:0}
ul.ask li{color:var(--tx);font-weight:600}.cp{align-self:flex-start;background:var(--wash);color:var(--ac);border:1px solid var(--ac);border-radius:8px;padding:8px 14px;font-size:14px;cursor:pointer}
.ind{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px}.ii{border:1px solid var(--bd);border-radius:10px;padding:10px 12px;background:var(--card);font-size:15px;min-width:0}
@media print{body{overflow:visible;height:auto}.hd,.dots{display:none}#deck{display:block;height:auto;overflow:visible}
.slide{height:auto;min-height:0;page-break-after:always;break-after:page;padding:24px}}
"""

JS = r"""
(function(){var d=document.getElementById('deck'),n=document.getElementById('n'),ss=d.querySelectorAll('.slide'),dots=document.querySelectorAll('.dots i');
var at=0,prog=0;
function cur(){var w=d.clientWidth;return w>0?Math.round(d.scrollLeft/w):0;}
function show(i){n.textContent=i+1;dots.forEach(function(x,k){x.className=k===i?'on':'';});}
function go(i){at=Math.max(0,Math.min(ss.length-1,i));show(at);prog=Date.now();d.scrollTo({left:at*d.clientWidth,behavior:'smooth'});}
d.addEventListener('scroll',function(){window.requestAnimationFrame(function(){if(Date.now()-prog<700)return;at=cur();show(at);});});
d.addEventListener('scrollend',function(){if(Date.now()-prog<700&&cur()!==at)return;at=cur();show(at);});show(0);
document.getElementById('pv').onclick=function(){go(at-1);};document.getElementById('nx').onclick=function(){go(at+1);};
document.addEventListener('keydown',function(ev){if(ev.key==='ArrowRight'||ev.key==='PageDown'){go(at+1);ev.preventDefault();}
 if(ev.key==='ArrowLeft'||ev.key==='PageUp'){go(at-1);ev.preventDefault();}});
window.addEventListener('resize',function(){d.scrollLeft=at*d.clientWidth;});
document.querySelectorAll('.cp').forEach(function(b){b.onclick=function(){var t=b.getAttribute('data-copy'),l=b.textContent;
 function ok(){b.textContent='已複製';setTimeout(function(){b.textContent=l;},1500);}
 function fb(){var a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();try{document.execCommand('copy');ok();}catch(x){}a.remove();}
 if(navigator.clipboard){navigator.clipboard.writeText(t).then(ok,fb);}else{fb();}};});
if(location.hash&&/^#s\d+$/.test(location.hash)){setTimeout(function(){go(+location.hash.slice(2)-1);},50);}
})();
"""


def og_png(px: "Px", week: str, path) -> bool:
    """1200×630 share-preview image (LINE / Facebook): brand, week, and the two-week lines of NVDA, TAIEX and S&P 500.
    Latin text only — the CI runner may have no CJK font and Chinese would render as boxes."""
    from datetime import date
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:  # noqa: BLE001
        return False
    start, end = week_bounds(week)
    if not start:
        return False
    s0 = (date.fromisoformat(start) - timedelta(days=10)).isoformat()
    lines = [("NVDA", _pts(px, "NVDA", s0, end), (57, 135, 229)), ("TAIEX", _pts(px, "^TWII", s0, end), (224, 138, 44)),
             ("S&P 500", _pts(px, "^GSPC", s0, end), (167, 139, 250))]
    lines = [(n, [(d, v / p_[0][1] * 100) for d, v in p_], c) for n, p_, c in lines if len(p_) >= 2]
    W, H = 1200, 630
    im = Image.new("RGB", (W, H), (10, 11, 13))
    dr = ImageDraw.Draw(im)

    def font(sz):
        try:
            return ImageFont.load_default(size=sz)
        except TypeError:                                   # Pillow < 10.1
            return ImageFont.load_default()
    dr.text((60, 48), "WALLSTREET SENTINEL", fill=(57, 135, 229), font=font(34))
    dr.text((60, 100), f"Weekly brief  {start[5:].replace('-', '/')} - {end[5:].replace('-', '/')}", fill=(242, 242, 240), font=font(56))
    if lines:
        vals = [v for _, p_, _ in lines for _, v in p_]
        lo, hi = min(vals), max(vals)
        pad = (hi - lo) * 0.1 or 1
        lo, hi = lo - pad, hi + pad
        dates = sorted({d for _, p_, _ in lines for d, _ in p_})
        L, R, T, B = 60, 900, 210, 580
        X = {d: L + i * (R - L) / max(1, len(dates) - 1) for i, d in enumerate(dates)}
        Y = lambda v: T + (hi - v) / (hi - lo) * (B - T)  # noqa: E731
        dr.line([(L, Y(100)), (R, Y(100))], fill=(60, 60, 58), width=2)
        ys = []
        for n, p_, c in lines:
            dr.line([(X[d], Y(v)) for d, v in p_], fill=c, width=6)
            ys.append([Y(p_[-1][1]), n, p_[-1][1], c])
        ys.sort()
        for i in range(1, len(ys)):
            ys[i][0] = max(ys[i][0], ys[i - 1][0] + 44)
        for y, n, v, c in ys:
            dr.text((925, y - 18), f"{n} {v - 100:+.0f}%", fill=c, font=font(34))
    try:
        im.save(path, "PNG", optimize=True)
        return True
    except OSError:
        return False


def _macro_map(eng) -> Dict:
    try:
        from tools import site_macro_map as SMM
        if not SMM.LAST:
            from wsb.analytics import macro_map as MM
            SMM.LAST.update(MM.build(eng.fred, eng.market, extras=SMM.extras(eng)))
        return SMM.LAST
    except Exception:  # noqa: BLE001
        return {}


def build(eng, page_html: str = "") -> str:
    """deck.html for the build: live numbers from the engine and the site's own JSON, stories from deck.json."""
    deck = load_deck()
    if not deck.get("slides"):
        return ""
    from tools import site_forecast as SF
    voice = SF.voice() or {}
    hist = SF.voice_history(voice)
    try:
        from tools import site_macro_dash as SMD
        dash = SMD.public(eng)
    except Exception:  # noqa: BLE001
        dash = {}
    try:
        from tools import site_events as SEVT
        up = SEVT.upcoming(eng).get("items") or []
    except Exception:  # noqa: BLE001
        up = []
    try:
        from wsb.data import tw_bubble as B
        tw_rows = sorted({tuple(r) for m in (B.load().get("fm") or {}).values() for r in m})
    except Exception:  # noqa: BLE001
        tw_rows = []
    try:
        from wsb.data import tw_foreign_month as TFM
        fm = TFM.load()
    except Exception:  # noqa: BLE001
        fm = {}
    mratio = None
    try:
        from wsb.data import tw_chips as CH
        mratio = CH.refresh().get("mratio")
    except Exception:  # noqa: BLE001
        pass
    try:
        from wsb.data import tw_margin as TMG
        floor = TMG.floor_on()
    except Exception:  # noqa: BLE001
        floor = 120
    fc = {}
    for k, name in (("fus", "forecast.json"), ("ftw", "tw_forecast.json")):
        try:
            fc[k] = json.loads((FEED / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            fc[k] = {}
    return page(deck, voice, hist, dash.get("rows") or [], dash.get("updated") or "", up, tw_rows, fm, page_html,
                px=Px(eng), mratio=mratio, floor=floor, fus=fc["fus"], ftw=fc["ftw"], mm=_macro_map(eng), lz=lenses(eng))
