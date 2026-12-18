"""市場用錢押的機率卡（全方位風險分頁，2026-12-17 SK：「朝向華爾街金融分析情報預判的工具」）。
計算在 wsb/analytics/implied_dist.py（Cboe 選擇權整條報價曲線 → 到期價格的機率分布），這裡只排版。"""
from __future__ import annotations

from typing import Dict, List, Optional

from tools.sitekit import card, esc, fold_rows

HZ_ZH = {"7": "1 週", "30": "1 個月", "91": "3 個月", "182": "6 個月"}
MOVE_ZH = {"-0.20": "跌 20%", "-0.10": "跌 10%", "-0.05": "跌 5%", "+0.05": "漲 5%", "+0.10": "漲 10%"}

NOTE = ("怎麼算的：同一個到期日、所有履約價的選擇權價格合起來，就是市場對「到期那天價格會在哪裡」的一整條機率分布"
        "（賣權價格隨履約價變化的斜率 = 跌破那個價位的機率；交易台叫 Breeden–Litzenberger）。比只看 VIX 一個數字多了一件事："
        "跌的保險通常比漲的貴（偏斜），整條曲線會把它算進去。"
        "「目前位置」：標普與那指用最近到期選擇權的買賣權平價推回來的位置，台灣白天時 Cboe 夜盤還在交易，所以會比昨天現貨收盤新；"
        "其他標的用最新價。美股盤外個股與 ETF 沒有即時雙邊報價，改用 Cboe 依最後報價算的隱含波動率（標「收盤估值」）。"
        "機率都是「到期那天收在比目前位置低（高）多少以上」，不是途中碰到。"
        "重要：這是「風險中性」機率，裡面含大家願意多付的保險費，所以下跌機率通常比歷史真的發生的頻率高、上漲偏低；"
        "兩邊差距本身就是資訊（差距變大 = 市場比平常怕）。「歷史頻率」：過去 20 年任一天起算、同樣交易日數後的實際漲跌，"
        "「波動相近」只取當時 20 日實際波動落在同一個五分位的日子。門檻超出有報價的履約價範圍時標「外推」。"
        "每天記一筆，到期後用實際收盤對答案：市場的 90% 區間應該包住約九成的結果。來源：Cboe 延遲報價（約 15 分鐘）。"
        "統計描述，不是預測，也不是買賣建議。")


def _p(x: Optional[float], ext: bool = False) -> str:
    if x is None:
        return "—"
    s = "<0.5%" if x < 0.005 else f"{x * 100:.0f}%" if x >= 0.095 else f"{x * 100:.1f}%"
    return s + ('<sup class="muted">外推</sup>' if ext else "")


def _lvl(x: float, ref: float) -> str:
    big = ref >= 1000
    return f"{x:,.0f}" if big else f"{x:,.1f}" if ref >= 50 else f"{x:,.2f}"


def _chg(x: float, ref: float) -> str:
    return f"{(x / ref - 1) * 100:+.1f}%"


def _hist_cell(s: Dict, m: str) -> str:
    h = s.get("hist") or {}
    a = (h.get("all") or {}).get(m)
    same = (h.get("same") or {}).get(m) if h.get("same") else None
    if a is None:
        return '<td class="r muted">—</td>'
    return f'<td class="r">{_p(a)}' + (f'<div class="small muted">波動相近 {_p(same)}</div>' if same is not None else "") + "</td>"


def _row(r: Dict, h: str) -> str:
    s = r["hz"].get(h)
    if not s:
        return ""
    ref = r["ref"]
    ext = set(s.get("ext") or [])
    q = s["q"]
    lo90, mid, hi90 = q["0.05"], q["0.50"], q["0.95"]
    mode = '<div class="small muted">收盤估值</div>' if s.get("mode") == "cboe" else ""
    sk = "—" if s.get("skew") is None else "0.0" if abs(s["skew"]) < 0.05 else f'{s["skew"]:.1f}'
    cells = "".join(f'<td class="r">{_p(s["p"].get(m), m in ext)}</td>' for m in ("-0.10", "-0.05", "+0.05", "+0.10"))
    return (f'<tr><td class="nw"><b>{esc(r["name"])}</b><div class="small muted">{esc(s["day"][5:].replace("-", "/"))} 到期</div>{mode}</td>'
            f'<td class="r">{_lvl(ref, ref)}</td>'
            f'<td class="r">{_lvl(mid, ref)}<div class="small muted">{_chg(mid, ref)}</div></td>'
            f'<td class="r nw">{_chg(lo90, ref)}～{_chg(hi90, ref)}</td>'
            f'{cells}{_hist_cell(s, "-0.10")}{_hist_cell(s, "+0.10")}'
            f'<td class="r">{sk}</td></tr>')


HEAD = ('<tr><th>標的</th><th class="r">目前位置</th><th class="r">市場中位數</th><th class="r">90% 區間</th>'
        '<th class="r">跌 ≥10%</th><th class="r">跌 ≥5%</th><th class="r">漲 ≥5%</th><th class="r">漲 ≥10%</th>'
        '<th class="r">歷史：跌 ≥10%</th><th class="r">歷史：漲 ≥10%</th><th class="r">下檔偏斜</th></tr>')


def table(v: Dict, h: str) -> str:
    rows = [x for x in (_row(r, h) for r in v["rows"] if r["kind"] != "vix") if x]
    return fold_rows(rows, 10, HEAD, "檔")


def vix_block(v: Dict) -> str:
    r = next((x for x in v["rows"] if x["kind"] == "vix"), None)
    if not r:
        return ""
    out = []
    for h in ("30", "91", "182"):
        s = r["hz"].get(h)
        if not s:
            continue
        lv, ext = s.get("lv") or {}, set(s.get("ext") or [])
        out.append(f'<tr><td>{HZ_ZH[h]}<div class="small muted">{esc(s["day"][5:].replace("-", "/"))} 到期</div></td>'
                   f'<td class="r">{s["q"]["0.50"]:.1f}</td><td class="r">{s["q"]["0.05"]:.1f}～{s["q"]["0.95"]:.1f}</td>'
                   + "".join(f'<td class="r">{_p(lv.get(k), k in ext)}</td>' for k in ("<=15", ">=20", ">=30", ">=40")) + "</tr>")
    if not out:
        return ""
    head = ('<tr><th>期限</th><th class="r">中位數</th><th class="r">90% 區間</th><th class="r">≤15</th><th class="r">≥20</th>'
            '<th class="r">≥30</th><th class="r">≥40</th></tr>')
    return (f'<h3>VIX 到期時會在哪裡（目前 {r["spot"]:.1f}）</h3>'
            f'<div class="scroll"><table class="mini"><thead>{head}</thead><tbody>{"".join(out)}</tbody></table></div>'
            '<p class="small muted">VIX 選擇權跟的是 VIX 期貨，到期時結算，所以中位數常常和今天的 VIX 不一樣（期貨正價差＝市場預期恐慌會退）。</p>')


def lead(v: Dict) -> str:
    spx = next((r for r in v["rows"] if r["sym"] == "_SPX"), None)
    if not spx:
        return ""
    parts: List[str] = []
    for h in ("30", "91"):
        s = spx["hz"].get(h)
        if not s:
            continue
        hi = s.get("hist") or {}
        hist, same = hi.get("all") or {}, hi.get("same") or {}
        dn, up = s["p"].get("-0.10"), s["p"].get("+0.10")
        t = f'{HZ_ZH[h]}（{s["day"][5:].replace("-", "/")}）跌 10% 以上 {_p(dn)}、漲 10% 以上 {_p(up)}'
        if same.get("-0.10") is not None:
            t += f'（波動相近的歷史時期 {_p(same["-0.10"])}／{_p(same.get("+0.10"))}）'
        elif hist.get("-0.10") is not None:
            t += f'（歷史頻率 {_p(hist["-0.10"])}／{_p(hist.get("+0.10"))}）'
        parts.append(t)
    if not parts:
        return ""
    s = "一句話看懂：選擇權市場押的標普 500 機率——" + "；".join(parts) + "。"
    g = gaps(v)
    if g:
        x = g[0]
        word = "是歷史的" if x["ratio"] > 1 else "只有歷史的"
        base = "波動相近時期" if x.get("same") else "歷史"
        # 12-18: "標普 500" + "1 個月" printed as 「標普 5001 個月」; the label and the horizon need a separator
        s += (f' 市場跟歷史差最多的是{x["name"]}的「{HZ_ZH[x["h"]]}{MOVE_ZH[x["m"]]}以上」：市場 {_p(x["mkt"])}、{base} {_p(x["hist"])}，'
              f'{word} {x["ratio"]:.1f} 倍。')
    return s


def gaps(v: Dict) -> List[Dict]:
    from wsb.analytics import implied_dist as ID
    return ID.gaps(v)


def gap_block(v: Dict) -> str:
    g = gaps(v)
    if not g:
        return ""
    items = "".join(
        f'<li><b>{esc(x["name"])}</b> {HZ_ZH[x["h"]]}（{x["day"][5:].replace("-", "/")}）{MOVE_ZH[x["m"]]}以上：市場 {_p(x["mkt"])}、'
        f'{"波動相近時期" if x.get("same") else "歷史"} {_p(x["hist"])}（{x["ratio"]:.1f} 倍）</li>' for x in g)
    return ('<h3>選擇權跟歷史差最多的地方</h3><ul class="small">' + items + "</ul>"
            '<p class="small muted">優先跟「波動相近時期」比（當時 20 日實際波動和現在在同一個五分位，平靜的市場不拿去跟 2008、2020 比），'
            '日子不夠才用全部歷史。倍數 > 1：市場押的機率比歷史上真的發生的多（下跌那一側通常如此，是保險費）；< 1：市場比歷史樂觀或沒那麼在意。'
            '要看的是倍數跟平常比有沒有變。</p>')


def cal_block(v: Dict) -> str:
    cal = v.get("cal") or {}
    rows = []
    from wsb.analytics import implied_dist as ID
    for sym, name in ((u[0], u[2]) for u in ID.UNDER):
        for h in ("7", "30", "91", "182"):
            c = cal.get(f"{sym}:{h}")
            if not c or c["n"] < 5:
                continue
            rows.append(f'<tr><td>{esc(name)}</td><td>{HZ_ZH[h]}</td><td class="r">{c["n"]}</td>'
                        f'<td class="r">{c["in90"] / c["n"] * 100:.0f}%</td><td class="r">{c["in50"] / c["n"] * 100:.0f}%</td>'
                        f'<td class="r">{c["below_med"] / c["n"] * 100:.0f}%</td></tr>')
    days = v.get("days_logged") or 0
    if not rows:
        return (f'<p class="small muted">對答案：從 2026-12-17 開始每天記錄（已記 {days} 天）。每個到期日過了、累積 5 筆以上就會在這裡列出'
                '「市場的 90% 區間實際包住幾成」，最先出來的是 1 週期限。</p>')
    head = ('<tr><th>標的</th><th>期限</th><th class="r">已到期</th><th class="r">落在 90% 區間</th><th class="r">落在 50% 區間</th>'
            '<th class="r">收在中位數以下</th></tr>')
    return ('<h3>對答案：市場的分布準不準</h3>'
            f'<div class="scroll"><table class="mini"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table></div>'
            '<p class="small muted">分布準的話：90% 區間包住約 90%、50% 區間約 50%、中位數以下約 50%。區間包住太多 = 選擇權付太多保險；'
            '太少 = 市場低估了波動。每天的紀錄期限互相重疊，前幾個月的數字只是方向。</p>')


def sec_implied(eng=None) -> str:
    try:
        from wsb.analytics import implied_dist as ID
        v = ID.view(eng)
    except Exception:  # noqa: BLE001
        return ""
    if not v or not v["rows"]:
        return ""
    body = f'<p class="rimp big2"><b>{esc(lead(v))}</b></p>' if lead(v) else ""
    body += f'<h3>1 個月</h3>{table(v, "30")}<h3>3 個月</h3>{table(v, "91")}'
    more = "".join(f'<details><summary>{HZ_ZH[h]}</summary>{table(v, h)}</details>' for h in ("7", "182") if table(v, h))
    body += more + vix_block(v) + gap_block(v) + cal_block(v)
    body += ('<p class="small muted">下檔偏斜：同樣價外程度（約 25 delta）的賣權波動率減買權波動率，單位百分點；越大代表跌的保險相對越貴。'
             f'報價時間 {esc(v.get("fetched") or "")}。</p>')
    body += f'<p class="note">{NOTE}</p>'
    return card("市場用錢押的機率：選擇權算出來的漲跌分布", "Option-implied odds", body, "wide",
                sub="Cboe 選擇權整條報價曲線換算到期價格的機率，跟歷史實際頻率並排，每天記錄、到期對答案")
