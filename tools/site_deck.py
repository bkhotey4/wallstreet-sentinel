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
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" aria-label="{e(unit)}">',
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
            out.append(f'<text x="{x + bw * 0.32:.1f}" y="{ty:.1f}" class="vl">{v:+,.1f}</text>')
        out.append(f'<text x="{x + bw * 0.32:.1f}" y="{h - 6}" class="xl">{e(lab)}</text>')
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


def _slide(kicker: str, title: str, one: str, body: str, sowhat: str, src: List[Dict], ids: Optional[Dict] = None, live: str = "") -> str:
    return (f'<section class="slide"><div class="in"><div class="kick"><span>{e(kicker)}</span>'
            + (f'<span class="live">{e(live)}</span>' if live else "") + f'</div><h2>{e(title)}</h2>'
            f'<p class="one">{e(one)}</p>{body}'
            + (f'<p class="sw"><b>這代表什麼</b>：{e(sowhat)}</p>' if sowhat else "")
            + (f'<p class="src">來源：{_src(src, ids or {})}</p>' if src else "") + "</div></section>")


def story_slide(s: Dict, week: str, charts: Dict[str, str], ids: Dict[str, str]) -> str:
    pts = "".join(f"<li>{e(p)}</li>" for p in s.get("points") or [])
    body = (charts.get(s.get("chart") or "", "") + (f"<ul>{pts}</ul>" if pts else ""))
    return _slide(f'{s.get("kicker") or "故事"}・{week} 週報', s.get("title"), s.get("one"), body, s.get("sowhat"), s.get("src"), ids)


def page(deck: Dict, voice: Dict, hist: List[Dict], dash_rows: List[Dict], dash_upd: str, upcoming: List[Dict],
         tw_rows: List[tuple], fm: Dict[str, float], page_html: str = "", built: Optional[datetime] = None) -> str:
    built = built or datetime.now(TPE)
    ids = card_ids(page_html)
    week, upd = deck.get("week") or "", deck.get("updated") or ""
    charts = {"tw_days": tw_days_chart(tw_rows), "foreign_months": foreign_chart(fm)}
    today = (f'<div class="today"><span class="mu">今天一句話（{e(voice.get("updated"))} {e(voice.get("edition"))}，自動更新）</span>'
             f'<p>{e(voice.get("one"))}</p></div>' if voice.get("one") else "")
    cover = (f'<section class="slide cover"><div class="in"><div class="kick"><span>WallStreet Sentinel・{e(deck.get("edition") or "週報")}</span>'
             f'<span>{e(week)}</span></div><h1>{e(deck.get("title"))}</h1><p class="one">{e(deck.get("one"))}</p>{today}'
             '<p class="mu small">給朋友的一週重點：「即時」的頁面每次網站更新都會重算；「週報」的故事是當週寫的解讀。'
             '手機左右滑，電腦按 ← →。</p></div></section>')
    slides = [cover, now_slide(dash_rows, dash_upd), after_slide(editions_after(voice, hist, _ts(upd)), upd)]
    slides += [story_slide(s, week, charts, ids) for s in deck.get("slides") or []]
    slides.append(cal_slide(upcoming))
    slides.append('<section class="slide"><div class="in"><div class="kick"><span>最後</span></div><h2>關於這份簡報</h2>'
                  f'<p class="one">完整資料、每一個數字的來源和更新時間都在網站上：<a href="{SITE}">{SITE}</a></p>'
                  '<ul><li>描述現況和歷史統計，不是預測，也不是投資建議。</li><li>本站的判斷錯了也會留著，見「判斷成績單」。</li>'
                  f'<li>這份週報寫於 {e(upd)}；即時的頁面最後重算於 {built:%Y-%m-%d %H:%M} 台北。</li></ul></div></section>')
    slides = [s for s in slides if s]
    dots = "".join(f'<i data-i="{i}"></i>' for i in range(len(slides)))
    return (f'<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<title>一週重點簡報｜WallStreet Sentinel</title><meta name="description" content="{e(deck.get("one"))}">'
            f'<meta property="og:title" content="一週重點：{e(deck.get("title"))}"><meta property="og:description" content="{e(deck.get("one"))}">'
            f'<style>{CSS}</style></head><body><header class="hd"><a href="{SITE}" class="brand">WallStreet Sentinel</a>'
            f'<span class="ctr"><b id="n">1</b> / {len(slides)}</span><button id="pv" aria-label="上一張">‹</button><button id="nx" aria-label="下一張">›</button></header>'
            f'<main id="deck">{"".join(slides)}</main><nav class="dots">{dots}</nav><script>{JS}</script></body></html>')


CSS = """
:root{color-scheme:dark;--bg:#0a0b0d;--card:#141518;--bd:rgba(255,255,255,.1);--tx:#f2f2f0;--tx2:#c3c2b7;--mu:#8f8d86;--up:#e5484d;--dn:#2fbf71;--ac:#3987e5;--wash:rgba(57,135,229,.13);--zl:#4a4945}
@media (prefers-color-scheme:light){:root:not([data-theme="dark"]){color-scheme:light;--bg:#f4f4f1;--card:#fcfcfb;--bd:rgba(11,11,11,.1);--tx:#0b0b0b;--tx2:#52514e;--mu:#6f6d67;--up:#c9302c;--dn:#127a3e;--ac:#2a78d6;--wash:rgba(42,120,214,.1);--zl:#c3c2b7}}
:root[data-theme="light"]{color-scheme:light;--bg:#f4f4f1;--card:#fcfcfb;--bd:rgba(11,11,11,.1);--tx:#0b0b0b;--tx2:#52514e;--mu:#6f6d67;--up:#c9302c;--dn:#127a3e;--ac:#2a78d6;--wash:rgba(42,120,214,.1);--zl:#c3c2b7}
*{box-sizing:border-box}html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--tx);font:16px/1.6 system-ui,-apple-system,"Segoe UI","Noto Sans TC","Microsoft JhengHei",sans-serif;overflow:hidden}
a{color:var(--ac)}.mu{color:var(--mu)}.small{font-size:13px}.up{color:var(--up)}.dn{color:var(--dn)}.r{text-align:right}.nw{white-space:nowrap}
.hd{position:fixed;top:0;left:0;right:0;z-index:5;display:flex;align-items:center;gap:10px;padding:10px max(16px,env(safe-area-inset-right)) 10px max(16px,env(safe-area-inset-left));padding-top:calc(10px + env(safe-area-inset-top));background:var(--bg);border-bottom:1px solid var(--bd)}
.brand{font-weight:800;letter-spacing:.06em;font-size:13px;color:var(--tx);text-decoration:none;margin-right:auto}
.hd button{background:var(--card);color:var(--tx);border:1px solid var(--bd);border-radius:8px;width:38px;height:34px;font-size:20px;cursor:pointer}
.ctr{font-size:13px;color:var(--mu)}
#deck{display:flex;height:100%;overflow-x:auto;overflow-y:hidden;scroll-snap-type:x mandatory;scrollbar-width:none}#deck::-webkit-scrollbar{display:none}
.slide{flex:0 0 100%;height:100%;scroll-snap-align:start;overflow-y:auto;padding:calc(70px + env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) 56px max(16px,env(safe-area-inset-left))}
.in{max-width:820px;margin:0 auto;display:flex;flex-direction:column;gap:14px}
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
.chart .vl,.chart .xl{fill:var(--tx2);font-size:12px;text-anchor:middle}.chart .xl{fill:var(--mu)}.cap{margin:0;font-size:13px;color:var(--mu)}
.dots{position:fixed;bottom:calc(14px + env(safe-area-inset-bottom));left:0;right:0;display:flex;justify-content:center;gap:6px;pointer-events:none}
.dots i{width:7px;height:7px;border-radius:50%;background:var(--bd)}.dots i.on{background:var(--ac)}
@media print{body{overflow:visible;height:auto}.hd,.dots{display:none}#deck{display:block;height:auto;overflow:visible}
.slide{height:auto;min-height:0;page-break-after:always;break-after:page;padding:24px}}
"""

JS = r"""
(function(){var d=document.getElementById('deck'),n=document.getElementById('n'),ss=d.querySelectorAll('.slide'),dots=document.querySelectorAll('.dots i');
var at=0,tm=null;
function cur(){var w=d.clientWidth;return w>0?Math.round(d.scrollLeft/w):0;}
function show(i){n.textContent=i+1;dots.forEach(function(x,k){x.className=k===i?'on':'';});}
function go(i){at=Math.max(0,Math.min(ss.length-1,i));show(at);d.scrollTo({left:at*d.clientWidth,behavior:'smooth'});}
d.addEventListener('scroll',function(){clearTimeout(tm);tm=setTimeout(function(){at=cur();show(at);},120);});show(0);
document.getElementById('pv').onclick=function(){go(at-1);};document.getElementById('nx').onclick=function(){go(at+1);};
document.addEventListener('keydown',function(ev){if(ev.key==='ArrowRight'||ev.key==='PageDown'){go(at+1);ev.preventDefault();}
 if(ev.key==='ArrowLeft'||ev.key==='PageUp'){go(at-1);ev.preventDefault();}});
window.addEventListener('resize',function(){d.scrollLeft=at*d.clientWidth;});
if(location.hash&&/^#s\d+$/.test(location.hash)){setTimeout(function(){go(+location.hash.slice(2)-1);},50);}
})();
"""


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
    return page(deck, voice, hist, dash.get("rows") or [], dash.get("updated") or "", up, tw_rows, fm, page_html)
