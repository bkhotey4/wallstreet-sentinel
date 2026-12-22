"""台股季報深度體檢卡（台股財報頁；2026-12-10）。

使用者 12-10：「附註裡同樣有背書保證、資金貸與、關係人交易、客戶集中這些內容。網站現在的台股季報速讀只看數字，沒有讀這些文字。
要我比照美股做一套嗎？ ==> 台股比照美股」。
家裡電腦（wsb/data/twq.py，經 tools.relay_seeds 每 3 小時接力）輪流掃全部上市櫃最新一季財報的附註、算程式警訊；雲端「台股季報深度體檢」
排程讀追蹤池與高分公司的節錄、做外部研究，把結論寫進 research_feed/twq_deep.json。這張卡上半是 AI 讀完的結論（每週一有一週彙整），
中間是全市場的程式警訊統計，下半是排隊等 AI 讀的公司。描述公司申報文件寫了什麼，不是投資建議。"""
from __future__ import annotations

import logging
from typing import Dict, List

from tools.sitekit import T, card, esc, fold_items, fold_rows

log = logging.getLogger(__name__)
VERDICT = {"警訊": ("🔴", 0), "留意": ("🟡", 1), "健康": ("🟢", 2)}
SHOW = 4            # 12-22 (SK: 少一點文字): 4 reads open, the rest one tap away in the fold (was 12; nothing is dropped)


def _a(url: str, label: str) -> str:
    return f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}</a>' if url else esc(label)


def latest_items(fd: Dict) -> List[Dict]:
    """One read per company (the newest period), worst verdict first, then newest read."""
    best: Dict[str, Dict] = {}
    for x in fd.get("items") or []:
        if not isinstance(x, dict) or not x.get("code"):
            continue
        k = str(x["code"])
        if k not in best or (str(x.get("period") or ""), str(x.get("analyzed") or "")) > (str(best[k].get("period") or ""), str(best[k].get("analyzed") or "")):
            best[k] = x
    out = list(best.values())
    out.sort(key=lambda x: str(x.get("analyzed") or ""), reverse=True)
    out.sort(key=lambda x: VERDICT.get(str(x.get("verdict") or ""), ("", 1))[1])
    return out


def _item(x: Dict) -> str:
    icon = VERDICT.get(str(x.get("verdict") or ""), ("⚪", 1))[0]
    fs = []
    for f in (x.get("findings") or [])[:5]:
        if isinstance(f, dict) and f.get("text"):
            q = (f' <span class="muted small">（{esc(f.get("where") or "")}{"：" + esc(f["quote"]) if f.get("quote") else ""}）</span>'
                 if (f.get("where") or f.get("quote")) else "")
            fs.append(f'<li><b>{esc(f.get("area") or "")}</b>：{esc(f["text"])}{q}</li>')
    ch = "".join(f"<li>{esc(c)}</li>" for c in (x.get("changes") or [])[:4] if isinstance(c, str))
    rs = "".join(f'<li>{esc(r.get("text") or "")} <span class="small">{_a(r.get("url") or "", r.get("src") or "來源")}</span></li>'
                 for r in (x.get("research") or [])[:3] if isinstance(r, dict) and r.get("text"))
    fc = "".join(f'<li>{esc(r.get("flag") or "")}：{esc(r.get("read") or "")}</li>' for r in (x.get("flags_check") or [])[:5] if isinstance(r, dict))
    cu = x.get("customers")
    det = ""
    if ch or rs or fc:
        det = (f'<details class="sgx"><summary>{T("這一季改了什麼、外部研究、程式警訊對答案", "Changes, research, flag check")}</summary>'
               + (f'<p class="small"><b>和上一季比，改了什麼</b></p><ul class="small">{ch}</ul>' if ch else "")
               + (f'<p class="small"><b>外部研究</b></p><ul class="small">{rs}</ul>' if rs else "")
               + (f'<p class="small"><b>程式先標的警訊，讀完後的判斷</b></p><ul class="small">{fc}</ul>' if fc else "") + "</details>")
    return (f'<div class="rpt" data-q="{esc((str(x.get("code")) + " " + str(x.get("name") or "")).lower())}">'
            f'<p><b>{icon} {esc(x.get("name") or x.get("code"))}</b> <span class="muted small">{esc(x.get("code"))}・'
            f'{_a(x.get("url") or "", str(x.get("form") or x.get("period") or ""))}（{esc(x.get("period") or "")}）・{esc(x.get("verdict") or "")}</span></p>'
            f'<p>{esc(x.get("one") or "")}</p>'
            + (f'<ul class="small">{"".join(fs)}</ul>' if fs else "")
            + (f'<p class="small"><b>客戶集中</b>：{esc(cu)}</p>' if isinstance(cu, str) and cu else "")
            + (f'<p class="small"><b>下一季要看</b>：{esc(x["watch"])}</p>' if x.get("watch") else "")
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


# 12-22 column heads for the flag grid (the full wording is in each mark's tooltip and in the folded table)
_FLAG_SHORT = {"going": "繼續經營疑慮", "adverse": "否定或無法表示", "qualified": "保留結論", "auditor": "換會計師", "loan_over": "貸與超限", "loan_out": "貸給非關係人",
               "loan_bad": "貸與提呆帳", "unrev": "子公司未核閱", "emphasis": "強調事項", "guar_high": "保證過半淨值", "guar_out": "保證給非子公司", "guar_jump": "保證大增",
               "guar_over": "保證超限", "ar_old": "應收帳齡久", "ar_fast": "應收增太快", "rel_sales": "關係人銷貨", "npl": "逾放偏高", "litig": "訴訟調查", "loss": "由盈轉虧"}


def _board(b: Dict, names: Dict[str, str]) -> str:
    """Full-market tally of the program flags and the companies with the highest scores."""
    from wsb.data import twq as TQ
    if not b.get("n"):
        return ""
    cnt = sorted(((k, n) for k, n in (b.get("count") or {}).items() if k != "annual"), key=lambda kn: (-TQ.FLAG_ZH.get(kn[0], ("", 0))[1], -kn[1]))
    tally = "".join(f'<tr><td>{esc(TQ.FLAG_ZH.get(k, (k, 0))[0])}</td><td class="r">{n}</td></tr>' for k, n in cnt)
    rows = []
    for c, r in b.get("top") or []:
        why = "；".join(TQ.FLAG_ZH.get(f, (f, 0))[0] for f in r.get("f") or [] if f != "annual")
        v = r.get("v") or {}
        nums = "、".join(s for s in (f'背書保證占淨值 {v["g_ratio"]}%' if v.get("g_ratio") else "",
                                     f'貸給非關係人 {v["loan_out"]} 億' if v.get("loan_out") else "",
                                     f'一年以上應收 {v["ar_old"]}%' if v.get("ar_old") else "",
                                     f'關係人銷貨 {v["rel"]}%' if v.get("rel") else "") if s)
        rows.append(f'<tr><td class="nw"><b>{esc(r.get("n") or names.get(c) or c)}</b> <span class="muted small">{esc(c)}</span></td>'
                    f'<td class="small">{esc(why)}{("<br><span class=muted>" + esc(nums) + "</span>") if nums else ""}</td>'
                    f'<td class="small nw">{esc((r.get("a") or "").replace("聯合會計師事務所", ""))}</td><td class="r">{int(r.get("s") or 0)}</td></tr>')
    head = "<tr><th>公司</th><th>程式警訊</th><th>會計師</th><th>分數</th></tr>"
    mk = b.get("market") or "—"
    # 12-22 (SK: 改成圖表、少一點文字): how many companies trip each flag as bars, and the high-score companies as a grid of
    # marks (one column per flag); both tables are unchanged in the folds.
    from tools import viz as VZ
    wt = lambda k: TQ.FLAG_ZH.get(k, (k, 0))[1]  # noqa: E731
    zh = lambda k: TQ.FLAG_ZH.get(k, (k, 0))[0]  # noqa: E731
    bars = VZ.hbars([{"label": esc(zh(k)), "v": float(n), "kind": "dn" if wt(k) >= 3 else "warn" if wt(k) >= 2 else "mid", "text": f"<b>{n}</b> 家",
                      "tip": f"{zh(k)}|{n} 家|這一項算 {wt(k)} 分"} for k, n in cnt[:10]]) if cnt else ""
    grid = ""
    top = b.get("top") or []
    if top:
        seen: Dict[str, int] = {}
        for _c, r in top:
            for f in r.get("f") or []:
                if f != "annual":
                    seen[f] = seen.get(f, 0) + 1
        cols_k = sorted(seen, key=lambda k: (-wt(k), -seen[k]))[:12]
        cols = [(k, esc(_FLAG_SHORT.get(k) or zh(k))) for k in cols_k]
        body_ = [{"label": f'<b>{esc(r.get("n") or names.get(c) or c)}</b> <span class="muted small">{esc(c)}</span>',
                  "cells": {f: ("alert" if wt(f) >= 3 else "watch", f'{r.get("n") or c}|{zh(f)}|這一項算 {wt(f)} 分') for f in r.get("f") or [] if f in cols_k},
                  "right": f'<b>{int(r.get("s") or 0)}</b>'} for c, r in top]
        grid = (VZ.sig_legend("較重的警訊（3 分以上）", "一般警訊", "", "空白＝沒有這一項") + VZ.matrix(cols, body_, first="公司", last="分數", n=10)
                + VZ.fold(f"看這 {len(rows)} 家的警訊文字、數字與會計師", fold_rows(rows, len(rows), head, "家")))
    return (f'<p class="small"><b>{T("全市場程式掃描", "Full-market scan")}</b>：{esc(b.get("period") or "")} 已掃 {b["n"]} 家（上市櫃普通股約 {mk} 家）。'
            '每家都看會計師報告、或有事項與期後事項、資金貸與、背書保證、應收帳款帳齡、關係人交易。</p>'
            + (f'<p class="small"><b>各項警訊有幾家</b>（最多的 10 項）</p>{bars}'
               + VZ.fold(f"看全部 {len(cnt)} 項的家數", f'<div class="scroll"><table class="mini"><tbody>{tally}</tbody></table></div>') if tally else "")
            + (f'<p class="small"><b>分數 4 分以上的公司：{len(rows)} 家</b>（程式先標，還沒經過 AI 判讀；保留結論若只因為非重要子公司未核閱是例行寫法，不列警訊）</p>'
               + grid if rows else ""))


def _queue_rows(q: Dict) -> str:
    rows = []
    for r in q.get("pending") or []:
        why = "；".join(r.get("why") or []) or "沒有程式警訊（追蹤池例行讀）"
        rows.append(f'<tr><td class="nw"><b>{esc(r.get("name") or r["code"])}</b> <span class="muted small">{esc(r["code"])}</span></td>'
                    f'<td class="nw small">{_a(r.get("url") or "", str(r.get("period") or ""))}</td>'
                    f'<td class="small">{esc(why)}</td><td class="r">{int(r.get("score") or 0)}</td></tr>')
    if not rows:
        return ""
    head = "<tr><th>公司</th><th>季別</th><th>程式先標的警訊</th><th>優先分數</th></tr>"
    return (f'<p class="small"><b>{T("排隊等 AI 讀", "Waiting for a full read")}：{len(rows)} 家</b>（分數高的先讀；每次最多 {int(q.get("per_run") or 6)} 家，'
            f'分數 ≥ {int(q.get("urgent_at") or 6)} 的優先）</p>' + fold_rows(rows, 8, head, "家"))


def sec_twq(eng=None) -> str:
    from wsb.data import twq as TQ
    fd, sd = TQ.feed(), TQ.seed()
    try:
        q = TQ.queue(sd, fd)
        b = TQ.board(sd)
    except Exception:  # noqa: BLE001
        log.exception("twq queue")
        q, b = {}, {}
    items = latest_items(fd)
    if not items and not b.get("n"):
        return ""
    red = [x for x in items if x.get("verdict") == "警訊"]
    hi = len(b.get("top") or [])
    one = (f"全部上市櫃已掃 {b.get('n') or 0} 家的 {b.get('period') or ''} 財報附註，程式標出 {hi} 家分數 4 分以上；"
           + (f"AI 已讀完 {len(items)} 家" + (f"，{len(red)} 家有警訊：{'、'.join(str(x.get('name') or x.get('code')) for x in red[:5])}" if red else "，目前沒有讀到警訊")
              if items else "AI 深讀還沒開始")
           + (f"；還有 {q.get('n_pending')} 家排隊中。" if q.get("n_pending") else "。"))
    mixbar = ""
    if items:
        from tools import viz as VZ
        vc = {k: sum(1 for x in items if x.get("verdict") == k) for k in ("警訊", "留意", "健康")}
        oth = len(items) - sum(vc.values())
        mixbar = (f'<p class="small"><b>{T(f"AI 已讀完的 {len(items)} 家，結論分布", "")}</b></p>'
                  + VZ.seg([(vc["警訊"], "dn", "警訊", f"🔴 警訊 {vc['警訊']}"), (vc["留意"], "warn", "留意", f"🟡 留意 {vc['留意']}"),
                            (vc["健康"], "up", "健康", f"🟢 健康 {vc['健康']}"), (oth, "mid", "其他", f"其他 {oth}")], f"AI 已讀完 {len(items)} 家"))
    body = (f'<p class="rimp big2"><b>{T("一句話看懂：" + one, "")}</b></p>' + mixbar
            + _week(fd.get("week") or {})
            + (fold_items([_item(x) for x in items], SHOW, "家") if items else "")
            + _board(b, {})
            + _queue_rows(q)
            + f'<details class="sgx"><summary>{T("怎麼做的、限制", "Method & limits")}</summary>'
              '<p class="small"><b>程式（不花 AI 額度）</b>：家裡電腦每 3 小時從公開資訊觀測站的財報頁（iXBRL 版，雲端主機會被擋）輪流抓全部上市櫃最新一季財報，'
              '讀會計師核閱或查核報告（保留、否定、無法表示結論，強調事項，繼續經營疑慮，換事務所）、重大或有負債與合約承諾、重大期後事項、'
              '資金貸與他人（對象是不是關係人、有沒有超過限額、有沒有提列呆帳）、為他人背書保證（占淨值比率、是不是給非子公司、比上一季增加多少）、'
              '應收帳款帳齡、關係人銷貨占營收，算出優先分數。追蹤池（個股評分的台股名單）每家都排 AI 讀，其他公司分數 4 分以上才排。</p>'
              '<p class="small"><b>AI（有新季報才跑）</b>：讀節錄與財報頁原文、和上一季比改了什麼、查新聞、法說會與重大訊息做外部研究，寫結論與下一季要看什麼；'
              '每週一寫一週彙整。結論是「文件寫了什麼、代表什麼」，不是股價預測。</p>'
              '<p class="small"><b>限制</b>：季報依規定不必揭露主要客戶，這張財報頁也沒有客戶表；客戶集中由 AI 從年報、法說會資料與新聞補，查不到會寫查無。'
              '保留結論如果只是因為「非重要子公司未經會計師核閱」，是台灣季報常見的例行寫法，不算警訊；未核閱子公司占總資產兩成以上才標。'
              '燈號：🔴 警訊＝文件裡有會影響公司存續、財報可信度或大額保證、借款的事；🟡 留意＝有變差的趨勢或新風險；🟢 健康＝沒有讀到值得擔心的改變。</p></details>'
            + f'<p class="note">AI 整理時間：{esc(fd.get("updated") or "—")}；掃描資料最後更新：{esc(sd.get("fetched") or "—")}。只描述公司公告的財務報告，不是投資建議。</p>')
    return card("台股季報深度體檢：全部上市櫃財報附註掃描＋AI 深讀", "Taiwan quarterly report deep read", body, "wide")
