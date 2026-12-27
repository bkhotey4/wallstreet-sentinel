"""每日總經情勢 and 一個月預判 (top of 總覽).
- 每日總經情勢: research_feed/macro_voice.json holds a spoken-style script from a daily cloud routine; the build turns it
  into market/macro.mp3 and the card plays it.  Without audio the card still shows the script.
- 一個月預判: research_feed/forecast.json, written by a cloud routine twice a week: dated calls with a probability and a
  measure, each scored afterwards, plus what this season's reports say about next quarter.
Static content: the routines commit the JSON and the site shows it as written."""
from __future__ import annotations

import asyncio
import hashlib
import html
import re
import json
import os
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional

from tools.sitekit import card, guard_safe, tpe_today
from tools import feedcheck as FC, viz as VZ

log = logging.getLogger(__name__)
FILE = Path(__file__).resolve().parents[1] / "research_feed" / "forecast.json"   # public repo only
TREND = {"上修": "up", "下修": "dn"}
VOICE = "zh-TW-HsiaoChenNeural"
AUDIO = {"v": ""}            # set by make_audio when market/macro.mp3 was written for this build


def _json(f: Path) -> Dict:
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return FC.scrub(d) if isinstance(d, dict) else {}       # AI quotes of the headline closes checked against ours


def load() -> Dict:
    return _json(FILE)


def voice() -> Dict:
    return _json(FILE.with_name("macro_voice.json"))


def _e(x) -> str:
    return html.escape(guard_safe(str(x if x is not None else "")))


def _src(xs) -> str:
    out = []
    for s in xs or []:
        if not isinstance(s, dict):
            continue
        u = str(s.get("url") or "")
        name = _e(s.get("name") or "來源")
        out.append(f'<a href="{html.escape(u)}" target="_blank" rel="noopener noreferrer">{name}</a>' if u.startswith("https://") else name)
    return "、".join(out)


def make_audio(dest: Path) -> None:
    """market/macro.mp3 from the daily script; a failure only means the card shows text."""
    AUDIO["v"] = ""
    script = guard_safe(str(voice().get("script") or "")).strip()
    if not script:
        return
    try:
        import edge_tts
        dest.mkdir(parents=True, exist_ok=True)
        job = lambda: asyncio.run(edge_tts.Communicate(script, VOICE).save(str(dest / "macro.mp3")))   # noqa: E731
        with ThreadPoolExecutor(1) as pool:   # its own thread: the site build already runs inside an event loop
            pool.submit(job).result(timeout=180)
        AUDIO["v"] = hashlib.sha1(script.encode("utf-8")).hexdigest()[:10]
    except Exception:  # noqa: BLE001
        log.exception("macro audio failed")


def voice_history(x: Dict, keep: int = 24) -> List[Dict]:
    """Every edition the build has seen (the routines overwrite macro_voice.json), newest first. Kept in data_cache/econ_* so
    the Actions cache carries it between builds; the current file is added when its `updated` is new."""
    try:
        from wsb.config import DATA_DIR
        f = DATA_DIR / "econ_voice_hist.json"
        hist = json.loads(f.read_text(encoding="utf-8")).get("items", []) if f.exists() else []
    except Exception:  # noqa: BLE001
        return [x]
    seen = {h.get("updated") for h in hist}                # editions published before the archive existed (public repo seed)
    hist = sorted(hist + [h for h in (_json(FILE.with_name("macro_voice_hist.json")).get("items") or []) if h.get("updated") not in seen],
                  key=lambda h: str(h.get("updated") or ""), reverse=True)
    if x.get("updated") and not any(h.get("updated") == x["updated"] for h in hist):
        hist = ([{k: x.get(k) for k in ("updated", "date", "edition", "one", "script", "regions", "bonds", "reads", "outlook")}] + hist)[:keep]
        try:
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps({"items": hist}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
        except Exception:  # noqa: BLE001
            pass
    return hist


def _paras(x: Dict) -> str:
    return "".join(f"<p>{_e(p)}</p>" for p in str(x.get("script") or "").split("\n") if p.strip())


def _one_split(text):
    """12-22 (SK: 「或許這樣不用那麼多文字」): the first sentence stays on the card, the rest of the paragraph folds under one
    line that names what is inside (the same bold 「標籤：」 heads as before)."""
    sents = [x.strip() for x in re.split(r"(?<=。)", str(text or "")) if x.strip()]
    if len(sents) < 4:
        return _one_lines(text), "", []
    rest, heads = [], []
    for x in sents[1:]:
        m = re.match(r"^([^。：，]{1,14})：(.+)$", x)
        if m:
            heads.append(m.group(1))
        rest.append(f"<b>{_e(m.group(1))}：</b>{_e(m.group(2))}" if m else _e(x))
    return f"<b>一句話看懂：{_e(sents[0])}</b>", "<br>".join(rest), heads


def _one_lines(text) -> str:
    """一句話看懂 as one line per sentence (user 11-25: 「#01-06 的一句話看懂，是否能作換行?」): the first sentence stays bold,
    each later sentence starts on its own line, and a short 「標籤：」 at its start is bold so the eye can scan the paragraph."""
    sents = [x.strip() for x in re.split(r"(?<=。)", str(text or "")) if x.strip()]
    if not sents:
        return "<b>一句話看懂：</b>"
    out = [f"<b>一句話看懂：{_e(sents[0])}</b>"]
    for x in sents[1:]:
        m = re.match(r"^([^。：，]{1,14})：(.+)$", x)
        out.append(f"<b>{_e(m.group(1))}：</b>{_e(m.group(2))}" if m else _e(x))
    return "<br>".join(out)


def _ed_pill(ed: str) -> str:
    return f'<span class="pill{" warn" if ed == "加班" else ""}">{_e("🚨 緊急加班" if ed == "加班" else ed)}</span> ' if ed else ""


REGIONS = ("台灣", "香港", "日本")


def _part(x: Dict) -> str:
    """One region / the bond section: a lead sentence, the reasoning, its sources."""
    if not isinstance(x, dict) or not (x.get("one") or x.get("text")):
        return ""
    paras = "".join(f'<p class="small">{_e(p)}</p>' for p in str(x.get("text") or "").split("\n") if p.strip())
    src = _src(x.get("src"))
    return (f'<p class="small"><b>{_e(x.get("one"))}</b></p>{paras}'
            + (f'<p class="small muted">來源：{src}</p>' if src else ""))


def _regions(x: Dict) -> str:
    """亞洲三地與美債 (2026-11-21, user: 「每日總經是不是少了台股／港股跟日股總經的分析…美債也可以分析一下」).
    Written by the same routine as the script; a missing region is said, never filled in by the build."""
    rg = {str(r.get("name") or ""): r for r in (x.get("regions") or []) if isinstance(r, dict)}
    parts = [(n, _part(rg.get(n) or {})) for n in REGIONS] + [("美債", _part(x.get("bonds") or {}))]
    have = [(n, h) for n, h in parts if h]
    if not have:
        return ""
    miss = [n for n, h in parts if not h]
    return (f'<details class="sgx"><summary>台灣・香港・日本・美債（{len(have)} 段）</summary>'
            + "".join(f'<h3>{_e(n)}</h3>{h}' for n, h in have)
            + (f'<p class="small muted">這班沒有寫：{"、".join(miss)}。</p>' if miss else "") + "</details>")


def _reads(x: Dict) -> str:
    """The full articles this edition actually read (user 11-21: 不要只讀標題…這樣就很像記者).  Fewer than two = said plainly."""
    rs = [r for r in (x.get("reads") or []) if isinstance(r, dict) and r.get("title") and r.get("gist")]
    if not rs:
        return ('<p class="small muted">⚠ 這班沒有附上讀過的原文，裡面說的「原因」只根據標題與行情時間，可信度較低。</p>'
                if x.get("script") else "")
    items = "".join(
        f'<li><b>{_e(r.get("src"))}</b>・' + (f'<a href="{html.escape(str(r["url"]))}" target="_blank" rel="noopener noreferrer">{_e(r["title"])}</a>'
                                              if str(r.get("url") or "").startswith("https://") else _e(r["title"]))
        + f'<br>內文重點：{_e(r["gist"])}' + (f'<br><span class="muted">標題沒說的／說過頭的：{_e(r["gap"])}</span>' if r.get("gap") else "") + "</li>"
        for r in rs)
    warn = '<p class="small muted">⚠ 只讀了 1 篇原文，原因判斷可信度較低。</p>' if len(rs) < 2 else ""
    return f'<details class="sgx"><summary>這班讀過的原文（{len(rs)} 篇）</summary><ul class="small">{items}</ul>{warn}</details>'


HORIZONS = ("未來一週", "一到三個月", "半年到一年")


_LINE = re.compile(r"(跌破|失守|低於|站上|突破|高於)\s*([\d,]{4,})")


def crossed(paths, q, updated: str, zh: str = "台股加權") -> str:
    """A scenario's own line (「跌破 37,500」「站上 41,000」) that the index has already crossed: say so beside the odds.
    12-11: the index was at 36,800 while the page still read 「跌破 37,500 27%」, written the afternoon before."""
    px = (q or {}).get("price")
    if not isinstance(px, (int, float)) or px != px or str(q.get("asof") or "")[:10] < str(updated or "")[:10]:
        return ""
    for p in paths or []:
        m = _LINE.search(str(p.get("name") or ""))
        if not m:
            continue
        lv = float(m.group(2).replace(",", ""))
        down = m.group(1) in ("跌破", "失守", "低於")
        if (px < lv) if down else (px > lv):
            return (f'<p class="small"><span class="pill warn">已經發生</span> {zh}最新 {px:,.0f} 點（{_e(str(q.get("asof"))[5:10])}），'
                    f'已經{"低" if down else "高"}於 {lv:,.0f}。上面的機率是 {_e(str(updated)[:16])} 寫的，這段行情還沒算進去，等下一次更新。</p>')
    return ""


def tw_now(eng) -> Dict:
    try:
        return eng.market.q("^TWII") or {}
    except Exception:  # noqa: BLE001  (no engine in tests)
        return {}


def _paths_line(f: Path, label: str, q: Dict = None) -> str:
    """The scenario probabilities the forecast cards currently show, so the outlook text can't drift from them."""
    d = _json(f)
    ps = [x for x in d.get("paths") or [] if isinstance(x, dict) and x.get("name")]
    if not ps:
        return ""
    when = str(d.get("updated") or "")[:16]
    stale = ""
    try:
        from datetime import datetime, timedelta, timezone
        # `updated` is written in Taipei time; the cloud build runs in UTC, so compare in Taipei time (Gemini CODE-1, 11-29)
        now_tpe = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
        age = (now_tpe - datetime.strptime(when, "%Y-%m-%d %H:%M")).days
        if age >= 2:
            stale = f'<span class="muted">（{age} 天前的版本，之後的行情還沒算進去）</span>'
    except ValueError:
        pass
    return (f'<p class="small"><b>{label}</b>：' + "｜".join(f'{_e(x["name"])} <b>{_prob_text(x)}</b>' for x in ps)
            + f' <span class="muted small">{_e(when)}</span>{stale}</p>' + (crossed(ps, q, when) if q else ""))


def _outlook(x: Dict, eng=None) -> str:
    """接下來的總經 (2026-11-21, user: 「在每日總經中，也新增對未來總經的看法吧」): the edition's own view by horizon,
    what would change it, and the scenario probabilities of the two forecast cards beside it."""
    o = x.get("outlook") if isinstance(x.get("outlook"), dict) else {}
    # 11-21 later (user: 「台股未來看法與總經看法也加進去吧」): besides the global / US view, a 台灣總經 and a 台股 view
    groups = [("全球與美國總經", o)] + [(n, o.get(k)) for n, k in (("台灣總經", "tw_macro"), ("台股", "tw_market"),
                                                           ("香港：總經與港股", "hk"), ("日本：總經與日股", "jp"))]   # 港日 11-21 (「港股跟日股的想法也加進去吧」)
    body = ""
    for name, g in groups:
        if not isinstance(g, dict):
            continue
        hz = {str(h.get("name") or ""): h for h in (g.get("horizons") or []) if isinstance(h, dict) and h.get("text")}
        if not (g.get("one") or hz):
            continue
        txt = "".join(f'<p class="small"><b>{_e(n)}</b>：' + "<br>".join(_e(p) for p in str(hz[n]["text"]).split("\n") if p.strip()) + "</p>"
                      for n in HORIZONS if n in hz)
        chg = f'<p class="small"><b>什麼消息會讓這個看法改變：</b>{_e(g.get("change"))}</p>' if g.get("change") else ""
        body += f'<h3>{_e(name)}</h3><p class="small"><b>{_e(g.get("one"))}</b></p>{txt}{chg}'
    if not body:
        return ""
    src = _src(o.get("src"))
    paths = _paths_line(FILE, "美國一個月劇本") + _paths_line(FILE.with_name("tw_forecast.json"), "台股劇本", tw_now(eng))
    return (f'<details class="sgx"><summary>接下來的總經與股市（美國・台灣・香港・日本）：我的看法</summary>{body}'
            + (f'<div class="rpt">{paths}</div>' if paths else "")
            + (f'<p class="small muted">來源：{src}</p>' if src else "")
            + '<p class="note">看法是 AI 根據已公布的資料推論，會隨新數據修正；機率與到期對答案的題目在「一個月後的總經」與「台股總經展望」卡。不是預測保證。</p></details>')


def _entry(eng) -> str:
    """想進場前，可以從哪裡想 (11-21, user: 「每日總經是不是新增如果要入場，可以從哪裡思考？」)."""
    try:
        from tools import site_entry_think as ET
        return ET.block(eng)
    except Exception:  # noqa: BLE001
        log.exception("entry block failed")
        return ""


def _dash(eng) -> str:
    """Program-computed numbers and the next 72 hours under the AI script (11-18, user: 「每日總經可以再多補充的吧」)."""
    try:
        from tools import site_macro_dash as MD
        return MD.block(eng)
    except Exception:  # noqa: BLE001
        log.exception("macro dashboard failed")
        return ""


def sec_macro_voice(eng) -> str:
    x = voice()
    if not x.get("script"):
        return ""
    from tools import flow_guard as FG
    from wsb.data import tw_margin as TM

    try:
        final = FG.final_days()
    except Exception:  # noqa: BLE001
        final = {}

    def mfix(h, html):                  # 追繳線 against the rule in force on that edition's own day (11-25 slip: 130% for 120%)
        html = FG.fix_day(html, final)
        try:
            return FG.fix_margin(html, TM.floor_on(str(h.get("updated") or h.get("date") or "")[:10] or None))
        except Exception:  # noqa: BLE001
            return html
    earlier = [h for h in voice_history(x) if h.get("updated") != x.get("updated") and h.get("script")][:8]   # a day of editions
    player = (f'<audio controls preload="none" style="width:100%" src="market/macro.mp3?v={AUDIO["v"]}">你的瀏覽器不支援播放。</audio>' if AUDIO["v"] else "")
    prev = ""
    if earlier:
        prev = (f'<details class="sgx"><summary>前幾班（{len(earlier)} 班）</summary>'
                + "".join(f'<div class="rpt"><p>{_ed_pill(str(h.get("edition") or ""))}<span class="muted small">{_e(h.get("updated"))}</span><br>'
                          f'<b>{_e(h.get("one"))}</b></p><details class="sgx"><summary>看文字稿</summary>{mfix(h, _paras(h))}</details></div>' for h in earlier)
                + '<p class="small muted">語音只有最新一班；前幾班保留文字稿。</p></details>')
    body = (mfix(x, f'<p class="rimp big2">{_ed_pill(str(x.get("edition") or ""))}<b>一句話看懂：{_e(x.get("one"))}</b></p>{player}'
                    f'<details class="sgx"><summary>看文字稿</summary>{_paras(x)}</details>' + _regions(x) + _outlook(x, eng) + _reads(x))
            + _entry(eng) + _dash(eng) + prev
            + f'<p class="note">{_e(x.get("updated") or x.get("date"))} 雲端 AI 撰稿。固定班：早班 6:30（週一到週六，講前一晚美國）、平日午班 14:10、晚班 20:00、'
            f'有美國數據的晚上 21:45 數據班、週六 14:00、週日 20:00；另外每 3 小時（台北 1:30 起）掃一次行情與新聞，有變動才寫新一班，沒變動頁面不動。'
            f'語音由電腦合成。是對當下的解讀，不是預測保證。不構成投資建議。</p>')
    return card("每日總經情勢", "Daily macro", body, "wide", sub="用聽的，約兩三分鐘")


def _rows(xs, *keys) -> List[Dict]:
    return [x for x in xs or [] if isinstance(x, dict) and all(x.get(k) for k in keys)]


def _title(x: Dict) -> str:
    # Some editions supply just the full call. Keep the original fields for scoring.
    return _e(x.get("name") or x["call"])


def _prob(x: Dict) -> Optional[float]:
    try:
        p = float(x.get("prob"))
    except (TypeError, ValueError):
        return None
    return p if 0 <= p <= 100 else None


def _prob_text(x: Dict) -> str:
    return f'{_e(x["prob"])}%' if _prob(x) is not None else "—"


def _path_bars(paths: List[Dict]) -> str:
    if not paths:
        return ""
    bars = [{"label": _e(p["name"]), "v": _prob(p), "text": f'<b>{_prob_text(p)}</b>', "note": "未提供機率"}
            for p in paths]
    title = "三種走法" if len(paths) == 3 else "情境機率"
    return f'<p class="small"><b>{title}</b></p>' + VZ.hbars(bars, mx=100)


NOBASE = re.compile(r"查無|查不到|找不到|沒有(?:資料|數字|公布)|尚未公布|無資料")


def no_base(x: Dict) -> bool:
    """11-30 backlog (11-19 core-PCE call written with 「9 月核心 PCE 數字：查無」): a call whose own 「現在」 has no base number."""
    return bool(NOBASE.search(str(x.get("now") or "")))


NOBASE_TXT = "⚠️ 寫這題時沒有上一期的實際數字，機率的根據比較弱"


def _table(xs: List[Dict]) -> str:
    rows = []
    for x in xs:
        p = _prob(x)
        flag = f'<div class="small warn">{NOBASE_TXT}</div>' if no_base(x) else ""
        cells = f'<td><b>{_title(x)}</b></td><td>' if x.get("name") else '<td colspan="2">'
        rows.append(f'<tr>{cells}{_e(x["call"])}{flag}</td>'
                    f'<td class="r" data-col="機率">{_prob_text(x)}{VZ.probability(p / 100 if p is not None else None)}</td>'
                    f'<td class="r" data-col="到期">{_e(str(x.get("by") or "")[5:])}</td></tr>')
    return (f'<div class="scroll"><table class="mini vz-probs v-calls"><thead><tr><th>項目</th><th>預判</th>'
            f'<th class="r">機率</th><th class="r">到期</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def _why(xs: List[Dict]) -> str:
    return "".join(f'<p class="small"><b>{_title(x)}</b>：現在 {_e(x.get("now"))} {_e(x.get("why"))} 可能錯在：{_e(x.get("wrong"))} 算法：{_e(x.get("measure"))}</p>' for x in xs)


def _score(xs: List[Dict]) -> str:
    done = [x for x in xs if x.get("result") in ("對", "錯")]
    void = [x for x in xs if x.get("result") and x.get("result") not in ("對", "錯")]   # e.g. 無法判定: shown, never counted
    vrows = "".join(f'<p class="small"><b>{_title(x)}</b>（估 {_prob_text(x)}）<b>{_e(x["result"])}</b>（不計入成績）：{_e(x.get("note"))}</p>' for x in void)
    if not done:
        return (f'<p class="small"><b>過去成績</b>：還沒有可判定對錯的題目。</p><details class="sgx"><summary>看每一題結果</summary>{vrows}</details>') if void else ""
    hit = sum(x["result"] == "對" for x in done)
    ps = [p for x in done if (p := _prob(x)) is not None]
    avg = sum(ps) / len(ps) if ps else 0.0
    rows = "".join(f'<p class="small"><b>{_title(x)}</b>（估 {_prob_text(x)}）<b class="{"up" if x["result"] == "對" else "dn"}">{_e(x["result"])}</b>：{_e(x.get("note"))}</p>' for x in done)
    bars = VZ.hbars([{"label": "實際命中", "v": hit / len(done) * 100, "text": f"<b>{hit / len(done) * 100:.0f}%</b>", "sub": f"{len(done)} 題對 {hit} 題"},
                     {"label": "當時平均估的機率", "v": avg, "text": f"{avg:.0f}%", "kind": "mid"}], mx=100) if len(ps) == len(done) else ""
    summary = (f"，當時平均估 {avg:.0f}%，兩者越接近代表機率估得越準。" if bars else
               f"，其中 {len(ps)} 題有預估機率，平均估 {avg:.0f}%。" if ps else "，沒有可比較的預估機率。")
    return (f'<p class="small"><b>過去成績</b>：{len(done)} 題對 {hit} 題（{hit / len(done) * 100:.0f}%）{summary}</p>{bars}'
            f'<details class="sgx"><summary>看每一題結果</summary>{rows}{vrows}</details>')


def _num(v: float, pct: bool) -> str:
    return f"{v:.2f}%" if pct else (f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.2f}".rstrip("0").rstrip("."))


def range_groups(live: List[Dict], eng) -> tuple:
    """12-22: the level calls (「某資產在某天收在 A 到 B 之間」) as bands on one scale per asset, with where it trades now.
    Returns (groups for viz.ranges, the calls that are not level calls, [(name, due, side, level, now)] already outside)."""
    from wsb.analytics import forecast_score as FS
    try:
        from wsb.data import fred as FR
        restricted = FR.restricted
    except Exception:  # noqa: BLE001
        restricted = lambda sid: False  # noqa: E731
    by: Dict[str, Dict] = {}
    rest: List[Dict] = []
    for x in live:
        spec = FS.parse(x)
        if not spec or (spec["lo"] is None and spec["hi"] is None) or _prob(x) is None:
            rest.append(x)
            continue
        by.setdefault(spec["id"], {"spec": spec, "rows": []})["rows"].append((x, spec))
    groups, outside = [], []
    for sid, g in by.items():
        spec, pct = g["spec"], g["spec"]["unit"] == "bp"
        now, day = None, ""
        if getattr(eng, "market", None) is not None and not (spec["src"] == "fred" and restricted(sid)):   # licensed series: no raw value
            s = FS._series(spec, eng.market, getattr(eng, "fred", None))
            if len(s):
                now, day = float(s.iloc[-1]), s.index[-1].strftime("%m/%d")
        vals = [v for _x, sp in g["rows"] for v in (sp["lo"], sp["hi"]) if v is not None] + ([now] if now is not None else [])
        lo, hi = min(vals), max(vals)
        pad = (hi - lo) * 0.06 or abs(hi) * 0.05 or 1.0
        lo, hi = lo - (pad * 6 if any(sp["lo"] is None for _x, sp in g["rows"]) else pad), hi + (pad * 6 if any(sp["hi"] is None for _x, sp in g["rows"]) else pad)
        rows = []
        for x, sp in sorted(g["rows"], key=lambda t: t[1]["date"]):
            due = f'{sp["date"][5:7]}/{sp["date"][8:10]}'
            a, b = sp["lo"], sp["hi"]
            rng = (f"{_num(a, pct)}～{_num(b, pct)}" if a is not None and b is not None else f"{_num(b, pct)} 以下" if b is not None else f"{_num(a, pct)} 以上")
            k = (float(x["prob"]) - 50) / 40
            rows.append((due, a, b, k, f'{sp["zh"]}・{due} 到期|{rng}|估 {_prob_text(x)}' + ("|寫這題時沒有上一期的實際數字" if no_base(x) else ""),
                         "weak" if no_base(x) else ""))
            if now is not None and not FS.inside(sp, now):
                low = a is not None and now < a
                outside.append((sp["zh"], due, "下限" if low else "上限", _num(a if low else b, pct), _num(now, pct)))
        title = spec["zh"]
        if title == sid:                                   # a call filed under a ticker the name list above does not know (^TNX …)
            try:
                from wsb.config import SETTINGS
                title = str(SETTINGS.names().get(sid) or sid).replace("^", "")
            except Exception:  # noqa: BLE001
                title = str(sid).replace("^", "")
        groups.append({"title": title, "now": now, "now_txt": f"現在 <b>{_num(now, pct)}</b>" if now is not None else "",
                       "now_tip": f'現在|{_num(now, pct)}（{day}）' if now is not None else "", "lo": lo, "hi": hi,
                       "lo_txt": _num(lo, pct), "hi_txt": _num(hi, pct), "rows": rows})
    return groups, rest, outside


def sec_forecast(eng) -> str:
    d = load()
    calls = _rows(d.get("calls"), "call")
    if not calls:
        return ""
    try:                         # 12-08: past-due level calls (資產某天收在某範圍) are scored from the site's own quotes
        from wsb.analytics import forecast_score as FS
        if getattr(eng, "market", None) is not None:
            calls = FS.auto_score(calls, eng.market, eng.fred, tpe_today())
    except Exception:  # noqa: BLE001
        log.exception("forecast auto score failed")
    # 2026-11-16 (same root cause as the earnings preview): "live" = not scored AND not yet due.  A past-due call waiting for
    # its result must not keep sitting in the live table and push the newer calls down.
    today = tpe_today().isoformat()
    live = [x for x in calls if not x.get("result") and str(x.get("by") or "9999")[:10] >= today]
    overdue = [x for x in calls if not x.get("result") and str(x.get("by") or "9999")[:10] < today]
    paths = _rows(d.get("paths"), "name")
    nq = _rows((d.get("nextq") or {}).get("groups"), "name", "read")
    more = ("".join(f'<p class="small"><b>{_e(p["name"])}</b>：{_e(p.get("what"))}</p>' for p in paths)
            + "".join(f'<p class="small"><b>{_e(g["name"])}</b>：{_e(g["read"])} {_e(g.get("evidence"))}</p>' for g in nq)
            + _why(live) + (f'<p class="small muted">來源：{_src(d.get("sources"))}</p>' if d.get("sources") else ""))
    first, rest_txt, heads = _one_split(d.get("one"))
    groups, others, outside = [], live, []
    try:
        groups, others, outside = range_groups(live, eng)
    except Exception:  # noqa: BLE001
        log.exception("forecast range chart failed")
    chart = ""
    if groups:
        n = sum(len(g["rows"]) for g in groups)
        unknown = sum(len(g["rows"]) for g in groups if g["now"] is None)
        if outside:
            o = outside[0]
            word = (f'{n} 題區間題裡，現在的價位有 {len(outside)} 題在區間外：{o[0]} 現在 {o[4]}，{"低" if o[2] == "下限" else "高"}於 {o[1]} 到期那題的{o[2]} {o[3]}'
                    + (f"，另 {len(outside) - 1} 題" if len(outside) > 1 else "") + "。到期日的收盤才算答案。")
        elif unknown:
            word = f"{n} 題區間題裡，目前有報價可比的 {n - unknown} 題都在區間內。" if unknown < n else f"共 {n} 題區間題。"
            word += "到期日的收盤才算答案。"
        else:
            word = f"{n} 題區間題，現在的價位都還在區間裡。到期日的收盤才算答案。"
        if unknown:
            word += f" 有 {unknown} 題缺少可顯示的報價，暫不比較。"
        chart = (f'<p class="small"><b>{_e(word)}</b></p>'
                 + VZ.legend([("ac", "box", "預測區間（左邊是到期日，顏色越實估的機率越高）"), ("warn", "tick", "現在")]) + VZ.ranges(groups))
    # the 下一季 paragraph: one sentence on the card (the 「主線…」 one when there is one), the whole paragraph one tap away
    nq_txt = str((d.get("nextq") or {}).get("one") or "")
    nq_s = [x.strip() for x in re.split(r"(?<=。)", nq_txt) if x.strip()]
    nq_one, nq_more = _e(nq_txt), ""
    if len(nq_s) >= 3:
        nq_one = _e(next((x for x in nq_s if x.startswith("主線")), nq_s[0]))
        nq_more = VZ.fold("看下一季的完整說明", f'<p class="small">{_e(nq_txt)}</p>')
    chips = "".join(f'<span class="vz-chip">{_e(g["name"])} <b class="{TREND.get(g.get("trend"), "")}">'
                    f'{"▲ " if g.get("trend") == "上修" else "▼ " if g.get("trend") == "下修" else ""}{_e(g.get("trend"))}</b></span>' for g in nq)
    body = (f'<p class="rimp">{first}</p>'
            + (VZ.fold("看完整解讀" + (f'：{"、".join(heads[:6])}' if heads else ""), f'<p class="small">{rest_txt}</p>') if rest_txt else "")
            + _path_bars(paths) + chart
            + ((f'<p class="small"><b>其他題目</b>（經濟數據、聯準會等沒有每日報價的題目，或未提供機率）</p>' if groups else "") + _table(others) if others else "")
            + (f'<p class="small muted">另有 {len(overdue)} 題已到期、等對答案：{"、".join(_title(x) for x in overdue)}。</p>' if overdue else "")
            + (f'<p class="small"><b>下一季</b>：{nq_one}</p><div class="vz-chips">{chips}</div>{nq_more}' if nq else "")
            + _score(calls)
            + f'<details class="sgx"><summary>看依據{f"與全部 {len(live)} 題的文字" if groups else ""}</summary>{_table(live) if groups else ""}{more}</details>'
            + f'<p class="note">機率是 AI 的主觀判斷，{_e(d.get("updated"))} 更新，每週兩次，到期公開對答案。不構成投資建議。</p>')
    return card("一個月後的總經，與財報裡的下一季", "One month ahead", body, "wide")
