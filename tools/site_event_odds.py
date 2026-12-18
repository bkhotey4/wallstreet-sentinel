"""重大事件的市場定價卡（財經日曆分頁，本週數據下面；2026-12-18）。計算在 wsb/analytics/event_odds.py。"""
from __future__ import annotations

from datetime import datetime
from typing import Dict, Optional
from zoneinfo import ZoneInfo

from tools.sitekit import card, esc
from wsb.analytics.event_odds import SAME

TPE = ZoneInfo("Asia/Taipei")
WD = "一二三四五六日"
NOTE = ("怎麼算：標普 500 每天都有選擇權到期，「事件前一天收盤到期」和「事件當天收盤到期」的總變異數相減，再扣掉中間平常日子的部分，"
        "就是市場給事件那一個交易日的波動。平常日子＝未來 45 天裡、中間沒有 FOMC／CPI／非農的相鄰到期日，取中位數。"
        "「市場押當天平均漲跌」不分方向，是日標準差 × 0.8（中位數是 × 0.67）；跟歷史比用中位數，因為一次極端日子會把平均拉高；「漲跌超過 1% 的機率」用常態近似，極端日子的機率會算得偏少。"
        "選擇權價格含保險費（風險中性），所以市場數字通常比歷史略高，這不代表市場一定猜錯。"
        "歷史：1995 年起與近 3 年，同類事件當天標普收盤對收盤的平均漲跌幅。"
        "公布前最後一次讀到的定價記一筆，公布後自動對答案；Brier 分數越低越準，跟「一律報近 3 年歷史比例」比。統計描述，不是投資建議。")


def _p(x: Optional[float]) -> str:
    return "—" if x is None else "<1%" if x < 0.01 else f"{x * 100:.0f}%"


def _when(t: str) -> str:
    d = datetime.fromisoformat(t).astimezone(TPE)
    return f'{d.month}/{d.day}（{WD[d.weekday()]}）{d.strftime("%H:%M")}'


def _row(r: Dict) -> str:
    m, rec, al = r.get("mkt"), r.get("recent") or {}, r.get("all") or {}
    if m:
        mk = f'<b>±{m["exp_abs"]:.2f}%</b><div class="small muted">中位數 ±{m["med_abs"]:.2f}%</div>'
        pr = f'{m["prem"]:.1f} 倍' if m["prem"] >= SAME else "跟平常差不多（市場沒有特別替這天加價）"
        p1 = _p(m["p1"])
        if m["n"] > 1:
            pr += f'（粗估：事件當天和前一天還沒有到期日，用 {m["from"][5:].replace("-", "/")}→{m["to"][5:].replace("-", "/")} {m["n"]} 天扣掉平常日推算，到期日掛牌後會變準）'
        if m.get("shared"):
            pr += f'（同一段還有 {"、".join(x[5:].replace("-", "/") for x in m["shared"])} 的事件，數字合在一起）'
    else:
        mk, pr, p1 = "—", "還沒有每天到期的選擇權可以拆", "—"
    h3 = (f'±{rec["mean"]:.2f}%<div class="small muted">中位數 ±{rec["med"]:.2f}%，{rec["n"]} 次</div>'
          if rec.get("mean") is not None else "—")
    ha = f'±{al["mean"]:.2f}%' if al.get("mean") is not None else "—"
    hb = f'{rec["big"]:.0f}%' if rec.get("big") is not None else "—"
    return (f'<tr><td><b>{esc(r["zh"])}</b><div class="small muted">{esc(_when(r["t"]))} 台北</div></td><td class="r">{mk}</td>'
            f'<td class="small">{esc(pr)}</td><td class="r">{h3}</td><td class="r muted">{ha}</td><td class="r">{p1}</td><td class="r">{hb}</td></tr>')


HEAD = ('<tr><th>事件</th><th class="r">市場押當天平均漲跌</th><th>比平常日子大幾倍</th><th class="r">近 3 年同類實際</th>'
        '<th class="r">1995 年起</th><th class="r">市場：漲跌 ≥1% 機率</th><th class="r">近 3 年 ≥1% 的比例</th></tr>')


def lead(v: Dict) -> str:
    rows = [r for r in v["rows"] if r.get("mkt")]
    if not rows:
        return "一句話看懂：未來 7 週的重大事件還沒有可以拆開的選擇權定價。"
    r = rows[0]
    m, rec = r["mkt"], r.get("recent") or {}
    s = (f'一句話看懂：下一個重大事件是 {_when(r["t"])} 的{r["zh"]}，標普選擇權押當天平均漲跌 ±{m["exp_abs"]:.2f}%'
         f'（平常一天約 ±{m["base_abs"]:.2f}%，{"是平常的 " + format(m["prem"], ".1f") + " 倍" if m["prem"] >= SAME else "市場沒有特別替這天加價"}）')
    if rec.get("med") is not None:                      # medians: one extreme day (e.g. a 6 % jobs day) drags a 3-year mean
        diff = m["med_abs"] / rec["med"]
        s += (f'；跟近 3 年同類事件比（都看中位數：市場 ±{m["med_abs"]:.2f}%、實際 ±{rec["med"]:.2f}%），'
              f'{"市場押得比較大" if diff > 1.15 else "市場押得比較小" if diff < 0.87 else "差不多"}')
    s += "。"
    big = max(rows, key=lambda x: x["mkt"]["prem"])
    if big is not r and big["mkt"]["prem"] > 1.3:
        s += (f' 未來 7 週市場最在意的是 {_when(big["t"])} 的{big["zh"]}（平常日子的 {big["mkt"]["prem"]:.1f} 倍'
              + ("，粗估" if big["mkt"]["n"] > 1 else "") + "）。")
    return s


def score_block(st: Dict) -> str:
    if not st.get("n"):
        return (f'<p class="small muted">對答案：從 2026-12-18 開始記錄，第一個事件公布後就會出現（等待公布 {st.get("pending", 0)} 個）。</p>')
    hb = f'，「一律報近 3 年歷史比例」是 {st["brier_hist"]:.2f}' if st.get("brier_hist") is not None else ""
    li = "".join(f'<li>{esc(x["day"][5:].replace("-", "/"))} {esc(x["key"].upper())}：市場押 ±{x["exp_abs"]:.2f}%，實際 {x["act"]:+.2f}%</li>'
                 for x in st.get("recent") or [])
    return (f'<p class="small"><b>對答案：已公布 {st["n"]} 個事件。</b>實際平均漲跌 ±{st["act_abs"]:.2f}%，市場平均押 ±{st["exp_abs"]:.2f}%'
            f'（實際 ÷ 市場 {st["ratio"]:.2f}），{st["beat"]} 次動得比市場押的大。「漲跌 ≥1%」機率 Brier {st["brier"]:.2f}{hb}（越低越準）。</p>'
            f'<ul class="small">{li}</ul>')


def sec_event_odds(eng) -> str:
    try:
        from wsb.analytics import event_odds as EO
        v = EO.view(eng)
    except Exception:  # noqa: BLE001
        return ""
    if not v:
        return ""
    body = f'<p class="rimp big2"><b>{esc(lead(v))}</b></p>'
    if v["rows"]:
        body += f'<div class="scroll"><table class="mini"><thead>{HEAD}</thead><tbody>{"".join(_row(r) for r in v["rows"])}</tbody></table></div>'
    body += score_block(v.get("stats") or {}) + f'<p class="note">{NOTE}</p>'
    return card("重大事件的市場定價：FOMC、CPI、非農當天，選擇權押會動多大", "Event-day implied moves", body, "wide",
                sub="標普每天到期的選擇權拆出事件那一天的波動，跟過去同類事件實際動多大並排，公布後自動對答案")
