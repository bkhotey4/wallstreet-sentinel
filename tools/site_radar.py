"""全市場申報雷達卡（2026-12-10）：全部美股的 8-K 重大事件、內部人買賣、大股東、增資、委託書、外國公司公告、延遲申報。

使用者 12-10：「把上述都列進去吧~」「加入排成任務吧」。程式（wsb/data/filings_radar.py）每次建置讀 SEC 最新申報清單、分級；
重大件（嚴重 8-K、新 13D、委託書爭奪、追蹤池委託書）由「10-Q／10-K 深度體檢」同一個雲端排程讀原文寫結論
（research_feed/tenq_deep.json 裡 kind 不是 10-Q 的那些）。只描述公司交給 SEC 的文件，不是投資建議。"""
from __future__ import annotations

import logging
from typing import Dict, List

from tools.sitekit import T, card, esc, fold_items, fold_rows

log = logging.getLogger(__name__)
RADAR_KINDS = {"8-K", "13D", "委託書", "委託書爭奪"}


def _a(url: str, label: str) -> str:
    return f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}</a>' if url else esc(label)


def _b(v) -> str:
    return f"${v / 1e8:,.0f} 億" if v else "—"


def _co(r: Dict) -> str:
    star = " ⭐" if r.get("pool") else ""
    return (f'<td class="nw"><b>{esc(r.get("sym") or "")}</b>{star}'
            f'<div class="small muted">{esc((r.get("name") or "")[:36])}</div></td>')


def ai_items(fd: Dict) -> List[Dict]:
    xs = [x for x in fd.get("items") or [] if isinstance(x, dict) and x.get("kind") in RADAR_KINDS]
    xs.sort(key=lambda x: str(x.get("analyzed") or ""), reverse=True)
    return xs


def _ai(x: Dict) -> str:
    icon = {"警訊": "🔴", "留意": "🟡", "健康": "🟢"}.get(str(x.get("verdict") or ""), "⚪")
    fs = "".join(f'<li><b>{esc(f.get("area") or "")}</b>：{esc(f.get("text") or "")}</li>'
                 for f in (x.get("findings") or [])[:4] if isinstance(f, dict) and f.get("text"))
    return (f'<div class="rpt" data-q="{esc((str(x.get("sym")) + " " + str(x.get("name") or "")).lower())}">'
            f'<p><b>{icon} {esc(x.get("name") or x.get("sym"))}</b> <span class="muted small">{esc(x.get("sym"))}・'
            f'{_a(x.get("url") or "", str(x.get("form") or ""))}（{esc(x.get("filed") or "")}）・{esc(x.get("kind") or "")}</span></p>'
            f'<p>{esc(x.get("one") or "")}</p>' + (f'<ul class="small">{fs}</ul>' if fs else "")
            + (f'<p class="small"><b>接下來要看</b>：{esc(x["watch"])}</p>' if x.get("watch") else "") + "</div>")


def _events(rs: List[Dict]) -> str:
    rows = [f'<tr>{_co(r)}<td class="nw small">{_a(r.get("url") or "", str(r.get("form") or ""))}<br>{esc(r.get("date") or "")}</td>'
            f'<td class="small">{esc("、".join(r.get("what") or []))}</td><td class="r small">{_b(r.get("float"))}</td></tr>' for r in rs]
    return fold_rows(rows, 10, "<tr><th>公司</th><th>申報</th><th>重大事件（8-K 項目）</th><th>公眾持股市值</th></tr>", "則") if rows else ""


def _insiders(rs: List[Dict]) -> str:
    rows = [f'<tr>{_co(r)}<td class="small">{esc("；".join(r.get("why") or []))}</td>'
            f'<td class="nw small">{_a(r.get("url") or "", "最近一份")}<br>{esc(r.get("last") or "")}</td></tr>' for r in rs]
    return fold_rows(rows, 10, "<tr><th>公司</th><th>30 天內</th><th>申報</th></tr>", "家") if rows else ""


def _holders(act: List[Dict], upd: List[Dict], pas: List[Dict]) -> str:
    rows = [f'<tr>{_co(r)}<td class="small"><b>{esc(r.get("filer") or "")}</b>'
            + (f'（{r["pct"]:g}%）' if r.get("pct") else "") + (f'<div class="muted">{esc((r.get("purpose") or "")[:240])}</div>' if r.get("purpose") else "")
            + f'</td><td class="nw small">{_a(r.get("url") or "", "13D")}<br>{esc(r.get("date") or "")}</td></tr>' for r in act]
    out = fold_rows(rows, 8, "<tr><th>公司</th><th>新的大股東（13D，可能介入經營）與目的</th><th>申報</th></tr>", "份") if rows else ""
    urows = [f'<tr>{_co(r)}<td class="small">{esc(r.get("filer") or "")}' + (f'：{r["pct"]:g}%' if r.get("pct") is not None else "")
             + f'</td><td class="nw small">{_a(r.get("url") or "", "13D/A")}<br>{esc(r.get("date") or "")}</td></tr>' for r in upd]
    if urows:
        out += (f'<details class="sgx"><summary>{T(f"大股東持股更新（13D/A）{len(urows)} 份", "13D/A updates")}</summary>'
                + fold_rows(urows, 15, "<tr><th>公司</th><th>股東與最新持股比例</th><th>申報</th></tr>", "份") + "</details>")
    if pas:
        out += (f'<p class="small muted">被動持股 5% 以上（13G）一週內最多的：'
                + "、".join(f'{esc(x["sym"])} {x["n"]} 份' for x in pas[:12]) + "。</p>")
    return out


def _list(rs: List[Dict], head: str, what_col: bool = True, n: int = 8) -> str:
    rows = [f'<tr>{_co(r)}<td class="nw small">{_a(r.get("url") or "", str(r.get("form") or ""))}<br>{esc(r.get("date") or "")}</td>'
            + (f'<td class="small">{esc(r.get("what") or "")}</td>' if what_col else "") + f'<td class="r small">{_b(r.get("float"))}</td></tr>' for r in rs]
    return fold_rows(rows, n, head, "份") if rows else ""


# what each counted family is, in plain words (the keys are filings_radar's own)
FAM_ZH = {"4": "內部人買賣（Form 4）", "8-K": "重大事件（8-K）", "6-K": "外國公司公告（6-K）", "13D": "大股東（13D）", "13G": "被動大股東（13G）",
          "增資": "增資與發行", "委託書": "委託書", "NT": "延遲申報（NT）"}


def sec_radar(eng=None) -> str:
    from wsb.data import filings_radar as FR
    from wsb.data import tenq as TQ
    fd = TQ.feed()
    try:
        p = FR.public(done=TQ.done_accs(fd))
    except Exception:  # noqa: BLE001
        log.exception("filings radar public")
        return ""
    if not p.get("updated"):
        return ""
    reads = ai_items(fd)
    c = p.get("count7") or {}
    cnt = "、".join(f"{k} {v:,} 份" for k, v in sorted(c.items(), key=lambda x: -x[1]))
    ev, ins = p.get("events") or [], p.get("insiders") or []
    top_ev = [r for r in ev if (r.get("sev") or 0) >= 4]
    one = (f"過去 7 天，有股票代號的美國申報公司交了 {sum(c.values()):,} 份申報"
           + (f"；最嚴重的 8-K 有 {len(top_ev)} 則（{'、'.join(str(r.get('sym')) for r in top_ev[:5])}）" if top_ev else "")
           + (f"；內部人大額買進或多人同買 {sum(1 for r in ins if r.get('sev', 0) >= 3)} 家" if ins else "") + "。")
    from tools import viz as VZ
    week = ""
    if c:
        ordered = sorted(c.items(), key=lambda x: -x[1])
        tot = sum(c.values()) or 1
        week = (f'<h4>一週申報量：哪一種文件最多（共 {sum(c.values()):,} 份）</h4>'
                + VZ.hbars([{"label": esc(FAM_ZH.get(str(k), str(k))), "v": v, "kind": "ac", "text": f"{v:,} 份",
                             "tip": f"{k}|{v:,} 份，占 {v / tot * 100:.0f}%"} for k, v in ordered]))
    sec = []
    if reads:
        sec.append(f'<h3>{T("AI 讀完的重大申報", "AI reads")}</h3>' + fold_items([_ai(x) for x in reads], 6, "份"))
    if p.get("ai"):
        sec.append(f'<p class="small"><b>排隊等 AI 讀</b>：{len(p["ai"])} 份（'
                   + "、".join(f'{esc(x["sym"])} {esc(x["kind"])}' for x in p["ai"][:8]) + "）</p>")
    blocks = [("8-K 重大事件（破產、財報不可信賴、換會計師、下市通知、債務加速、資安、減損、控制權、重整、私募）", _events(ev)),
              ("內部人買賣（Form 4，公開市場）", _insiders(ins)),
              ("大股東（13D／13G）", _holders(p.get("activists") or [], p.get("holder_updates") or [], p.get("passive") or [])),
              ("增資與發行（S-1／S-3／424B）", _list(p.get("offerings") or [], "<tr><th>公司</th><th>申報</th><th>是什麼</th><th>公眾持股市值</th></tr>")),
              ("委託書（股東會、併購投票、委託書爭奪）", _list(p.get("proxies") or [], "<tr><th>公司</th><th>申報</th><th>是什麼</th><th>公眾持股市值</th></tr>")),
              ("延遲申報（NT）", _list(p.get("late") or [], "<tr><th>公司</th><th>申報</th><th>是什麼</th><th>公眾持股市值</th></tr>")),
              ("外國公司公告（6-K，一週內）", _list(p.get("foreign") or [], "<tr><th>公司</th><th>申報</th><th>公眾持股市值</th></tr>", False, 6))]
    for title, html in blocks:
        if html:
            sec.append(f"<h3>{esc(title)}</h3>{html}")
    body = (f'<p class="rimp big2"><b>{T("一句話看懂：" + one, "")}</b></p>'
            + week + "".join(sec)
            + f'<details class="sgx"><summary>{T("怎麼做的、限制", "Method & limits")}</summary>'
              '<p class="small"><b>程式（每小時，不花 AI 額度）</b>：讀 SEC「最新申報」清單，只留有股票代號的公司（含 OTC 與外國公司）。'
              '8-K 依項目編號分級；內部人申報（Form 4）逐份讀，只算公開市場買進與賣出，30 天內單人買進 ≥ 100 萬美元、3 位以上內部人同買、'
              '執行長／財務長／董事長賣出 ≥ 500 萬美元會標出（「事先排定計畫」＝10b5-1，賣出時間不是自己臨時決定的）；'
              '新的 13D 讀封面的持股比例與目的。增資、委託書、6-K、延遲申報列出來。</p>'
              '<p class="small"><b>AI（和 10-Q 深度體檢同一個每日排程，有新件才跑）</b>：追蹤池或公眾持股市值 ≥ 20 億美元的公司，'
              '嚴重 8-K（財報不可信賴、破產、債務加速、換會計師、資安、下市通知、控制權變動）、新的 13D、委託書爭奪，以及追蹤池公司的年度委託書，'
              '讀原文寫結論。</p>'
              '<p class="small"><b>限制</b>：機構季報（13F）每季八千多家、每份很大，全市場讀太重，只看「大師持股」那張卡；'
              '6-K 和委託書只列出來，AI 只讀上面說的那幾種；⭐＝追蹤池。</p></details>'
            + f'<p class="note">更新：{esc(p.get("updated") or "—")}。只描述公司交給美國 SEC 的文件，不是投資建議。</p>')
    return card("全市場申報雷達：8-K・內部人・大股東・增資・委託書（全部美股）", "Filings radar (all US listed)", body, "wide")
