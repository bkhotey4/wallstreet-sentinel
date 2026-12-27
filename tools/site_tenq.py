"""財報深度體檢卡：追蹤池 10-Q／10-K 逐家讀全文（2026-12-10）。

使用者 12-10：「我們有針對10-Q 做詳細分度分析嗎?? 不是只有輝達」→「做!! 並在每日排程去做掃描+深度分析+研究+結論」。
程式（wsb/data/tenq.py）每天掃描追蹤池最新一份 10-Q／10-K／20-F、抽出重點與警訊；雲端「10-Q／10-K 深度體檢」排程讀全文、
做外部研究，把結論寫進 research_feed/tenq_deep.json。這張卡上半是 AI 讀完的結論（每週一有一週彙整），下半是程式已經
掃到、還在排隊等 AI 讀的申報與程式先標的警訊。描述公司文件寫了什麼，不是投資建議。"""
from __future__ import annotations

import logging
from typing import Dict, List

from tools.sitekit import T, card, esc, fold_items, fold_rows

log = logging.getLogger(__name__)
VERDICT = {"警訊": ("🔴", 0), "留意": ("🟡", 1), "健康": ("🟢", 2)}
SHOW = 12


def _a(url: str, label: str) -> str:
    return f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}</a>' if url else esc(label)


def latest_items(fd: Dict) -> List[Dict]:
    """One read per company (the newest filing), worst verdict first, then newest read."""
    best: Dict[str, Dict] = {}
    for x in fd.get("items") or []:
        if not isinstance(x, dict) or not x.get("sym") or x.get("kind") not in (None, "", "10-Q"):   # radar reads: site_radar
            continue
        k = str(x["sym"])
        if k not in best or (str(x.get("filed") or ""), str(x.get("analyzed") or "")) > (str(best[k].get("filed") or ""), str(best[k].get("analyzed") or "")):
            best[k] = x
    out = list(best.values())
    out.sort(key=lambda x: str(x.get("analyzed") or ""), reverse=True)
    out.sort(key=lambda x: VERDICT.get(str(x.get("verdict") or ""), ("", 1))[1])
    return out


def _company_note(text: str) -> str:
    # Keep issuer commentary distinct from personal account labels. Quotes and sources are verbatim.
    return esc(text.replace("未實現損失", "尚未變現的帳面損失"))


def _item(x: Dict) -> str:
    icon = VERDICT.get(str(x.get("verdict") or ""), ("⚪", 1))[0]
    fs = []
    for f in (x.get("findings") or [])[:5]:
        if isinstance(f, dict) and f.get("text"):
            q = f' <span class="muted small">（{esc(f.get("where") or "")}{"：" + esc(f["quote"]) if f.get("quote") else ""}）</span>' if (f.get("where") or f.get("quote")) else ""
            fs.append(f'<li><b>{esc(f.get("area") or "")}</b>：{_company_note(f["text"])}{q}</li>')
    ch = "".join(f"<li>{_company_note(c)}</li>" for c in (x.get("changes") or [])[:4] if isinstance(c, str))
    rs = "".join(f'<li>{_company_note(r.get("text") or "")} <span class="small">{_a(r.get("url") or "", r.get("src") or "來源")}</span></li>'
                 for r in (x.get("research") or [])[:3] if isinstance(r, dict) and r.get("text"))
    fc = "".join(f'<li>{esc(r.get("flag") or "")}：{esc(r.get("read") or "")}</li>' for r in (x.get("flags_check") or [])[:4] if isinstance(r, dict))
    det = ""
    if ch or rs or fc:
        det = (f'<details class="sgx"><summary>{T("這一季改了什麼、外部研究、程式警訊對答案", "Changes, research, flag check")}</summary>'
               + (f'<p class="small"><b>和上一份比，改了什麼</b></p><ul class="small">{ch}</ul>' if ch else "")
               + (f'<p class="small"><b>外部研究</b></p><ul class="small">{rs}</ul>' if rs else "")
               + (f'<p class="small"><b>程式先標的警訊，讀完後的判斷</b></p><ul class="small">{fc}</ul>' if fc else "") + "</details>")
    return (f'<div class="rpt" data-q="{esc((str(x.get("sym")) + " " + str(x.get("name") or "")).lower())}">'
            f'<p><b>{icon} {esc(x.get("name") or x.get("sym"))}</b> <span class="muted small">{esc(x.get("sym"))}・'
            f'{_a(x.get("url") or "", str(x.get("form") or ""))}（期末 {esc(x.get("period") or "")}，{esc(x.get("filed") or "")} 申報）・'
            f'{esc(x.get("verdict") or "")}</span></p>'
            f'<p>{esc(x.get("one") or "")}</p>'
            + (f'<ul class="small">{"".join(fs)}</ul>' if fs else "")
            + (f'<p class="small"><b>下一份財報要看</b>：{esc(x["watch"])}</p>' if x.get("watch") else "")
            + det + "</div>")


def _week(w: Dict) -> str:
    if not w or not w.get("one"):
        return ""
    th = "".join(f'<li><b>{esc(t.get("name") or "")}</b>：{esc(t.get("read") or "")}'
                 + (f' <span class="muted small">（{esc("、".join(t.get("who") or []))}）</span>' if t.get("who") else "") + "</li>"
                 for t in (w.get("themes") or [])[:5] if isinstance(t, dict))
    wt = "".join(f"<li>{esc(s)}</li>" for s in (w.get("watch") or [])[:4] if isinstance(s, str))
    return (f'<div class="rimp"><p><b>{T("本週彙整", "This week")}（{esc(w.get("date") or "")}）：{esc(w["one"])}</b></p>'
            + (f"<ul class='small'>{th}</ul>" if th else "") + (f"<p class='small'><b>接下來要看</b></p><ul class='small'>{wt}</ul>" if wt else "") + "</div>")


def _queue_rows(q: Dict) -> str:
    rows = []
    for r in q.get("pending") or []:
        why = "；".join(r.get("why") or []) or "沒有程式警訊"
        rows.append(f'<tr><td class="nw"><b>{esc(r.get("zh") or r["sym"])}</b> <span class="muted small">{esc(r["sym"])}</span></td>'
                    f'<td class="nw small">{_a(r.get("url") or "", str(r.get("form") or ""))}<br>{esc(r.get("filed") or "")}</td>'
                    f'<td class="small">{esc(why)}</td><td class="r">{int(r.get("score") or 0)}</td></tr>')
    if not rows:
        return ""
    head = "<tr><th>公司</th><th>申報</th><th>程式先標的警訊</th><th>優先分數</th></tr>"
    return (f'<p class="small"><b>{T("排隊等 AI 讀全文", "Waiting for a full read")}：{len(rows)} 份</b>（分數高的先讀；每次最多 {int(q.get("per_run") or 6)} 份，'
            f'分數 ≥ {int(q.get("urgent_at") or 6)} 的優先）</p>' + fold_rows(rows, 8, head, "份"))


def _fmt_b(v) -> str:
    return f"{v / 1e8:,.0f} 億" if v else "—"


def _market(mp: Dict) -> str:
    """全市場掃描（程式，免費）：每家有股票代號的美國公司最新一份 10-Q／10-K 的警訊。"""
    if not mp or not mp.get("read"):
        return ""
    cnt = mp.get("count") or {}
    top = [r for r in mp.get("flagged") or [] if (r.get("score") or 0) >= 6]
    rows = [f'<tr><td class="nw"><b>{esc(r.get("sym") or "")}</b><div class="small muted">{esc((r.get("name") or "")[:40])}</div></td>'
            f'<td class="nw small">{_a(r.get("url") or "", str(r.get("form") or ""))}<br>{esc(r.get("date") or "")}</td>'
            f'<td class="small">{esc("；".join(r.get("why") or []))}</td>'
            f'<td class="r small">{("$" + _fmt_b(r["float"])) if r.get("float") else "—"}</td></tr>' for r in top]
    head = "<tr><th>公司</th><th>申報</th><th>程式標的警訊</th><th>公眾持股市值</th></tr>"
    c = "、".join(f"{esc(k)} {v} 家" for k, v in list(cnt.items())[:5])
    from tools import viz as VZ
    top_c = sorted(((k, v) for k, v in cnt.items() if v), key=lambda kv: -kv[1])[:10]
    flags = ('<h4>全市場最常見的警訊（幾家公司的最新財報有這一項）</h4>'
             + VZ.hbars([{"label": esc(str(k)), "v": v, "kind": "warn", "text": f"{v:,} 家", "tip": f"{k}|{v:,} 家"} for k, v in top_c])) if len(top_c) >= 3 else ""
    return (f'<h3>{T("全市場掃描（程式，每天）", "Whole-market scan")}</h3>'
            f'<p class="small">追蹤池以外、有股票代號的美國申報公司（含 OTC）：已讀 {mp.get("read"):,} 家最新一份 10-Q／10-K'
            + (f"，還有 {mp.get('waiting'):,} 份排隊下載" if mp.get("waiting") else "") + (f"。警訊統計：{c}" if c else "") + "。"
            '公眾持股市值 ≥ 20 億美元且有重大警訊的，會排進上面的 AI 深讀。</p>'
            + flags + (fold_rows(rows, 10, head, "家") if rows else '<p class="small muted">目前沒有重大警訊。</p>'))


def sec_tenq(eng=None) -> str:
    from wsb.data import tenq as TQ
    fd = TQ.feed()
    try:
        q = TQ.queue(fd=fd)
    except Exception:  # noqa: BLE001
        log.exception("tenq queue")
        q = {}
    items = latest_items(fd)
    try:
        mp = TQ.market_public()
    except Exception:  # noqa: BLE001
        log.exception("tenq market")
        mp = {}
    if not items and not q.get("pending") and not mp.get("read"):
        return ""
    red = [x for x in items if x.get("verdict") == "警訊"]
    one = (f"追蹤池 {q.get('pool') or '—'} 家，AI 已逐份讀完 {len(items)} 家最新一份 10-Q／10-K"
           + (f"，{len(red)} 家有警訊：{'、'.join(str(x.get('name') or x.get('sym')) for x in red[:5])}" if red else "，目前沒有讀到警訊")
           + (f"；還有 {q.get('n_pending')} 份排隊中。" if q.get("n_pending") else "。"))
    from tools import viz as VZ
    mixc = ""
    if items:
        nv = {k: sum(1 for x in items if x.get("verdict") == k) for k in VERDICT}
        other = len(items) - sum(nv.values())
        mixc = (f'<h4>追蹤池已讀的 {len(items)} 家：AI 讀完給的燈號</h4>'
                + VZ.seg([(nv["警訊"], "dn", "警訊", str(nv["警訊"])), (nv["留意"], "warn", "留意", str(nv["留意"])),
                          (nv["健康"], "up", "健康", str(nv["健康"])), (other, "na", "還沒有燈號", str(other))], "追蹤池財報體檢的燈號分布")
                + VZ.legend([("dn", "box", "警訊"), ("warn", "box", "留意"), ("up", "box", "健康")] + ([("na", "box", "還沒有燈號")] if other else [])))
    body = (f'<p class="rimp big2"><b>{T("一句話看懂：" + one, "")}</b></p>' + mixc
            + _week(fd.get("week") or {})
            + (fold_items([_item(x) for x in items], SHOW, "家") if items else "")
            + _queue_rows(q)
            + _market(mp)
            + f'<details class="sgx"><summary>{T("怎麼做的、限制", "Method & limits")}</summary>'
              '<p class="small"><b>程式（每天，不花 AI 額度）</b>：從 SEC 抓追蹤池每家最新一份季報（10-Q）、年報（10-K）或外國公司年報（20-F），'
              '切出管理層討論（MD&amp;A，含流動性）、風險因子、內控、法律訴訟，再從附註抓擔保、採購承諾、客戶集中、繼續經營、債務條款、減損、'
              '調查、出口管制、關係人、表外安排、供應商融資、應收帳款出售的段落；加上財務壓力六項（收款變慢、存貨堆積、資金缺口、利息壓力、'
              '負債快速擴張、買了還沒上線）和警訊（內控寫無效、繼續經營疑慮、延遲申報後補交、換會計師、季報風險因子有更新、修正版）算優先分數。</p>'
              '<p class="small"><b>AI（有新申報才跑）</b>：讀全文、和上一份比改了什麼、查新聞與同業做外部研究，寫結論與下一份要看什麼；'
              '每週一寫一週彙整。結論是「文件寫了什麼、代表什麼」，不是股價預測。</p>'
              '<p class="small"><b>限制</b>：節錄可能漏掉表格；銀行與 BDC 的季報很長，AI 只讀重點段落與附註；外國公司一年才交一次年報。'
              '燈號：🔴 警訊＝文件裡有會影響公司存續、財報可信度或大客戶的事；🟡 留意＝有變差的趨勢或新風險；🟢 健康＝沒有讀到值得擔心的改變。</p></details>'
            + f'<p class="note">整理時間：{esc(fd.get("updated") or "—")}；掃描時間：{esc(q.get("updated") or "—")}。只描述公司交給美國 SEC 的文件，不是投資建議。</p>')
    return card("財報深度體檢：10-Q／10-K 逐家讀全文（追蹤池＋全部美股警訊）", "10-Q / 10-K deep read", body, "wide")
