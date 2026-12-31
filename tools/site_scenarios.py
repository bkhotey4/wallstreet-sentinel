"""多空情境劇本卡（全方位風險分頁，2026-12-17，SK 選 A～D 的 B）。計算在 wsb/analytics/scenarios.py，這裡只排版。"""
from __future__ import annotations

from typing import Dict, Optional

from tools.sitekit import card, esc
from wsb.data.freshness import close_word

TOPZH = {"bear": "悲觀", "bull": "樂觀"}
SRC = (("mkt", "市場（選擇權）"), ("hist", "歷史（波動相近）"), ("model", "本站壓力指數"))
NOTE = ("三個區間：3 個月後收在比今天低 10% 以上＝悲觀、高 10% 以上＝樂觀；12 個月用 ±15%。"
        "「市場」：標普選擇權整條報價曲線換算的機率（風險中性，含保險費，悲觀那一側通常偏高）；台指選擇權只有近月，所以台股沒有這一欄。"
        "「歷史（波動相近）」：過去 20 年、當時 20 日實際波動跟今天在同一個五分位的日子，之後同樣天數真的漲跌多少。"
        "「本站壓力指數」：壓力指數跟今天在同一區的日子，之後的實際漲跌；台股也用同一個全球壓力指數。"
        "12 個月的同一個五分位期間太少，放寬到上下相鄰的五分位（數字旁標 *）。不重疊的期間少於 5 段的格子不算。「本站綜合」＝有數字的幾欄等權平均，是透明的平均，不是擬合出來的模型。"
        "「典型落點」＝全部歷史裡落在那個情境的漲跌中位數。翻轉條件用同一套歷史算：條件變了，悲觀機率會變成多少。"
        "每天記一筆，到期用實際收盤對答案（三類 Brier 分數，越低越準，跟「一律報歷史平均」比）。統計描述，不是預測，也不是買賣建議。")


def _p(x: Optional[float]) -> str:
    return "—" if x is None else "<1%" if x < 0.01 else f"{x * 100:.0f}%"


def _lv(x: Optional[float], ref: float) -> str:
    return "—" if x is None else f"{x:,.0f}（{(x / ref - 1) * 100:+.0f}%）"


def _block(r: Dict) -> str:
    b = r["blend"]
    head = ('<tr><th>情境</th><th class="r">本站綜合</th>' + "".join(f'<th class="r">{z}</th>' for k, z in SRC)
            + '<th class="r">全部歷史</th><th class="r">典型落點</th></tr>')
    rng = {"bear": f'≤ {r["lo"] * 100:+.0f}%', "base": f'{r["lo"] * 100:+.0f}%～{r["hi"] * 100:+.0f}%', "bull": f'≥ {r["hi"] * 100:+.0f}%'}
    zh = {"bear": "悲觀", "base": "基本", "bull": "樂觀"}
    cls = {"bear": "dn", "base": "", "bull": "up"}
    body = ""
    for c in ("bull", "base", "bear"):
        legs = "".join(f'<td class="r">{_p((r["legs"].get(k) or {}).get(c))}{"*" if (r["legs"].get(k) or {}).get("wide") else ""}</td>'
                       for k, _z in SRC)
        body += (f'<tr><td class="{cls[c]}"><b>{zh[c]}</b><div class="small muted">{rng[c]}</div></td><td class="r"><b>{_p(b[c])}</b></td>'
                 f'{legs}<td class="r muted">{_p(r["base_rate"].get(c))}</td><td class="r">{_lv(r["lv"].get(c), r["ref"])}</td></tr>')
    flips = "".join(f'<li>{esc(f["what"])}：悲觀 {_p(f["now"])} → <b>{_p(f["bear"])}</b>、樂觀 → {_p(f["bull"])}</li>' for f in r["flips"])
    ctx = f'目前 {r["ref"]:,.0f}（{r["ref_day"][5:].replace("-", "/")} {close_word(r["sym"], r["ref_day"])}）'
    if r.get("ssi") is not None:
        ctx += f'，壓力指數 {r["ssi"]:.0f}（{r["zone"]} 區）'
    ctx += f'，20 日波動年化 {r["vol"]:.0f}%'
    if r.get("mkt_day"):
        ctx += f'，選擇權用 {r["mkt_day"][5:].replace("-", "/")} 到期'
    return (f'<h3>{esc(r["name"])}：{r["hz"]}後</h3><p class="small muted">{esc(ctx)}</p>'
            f'<div class="scroll"><table class="mini"><thead>{head}</thead><tbody>{body}</tbody></table></div>'
            + (f'<p class="small"><b>什麼會翻轉看法</b></p><ul class="small">{flips}</ul>' if flips else ""))


def lead(v: Dict) -> str:
    parts = []
    for r in v["rows"]:
        if r["sym"] == "^GSPC" or r["h"] == 91:
            b = r["blend"]
            top = max(("bear", "base", "bull"), key=lambda c: b[c])
            parts.append(f'{r["name"]} {r["hz"]}：樂觀 {_p(b["bull"])}、基本 {_p(b["base"])}、悲觀 {_p(b["bear"])}'
                         + ("" if top == "base" else f'（{TOPZH[top]}最高）'))
    s = "一句話看懂：本站綜合三方的情境機率——" + "；".join(parts) + "。"
    if v.get("rec") is not None:
        s += f' 紐約聯準會殖利率曲線模型：12 個月內美國衰退機率 {v["rec"]:.0f}%。'
    return s


def _mix_chart(v: Dict) -> str:
    """12-24 chart: the blended chance of the three scenarios for every index and horizon, one split bar each, so the four
    tables under it can be compared at a glance (the 12-month pair used to sit inside the fold only)."""
    from tools import viz as VZ
    bars = []
    for r in v["rows"]:
        b = r["blend"]
        if any(b.get(c) is None for c in ("bear", "base", "bull")):
            continue
        lo, hi = r["lo"] * 100, r["hi"] * 100
        parts = [(b["bear"] * 100, "dn", f"悲觀（跌 {abs(lo):.0f}% 以上）", _p(b["bear"])), (b["base"] * 100, "mid", "基本", _p(b["base"])),
                 (b["bull"] * 100, "up", f"樂觀（漲 {hi:.0f}% 以上）", _p(b["bull"]))]
        bars.append((f'<b>{esc(r["name"])}</b><div class="vz-sub">{r["hz"]}後・界線 {lo:+.0f}%／{hi:+.0f}%</div>', VZ.seg(parts, f'{r["name"]} {r["hz"]}後')))
    if len(bars) < 2:
        return ""
    return ('<h4>本站綜合：三種情境各有多少機率</h4>' + VZ.legend([("dn", "box", "▼ 悲觀"), ("mid", "box", "基本"), ("up", "box", "▲ 樂觀")]) + VZ.rows(bars))


def score_block(v: Dict) -> str:
    sc = v.get("score") or {}
    rows = []
    names = {r["sym"]: r["name"] for r in v["rows"]}
    for k, o in sc.items():
        if o["n"] < 5:
            continue
        sym, h = k.split(":")
        b = o["brier"]
        rows.append(f'<tr><td>{esc(names.get(sym, sym))}</td><td>{"3 個月" if h == "91" else "12 個月"}</td><td class="r">{o["n"]}</td>'
                    f'<td class="r">{o["top_hits"] / o["n"] * 100:.0f}%</td>'
                    + "".join(f'<td class="r">{b[x]:.2f}</td>' if b.get(x) is not None else '<td class="r">—</td>' for x in ("blend", "mkt", "hist", "model", "base"))
                    + "</tr>")
    if not rows:
        return (f'<p class="small muted">對答案：從 2026-12-17 開始每天記錄（已記 {v.get("days_logged", 0)} 天），'
                '3 個月的第一批在 2027 年 3 月中到期，之後這裡會列出每一方的分數。</p>')
    head = ('<tr><th>指數</th><th>期限</th><th class="r">已到期</th><th class="r">最高機率情境命中</th><th class="r">綜合</th>'
            '<th class="r">市場</th><th class="r">歷史</th><th class="r">壓力指數</th><th class="r">一律報歷史平均</th></tr>')
    return ('<h3>對答案（三類 Brier 分數，越低越準）</h3>'
            f'<div class="scroll"><table class="mini"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table></div>')


def sec_scenarios(eng) -> str:
    try:
        from wsb.analytics import scenarios as SC
        v = SC.view(eng)
    except Exception:  # noqa: BLE001
        return ""
    if not v:
        return ""
    body = f'<p class="rimp big2"><b>{esc(lead(v))}</b></p>' + _mix_chart(v)
    first = [r for r in v["rows"] if r["h"] == 91]
    later = [r for r in v["rows"] if r["h"] != 91]
    body += "".join(_block(r) for r in first)
    if later:
        body += '<details class="sgx"><summary>12 個月後</summary>' + "".join(_block(r) for r in later) + "</details>"
    body += score_block(v) + f'<p class="note">{NOTE}</p>'
    return card("多空情境劇本：標普與台股 3 個月、12 個月後的三種可能", "Bull / base / bear scenarios", body, "wide",
                sub="選擇權、波動相近的歷史、本站壓力指數三方各算一次再平均，附翻轉條件，每天記錄、到期對答案")
