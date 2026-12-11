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
from typing import Dict, List

from tools.sitekit import card, guard_safe, tpe_today
from tools import feedcheck as FC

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
    return html.escape(guard_safe(str(x or "")))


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
    return (f'<p class="small"><b>{label}</b>：' + "｜".join(f'{_e(x["name"])} <b>{_e(x.get("prob"))}%</b>' for x in ps)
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

    def mfix(h, html):                  # 追繳線 against the rule in force on that edition's own day (11-25 slip: 130% for 120%)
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


NOBASE = re.compile(r"查無|查不到|找不到|沒有(?:資料|數字|公布)|尚未公布|無資料")


def no_base(x: Dict) -> bool:
    """11-30 backlog (11-19 core-PCE call written with 「9 月核心 PCE 數字：查無」): a call whose own 「現在」 has no base number."""
    return bool(NOBASE.search(str(x.get("now") or "")))


NOBASE_TXT = "⚠️ 寫這題時沒有上一期的實際數字，機率的根據比較弱"


def _table(xs: List[Dict]) -> str:
    rows = "".join(f'<tr><td><b>{_e(x["name"])}</b></td><td>{_e(x["call"])}' + (f'<div class="small warn">{NOBASE_TXT}</div>' if no_base(x) else "")
                   + f'</td><td class="r">{_e(x.get("prob"))}%</td><td class="r">{_e(str(x.get("by") or "")[5:])}</td></tr>' for x in xs)
    return (f'<div class="scroll"><table class="mini"><thead><tr><th>項目</th><th>預判</th><th class="r">機率</th><th class="r">到期</th></tr></thead><tbody>{rows}</tbody></table></div>')


def _why(xs: List[Dict]) -> str:
    return "".join(f'<p class="small"><b>{_e(x["name"])}</b>：現在 {_e(x.get("now"))} {_e(x.get("why"))} 可能錯在：{_e(x.get("wrong"))} 算法：{_e(x.get("measure"))}</p>' for x in xs)


def _score(xs: List[Dict]) -> str:
    done = [x for x in xs if x.get("result") in ("對", "錯")]
    void = [x for x in xs if x.get("result") and x.get("result") not in ("對", "錯")]   # e.g. 無法判定: shown, never counted
    vrows = "".join(f'<p class="small"><b>{_e(x["name"])}</b>（估 {_e(x.get("prob"))}%）<b>{_e(x["result"])}</b>（不計入成績）：{_e(x.get("note"))}</p>' for x in void)
    if not done:
        return (f'<p class="small"><b>過去成績</b>：還沒有可判定對錯的題目。</p><details class="sgx"><summary>看每一題結果</summary>{vrows}</details>') if void else ""
    hit = sum(x["result"] == "對" for x in done)
    ps = [float(x["prob"]) for x in done if x.get("prob") is not None]
    avg = sum(ps) / len(ps) if ps else 0.0
    rows = "".join(f'<p class="small"><b>{_e(x["name"])}</b>（估 {_e(x.get("prob"))}%）<b class="{"up" if x["result"] == "對" else "dn"}">{_e(x["result"])}</b>：{_e(x.get("note"))}</p>' for x in done)
    return (f'<p class="small"><b>過去成績</b>：{len(done)} 題對 {hit} 題（{hit / len(done) * 100:.0f}%），當時平均估 {avg:.0f}%，兩者越接近代表機率估得越準。</p>'
            f'<details class="sgx"><summary>看每一題結果</summary>{rows}{vrows}</details>')


def sec_forecast(eng) -> str:
    d = load()
    calls = _rows(d.get("calls"), "name", "call")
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
    from datetime import date
    today = tpe_today().isoformat()
    live = [x for x in calls if not x.get("result") and str(x.get("by") or "9999")[:10] >= today]
    overdue = [x for x in calls if not x.get("result") and str(x.get("by") or "9999")[:10] < today]
    paths = _rows(d.get("paths"), "name")
    nq = _rows((d.get("nextq") or {}).get("groups"), "name", "read")
    pline = "｜".join(f'{_e(p["name"])} <b>{_e(p.get("prob"))}%</b>' for p in paths)
    nline = "｜".join(f'{_e(g["name"])} <b class="{TREND.get(g.get("trend"), "")}">{_e(g.get("trend"))}</b>' for g in nq)
    more = ("".join(f'<p class="small"><b>{_e(p["name"])}</b>：{_e(p.get("what"))}</p>' for p in paths)
            + "".join(f'<p class="small"><b>{_e(g["name"])}</b>：{_e(g["read"])} {_e(g.get("evidence"))}</p>' for g in nq)
            + _why(live) + (f'<p class="small muted">來源：{_src(d.get("sources"))}</p>' if d.get("sources") else ""))
    body = (f'<p class="rimp">{_one_lines(d.get("one"))}</p>'
            + (f'<p class="small">三種走法：{pline}</p>' if pline else "") + _table(live)
            + (f'<p class="small muted">另有 {len(overdue)} 題已到期、等對答案：{"、".join(_e(x["name"]) for x in overdue)}。</p>' if overdue else "")
            + (f'<p class="small"><b>下一季</b>：{_e((d.get("nextq") or {}).get("one"))}</p><p class="small">{nline}</p>' if nq else "")
            + _score(calls) + f'<details class="sgx"><summary>看依據</summary>{more}</details>'
            + f'<p class="note">機率是 AI 的主觀判斷，{_e(d.get("updated"))} 更新，每週兩次，到期公開對答案。不構成投資建議。</p>')
    return card("一個月後的總經，與財報裡的下一季", "One month ahead", body, "wide")
