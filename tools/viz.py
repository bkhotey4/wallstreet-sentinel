"""Small charts for cards (2026-12-22, SK: 「有哪些可以做優化跟做成圖表？或許這樣不用那麼多文字」，選「三批全部做」).

Card-specific charts render directly as responsive HTML. Optional column bars are added lazily to comparable numeric
tables in the browser. All original tables remain usable without JavaScript. Rules the cards keep:
  * the numbers stay readable as text (a label on the mark, or the tooltip in `data-vt`), never colour alone;
  * the card's original table stays in place or in its existing fold (11-17: 「希望能有全部的資料」);
  * green / red follow the site's own `up` / `dn` meaning, grey is the neutral middle, blue is "this site's reading".
`CSS` and `JS` are added to the page once by tools/build_site.py."""
from __future__ import annotations

import html
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

esc = html.escape

KINDS = ("dn", "mid", "up", "ac", "a2", "a3", "warn")


def _tip(t: str, focus: bool = False) -> str:
    if not t:
        return ""
    return f' data-vt="{esc(t)}"' + (' tabindex="0"' if focus else "")


def _x(v: float, lo: float, hi: float) -> float:
    """Position of v on a lo..hi track in percent, held inside the track."""
    if hi <= lo:
        return 50.0
    return max(0.0, min(100.0, (v - lo) / (hi - lo) * 100))


def legend(items: Iterable[Tuple[str, str, str]]) -> str:
    """[(kind, shape, text)] — shape: box | dot | tick | band."""
    return ('<div class="vz-lg">' + "".join(f'<span><i class="vz-k v-{esc(s)} v-{esc(k)}"></i>{esc(t)}</span>' for k, s, t in items) + "</div>")


# ---------------------------------------------------------------- one whole split into parts
def seg(parts: Sequence[Tuple], label: str = "") -> str:
    """Segmented bar.  parts = [(share, kind, name[, text])]; a part of zero draws nothing, a narrow one prints no number
    (its value is still in the tooltip and in the folded table)."""
    tot = sum(max(float(p[0] or 0), 0.0) for p in parts) or 1.0
    out, said = "", []
    for p in parts:
        v = max(float(p[0] or 0), 0.0)
        if v <= 0:
            continue
        txt = p[3] if len(p) > 3 else f"{v:.0f}%"
        said.append(f"{p[2]} {txt}")
        show = v / tot >= 0.07
        out += (f'<span class="vz-s v-{esc(p[1])}{"" if show else " v-nl"}" style="flex:{v:.2f} 1 0"{_tip(f"{p[2]}|{txt}", True)}>'
                f'{esc(txt) if show else ""}</span>')
    return f'<div class="vz-seg" role="img" aria-label="{esc((label + "：" if label else "") + "、".join(said))}">{out}</div>'


def rows(items: Sequence[Tuple[str, str]], cls_: str = "") -> str:
    """[(label html, chart html)] laid out as label | chart; the label goes above the chart on a phone."""
    return (f'<div class="vz-rows {cls_}">'
            + "".join(f'<div class="vz-r"><div class="vz-l">{lab}</div><div class="vz-c">{body}</div></div>' for lab, body in items) + "</div>")


# ---------------------------------------------------------------- simple bars
def probability(p: Optional[float], base: Optional[float] = None, kind: str = "ac") -> str:
    """Inline 0–1 bar for a table cell. The table keeps the numbers, including any reference value."""
    if p is None or not 0 <= p <= 1:
        return ""
    tick = (f'<i class="vz-tick" style="left:{base * 100:.1f}%"></i>'
            if base is not None and 0 <= base <= 1 else "")
    return (f'<span class="vz-prob" aria-hidden="true"><i class="vz-b v-{esc(kind)}" '
            f'style="width:{p * 100:.1f}%"></i>{tick}</span>')


def hbars(items: Sequence[Dict], mx: Optional[float] = None, cls_: str = "") -> str:
    """[{label, v, text, kind?, base?, tip?, sub?, note?}] — one bar per row from a shared zero; `base` draws a reference tick.
    A row with no number shows its `note` (plain words) where the bar would be, so a rule-based reading can sit in the same list."""
    vals = [abs(float(i["v"])) for i in items if i.get("v") is not None] + [abs(float(i["base"])) for i in items if i.get("base") is not None]
    mx = mx or (max(vals) if vals else 1.0) or 1.0
    out = []
    for i in items:
        v = i.get("v")
        bar = ""
        if v is not None:
            bar = f'<i class="vz-b v-{esc(i.get("kind") or "ac")}" style="width:{_x(abs(float(v)), 0, mx):.1f}%"></i>'
        if i.get("base") is not None:
            bar += f'<i class="vz-tick" style="left:{_x(abs(float(i["base"])), 0, mx):.1f}%"></i>'
        sub = f'<div class="vz-sub">{i["sub"]}</div>' if i.get("sub") else ""
        if v is None and i.get("note"):
            out.append((f'{i["label"]}{sub}', f'<div class="vz-hb"{_tip(i.get("tip") or "", True)}><span class="vz-note">{i["note"]}</span>'
                                              f'<span class="vz-v">{i.get("text") or ""}</span></div>'))
            continue
        out.append((f'{i["label"]}{sub}',
                    f'<div class="vz-hb"{_tip(i.get("tip") or "", True)}><div class="vz-tr">{bar}</div><span class="vz-v">{i.get("text") or ""}</span></div>'))
    return rows(out, "v-hb " + cls_)


def zbars(items: Sequence[Dict], clip: float = 3.0, unit: str = "倍") -> str:
    """Change against its own usual size.  [{label, z, text, kind, sub?, tip?}] — z is signed and counted in "usual moves";
    the shaded middle is ±1 (inside it nothing unusual happened), bars past ±clip are cut and marked."""
    out = []
    for i in items:
        z = i.get("z")
        if z is None:
            body = f'<div class="vz-zb"><div class="vz-ztr"><i class="vz-zone"></i><i class="vz-zero"></i></div><span class="vz-v">{i.get("text") or ""}</span></div>'
        else:
            z = float(z)
            w = min(abs(z), clip) / clip * 50
            left = 50 - w if z < 0 else 50
            over = abs(z) > clip
            body = (f'<div class="vz-zb"{_tip(i.get("tip") or "", True)}><div class="vz-ztr"><i class="vz-zone" style="left:{50 - 50 / clip:.2f}%;width:{100 / clip:.2f}%"></i>'
                    f'<i class="vz-zero"></i><i class="vz-b v-{esc(i.get("kind") or "mid")}{" v-l" if z < 0 else ""}{" v-over" if over else ""}" '
                    f'style="left:{left:.2f}%;width:{max(w, 0.6):.2f}%"></i></div><span class="vz-v">{i.get("text") or ""}</span></div>')
        sub = f'<div class="vz-sub">{i["sub"]}</div>' if i.get("sub") else ""
        out.append((f'{i["label"]}{sub}', body))
    axis = (f'<div class="vz-r vz-ax"><div class="vz-l"></div><div class="vz-c"><div class="vz-zb"><div class="vz-ztr v-ax">'
            f'<span style="left:0">−{clip:g} {unit}</span><span style="left:50%">0</span><span style="left:100%">+{clip:g} {unit}</span></div>'
            f'<span class="vz-v"></span></div></div></div>')
    return ('<div class="vz-rows v-zb">' + "".join(f'<div class="vz-r"><div class="vz-l">{a}</div><div class="vz-c">{b}</div></div>' for a, b in out)
            + axis + "</div>")


# ---------------------------------------------------------------- a spread of outcomes
def strip(items: Sequence[Dict], lo: float, hi: float, ticks: Sequence[Tuple[float, str]], zero: Optional[float] = 0.0, cls_: str = "") -> str:
    """Dot strip on one shared axis.  [{label, right?, band?: (a, b), med?, dots?: [(v, tip) | (v, tip, kind)], tip?, bar?: (v, kind, tip)}]
    band = the middle 80% (or any range), med = the median tick, dots = single outcomes (kind "ho" = hollow, e.g. a year ago),
    bar = one reading drawn from the zero line."""
    grid = "".join(f'<i class="vz-g{" v-z" if zero is not None and abs(t - zero) < 1e-12 else ""}" style="left:{_x(t, lo, hi):.2f}%"></i>' for t, _l in ticks)
    out = ""
    for i in items:
        tr = grid
        if i.get("band"):
            a, b = i["band"]
            xa, xb = _x(a, lo, hi), _x(b, lo, hi)
            tr += f'<i class="vz-band" style="left:{xa:.2f}%;width:{max(xb - xa, 0.5):.2f}%"{_tip(i.get("tip") or "")}></i>'
        if i.get("bar") and i["bar"][0] is not None:
            bv, bk, bt = (list(i["bar"]) + ["ac", ""])[:3]
            x0, x1 = _x(zero or 0.0, lo, hi), _x(float(bv), lo, hi)
            tr += (f'<i class="vz-b vz-bar v-{esc(bk)}{" v-l" if x1 < x0 else ""}" style="left:{min(x0, x1):.2f}%;width:{max(abs(x1 - x0), 0.6) if x1 != x0 else 0:.2f}%"'
                   f'{_tip(bt, True)}></i>')
        for d in i.get("dots") or []:
            v, t, k = (list(d) + [""])[:3]
            off = " v-off" if v < lo or v > hi else ""
            tr += f'<i class="vz-d{off}{" v-" + esc(k) if k else ""}" style="left:{_x(v, lo, hi):.2f}%"{_tip(t)}></i>'
        if i.get("med") is not None:
            tr += f'<i class="vz-m" style="left:{_x(i["med"], lo, hi):.2f}%"{_tip(i.get("mtip") or "")}></i>'
        out += (f'<div class="vz-r"><div class="vz-l">{i["label"]}</div><div class="vz-c"><div class="vz-st">{tr}</div></div>'
                f'<div class="vz-rt">{i.get("right") or ""}</div></div>')
    ax = "".join(f'<span style="left:{_x(t, lo, hi):.2f}%">{esc(l)}</span>' for t, l in ticks)
    out += f'<div class="vz-r vz-ax"><div class="vz-l"></div><div class="vz-c"><div class="vz-st v-ax">{ax}</div></div><div class="vz-rt"></div></div>'
    return f'<div class="vz-rows v-st {cls_}">{out}</div>'


def divbars(items: Sequence[Tuple], unit: str = "", fmt: str = "+,.0f", kp: str = "up", kn: str = "dn",
            mark: Optional[Tuple[float, str]] = None, cls_: str = "") -> str:
    """Bars to the left and right of one zero line, all on the same symmetric scale.
    items = [(label html, value | None, tip[, right html])]; rows with no value are left out.  mark = (value, name) draws one
    extra axis tick (a benchmark)."""
    its = [(list(i) + [None])[:4] for i in items if i[1] is not None]
    vals = [abs(float(i[1])) for i in its] + ([abs(float(mark[0]))] if mark else [])
    if not vals or not max(vals):
        return ""
    m = max(vals) * 1.08
    au = unit.strip() if unit.strip() in ("%",) else ""
    neg, posv = any(float(i[1]) < 0 for i in its), any(float(i[1]) > 0 for i in its)
    lo, hi = (-m if neg or not posv else 0.0), (m if posv or not neg else 0.0)       # one-sided data keeps the whole width
    ticks = sorted({(t, "0" if not t else format(t, fmt) + au) for t in (lo, 0.0, hi)})
    if mark and lo < mark[0] < hi and abs(mark[0]) > m * 0.12:
        ticks = [t for t in ticks if not t[0] or abs(t[0] - mark[0]) > m * 0.25]          # an end label would sit on the benchmark's own
        ticks.append((float(mark[0]), mark[1]))
    return strip([{"label": lab, "bar": (float(v), kp if v > 0 else kn, tip),
                   "right": right if right is not None else f"<b>{format(v, fmt)}</b>{unit}"} for lab, v, tip, right in its], lo, hi, ticks, cls_=cls_)


def dumbbell(items: Sequence[Dict]) -> str:
    """Two (or more) readings of the same thing on its own scale.
    [{label, lo, hi, lo_txt, hi_txt, pts: [(v, kind, tip)], band?: (a, b), sub?, right?}]"""
    out = ""
    for i in items:
        lo, hi = float(i["lo"]), float(i["hi"])
        xs = [_x(float(p[0]), lo, hi) for p in i["pts"]]
        tr = ""
        if i.get("band"):
            xa, xb = _x(i["band"][0], lo, hi), _x(i["band"][1], lo, hi)
            tr += f'<i class="vz-band" style="left:{xa:.2f}%;width:{max(xb - xa, 0.5):.2f}%"{_tip(i.get("btip") or "")}></i>'
        if len(xs) >= 2:
            tr += f'<i class="vz-link" style="left:{min(xs):.2f}%;width:{max(xs) - min(xs):.2f}%"></i>'
        for (v, kind, t), x in zip(i["pts"], xs):
            tr += f'<i class="vz-d v-lg v-{esc(kind)}" style="left:{x:.2f}%"{_tip(t, True)}></i>'
        sub = f'<div class="vz-sub">{i["sub"]}</div>' if i.get("sub") else ""
        out += (f'<div class="vz-r"><div class="vz-l">{i["label"]}{sub}</div><div class="vz-c"><div class="vz-db"><div class="vz-st">{tr}</div>'
                f'<div class="vz-ends"><span>{esc(str(i.get("lo_txt") or ""))}</span><span>{esc(str(i.get("hi_txt") or ""))}</span></div></div></div>'
                f'<div class="vz-rt">{i.get("right") or ""}</div></div>')
    return f'<div class="vz-rows v-st v-db">{out}</div>'


# ---------------------------------------------------------------- ranges against where it is now
def ranges(groups: Sequence[Dict]) -> str:
    """Small multiples, one per thing being forecast.
    [{title, now?, now_txt?, lo_txt, hi_txt, lo, hi, rows: [(left label, a|None, b|None, strength 0..1, tip, flag)]}]
    a None = open below (「以下」), b None = open above.  `now` draws one line through all the rows."""
    out = ""
    for g in groups:
        lo, hi = float(g["lo"]), float(g["hi"])
        body = ""
        for lab, a, b, k, tip, flag in g["rows"]:
            xa = 0.0 if a is None else _x(a, lo, hi)
            xb = 100.0 if b is None else _x(b, lo, hi)
            c = (" v-ol" if a is None else "") + (" v-or" if b is None else "") + (f" v-{flag}" if flag else "")
            body += (f'<div class="vz-gr"><span class="vz-gl">{esc(lab)}</span><div class="vz-gt"><i class="vz-rb{c}" '
                     f'style="left:{xa:.2f}%;width:{max(xb - xa, 1):.2f}%;opacity:{0.35 + 0.65 * max(0.0, min(1.0, k)):.2f}"{_tip(tip, True)}></i></div></div>')
        now = ""
        if g.get("now") is not None:
            now = f'<i class="vz-now" style="--x:{_x(float(g["now"]), lo, hi) / 100:.4f}"{_tip(g.get("now_tip") or "")}></i>'
        out += (f'<div class="vz-gp"><div class="vz-gh"><b>{esc(g["title"])}</b><span>{g.get("now_txt") or ""}</span></div>'
                f'<div class="vz-gb">{body}{now}</div><div class="vz-gr vz-ga"><span class="vz-gl"></span><div class="vz-ends">'
                f'<span>{esc(str(g.get("lo_txt") or ""))}</span><span>{esc(str(g.get("hi_txt") or ""))}</span></div></div></div>')
    return f'<div class="vz-grp">{out}</div>'


# ---------------------------------------------------------------- a grid read by colour
def heat(head: Sequence[str], body: Sequence[Tuple[str, Sequence[Optional[Tuple]]]], cls_: str = "", first: str = "",
         n: int = 0, what: str = "項") -> str:
    """Table whose cells are tinted by a score.  body = [(row label html, [(text, score −1..1 | None, tip) | None, …])];
    positive scores take the site's `up` colour, negative `dn`; the text itself stays in the normal ink."""
    th = f"<th>{esc(first)}</th>" + "".join(f'<th class="r">{h}</th>' for h in head)
    trs: List[str] = []
    for lab, cells in body:
        tds = ""
        for c in cells:
            if not c:
                tds += '<td class="r muted">—</td>'
                continue
            txt, sc, tip = (list(c) + [None, ""])[:3]
            if sc is None:
                tds += f'<td class="r"{_tip(tip or "")}>{txt}</td>'
            else:
                s = max(-1.0, min(1.0, float(sc)))
                tds += f'<td class="r vz-h {"v-up" if s > 0 else "v-dn" if s < 0 else ""}" style="--h:{abs(s) * 0.55 + (0.08 if s else 0):.2f}"{_tip(tip or "")}>{txt}</td>'
        trs.append(f"<tr><td>{lab}</td>{tds}</tr>")
    if n and len(trs) > n:                               # every row is kept: the first n shown, the rest in a fold (11-17 rule)
        from tools.sitekit import fold_rows
        return fold_rows(trs, n, f"<tr>{th}</tr>", what, f"mini vz-heat {cls_}")
    return f'<div class="scroll"><table class="mini vz-heat {cls_}"><thead><tr>{th}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>'


# ---------------------------------------------------------------- many names × many checks
SIG = ("alert", "watch", "ok")


def sig(state: str, tip: str = "") -> str:
    """One status mark; the shape differs as well as the colour (round = alert, diamond = watch, small dot = ok)."""
    return f'<i class="vz-sg v-{state if state in SIG else "na"}"{_tip(tip)}></i>'


def sig_legend(alert: str = "紅燈", watch: str = "黃燈", ok: str = "正常", none: str = "空白＝不適用或沒有資料") -> str:
    return ('<div class="vz-lg">' + "".join(f'<span>{sig(k)} {esc(t)}</span>' for k, t in (("alert", alert), ("watch", watch), ("ok", ok)) if t)
            + (f"<span>{esc(none)}</span>" if none else "") + "</div>")


def matrix(cols: Sequence[Tuple[str, str]], body: Sequence[Dict], first: str = "", last: str = "", n: int = 0, what: str = "家") -> str:
    """One row per name, one narrow column per check.  cols = [(key, header html)];
    body = [{label: html, cells: {key: (state, tip)}, right?: html}].  A check a name does not have stays blank."""
    th = f"<th>{esc(first)}</th>" + "".join(f"<th>{h}</th>" for _k, h in cols) + (f'<th class="r">{esc(last)}</th>' if last else "")
    trs = []
    for b in body:
        tds = "".join(f"<td>{sig(*b['cells'][k]) if k in b['cells'] else ''}</td>" for k, _h in cols)
        trs.append(f'<tr><td>{b["label"]}</td>{tds}' + (f'<td class="r">{b.get("right") or ""}</td>' if last else "") + "</tr>")
    if n and len(trs) > n:
        from tools.sitekit import fold_rows
        return fold_rows(trs, n, f"<tr>{th}</tr>", what, "mini vz-mx")
    return f'<div class="scroll"><table class="mini vz-mx"><thead><tr>{th}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>'


def chips(groups: Sequence[Tuple[str, Sequence[str]]]) -> str:
    """Named groups of short labels: [(group title html, [chip html, …])]; an empty group is left out."""
    return "".join(f'<div class="vz-cg"><span class="vz-ct">{t}</span><div class="vz-chips">{"".join(f"<span class=vz-chip>{c}</span>" for c in cs)}</div></div>'
                   for t, cs in groups if cs)


def pos(pct: Optional[float], tip: str = "", zones: bool = False) -> str:
    """Where a reading sits in its own history, 0..100."""
    if pct is None:
        return '<span class="muted">—</span>'
    return (f'<div class="vz-pos{" v-z" if zones else ""}"{_tip(tip)}><i style="left:{max(0.0, min(100.0, float(pct))):.1f}%"></i></div>')


def tiles(items: Sequence[Dict]) -> str:
    """Stat tiles: [{label, value, sub?, kind?, meter?: 0..100, base?: 0..100, pos?: 0..100}]."""
    out = ""
    for i in items:
        m = ""
        if i.get("meter") is not None:
            base = f'<i class="vz-tick" style="left:{max(0.0, min(100.0, float(i["base"]))):.1f}%"></i>' if i.get("base") is not None else ""
            m = f'<div class="vz-tr"><i class="vz-b v-{esc(i.get("kind") or "ac")}" style="width:{max(0.0, min(100.0, float(i["meter"]))):.1f}%"></i>{base}</div>'
        elif i.get("pos") is not None:
            m = pos(i["pos"], zones=True)
        out += (f'<div class="vz-tile"><span class="vz-tl">{i["label"]}</span><b class="vz-tv">{i["value"]}</b>{m}'
                + (f'<span class="vz-ts">{i["sub"]}</span>' if i.get("sub") else "") + "</div>")
    return f'<div class="vz-tiles">{out}</div>'


def stack(items: Sequence[Dict], mx: Optional[float] = None, cls_: str = "") -> str:
    """Stacked horizontal bars on one shared scale: [{label, parts: [(value, kind, name)], text?, tip?}].
    The whole bar's length is the row's total, so rows compare; the parts say what the total is made of."""
    tots = [sum(max(float(v or 0), 0.0) for v, _k, _n in i["parts"]) for i in items]
    mx = mx or (max(tots) if tots else 1.0) or 1.0
    out = []
    for i, tot in zip(items, tots):
        segs = "".join(f'<i class="vz-b v-{esc(k)}" style="width:{max(float(v), 0.0) / tot * 100:.2f}%"{_tip(f"{n}|{float(v):g}", True)}></i>'
                       for v, k, n in i["parts"] if v and float(v) > 0) if tot else ""
        said = "、".join(f"{n} {float(v):g}" for v, _k, n in i["parts"] if v)
        out.append((i["label"], f'<div class="vz-hb"{_tip(i.get("tip") or "")}><div class="vz-tr"><div class="vz-stk" role="img" aria-label="{esc(said)}" '
                                f'style="width:{_x(tot, 0, mx):.1f}%">{segs}</div></div><span class="vz-v">{i.get("text") or ""}</span></div>'))
    return rows(out, "v-hb " + cls_)


def cols(series: Sequence[Tuple], unit: str = "", fmt: str = "+,.1f", kp: str = "up", kn: str = "dn", height: int = 132) -> str:
    """Columns over time, up and down from one zero line.  series = [(label, value | None, tip?)], oldest first.
    The first, middle and last labels are printed under the plot; every column carries its own value in the tooltip."""
    pts = [(str(p[0]), (None if p[1] is None else float(p[1])), (p[2] if len(p) > 2 else "")) for p in series]
    vals = [v for _l, v, _t in pts if v is not None]
    if not vals:
        return ""
    hi, lo = max(max(vals), 0.0), min(min(vals), 0.0)
    span = (hi - lo) or 1.0
    z = hi / span * 100                                           # the zero line, in percent from the top
    out = ""
    for lab, v, tip in pts:
        if v is None:
            out += f'<span class="vz-col"{_tip(f"{lab}|沒有資料", True)}></span>'
            continue
        h = abs(v) / span * 100
        top = z - h if v >= 0 else z
        out += (f'<span class="vz-col"{_tip(tip or f"{lab}|{format(v, fmt)}{unit}", True)}>'
                f'<i class="vz-b v-{esc(kp if v >= 0 else kn)}{"" if v >= 0 else " v-neg"}" style="top:{top:.2f}%;height:{max(h, 0.8):.2f}%"></i></span>')
    labs = [pts[0][0]] + ([pts[len(pts) // 2][0]] if len(pts) >= 9 else []) + ([pts[-1][0]] if len(pts) > 1 else [])
    ax = "".join(f"<span>{esc(x)}</span>" for x in labs)
    return (f'<div class="vz-cols"><div class="vz-cy"><span>{esc(format(hi, fmt))}{esc(unit)}</span><span>{esc(format(lo, fmt)) + esc(unit) if lo < 0 else "0"}</span></div>'
            f'<div class="vz-cp" style="height:{int(height)}px"><i class="vz-cz" style="top:{z:.2f}%"></i>{out}</div><div class="vz-cx">{ax}</div></div>')


def fold(summary: str, body: str) -> str:
    """The original table / notes, kept right under the chart."""
    return f'<details class="sgx vz-fold"><summary>{esc(summary)}</summary>{body}</details>' if body else ""


CSS = """
.g2>*{min-width:0}
@media(max-width:480px){
 .card .egrid,.card .expg,.card .debg,.card .olg,.card .geog{grid-template-columns:minmax(0,1fr)}
 .card .dtbp,.card>table.olt{display:block;max-width:100%;overflow-x:auto}
 .card summary .pill{max-width:100%;white-space:normal;overflow-wrap:anywhere;border-radius:12px}
 .card p{overflow-wrap:anywhere}
}
.vz-field{display:flex;align-items:center;flex-wrap:wrap;gap:5px 12px;margin:10px 0 4px;color:var(--mu);font-size:12px}
.vz-field label{display:inline-flex;align-items:center;gap:6px;max-width:100%;font-weight:600;color:var(--tx2)}
.vz-field select{min-width:0;max-width:min(42vw,260px);padding:5px 7px;color:var(--tx);font:inherit;border-radius:6px;background:var(--card2);border:1px solid var(--bd)}
.vz-field select:focus-visible{outline:2px solid var(--ac)}
.vz-insight{margin:6px 0 12px;border:1px solid var(--bd);border-radius:10px;background:var(--card2);font-size:13px;container-type:inline-size}
.vz-insight[hidden]{display:none}
.card .vz-insight>summary{font-size:13px;color:var(--tx);font-weight:600;padding:9px 12px;margin:0;cursor:pointer;overflow-wrap:anywhere}
.vz-insight .vf-grid{display:grid;grid-template-columns:minmax(0,1.85fr) minmax(184px,1fr);gap:14px;padding:0 12px 12px;align-items:center;font-variant-numeric:tabular-nums}
.vf-plot,.vf-aside,.vf-copy{min-width:0}
.vf-aside{border-left:2px solid var(--ac);padding-left:12px;font-size:13px;color:var(--tx2);line-height:1.65;overflow-wrap:anywhere}
.vf-aside strong{display:block;margin-bottom:4px;color:var(--tx);font-size:14px}
.vf-copy{margin-top:5px;font-size:12px;color:var(--mu)}
.vf-plot .vf-row{display:grid;width:100%;grid-template-columns:minmax(0,1.25fr) minmax(42px,1fr) min(var(--vf-num,76px),36%);gap:8px;align-items:center;background:none;color:var(--tx);padding:5px 2px;border:0;border-radius:4px;font:inherit;line-height:1.3;text-align:left;cursor:pointer}
.vf-row .vf-label{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.vf-row .vf-track{height:9px;position:relative;background:var(--grid);border-radius:2px}
.vf-track.vf-signed:after{content:"";position:absolute;left:50%;width:1px;top:-3px;bottom:-3px;background:var(--mu)}
.vf-row .vf-track i{position:absolute;height:100%;border-radius:2px;background:var(--ac)}
.vf-row .vf-track i.vf-minus{background:var(--va2)}
.vf-row b{font-size:12px;text-align:right;font-weight:600;overflow-wrap:anywhere}
.vf-plot .vf-row:hover,.vf-plot .vf-row:focus-visible{background:var(--grid);outline:1px solid var(--ac)}
.vf-plot .vf-gap{margin-top:4px;border-top:1px dashed var(--bd);border-radius:0;padding-top:8px}
.vf-plot svg{display:block;width:100%;height:auto;max-height:195px}
.vf-plot .vf-point{cursor:pointer;outline:none}
.vf-plot .vf-point:is(:hover,:focus) circle:first-child{stroke:var(--tx);stroke-width:2}
.vf-plot .vf-read{min-height:20px;font-size:12px;font-weight:600;text-align:center;color:var(--tx2)}
td.vf-focus:focus{outline:2px solid var(--ac);outline-offset:-2px}
@container (max-width:540px){
 .vz-insight .vf-grid{grid-template-columns:minmax(0,1fr);gap:10px}
 .vf-aside{font-size:12px}.vf-aside strong{font-size:13px}
 .vf-plot .vf-row{font-size:12px;gap:5px}
}
td.vz-cell{--vz-zero:0%;--vz-tone:var(--ac)}
td.vz-cell.vz-center{--vz-zero:50%}
td.vz-cell::after{content:"";display:block;min-width:36px;height:5px;margin-top:4px;border-radius:2px;background:linear-gradient(90deg,transparent 0 var(--vz-zero),var(--vz-tone) var(--vz-zero) calc(var(--vz-zero) + var(--vz-size)),transparent 0),linear-gradient(90deg,transparent 0 var(--vz-zero),var(--mu) var(--vz-zero) calc(var(--vz-zero) + 1px),transparent 0),var(--grid)}
td.vz-cell.vz-neg::after{transform:scaleX(-1);--vz-tone:var(--va2)}
@media print{.vz-field{display:none}}
.vz-chain,.vz-events{list-style:none;padding:0;margin:12px 0}
.vz-chain{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:24px}
.vz-chain li{position:relative;display:grid;align-content:center;justify-items:center;border:1px solid var(--bd);border-radius:10px;background:var(--card2);padding:12px 5px;text-align:center;font-size:13px}
.vz-chain li+li:before{content:"→";position:absolute;left:-24px;width:24px;top:50%;transform:translateY(-50%);color:var(--ac);font-size:18px}
.vz-chain b{font-size:18px;white-space:nowrap}.vz-chain small{color:var(--mu);font-size:12px}
.vz-events li{display:grid;grid-template-columns:95px minmax(0,1fr);font-size:13px}
.vz-events time{font-variant-numeric:tabular-nums;font-weight:600;padding:5px 0}
.vz-events li>div{position:relative;display:flex;flex-wrap:wrap;gap:6px;border-left:2px solid var(--bd);padding:1px 0 7px 16px}
.vz-events li>div:before{content:"";position:absolute;left:-5px;top:11px;background:var(--ac);width:8px;height:8px;border-radius:50%}
.vz-events span,.vz-direction{display:inline-block;font-size:12px;background:var(--card2);border-radius:6px;padding:3px 8px;overflow-wrap:anywhere}
.vz-events b,.vz-direction.v-hold{color:var(--ac)}.vz-events .v-risk b,.vz-direction.v-tight{color:var(--va2)}.vz-events .v-cash b,.vz-direction.v-ease{color:var(--va3)}
.vz-bubble{display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));margin-bottom:14px}
.vz-bubble>div{min-width:0}.vz-rows.v-st.vz-talks{--lw:218px;--rw:72px}.vz-rows.vz-revisions{--lw:122px}
.vz-revisions .vz-seg{gap:0}.vz-revisions .vz-seg .vz-s{padding:0;min-width:0;border-radius:0;display:flex;justify-content:center}
.vz-revisions .vz-seg{border-radius:5px;overflow:hidden}
@media(max-width:700px){
 .vz-chain{grid-template-columns:1fr;gap:18px}.vz-chain li{display:flex;justify-content:space-between;gap:4px;flex-wrap:wrap;padding:7px 10px}
 .vz-chain li+li:before{content:"↓";left:calc(50% - 12px);top:-10px;font-size:15px}.vz-chain b{font-size:15px}
 .vz-events li{grid-template-columns:82px minmax(0,1fr);font-size:12px}.vz-events li>div{padding-left:10px}
 table.vz-compact td,table.vz-compact th{font-size:11px;padding:6px 3px;white-space:normal}
}
:root{--vup:#1f8a53;--vdn:#c9383d;--vmid:#66655f;--va2:#e76624;--va3:#00a888}
:root[data-theme="light"]{--vup:#127a3e;--vdn:#c9302c;--vmid:#77756e;--va2:#f47230;--va3:#00b894}
.vz-lg{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:12px;color:var(--tx2);margin:8px 0}
.vz-k{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px;background:var(--ac)}
.vz-k.v-dot{border-radius:50%}.vz-k.v-tick{width:3px;height:13px;border-radius:1px;background:var(--tx)}.vz-k.v-band{opacity:.28}
.vz-k.v-dn,.vz-s.v-dn,.vz-b.v-dn,.vz-d.v-dn{background:var(--vdn)}.vz-k.v-up,.vz-s.v-up,.vz-b.v-up,.vz-d.v-up{background:var(--vup)}
.vz-k.v-mid,.vz-s.v-mid,.vz-b.v-mid,.vz-d.v-mid{background:var(--vmid)}.vz-k.v-ac,.vz-s.v-ac,.vz-b.v-ac,.vz-d.v-ac{background:var(--ac)}
.vz-k.v-a2,.vz-s.v-a2,.vz-b.v-a2,.vz-d.v-a2{background:var(--va2)}.vz-k.v-a3,.vz-s.v-a3,.vz-b.v-a3,.vz-d.v-a3{background:var(--va3)}
.vz-k.v-warn,.vz-b.v-warn,.vz-k.v-tick.v-warn{background:var(--warn)}
.vz-rows{display:grid;gap:8px 0;margin:8px 0;--lw:168px;--rw:0px}.vz-r{display:grid;grid-template-columns:var(--lw) minmax(0,1fr);gap:2px 14px;align-items:center}
.vz-rows.v-st{--lw:132px;--rw:150px}.vz-rows.v-db{--lw:270px;--rw:132px;gap:14px 0}.vz-rows.v-st .vz-r{grid-template-columns:var(--lw) minmax(0,1fr) var(--rw)}
.vz-l{font-size:13px;font-weight:600;min-width:0}.vz-sub{font-size:12px;font-weight:400;color:var(--mu);line-height:1.45}.vz-rt{font-size:12px;color:var(--tx2);white-space:nowrap;text-align:right}
.vz-seg{display:flex;gap:2px;height:26px}.vz-s{border-radius:4px;font-size:12.5px;font-weight:600;line-height:26px;padding-left:6px;white-space:nowrap;min-width:28px;overflow:hidden}
.vz-k.v-na,.vz-s.v-na{background:var(--grid)}.vz-seg .vz-s.v-na{color:var(--mu)}.vz-seg .vz-s{color:#fff}.vz-seg .vz-s.v-warn{background:var(--warn);color:#1c1c1c}.vz-k.v-up2,.vz-s.v-up2{background:color-mix(in srgb,var(--vup) 62%,var(--vmid))}.vz-s.v-nl{min-width:3px;padding:0}
.vz-hb,.vz-zb{display:flex;align-items:center;gap:8px}.vz-tr{position:relative;flex:1;height:12px;background:var(--card2);border-radius:0 4px 4px 0;min-width:0}
.vz-b{display:block;height:100%;border-radius:0 4px 4px 0}.vz-tick{position:absolute;top:-3px;width:2px;height:18px;background:var(--tx);border-radius:1px;transform:translateX(-1px)}
.vz-prob{display:block;position:relative;height:7px;margin:5px 0 3px;background:var(--grid);border-radius:3px}
.vz-prob .vz-b{border-radius:3px}.vz-prob .vz-tick{height:13px}
.vz-probs:not(.v-ensemble) td[data-col]{width:15%;min-width:76px;vertical-align:top}
.vz-probs:not(.v-ensemble) td[data-col="到期"]{width:7%;min-width:54px}
.vz-probs.v-ensemble th,.vz-live th,.vz-wrap-head th{white-space:normal}
.vz-crises .vz-colname{display:none}
@media(max-width:800px){
 .vz-crises,.vz-crises tbody{display:block}
 .vz-crises thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
 .vz-crises tr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 12px;padding:10px 0;border-bottom:1px solid var(--bd)}
 .vz-crises tr td{border:0;padding:0;text-align:left;white-space:normal}
 .vz-crises td:first-child,.vz-crises td:nth-child(2){grid-column:1/-1}
 .vz-crises td:first-child{font-weight:700}.vz-crises .vz-colname{display:block;color:var(--mu);font-size:11px}
 .vz-wrap-head td,.vz-wrap-head th{padding:6px 3px}
}
.vz-probs td[data-col="到期"]{white-space:nowrap}
.vz-probs.v-cal td[data-col]{width:38%;vertical-align:middle}
@media(max-width:640px){
 table.vz-probs:not(.v-cal),.vz-probs:not(.v-cal) tbody{display:block}
 .vz-probs:not(.v-cal) thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
 .vz-probs:not(.v-cal) tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr)) auto;align-items:start;gap:5px 10px;padding:10px 0;border-bottom:1px solid var(--bd)}
 .vz-probs:not(.v-cal) tr td[data-col],.vz-probs:not(.v-cal) tr td{padding:0;border:0;width:auto;min-width:0;text-align:left;overflow-wrap:anywhere}
 .vz-probs:not(.v-cal) td:first-child{grid-column:1/-1}
 .vz-probs:not(.v-cal) td[data-col]::before{content:attr(data-col);display:block;font-size:11px;color:var(--mu)}
 .vz-probs.v-calls tr{grid-template-columns:1fr auto}.vz-probs.v-calls td:nth-child(2):not([data-col]){grid-column:1/-1}
 .vz-probs.v-weekly tr,.vz-probs.v-ensemble tr{grid-template-columns:repeat(3,minmax(0,1fr))}
 .vz-probs.v-ensemble td:nth-child(n+5){grid-column:1/-1}
 .vz-probs.v-weekly td:last-child{grid-column:1/-1;color:var(--mu)}
 .vz-probs.v-cal th,.vz-probs.v-cal td{padding:5px 3px;font-size:12px}
}
.vz-v{font-size:12.5px;font-variant-numeric:tabular-nums;white-space:nowrap;min-width:56px;text-align:right;color:var(--tx)}
.vz-rows.v-zb .vz-v{min-width:118px}
.vz-ztr{position:relative;flex:1;height:14px;min-width:0}.vz-zone{position:absolute;top:0;bottom:0;left:33.33%;width:33.33%;background:var(--card2);border-radius:3px}
.vz-zero{position:absolute;top:-2px;bottom:-2px;left:50%;width:1px;background:var(--axis)}
.vz-ztr .vz-b{position:absolute;top:2px;height:10px}.vz-ztr .vz-b.v-l{border-radius:4px 0 0 4px}
.vz-ztr .vz-b.v-over::after{content:"";position:absolute;right:-9px;top:1px;border:4px solid transparent;border-left-color:var(--tx2)}
.vz-ztr .vz-b.v-l.v-over::after{right:auto;left:-9px;border-left-color:transparent;border-right-color:var(--tx2)}
.vz-ztr.v-ax,.vz-st.v-ax{height:16px;background:none}.vz-ztr.v-ax span,.vz-st.v-ax span{position:absolute;top:0;transform:translateX(-50%);font-size:11.5px;color:var(--mu);white-space:nowrap}
.vz-ztr.v-ax span:first-child,.vz-st.v-ax span:first-child{transform:none}.vz-ztr.v-ax span:last-child,.vz-st.v-ax span:last-child{transform:translateX(-100%)}
.vz-st{position:relative;height:24px}.vz-g{position:absolute;top:-4px;bottom:-4px;width:1px;background:var(--grid)}.vz-g.v-z{background:var(--axis)}
.vz-band{position:absolute;top:3px;bottom:3px;border-radius:4px;background:var(--ac);opacity:.24}
.vz-d{position:absolute;top:50%;width:9px;height:9px;margin:-4.5px 0 0 -4.5px;border-radius:50%;background:var(--ac);box-shadow:0 0 0 1.5px var(--card)}
.vz-d.v-off{opacity:.55}.vz-d.v-lg{width:13px;height:13px;margin:-6.5px 0 0 -6.5px;box-shadow:0 0 0 2px var(--card)}
.vz-m{position:absolute;top:-1px;bottom:-1px;width:3px;margin-left:-1.5px;border-radius:1px;background:var(--tx);box-shadow:0 0 0 1px var(--card)}
.vz-link{position:absolute;top:50%;height:2px;margin-top:-1px;background:var(--axis)}
.vz-db .vz-st{height:18px;background:linear-gradient(var(--grid),var(--grid)) center/100% 1px no-repeat}
.vz-ends{display:flex;justify-content:space-between;font-size:11.5px;color:var(--mu);flex:1;min-width:0}
.vz-contracts{--vz-label:105px}.vz-contracts .vz-gr{height:25px}.vz-contracts .vz-gh{flex-wrap:wrap}
.vz-grp{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:18px 26px;margin:10px 0}
.vz-gh{display:flex;justify-content:space-between;gap:8px;align-items:baseline;font-size:13px;margin-bottom:4px}.vz-gh span{color:var(--tx2);font-size:12.5px;white-space:nowrap}
.vz-gb{position:relative}.vz-gr{display:grid;grid-template-columns:var(--vz-label,42px) minmax(0,1fr);align-items:center;height:20px}
.vz-gl{font-size:11.5px;color:var(--mu);font-variant-numeric:tabular-nums}.vz-gt{position:relative;height:12px}
.vz-rb{position:absolute;top:0;height:12px;border-radius:4px;background:var(--ac)}.vz-rb.v-weak{background:repeating-linear-gradient(135deg,var(--ac) 0 4px,transparent 4px 7px)}
.vz-rb.v-ol{border-radius:0 4px 4px 0;-webkit-mask:linear-gradient(90deg,transparent,#000 40%);mask:linear-gradient(90deg,transparent,#000 40%)}
.vz-rb.v-or{border-radius:4px 0 0 4px;-webkit-mask:linear-gradient(270deg,transparent,#000 40%);mask:linear-gradient(270deg,transparent,#000 40%)}
.vz-now{position:absolute;top:-2px;bottom:-2px;width:2px;margin-left:-1px;border-radius:1px;background:var(--warn);left:calc(var(--vz-label,42px) + (100% - var(--vz-label,42px))*var(--x))}
.vz-ga{height:16px}
.vz-heat td.vz-h.v-up{background:color-mix(in srgb,var(--up) calc(var(--h)*100%),transparent)}.vz-heat td.vz-h.v-dn{background:color-mix(in srgb,var(--dn) calc(var(--h)*100%),transparent)}
.vz-heat td,.vz-heat th{border-bottom:2px solid var(--card);border-right:2px solid var(--card)}.vz-heat td.vz-h{color:var(--tx);border-radius:4px}.vz-heat td:first-child{white-space:nowrap}.vz-heat.v-wrap{width:100%;min-width:640px;table-layout:fixed}.vz-heat.v-wrap th,.vz-heat.v-wrap td,.vz-heat.v-wrap td:first-child{white-space:normal}.vz-heat.v-wrap th:first-child{width:21%}.vz-heat.v-wrap th{vertical-align:bottom}
.vz-pos{position:relative;height:6px;min-width:64px;background:var(--card2);border-radius:99px;margin:5px 0}
.vz-pos.v-z{background:linear-gradient(90deg,var(--vup) 0 33%,var(--vmid) 33% 67%,var(--vdn) 67%)}
.vz-pos i{position:absolute;top:-4px;width:3px;height:14px;background:var(--tx);border-radius:2px;transform:translateX(-1px);box-shadow:0 0 0 1.5px var(--card)}
.vz-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:6px 0}
.vz-tile{background:var(--card2);border:1px solid var(--bd);border-radius:10px;padding:9px 11px;display:flex;flex-direction:column;gap:2px;min-width:0}
.vz-tl{font-size:12px;color:var(--mu)}.vz-tv{font-size:20px;line-height:1.25}.vz-tv small{font-size:13px;font-weight:600}.vz-ts{font-size:12px;color:var(--tx2)}
.vz-tile .vz-tr{flex:none;margin:5px 0 3px;background:var(--card)}.vz-tile .vz-pos i{box-shadow:0 0 0 1.5px var(--card2)}
.vz-chips{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}.vz-chip{border:1px solid var(--bd);border-radius:99px;padding:2px 10px;font-size:12.5px;white-space:nowrap}
.vz-rows.v-nar{--lw:132px}.vz-pc{display:flex;align-items:center;gap:6px;justify-content:flex-end}.vz-pc .vz-pos{width:54px;min-width:54px;margin:0}
.vz-pc span{min-width:20px;text-align:right}
.vz-rows.v-st.v-wide{--lw:200px;--rw:118px}.vz-rows.v-hb.v-wide{--lw:280px}.vz-rows.v-hb.v-rw2 .vz-v{min-width:168px}.guru .vz-tr{background:var(--card)}.vz-stk{display:flex;gap:2px;height:100%}.vz-stk .vz-b{min-width:2px;border-radius:0}.vz-stk .vz-b:last-child{border-radius:0 4px 4px 0}
.vz-cols{display:grid;grid-template-columns:auto minmax(0,1fr);gap:2px 8px;margin:8px 0}.vz-cy{display:flex;flex-direction:column;justify-content:space-between;font-size:11.5px;color:var(--mu);text-align:right;font-variant-numeric:tabular-nums}
.vz-cp{position:relative;display:flex;gap:2px;align-items:stretch;border-left:1px solid var(--grid)}.vz-cz{position:absolute;left:0;right:0;height:1px;background:var(--axis)}
.vz-col{position:relative;flex:1 1 0;min-width:2px}.vz-col .vz-b{position:absolute;left:0;right:0;margin:0 auto;max-width:26px;border-radius:3px 3px 0 0}.vz-col .vz-b.v-neg{border-radius:0 0 3px 3px}
.vz-col:hover{background:var(--card2)}.vz-cx{grid-column:2;display:flex;justify-content:space-between;font-size:11.5px;color:var(--mu)}.vz-rows.v-st.v-rw2{--rw:176px}.vz-rows.v-st.v-rn{--rw:76px}.vz-mx th{white-space:normal;max-width:76px;vertical-align:bottom}
.vz-two{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:4px 28px}.vz-two .vz-rows{--lw:128px}
.vz-note{flex:1;min-width:0;font-size:12.5px;color:var(--tx2);line-height:1.45}
.vz-bar{position:absolute;top:6px;height:12px}.vz-bar.v-l{border-radius:4px 0 0 4px}.vz-b.v-warn{background:var(--warn)}
.vz-d.v-ho{background:var(--card);box-shadow:inset 0 0 0 2px var(--tx2)}
.vz-mx td,.vz-mx th{text-align:center;padding:5px 3px}.vz-mx th{font-size:11.5px;font-weight:500;line-height:1.25}
.vz-mx td:first-child,.vz-mx th:first-child{text-align:left;padding-left:8px;white-space:nowrap}.vz-mx td.r,.vz-mx th.r{text-align:right;padding-right:8px;white-space:nowrap}
.vz-sg{display:inline-block;width:12px;height:12px;vertical-align:-1px;border-radius:50%;background:var(--vdn)}
.vz-sg.v-watch{background:var(--warn);border-radius:2px;transform:rotate(45deg) scale(.82)}
.vz-sg.v-ok{width:6px;height:6px;background:var(--axis);vertical-align:2px}.vz-sg.v-na{width:6px;height:2px;border-radius:0;background:var(--grid);vertical-align:4px}
.vz-cg{display:grid;grid-template-columns:92px minmax(0,1fr);gap:4px 10px;align-items:start;margin:6px 0}.vz-ct{font-size:12.5px;font-weight:600;padding-top:3px;white-space:nowrap}
.vz-cg .vz-chips{margin:0;min-width:0}.vz-cg .vz-chip{white-space:normal;border-radius:12px;min-width:0}
@media(min-width:900px){.vz-rows.v-2c{grid-template-columns:1fr 1fr;column-gap:32px}}
[data-vt]{cursor:default}[data-vt]:focus-visible{outline:2px solid var(--ac);outline-offset:2px}
@media(max-width:640px){.vz-r{grid-template-columns:minmax(0,1fr)}.vz-rows.v-st .vz-r{grid-template-columns:minmax(0,1fr) auto}
.vz-rows.v-st .vz-l{grid-column:1}.vz-rows.v-st .vz-rt{grid-column:2;grid-row:1}.vz-rows.v-st .vz-c{grid-column:1/-1}.vz-rows{gap:10px 0}.vz-ax .vz-l,.vz-ax .vz-rt{display:none}
.vz-grp{grid-template-columns:minmax(0,1fr)}.vz-rows.v-zb .vz-v{min-width:0}}
/* 12-23 text diet (SK: 「現在網站上很多文字..看了好累」): long explanatory paragraphs start at two lines and open on a tap.
   12-24: tables, lists and sections are no longer folded (SK: fewer words, never fewer numbers); their rules stay for FOLD_DATA.
   Nothing is removed from the page; html.dz-off (the 完整 button) shows everything as before. */
.dz-c{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;cursor:pointer;position:relative}
.dz-c.dz-n{-webkit-line-clamp:1}
.dz-c::after{content:"展開 ▾";position:absolute;right:0;bottom:0;padding:0 8px;border-radius:9px;font-size:11.5px;line-height:1.55;font-weight:600;color:var(--ac);background:var(--card2);border:1px solid var(--bd)}
html[lang="en"] .dz-c::after{content:"More ▾"}
.dz-c:focus-visible{outline:2px solid var(--ac);outline-offset:2px}
.dz-c.dz-o{display:block;overflow:visible;cursor:auto}.dz-c.dz-o::after{content:none}
.dz-h{display:none!important}
.dz-t{max-height:420px;overflow-y:hidden;position:relative}
.dz-t::after{content:"";position:absolute;left:0;right:0;bottom:0;height:56px;pointer-events:none;background:linear-gradient(180deg,transparent,var(--card))}
.dz-btn{display:inline-block;margin:6px 0 10px;padding:4px 12px;border-radius:999px;border:1px solid var(--bd);background:var(--card2);color:var(--ac);font:600 12.5px/1.5 inherit;cursor:pointer}
.dz-btn:hover{border-color:var(--ac)}li.dz-li{list-style:none;margin-left:-1.2em}.dz-blk{grid-column:1/-1;justify-self:start}
.dz-s{display:none!important}
h3.dz-sh{cursor:pointer;padding:9px 12px;margin:8px 0 0;border:1px solid var(--bd);border-radius:10px;background:var(--card2)}
h3.dz-sh::before{content:"▸ ";color:var(--ac)}h3.dz-sh.dz-so::before{content:"▾ "}h3.dz-sh:focus-visible{outline:2px solid var(--ac);outline-offset:2px}
h3.dz-sh.dz-so{margin-bottom:8px}
.dz-off .dz-s{display:revert!important}.dz-off h3.dz-sh{cursor:auto;padding:0;border:0;background:none;margin:revert}.dz-off h3.dz-sh::before{content:none}
li.dz-li{counter-increment:list-item 0}
.dz-off .dz-c{display:block;overflow:visible;cursor:auto}.dz-off .dz-c::after{content:none}.dz-off .dz-h{display:revert!important}
.dz-off .dz-t{max-height:none;overflow-y:visible}.dz-off .dz-t::after{content:none}.dz-off .dz-btn{display:none}
@media print{.dz-s{display:revert!important}h3.dz-sh::before{content:none}.dz-c{display:block;overflow:visible}.dz-c::after{content:none}.dz-h{display:revert!important}.dz-t{max-height:none;overflow-y:visible}.dz-t::after,.dz-btn{display:none}}
"""

# one delegated tooltip for every [data-vt] mark: "first line|second line"; pointer, tap and keyboard focus
JS = r"""
(function(){var tip=document.getElementById('tip'),on=false;if(!tip)return;
function put(t,x,y){tip.textContent='';t.dataset.vt.split('|').forEach(function(r,i){var e=document.createElement(i?'span':'b');e.textContent=r;if(i)e.style.display='block';tip.appendChild(e);});
 tip.style.display='block';var w=tip.offsetWidth,h=tip.offsetHeight;tip.style.left=Math.max(8,Math.min(window.innerWidth-w-8,x+14))+'px';tip.style.top=Math.max(8,y-h-12)+'px';on=true;}
function off(){if(on){tip.style.display='none';on=false;}}
function ptr(ev){var t=ev.target.closest&&ev.target.closest('[data-vt]');if(t)put(t,ev.clientX,ev.clientY);else off();}
document.addEventListener('pointermove',ptr);document.addEventListener('pointerdown',ptr);
document.addEventListener('focusin',function(ev){var t=ev.target.closest&&ev.target.closest('[data-vt]');if(!t)return;var r=t.getBoundingClientRect();put(t,r.left+r.width/2,r.top);});
document.addEventListener('focusout',off);window.addEventListener('scroll',off,{passive:true});})();
/* text diet: see the CSS note.  Works card by card when a card first comes into view, so hidden tabs cost nothing. */
(function(){var D=document,R=D.documentElement,KEY='wss_diet';
function get(){try{return localStorage.getItem(KEY);}catch(e){return null;}}
function set(v){try{localStorage.setItem(KEY,v);}catch(e){}}
function txt(off){var b=D.getElementById('dietBtn');if(b){var en=R.lang==='en';b.textContent=off?(en?'Full':'完整'):(en?'Brief':'精簡');b.setAttribute('aria-pressed',off?'false':'true');
 b.title=off?'現在顯示全部文字；按一下改成精簡（長段落、長表格先收起來）':'現在是精簡顯示；按一下改成顯示全部文字';}}
function mode(off){R.classList.toggle('dz-off',!!off);txt(off);}
mode(get()==='off');
var SKIP='details:not([open]),.rimp,.big2,.upd,.sub,.takeaways,.vz-lg,.fmctl,.sbox,[data-dz="off"]',BLK={rpt:3,ecard:6,guru:4};
/* 12-24 SK: 「所謂優化不是把看的數據變少，而是把文字濃縮成圖表」 -> tables, lists, report blocks and sections all stay in view;
   the diet only shortens long explanatory paragraphs.  FOLD_DATA=true brings the 12-23 folding back. */
var FOLD_DATA=false;
function inSkip(e,card){var p=e.closest(SKIP);return !!(p&&card.contains(p));}
function btn(label,en){var b=D.createElement('button');b.type='button';b.className='dz-btn';b.textContent=(R.lang==='en'&&en)?en:label;return b;}
function para(e){if((e.textContent||'').replace(/\s+/g,'').length<110)return;
 e.classList.add('dz-c');if(e.classList.contains('note'))e.classList.add('dz-n');
 if(e.offsetParent!==null&&e.scrollHeight<=e.clientHeight+3){e.classList.remove('dz-c','dz-n');return;}
 e.tabIndex=0;e.setAttribute('role','button');e.setAttribute('aria-expanded','false');}
function list(l){var li=[].filter.call(l.children,function(c){return c.tagName==='LI';});if(li.length<=6)return;
 var tail=l.getAttribute('data-dz')==='tail',keep=5,hid=tail?li.slice(0,li.length-keep):li.slice(keep);
 hid.forEach(function(x){x.classList.add('dz-h');});
 var w=D.createElement('li');w.className='dz-li';var b=btn((tail?'看更早的 ':'看其餘 ')+hid.length+' 則',(tail?'Show ':'Show ')+hid.length+(tail?' earlier':' more'));w.appendChild(b);
 if(tail)l.insertBefore(w,l.firstChild);else l.appendChild(w);
 b.addEventListener('click',function(){hid.forEach(function(x){x.classList.remove('dz-h');});w.remove();});}
function table(t){var n=t.tBodies.length?t.tBodies[0].rows.length:t.rows.length;if(n<=14&&!(t.offsetParent!==null&&t.offsetHeight>620))return;
 var box=t.parentElement;if(!box.classList.contains('scroll')){box=D.createElement('div');t.parentNode.insertBefore(box,t);box.appendChild(t);}
 if(box.dataset.dzDone)return;box.dataset.dzDone='1';box.classList.add('dz-t');
 var b=btn('顯示完整表格（'+n+' 列）','Show the whole table ('+n+' rows)');box.parentNode.insertBefore(b,box.nextSibling);
 b.addEventListener('click',function(){box.classList.remove('dz-t');b.remove();});}
function blocks(c){Object.keys(BLK).forEach(function(k){var seen=[];c.querySelectorAll('.'+k).forEach(function(e){var par=e.parentElement;if(seen.indexOf(par)>=0)return;seen.push(par);
  if(inSkip(e,c))return;var runs=[],cur=null;[].forEach.call(par.children,function(x){if(x.classList.contains(k)){if(!cur){cur=[];runs.push(cur);}cur.push(x);}else cur=null;});
  runs.forEach(function(kids){if(kids.length<=BLK[k]+1)return;
   var hid=kids.slice(BLK[k]);hid.forEach(function(x){x.classList.add('dz-h');});var b=btn('看其餘 '+hid.length+' 則','Show '+hid.length+' more');b.classList.add('dz-blk');par.insertBefore(b,hid[0]);
   b.addEventListener('click',function(){hid.forEach(function(x){x.classList.remove('dz-h');});b.remove();});});});});}
function dets(c){var d=[].filter.call(c.querySelectorAll('details[open]'),function(x){var up=x.parentElement.closest('details');return !(up&&c.contains(up));});
 if(d.length<3)return;d.slice(1).forEach(function(x){x.dataset.dzd='1';if(!R.classList.contains('dz-off'))x.open=false;});}
function secs(c){if(c.offsetParent===null||c.offsetHeight<1500)return;var ks=[].slice.call(c.children),hs=ks.filter(function(k){return k.tagName==='H3';});if(hs.length<3)return;
 var top=c.getBoundingClientRect().top;hs.forEach(function(h,i){if(i===0||h.getBoundingClientRect().top-top<700)return;
  var body=[],e=h.nextElementSibling;while(e&&e.tagName!=='H3'){if(!(e.tagName==='P'&&e.classList.contains('note')))body.push(e);e=e.nextElementSibling;}
  if(!body.length)return;h.classList.add('dz-sh');h.tabIndex=0;h.setAttribute('role','button');h.setAttribute('aria-expanded','false');body.forEach(function(x){x.classList.add('dz-s');});
  h._dz=body;});}
function sopen(h,on){if(!h._dz)return;var o=on===undefined?!h.classList.contains('dz-so'):on;h.classList.toggle('dz-so',o);h.setAttribute('aria-expanded',o?'true':'false');h._dz.forEach(function(x){x.classList.toggle('dz-s',!o);});}
function undiet(c){c.querySelectorAll('.dz-btn').forEach(function(b){b.click();});c.querySelectorAll('.dz-c:not(.dz-o)').forEach(open);c.querySelectorAll('.dz-sh').forEach(function(h){sopen(h,true);});
 c.querySelectorAll('details[data-dzd]').forEach(function(x){x.open=true;});}
/* One comparable column per table. Keep each original cell intact for search, translation and copy. */
function fieldCharts(card){
 function original(el){
   if(!el.querySelector('[data-zh]'))return (el.dataset.zh||el.textContent).trim();
   var copy=el.cloneNode(true);
   copy.querySelectorAll('[data-zh]').forEach(function(s){s.textContent=s.dataset.zh;});
   return copy.textContent.trim();
 }
 function word(el,zh,en){
   el.dataset.zh=zh;el.dataset.en=en;el.textContent=R.lang==='en'?en:zh;
 }
 // Build on the exact cells used for in-table bars, including the continuation of a long table.
 function insight(box,head,rows){
   var frame=D.createElement('details'),summary=D.createElement('summary'),grid=D.createElement('div'),
       plot=D.createElement('div'),aside=D.createElement('aside'),first=true;
   frame.className='vz-insight';grid.className='vf-grid';plot.className='vf-plot';aside.className='vf-aside';
   grid.append(plot,aside);frame.append(summary,grid);box.before(frame);
   function add(parent,tag,cls,zh,en){
     var node=D.createElement(tag);node.className=cls;
     if(zh!=null)word(node,zh,en||zh);
     parent.append(node);return node;
   }
   function jump(p){
     for(var el=p.td.parentElement;el;el=el.parentElement)if(el.tagName==='DETAILS')el.open=true;
     var td=p.td,tab=td.getAttribute('tabindex');
     td.classList.add('vf-focus');td.setAttribute('tabindex','-1');td.focus({preventScroll:true});
     td.scrollIntoView({block:'center',inline:'center'});
     td.addEventListener('blur',function(){
       td.classList.remove('vf-focus');
       if(tab===null)td.removeAttribute('tabindex');else td.setAttribute('tabindex',tab);
     },{once:true});
   }
   function rowLabel(td){
     var r=td.parentElement,cell=r.cells[0];
     if(/^#|^序號$/.test(original(head[0]))&&r.cells.length>1)cell=r.cells[1];
     var label=original(cell).replace(/\s+/g,' '),en=cell.querySelector('[data-en]');
     var pair=[label,cell.dataset.en||(en&&en.dataset.en)||label];
     // Descriptive columns such as horizon and industry can disambiguate repeated row names.
     for(var i=1;i<Math.min(3,r.cells.length);i++){
       if(!/^(?:之後|跟著動|期間|事件|產業|年期|公司|公司名稱|期限)$/.test(original(head[i])))continue;
       var sub=original(r.cells[i]);
       if(sub&&sub.length<38)pair=pair.map(function(name){return name+' · '+sub;});
     }
     return pair;
   }
   function dates(points){
     if(!/^(?:月份|日期|訊號月|交易日|資料日)$/.test(original(head[0])))return null;
     var seq=points.map(function(p){return p.label[0];});
     if(!seq.every(function(s,i){return !i||s>seq[i-1];})&&!seq.every(function(s,i){return !i||s<seq[i-1];}))return null;
     var seen=new Set(),monthly=/^\d{4}-\d\d$/.test(points[0].label[0]);
     for(var p of points){
       var s=p.label[0];
       if(!(monthly?/^\d{4}-\d\d$/:/^\d{4}-\d\d-\d\d$/).test(s))return null;
       var d=Date.parse(s+(monthly?'-01':''));
       if(!isFinite(d)||seen.has(d))return null;
       p.time=d;seen.add(d);
     }
     var ordered=points.slice().sort(function(a,b){return a.time-b.time;});
     // Dates can be irregular and are spaced by elapsed days. No line across a missing observation.
     return ordered;
   }
   function series(list,fmt,low,high){
     var ns='http://www.w3.org/2000/svg',start=list[0],end=list[list.length-1];
     function node(parent,tag,attrs){
       var n=D.createElementNS(ns,tag);
       Object.keys(attrs).forEach(function(k){n.setAttribute(k,attrs[k]);});parent.append(n);return n;
     }
     var svg=node(plot,'svg',{viewBox:'0 0 390 167',role:'group'});
     var read=add(plot,'div','vf-read');
     function label(x,y,anchor,s){
       node(svg,'text',{x:x,y:y,'text-anchor':anchor,'font-size':13,fill:'var(--tx2)'}).textContent=s;
     }
     var left=12,right=292;
     function y(v){return 130-112*(v-low)/(high-low);}
     function x(p){return left+(right-left)*(p.time-start.time)/(end.time-start.time);}
     [high,low].forEach(function(v){
       node(svg,'line',{x1:left,x2:right,y1:y(v),y2:y(v),stroke:'var(--bd)'});
       label(387,y(v)+4,'end',fmt(v));
     });
     if(low<0&&high>0)node(svg,'line',{x1:left,x2:right,y1:y(0),y2:y(0),stroke:'var(--mu)','stroke-dasharray':'4 3'});
     label(left,156,'start',start.label[0]);label(right,156,'end',end.label[0]);
     var intervals=list.slice(1).map(function(p,i){return p.time-list[i].time;}).sort(function(a,b){return a-b;});
     var limit=start.label[0].length===7?32*86400000:1.65*intervals[Math.floor((intervals.length-1)/2)];
     list.forEach(function(p,i){
       if(!i)return;
       var a=list[i-1];
       if(p.time-a.time>limit||Math.abs(p.row-a.row)!==1)return;
       node(svg,'line',{x1:x(a),y1:y(a.v),x2:x(p),y2:y(p.v),stroke:'var(--ac)','stroke-width':2});
     });
     list.forEach(function(p){
       var desc=p.label[0]+'　'+p.raw;
       var group=node(svg,'g',{class:'vf-point',role:'button',tabindex:0,'aria-label':desc});
       node(group,'circle',{cx:x(p),cy:y(p.v),r:3.8,fill:p.v<0?'var(--va2)':'var(--ac)'});
       node(group,'circle',{cx:x(p),cy:y(p.v),r:8,fill:'transparent'});
       function show(){read.textContent=desc;}
       group.addEventListener('pointerenter',show);group.addEventListener('focus',show);
       group.addEventListener('click',function(){show();jump(p);});
       group.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();jump(p);}});
       show();
     });
   }
   return function(f,changed){
     frame.hidden=!f;plot.replaceChildren();aside.replaceChildren();
     if(!f)return;
     var positions=new Map(rows.map(function(r,i){return [r,i];}));
     var points=f.cells.map(function(c){
       return {td:c[0],v:c[1],raw:c[2],label:rowLabel(c[0]),row:positions.get(c[0].parentElement)};
     });
     var n=points.length,ordered=dates(points),rank=points.slice().sort(function(a,b){return b.v-a.v;});
     var lo=rank[n-1],hi=rank[0],median=(rank[Math.floor(n/2)].v+rank[Math.floor((n-1)/2)].v)/2;
     var suffix=f.unit||head[f.index].dataset.vzUnit||((f.name.match(/（(億|億元|億美元|元|萬張|百萬美元|十億美元|百分點|張|人|股|口|年|天|%|倍)）$/)||[])[1]||'');
     function format(v){return v.toLocaleString('en-US',{maximumFractionDigits:4})+suffix;}
     var caption=ordered?'時間走勢':n>6?'最高與最低各 3 筆':'數值比較';
     var en=ordered?'Trend':n>6?'Top and bottom 3':'Comparison';
     word(summary,f.name+' · '+caption+'　'+n+' 筆',f.en+' · '+en+' · '+n+' values');
     if(first && (ordered || n>=8) && !card.querySelector('.vz-insight[open]'))frame.open=true;
     first=false;
     if(changed)frame.open=true;
     frame.ontoggle=null;
     if(!frame.open){
       frame.ontoggle=function(){if(frame.open){frame.ontoggle=null;render();}};
       return;
     }
     render();
     function render(){
       if(ordered){
         series(ordered,format,lo.v,hi.v);
         var a=ordered[0],b=ordered[n-1],delta=b.v-a.v;
         var diff=(delta>0?'+':'')+delta.toLocaleString('en-US',{maximumFractionDigits:4});
         add(aside,'strong','',b.label[0]+'　'+b.raw);
         add(aside,'div','',a.label[0]+' 為 '+a.raw+'，首末相差 '+diff+(suffix==='%'?' 個百分點':suffix)+'。',
            'From '+a.raw+' on '+a.label[0]+', a change of '+diff+(suffix==='%'?' pp':suffix)+'.');
         add(aside,'div','vf-copy','期間高點 '+hi.label[0]+'，低點 '+lo.label[0]+'。點圖可回到原表。',
             'High '+hi.label[0]+', low '+lo.label[0]+'. Select a point to find its row.');
       }else{
         var subset=n<=6?rank:rank.slice(0,3).concat(rank.slice(-3));
         var chars=Math.max.apply(null,subset.map(function(p){return p.raw.replace(/[^\x00-\x7F]/g,'xx').length;}));
         plot.style.setProperty('--vf-num',Math.max(48,8*chars+4)+'px');
         subset.forEach(function(p,i){
           var row=add(plot,'button','vf-row'+(i===3&&n>6?' vf-gap':''));
           row.type='button';row.title=p.label[0]+' · '+p.raw;
           add(row,'span','vf-label',p.label[0],p.label[1]);
           var track=add(row,'span','vf-track'+(f.signed?' vf-signed':''));
           var bar=add(track,'i',p.v<0?'vf-minus':'');
           var w=Math.abs(p.v)/f.max*(f.signed?50:100);
           bar.style.left=(f.signed?50-(p.v<0?w:0):0)+'%';bar.style.width=w+'%';
           add(row,'b','',p.raw);row.addEventListener('click',function(){jump(p);});
         });
         add(aside,'strong','','中位數 '+format(median),'Median '+format(median));
         var above=rank.filter(function(p){return p.v>median;}).length;
         var below=rank.filter(function(p){return p.v<median;}).length;
         if(f.signed){
           var positive=rank.filter(function(p){return p.v>0;}).length,negative=rank.filter(function(p){return p.v<0;}).length;
           add(aside,'div','',positive+' 筆為正，'+negative+' 筆為負，'+(n-positive-negative)+' 筆為 0。',
               positive+' positive, '+negative+' negative, '+(n-positive-negative)+' zero.');
         }else add(aside,'div','',above+' 筆高於中位數，'+below+' 筆低於中位數。',above+' above and '+below+' below the median.');
         var msg=f.signed?'中央為 0，藍色向右為正，橘色向左為負。':f.fixed?'以 0 到 100 為固定刻度。':'最長的一條代表本欄最高值。';
         var detail=f.signed?'Zero at center. Blue is positive, orange negative.':f.fixed?'Fixed scale from 0 to 100.':'The longest bar is the column maximum.';
         add(aside,'div','vf-copy',msg+'點選橫條可查看原始列。',detail+' Select a bar to find its row.');
       }
       if(rows.length>n)add(aside,'div','vf-copy','略過 '+(rows.length-n)+' 筆無數值資料。',(rows.length-n)+' missing values excluded.');
       var notes={
         '折溢價':['正值表示溢價，負值表示折價。','Positive means a premium, negative a discount.'],
         '毛利率':['圖中取當季毛利率，表內小字是與上季的差額。','Bars show the quarter. Smaller figures in the table show the change.'],
         '單季 EPS（元）':['圖中比較單季每股盈餘，小字保留上一季到本季的變化。','The chart compares quarterly earnings per share.'],
         '營業現金流':['同表單位為億元。負值表示營業活動淨流出。','Values in NT$100M. Negative means net operating outflow.'],
         '3 年最大回落':['離 0 越遠，這段期間的跌幅越深。','A larger distance from zero indicates a deeper drawdown.'],
         '回測 Brier':['此分數越小，機率預測與實際結果的平均平方差越小。','Lower scores mean a smaller mean squared probability error.']
       };
       if(Object.hasOwn(notes,f.name))add(aside,'div','vf-copy',notes[f.name][0],notes[f.name][1]);
     }

   };
 }
 function parseColumn(rows,th,index){
   var name=original(th).replace(/\s+/g,' '),unit=null,low=Infinity,high=-Infinity,cells=[];
   if(!name||/日期|序號|代碼|代號|編號|時間|年度|年份|排名|門檻值|^(?:#|期間|之後|期限|何時|月份|到期|距今|股號|股票|代碼|樣本期間)$/.test(name))return null;
   var plain=/^(?:歷史百分位|百分位|百分等級|歷史排名百分位|占比|樣本外 AUC|AUC|相關係數|下跌連動度|連動倍數|題數|家數|次數|檔數|人數|天數|季數|月數|近 [13] 年含息|1 年最大回落|事件天數|樣本數|受益人（萬）|本益比|股價淨值比|P\/S|PEG|警示數|改善中|轉弱中|票數|每次分鐘|一週分鐘|一週幾次)$/.test(name)||/（(?:億|億元|億美元|十億美元|百萬美元|元|萬元|股|張|萬張|萬人|人|bp|基點|倍|%|％)）$/.test(name);
   // Unitless values are eligible only when the column has a known quantitative meaning.
   plain=plain||/^(?:回補天數|突破那根收盤|現價|成交價|分析師數|下檔偏斜|回測 Brier|Brier|Brier 分數|近 \d+ 年百分位|年配息|連續(?:增配|配息)年數|(?:M |優先|平均綜合)?分數|相關（[^）]+）|相關|t 值|投信|外資|自營商(?:避險|自行)|淨新增|累計開戶人數|製造業 PMI|非製造業 NMI|經常性薪資|預定買回股數|預定轉讓)$/.test(name)||/（(?:百分點|美元|百萬港元|兆日圓|口|億股|年|天|分|人次)）$/.test(name);
   plain=plain||!!th.dataset.vzUnit||/^(?:F 分數|現在的標準分數|相似月份的標準分數|樣本|命中|誤報|億元|\d+ 年百分位)$/.test(name);
   for(var row of rows){
     var td=row.cells[index],primary=td.querySelector('[data-vz-primary]');
     if(!primary&&td.querySelector('div,br,small,sup,sub'))return null;
     var s=(primary||td).textContent.trim().replace(/−/g,'-').replace(/％/g,'%');
     if(!s||/^(?:—|–|-|N\/A|NA|無資料|暫缺|未揭露|未單獨揭露)$/i.test(s))continue;
     var m=s.match(/^([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(%|bp|倍|×|σ|億美元|億元|億股|萬股|億|萬張|張|家|檔|次|人|天|個月|口|R)?$/i);
     if(!m||(!m[2]&&!plain))return null;
     if((m[2]==='天'||m[2]==='個月')&&!/天數|月數|平均|中位數|隔多久申報/.test(name))return null;
     var u=m[2]||'',v=Number(m[1].replace(/,/g,''));
     if(!Number.isFinite(v)||(unit!==null&&unit!==u))return null;
     unit=u;low=Math.min(low,v);high=Math.max(high,v);cells.push([td,v,s]);
   }
   if(cells.length<3||low===high)return null;
   var fixed=low>=0&&high<=100&&/機率|比例|比率|百分位|占比|命中率|勝率|覆蓋率|上漲率|下跌率/.test(name);
   var en=th.querySelector('[data-en]');
   return {name:name,en:(th.dataset.en||(en&&en.dataset.en)||name),index:index,cells:cells,
           unit:unit,max:fixed?100:Math.max(Math.abs(low),Math.abs(high)),signed:low<0,fixed:fixed};
 }
 function enhance(t){
   if(t.dataset.vzFields||t.id||t.closest('.before,[data-no-fields]')||t.className.indexOf('vz-')!==-1||
      !t.tHead||t.tHead.rows.length!==1||t.tBodies.length!==1||t.querySelector('table,svg,button,input,select,[rowspan],[colspan],[data-vt]'))return;
   var head=Array.from(t.tHead.rows[0].cells),box=t.parentElement;
   if(!box.classList.contains('scroll')||head.length<2)return;
   var tables=[t],next=box.nextElementSibling;
   // fold_rows renders one logical dataset across two tables. They need one common scale.
   if(next&&next.matches('details.sgx')&&next.querySelector('summary')&&/^看其餘 /.test(next.querySelector('summary').textContent)){
     var extra=next.querySelector('table.mini');
     if(extra&&extra.tHead&&extra.tHead.textContent===t.tHead.textContent&&extra.tBodies.length===1&&!extra.querySelector('[colspan],[rowspan]'))tables.push(extra);
   }
   tables.forEach(function(table){table.dataset.vzFields='1';});
   var rows=tables.flatMap(function(table){return Array.from(table.tBodies[0].rows);});
   if(rows.length<3||rows.some(function(r){return r.cells.length!==head.length||r.querySelector('th');}))return;
   var fields=[];
   head.forEach(function(th,i){if(i){var f=parseColumn(rows,th,i);if(f)fields.push(f);}});
   if(!fields.length)return;
   var ctrl=D.createElement('div'),label=D.createElement('label'),title=D.createElement('span'),
       select=D.createElement('select'),hint=D.createElement('span'),shown=null;
   ctrl.className='vz-field';word(title,'圖表欄位','Chart column');
   label.append(title,select);ctrl.append(label,hint);
   fields.forEach(function(f,i){
     var o=D.createElement('option');o.value=String(i);word(o,f.name,f.en);select.appendChild(o);
   });
   var off=D.createElement('option');off.value='off';word(off,'只看數字','Numbers only');select.appendChild(off);
   box.before(ctrl);
   var draw=insight(box,head,rows);
   function paint(changed){
     if(shown)shown.cells.forEach(function(p){p[0].classList.remove('vz-cell','vz-neg','vz-center');p[0].style.removeProperty('--vz-size');});
     var f=shown=fields[select.value];
     draw(f,changed);
     ctrl.classList.toggle('vz-signed',!!(f&&f.signed));
     if(!f){word(hint,'','');return;}
     f.cells.forEach(function(p){
       var td=p[0];td.classList.add('vz-cell');td.classList.toggle('vz-neg',p[1]<0);td.classList.toggle('vz-center',f.signed);
       td.style.setProperty('--vz-size',(Math.abs(p[1])/f.max*(f.signed?50:100)).toFixed(3)+'%');
     });
     word(hint,f.signed?'表內短線左負右正，中央為 0':f.fixed?'表內短線固定刻度 0 至 100':'表內短線從 0 到本欄最大值',
               f.signed?'Table bars centered on zero':f.fixed?'Table bars · 0 to 100':'Table bars · zero to column maximum');
   }
   select.addEventListener('change',function(){
     paint(true);
     if(!shown){box.scrollLeft=0;return;}
     var r=head[shown.index].getBoundingClientRect(),b=box.getBoundingClientRect();
     if(r.left<b.left||r.right>b.right)box.scrollLeft+=r.left-b.left-(b.width-r.width)/2;
   });
   paint(false);
 }
 card.querySelectorAll('table.mini').forEach(enhance);
}
function card(c){if(c.dataset.dz)return;c.dataset.dz='1';
 fieldCharts(c);
 if(FOLD_DATA){dets(c);blocks(c);
  c.querySelectorAll('ul,ol').forEach(function(l){if(!inSkip(l,c))list(l);});
  c.querySelectorAll('table').forEach(function(t){if(!inSkip(t,c)&&!t.classList.contains('vz-heat'))table(t);});}
 c.querySelectorAll('p').forEach(function(e){if(!inSkip(e,c)&&!e.closest('table')&&!e.closest('li')&&!e.querySelector('input,select,button,textarea'))para(e);});if(FOLD_DATA)secs(c);}
function open(e){e.classList.add('dz-o');e.setAttribute('aria-expanded','true');e.removeAttribute('role');e.removeAttribute('tabindex');}
D.addEventListener('click',function(ev){var t=ev.target;if(t.id==='dietBtn'){var off=!R.classList.contains('dz-off');set(off?'off':'on');mode(off);D.querySelectorAll('details[data-dzd]').forEach(function(x){x.open=off;});return;}
 var sh=t.closest&&t.closest('.dz-sh');if(sh&&!R.classList.contains('dz-off')&&!t.closest('a,button,input,select')){sopen(sh);return;}
 if(t.closest&&t.closest('a,button,input,select,summary,label'))return;var e=t.closest&&t.closest('.dz-c:not(.dz-o)');
 if(e&&!R.classList.contains('dz-off')){var sel=window.getSelection&&String(window.getSelection());if(!sel)open(e);}});
function used(ev){var t=ev.target;if(t.closest('.vz-field')||!t.matches||!t.matches('input[type=search],input[type=text],select'))return;var c=t.closest('section.card');if(c){card(c);undiet(c);}}
D.addEventListener('input',used,true);D.addEventListener('change',used,true);
D.addEventListener('keydown',function(ev){if((ev.key==='Enter'||ev.key===' ')&&ev.target.classList&&ev.target.classList.contains('dz-sh')&&!R.classList.contains('dz-off')){ev.preventDefault();sopen(ev.target);return;}
 if((ev.key==='Enter'||ev.key===' ')&&ev.target.classList&&ev.target.classList.contains('dz-c')&&!ev.target.classList.contains('dz-o')){ev.preventDefault();open(ev.target);}});
function reveal(el){for(var e=el;e&&e!==D.body;e=e.parentElement){if(e.classList.contains('dz-h')){var l=e.parentElement,b=l&&l.querySelector(':scope>.dz-li .dz-btn');if(!b){b=e.previousElementSibling;while(b&&!b.classList.contains('dz-blk'))b=b.previousElementSibling;}if(b)b.click();else e.classList.remove('dz-h');}
  if(e.classList.contains('dz-t')){var nb=e.nextElementSibling;if(nb&&nb.classList.contains('dz-btn'))nb.click();else e.classList.remove('dz-t');}
  if(e.classList.contains('dz-c'))open(e);
  if(e.classList.contains('dz-s')){var h=e.previousElementSibling;while(h&&!h.classList.contains('dz-sh'))h=h.previousElementSibling;if(h)sopen(h,true);}
  if(e.tagName==='DETAILS'&&e.dataset.dzd)e.open=true;}}
function hash(){var id=decodeURIComponent((location.hash||'').slice(1));if(!id)return;var el=D.getElementById(id);if(!el)return;var c=el.closest('section.card');if(c)card(c);reveal(el);}
window.addEventListener('hashchange',hash);
function start(){var cs=D.querySelectorAll('section.card');
 if(!('IntersectionObserver' in window)){cs.forEach(card);hash();return;}
 var io=new IntersectionObserver(function(es){es.forEach(function(x){if(x.isIntersecting){io.unobserve(x.target);card(x.target);}});},{rootMargin:'600px 0px'});
 cs.forEach(function(c){io.observe(c);});hash();
 new MutationObserver(function(){txt(R.classList.contains('dz-off'));}).observe(R,{attributes:true,attributeFilter:['lang']});}
if(D.readyState==='loading')D.addEventListener('DOMContentLoaded',start);else start();})();
"""
