"""台股申報雷達卡（台股財報頁；2026-12-10）。

使用者 12-10：美股申報種類「把上述都列進去吧~」，接著問「那針對台股呢」→「把上述也都加進去」「加入排成任務吧」。
家裡電腦（wsb/data/tw_filings.py，經 tools.relay_seeds 每 3 小時接力）把全市場的重大訊息分類，並比對持股逾10%大股東、董監持股、
股東會公告、金管會裁罰、經營權異動、私募一覽與追蹤池每月資金貸與背書保證的變化，寫成 research_feed/tw_filings_seed.json；
重要的（等級 2）排進雲端「台股季報深度體檢」排程讓 AI 讀，讀完的白話寫在 research_feed/twq_deep.json 的 events。
描述公司公告了什麼，不是投資建議。"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Dict, Optional

from tools.sitekit import T, card, esc, fold_rows

log = logging.getLogger(__name__)
VERDICT = {"警訊": "🔴", "留意": "🟡", "健康": "🟢"}
AGM = "https://doc.twse.com.tw/server-java/t57sb01?step=1&colorchg=1&co_id={co}&year={roc}&seamon=&mtype=F&"
NEWS = "https://mops.twse.com.tw/mops/#/web/t05st01?companyId={co}"
LG_URL = "https://mops.twse.com.tw/mops/#/web/t05st11?companyId={co}"


def _a(url: str, label: str) -> str:
    return f'<a href="{esc(url)}" target="_blank" rel="noopener">{esc(label)}</a>' if url else esc(label)


def _today() -> date:
    from wsb.data.tw_filings import TPE
    return datetime.now(TPE).date()


def reads(fd: Dict) -> Dict[str, Dict]:
    """AI reads of the important filings, by event key."""
    return {str(x["key"]): x for x in fd.get("events") or [] if isinstance(x, dict) and x.get("key") and x.get("read")}


def _tally(sd: Dict, today: date) -> str:
    from wsb.data import tw_filings as TF
    w7 = TF.summary(sd, today, 7)["count"]
    w30 = TF.summary(sd, today, 30)["count"]
    keys = sorted(set(w30), key=lambda k: (-TF.CAT_ZH.get(k, ("", "", 0))[2], -w30.get(k, 0)))
    rows = []
    for k in keys:
        zh, us, lv = TF.CAT_ZH.get(k, (k, "", 1))
        rows.append(f'<tr><td>{"⚠️ " if lv >= 2 else ""}{esc(zh)}</td><td class="small muted">{esc(us or "—")}</td>'
                    f'<td class="r">{w7.get(k, 0)}</td><td class="r">{w30.get(k, 0)}</td></tr>')
    head = "<tr><th>種類</th><th>對應美股申報</th><th>7 天</th><th>30 天</th></tr>"
    return fold_rows(rows, 25, head, "類") if rows else ""


def _ev_row(e: Dict, rd: Dict[str, Dict], cat_zh) -> str:
    r = rd.get(e["key"]) or {}
    ai = (f'{VERDICT.get(str(r.get("verdict") or ""), "⚪")} {esc(r.get("read") or "")}' if r
          else ('<span class="muted">排隊等 AI 讀</span>' if e.get("lv", 0) >= 2 else ""))
    return (f'<tr><td class="nw small">{esc(e.get("date") or "")}</td>'
            f'<td class="nw"><b>{esc(e.get("name") or e["code"])}</b> <span class="muted small">{esc(e["code"])}</span></td>'
            f'<td class="small nw">{esc(cat_zh(e["cat"]))}</td>'
            f'<td class="small">{_a(NEWS.format(co=e["code"]) if e["cat"] not in ("big10_in", "big10_out", "dirs_cut") else "", e.get("subject") or "")}</td>'
            f'<td class="small">{ai}</td></tr>')


def _meetings(sd: Dict, today: date) -> str:
    rows = []
    for m in sd.get("meet") or []:
        if (m.get("date") or "") < today.isoformat():
            continue
        y = int(str(m["date"])[:4]) - 1911
        ex = "；".join(f"{k}：{v}" for k, v in (m.get("extra") or {}).items())[:160]
        cash = f'現金增資 {m["cash_raise"] / 1e8:,.1f} 億元' if m.get("cash_raise") else ""
        rows.append(f'<tr><td class="nw small">{esc(m["date"])}</td>'
                    f'<td class="nw"><b>{esc(m.get("name") or m["code"])}</b> <span class="muted small">{esc(m["code"])}</span></td>'
                    f'<td class="small nw">{esc(m.get("kind") or "")}</td><td class="small">{esc("；".join(s for s in (cash, ex) if s) or "—")}</td>'
                    f'<td class="small nw">{_a(AGM.format(co=m["code"], roc=y), "年報／議事手冊")}</td></tr>')
    head = "<tr><th>開會日</th><th>公司</th><th>常會或臨時會</th><th>議案重點</th><th>電子書</th></tr>"
    return (f'<p class="small"><b>{T("接下來的股東會", "Upcoming shareholder meetings")}：{len(rows)} 場</b>（證交所／櫃買中心股東會公告；議事手冊通常在開會前 21～30 天上傳）</p>'
            + fold_rows(rows, 8, head, "場")) if rows else ""


def _lg(sd: Dict, eq: Dict[str, float], names: Dict[str, str]) -> str:
    rows = []
    for c, x in sorted((sd.get("lg") or {}).items()):
        lo = sum(((x.get(k) or [0])[0] or 0) for k in ("loan_parent", "loan_sub")) / 1e5
        g = sum(((x.get(k) or [0, 0])[1] or 0) for k in ("g_parent", "g_sub")) / 1e5
        gd = ((x.get("g_parent") or [0])[0] or 0) / 1e5
        e = eq.get(c)
        rows.append((g / e * 100 if e else 0, f'<tr><td class="nw"><b>{esc(names.get(c) or c)}</b> <span class="muted small">{esc(c)}</span></td>'
                     f'<td class="nw small">{_a(LG_URL.format(co=c), str(x.get("ym") or "")[:4] + "/" + str(x.get("ym") or "")[4:])}</td>'
                     f'<td class="r">{lo:,.1f}</td><td class="r">{g:,.1f}</td><td class="r">{gd:+,.1f}</td>'
                     f'<td class="r">{f"{g / e * 100:.0f}%" if e else "—"}</td></tr>'))
    if not rows:
        return ""
    rows.sort(key=lambda r: -r[0])
    head = "<tr><th>公司</th><th>月份</th><th>資金貸與餘額（億）</th><th>背書保證累計（億）</th><th>母公司本月增減</th><th>保證占淨值</th></tr>"
    return (f'<p class="small"><b>{T("追蹤池每月資金貸與與背書保證", "Monthly loans & guarantees (tracked pool)")}</b>'
            '（每月 10 日前申報；母公司加子公司；保證占淨值＝累計除以最新一季母公司業主權益，比例高的排前面）</p>'
            + fold_rows([r for _s, r in rows], 10, head, "家"))


def sec_tw_filings(eng=None, today: Optional[date] = None) -> str:
    from wsb.data import tw_filings as TF
    from wsb.data import twq as TQ
    sd = TF.seed()
    if not sd.get("events"):
        return ""
    fd = TQ.feed()
    today = today or _today()
    rd = reads(fd)
    cat_zh = lambda k: TF.CAT_ZH.get(k, (k,))[0]  # noqa: E731
    lo14 = (today - timedelta(days=14)).isoformat()
    lo7 = (today - timedelta(days=7)).isoformat()
    evs = sd["events"]
    imp = [e for e in evs if e.get("lv", 0) >= 2 and (e.get("date") or "") >= lo14]
    minor = [e for e in evs if e.get("lv", 0) == 1 and (e.get("date") or "") >= lo7]
    red = [e for e in imp if (rd.get(e["key"]) or {}).get("verdict") == "警訊"]
    n_read = sum(1 for e in imp if e["key"] in rd)
    one = (f"過去 14 天全市場有 {len(imp)} 則重要申報（財報重編、換會計師、財務危機、經營權、訴訟裁罰、高層異動、大股東進出等）"
           + (f"，AI 已讀 {n_read} 則" + (f"，{len(red)} 則亮紅燈：{'、'.join(str(e.get('name') or e['code']) for e in red[:5])}" if red else "，沒有讀到紅燈")
              if n_read else "")
           + f"；另有 {len(minor)} 則一般申報（7 天內）。")
    head = "<tr><th>日期</th><th>公司</th><th>種類</th><th>主旨</th><th>AI 白話判讀</th></tr>"
    imp.sort(key=lambda e: (e["key"] in rd and (rd[e["key"]].get("verdict") == "警訊"), e.get("date") or "", e.get("time") or ""), reverse=True)
    eq = {}
    try:
        for c, r in (TQ.seed().get("rows") or {}).items():
            v = (r or {}).get("v") or {}
            if v.get("eq"):
                eq[c] = float(v["eq"])
    except Exception:  # noqa: BLE001
        log.exception("tw_filings eq")
    names = {**{e["code"]: e.get("name") for e in evs if e.get("name")}, **TQ.pool()}
    from tools import viz as VZ
    chart = ""
    try:
        w7, w30 = TF.summary(sd, today, 7)["count"], TF.summary(sd, today, 30)["count"]
        kinds = sorted((k for k in w30 if w30.get(k)), key=lambda k: -w30[k])[:12]
        if len(kinds) >= 3:
            chart = ('<h4>過去 30 天哪一種申報最多（則數）</h4>'
                     + VZ.hbars([{"label": esc(TF.CAT_ZH.get(k, (k, "", 1))[0]), "v": w30[k], "kind": "warn" if TF.CAT_ZH.get(k, (k, "", 1))[2] >= 2 else "ac",
                                  "text": f'{w30[k]:,} 則<span class="muted small">・近 7 天 {w7.get(k, 0):,}</span>',
                                  "tip": f'{TF.CAT_ZH.get(k, (k, "", 1))[0]}|30 天 {w30[k]:,} 則|7 天 {w7.get(k, 0):,} 則'} for k in kinds], cls_="v-rw2")
                     + VZ.legend([("warn", "box", "重要申報（會排給 AI 讀）"), ("ac", "box", "一般申報")]))
    except Exception:  # noqa: BLE001
        log.exception("tw_filings chart")
    body = (f'<p class="rimp big2"><b>{T("一句話看懂：" + one, "")}</b></p>' + chart
            + (f'<p class="small"><b>{T("重要申報（14 天）", "Important filings (14 days)")}</b></p>' + fold_rows([_ev_row(e, rd, cat_zh) for e in imp], 12, head, "則") if imp else "")
            + (f'<details class="sgx"><summary>一般申報（7 天，{len(minor)} 則：現增私募可轉債、庫藏股、取得處分資產、股東會、澄清報導等）</summary>'
               + fold_rows([_ev_row(e, rd, cat_zh) for e in minor], 30, head, "則") + "</details>" if minor else "")
            + f'<details class="sgx"><summary>{T("各種申報有幾則（對照美股）", "Counts by type, with US analogs")}</summary>{_tally(sd, today)}</details>'
            + _meetings(sd, today)
            + _lg(sd, eq, names)
            + f'<details class="sgx"><summary>{T("涵蓋哪些申報、怎麼做的", "Coverage & method")}</summary>'
              '<p class="small"><b>涵蓋</b>：財報更正／重編（美股 10-Q/A）、重大訊息全市場分類（8-K）、更換會計師（8-K 4.01）、'
              '持股逾 10% 大股東新進或退出（13D／13G）、董監持股單月減少 5% 以上（Form 4）、經營權異動與公開收購（SC TO、13D）、'
              '股東會與臨時會公告、年報與議事手冊（DEF 14A）、現增、私募、可轉債（S-1、424B、Reg D）、金管會裁罰、追蹤池每月資金貸與與背書保證（8-K 2.03）。'
              '內部人持股轉讓事前申報與庫藏股在本頁「公司自己的動作：庫藏股與內部人申報轉讓」卡；月營收在「月營收：AI 供應鏈哪一層在加速」與「台股電子業月營收」卡；每季財報附註在上面的「台股季報深度體檢」。</p>'
              '<p class="small"><b>做法</b>：家裡電腦每 3 小時讀證交所與櫃買中心 OpenAPI、公開資訊觀測站的私募一覽與每月資金貸與背書保證表，'
              '用關鍵字把重大訊息分成上面的種類，再比對前一次的名單找出大股東與董監持股的變化（第一次抓的名單只當基準）。'
              '重要的（⚠️）每天排進雲端 AI 讀，寫兩句白話與燈號；一般申報只列出、不花 AI 額度。關鍵字分類可能誤判，AI 讀到時會註明。</p></details>'
            + f'<p class="note">申報資料最後更新：{esc(sd.get("fetched") or "—")}；AI 判讀：{esc(fd.get("updated") or "—")}。只描述公司公告了什麼，不是投資建議。</p>')
    return card("台股申報雷達：重大訊息、大股東、董監、私募、股東會、資金貸與", "Taiwan filings radar", body, "wide")
