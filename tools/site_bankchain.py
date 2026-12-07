"""銀行連鎖倒閉鏈（2026-12-04，使用者問「銀行是否會倒閉，引發連環爆，這個有在我們網頁內嗎?」）。

站上原本有零散的銀行指標（金絲雀的貼現窗口與存款、聯準會壓力點的債券帳面損失、企業危機雷達的個別銀行），
但沒有一張把「一家銀行出事 → 傳到下一家」的順序排出來。這張卡把 2023 年矽谷銀行的過程拆成 7 個環節，
每個環節用站上已經在抓的資料亮燈，再加上 FDIC 官方倒閉名單。重點是看鏈子斷在哪裡：前面亮燈不代表會倒，
真正的分水嶺是「存款人開始搬錢」和「銀行開始跟聯準會借急錢」。"""
from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd

from tools.sitekit import T, card, esc, num, tpe_today

EMO = {"ok": "🟢", "watch": "🟡", "alert": "🔴", "na": "⚪"}
RANK = {"na": -1, "ok": 0, "watch": 1, "alert": 2}
REL_DAYS = 63                 # KRE vs SPY over about 3 months
BIG_FAIL = 10_000             # 百萬美元：一年內倒閉資產 ≥ 100 億美元 → 黃燈；≥ 500 億 → 紅燈
HUGE_FAIL = 50_000
SVB_RUN_YI = 420              # 億美元：2023-03-09 一天被提領約 420 億美元（Fed Barr 報告 2023-04-28，checked 2026-12-05）


def _canary(eng) -> Dict[str, Dict]:
    cv = getattr(eng, "canary", None) or {}
    rows = cv.get("rows") or [] if isinstance(cv, dict) else cv        # the engine keeps {"rows": [...], ...}
    return {r.get("id"): r for r in rows if isinstance(r, dict)}


def _st(r: Optional[Dict]) -> str:
    s = (r or {}).get("state") or "na"
    return s if s in RANK else "na"


def _worst(*ss: str) -> str:
    ss = [s for s in ss if s != "na"]
    return max(ss, key=lambda s: RANK[s]) if ss else "na"


def _ctxt(r: Optional[Dict]) -> str:
    """One canary row as text, never the raw value of a licensed series."""
    if not r:
        return "沒有資料"
    if r.get("value_txt"):
        return r["value_txt"]
    if r.get("licensed") or r.get("value") is None:
        return f"分數 {num(r.get('score'), 0)}（0～100，越高越緊）" if r.get("score") is not None else (r.get("note") or "沒有資料")
    u, v = r.get("unit") or "", r["value"]
    txt = (f"{v * 10:,.0f} 億美元" if u == "$B" else f"{v:+.2f}%" if u == "%" else f"{v:,.2f}{u}")
    return f"{txt}（分數 {num(r.get('score'), 0)}，0～100，越高越緊）"


def kre_rel(market) -> Optional[Dict]:
    """Regional banks vs the S&P 500 over 3 months, and where that sits in 5 years (lower = worse)."""
    try:
        k, s = market.series("KRE").dropna(), market.series("SPY").dropna()
    except Exception:  # noqa: BLE001
        return None
    j = pd.concat([k, s], axis=1, join="inner").dropna()
    if len(j) < 400:
        return None
    rel = ((j.iloc[:, 0] / j.iloc[:, 0].shift(REL_DAYS)) - (j.iloc[:, 1] / j.iloc[:, 1].shift(REL_DAYS))).dropna() * 100
    w = rel[rel.index >= rel.index[-1] - pd.Timedelta(days=1826)]
    now = float(rel.iloc[-1])
    past = w.iloc[:-1].round(6)
    pct = float(((past < round(now, 6)).sum() + 0.5 * (past == round(now, 6)).sum()) / len(past) * 100)   # ties count half
    return {"rel": now, "pct": pct, "date": rel.index[-1].strftime("%Y-%m-%d"),
            "kre": float(j.iloc[-1, 0] / j.iloc[-1 - REL_DAYS, 0] - 1) * 100}


def _fred_last(eng, sid: str):
    try:
        s = eng.fred.get(sid).dropna()
        return (float(s.iloc[-1]), s.index[-1].strftime("%Y-%m-%d")) if len(s) else (None, None)
    except Exception:  # noqa: BLE001
        return None, None


def fail_state(fv: Dict) -> str:
    if not fv:
        return "na"
    a = fv.get("assets12") or 0
    return "alert" if a >= HUGE_FAIL else "watch" if a >= BIG_FAIL or (fv.get("n12") or 0) >= 10 else "ok"


def steps(eng, fv: Dict, bk: Optional[Dict], kr: Optional[Dict]) -> List[Dict]:
    c = _canary(eng)
    out = []
    # 1 引信：利率越高越久，銀行手上的舊債越不值錢
    y10, y10d = _fred_last(eng, "DGS10")
    hk = c.get("hike_pricing")
    out.append({"k": "rate", "zh": "引信：利率還在往上", "state": _st(hk),
                "why": "利率升，銀行幾年前買的低利率債券就跌價。2023 年矽谷銀行的起點就是 2022 年快速升息。",
                "now": "；".join(x for x in ((f"10 年期美債 {y10:.2f}%（{y10d}）" if y10 is not None else ""),
                                            (f"期貨：{_ctxt(hk)}" if hk else "")) if x) or "沒有資料",
                "asof": (hk or {}).get("asof") or y10d})
    # 2 帳面損失：自己的歷史前 10% → 黃（fsr_watch 的燈），或一年內占股東權益多 3 個百分點以上 → 黃
    if bk:
        up = abs(bk["ratio"]) - abs(bk["ratio_1y"]) if bk.get("ratio_1y") is not None else None
        s = "watch" if bk.get("emoji") == "🟡" or (up is not None and up >= 3) else "ok"
        now = (f"債券帳面損失約 {abs(bk['unreal']) * 10000:,.0f} 億美元＝股東權益的 {abs(bk['ratio']):.1f}%"
               + (f"（一年前 {abs(bk['ratio_1y']):.1f}%，{'變大' if up > 0 else '變小'} {abs(up):.1f} 個百分點）" if up is not None else "")
               + f"；最糟是 {esc(bk['worst_date'][:7])} 的 {abs(bk['worst']):.1f}%")
        out.append({"k": "loss", "zh": "帳面損失：手上債券跌價", "state": s, "now": now, "asof": bk["date"][:7],
                    "why": "不賣就不會認列，所以平常看不到。只有被迫賣債（存款人來提款）時，帳面損失才會變成真的虧損。"})
        # 3 擠兌條件：超過保險上限的存款比例
        s3 = "watch" if (bk.get("unins_pct") or 0) >= 80 else "ok"
        out.append({"k": "unins", "zh": "擠兌條件：沒有保險的存款", "state": s3, "asof": bk["date"][:7],
                    "now": f"{bk['unins']:.0f}% 的存款超過 25 萬美元保險上限（{bk['since']} 年以來第 {num(bk['unins_pct'], 0)} 百分位）",
                    "why": "有保險的存款人不急著跑；超過上限的大戶（多半是企業）一聽到風聲就會搬錢。矽谷銀行約 9 成存款沒保險。"})
    else:
        out.append({"k": "loss", "zh": "帳面損失：手上債券跌價", "state": "na", "now": "FDIC 季資料暫時抓不到", "why": "", "asof": None})
    # 4 擠兌有沒有發生：存款 4 週變化（金絲雀）＋區域銀行股相對大盤
    dep = c.get("bank_deposits")
    ks = "na" if not kr else "watch" if kr["pct"] <= 5 else "ok"
    s4 = "alert" if _st(dep) == "alert" else _worst(_st(dep), ks)
    out.append({"k": "run", "zh": "擠兌有沒有發生：存款搬走、銀行股被拋", "state": s4, "asof": (dep or {}).get("asof") or (kr or {}).get("date"),
                "now": "；".join(x for x in ((f"全體銀行存款：{_ctxt(dep)}" if dep else ""),
                                            (f"區域銀行 ETF（KRE）3 個月 {kr['kre']:+.1f}%，比標普 {kr['rel']:+.1f} 個百分點"
                                             f"（5 年裡第 {kr['pct']:.0f} 百分位，越低越差；{kr['date']}）" if kr else "")) if x) or "沒有資料",
                "why": f"這是分水嶺。2023 年 3 月矽谷銀行一天被提走 {SVB_RUN_YI} 億美元，區域銀行股兩週跌三成。存款沒動，前面的條件再差也只是「可能」。"})
    # 5 銀行缺錢：貼現窗口（向聯準會借急錢）、資金市場利率、逆回購緩衝
    dw, so, rr = c.get("discount_window"), c.get("sofr_iorb"), c.get("rrp_buffer")
    s5 = "alert" if _st(dw) == "alert" else _worst(_st(dw), "watch" if RANK[_st(so)] >= 1 or RANK[_st(rr)] >= 1 else _worst(_st(so), _st(rr)))
    out.append({"k": "cash", "zh": "銀行缺錢：向聯準會借急錢", "state": s5, "asof": (dw or {}).get("asof"),
                "now": "；".join(x for x in ((f"貼現窗口：{_ctxt(dw)}" if dw else ""), (f"SOFR−IORB：{_ctxt(so)}" if so else ""),
                                            (f"逆回購緩衝：{_ctxt(rr)}" if rr else "")) if x) or "沒有資料",
                "why": "銀行寧可付比較高的利息跟聯準會借錢（貼現窗口），通常代表在市場上借不到或怕被看到。資金市場利率高於聯準會付給準備金的利率，代表整個系統的現金變緊。只有貼現窗口本身到紅燈，這一環才算紅。"})
    # 6 已經倒的：FDIC 官方名單
    lt = (fv or {}).get("latest") or {}
    out.append({"k": "fail", "zh": "已經倒的：FDIC 接管名單", "state": fail_state(fv), "asof": lt.get("date"),
                "now": (f"近 12 個月 {fv['n12']} 家，倒閉時資產合計 {fv['assets12'] / 100:,.1f} 億美元"
                        + (f"；最近一家 {esc(lt['name'])}（{esc(lt['city'])}，{lt['date']}，資產 {lt['assets']:,.0f} 百萬美元）" if lt else "")) if fv else "沒有資料",
                "why": f"小銀行每年都會倒幾家，FDIC 找另一家銀行承接，存款人通常隔天照常領錢。要擔心的是「大」——一年內倒閉資產超過 {BIG_FAIL / 100:,.0f} 億美元。"})
    # 7 擴散：信用市場與私募信貸（銀行借錢給這些基金，壓力會繞回來）
    pt, cb = c.get("pc_tenders"), c.get("ccc_bb")
    alerts = sum(1 for r in (pt, cb) if _st(r) == "alert")
    s7 = "alert" if alerts >= 2 else _worst(_st(pt), _st(cb))
    s7 = "watch" if s7 == "alert" and alerts < 2 else s7
    out.append({"k": "spread", "zh": "擴散：借錢的人也開始緊", "state": s7, "asof": (cb or pt or {}).get("asof"),
                "now": "；".join(x for x in ((f"私募信貸贖回：{_ctxt(pt)}" if pt else ""), (f"CCC−BB 利差：{_ctxt(cb)}" if cb else "")) if x) or "沒有資料",
                "why": "銀行出事會少放款，最弱的公司先借不到錢；反過來，銀行也借了大約上兆美元給私募信貸與其他非銀行機構，那邊出事也會繞回銀行。"})
    return out


def lead(ss: List[Dict]) -> str:
    by = {s["k"]: s for s in ss}
    lit = [s for s in ss if s["state"] in ("watch", "alert")]
    gate = [by[k] for k in ("run", "fail") if k in by]
    gate_lit = [s for s in gate if s["state"] in ("watch", "alert")]
    if not lit:
        return "銀行連鎖倒閉要一串條件同時成立；7 個環節目前都沒有亮燈。"
    if not gate_lit:
        return (f"7 個環節有 {len(lit)} 個亮燈（{'、'.join(s['zh'].split('：')[0] for s in lit)}），"
                "但最關鍵的「存款搬走」沒有發生、近一年倒的都是小銀行：現在是條件在累積，不是連鎖倒閉正在發生。")
    return (f"7 個環節有 {len(lit)} 個亮燈，而且分水嶺也亮了（{'、'.join(s['zh'].split('：')[0] for s in gate_lit)}）："
            "這是 2023 年 3 月那種情況的前段，要每天盯。")


def alert_items(ss: List[Dict], fv: Dict, today=None) -> List[Dict]:
    """Bell: only the two gate links (deposits leaving / a large failure in the last 10 days). The earlier links light up
    often and stay on the card."""
    from datetime import date, timedelta
    out = []
    run = {s["k"]: s for s in ss}.get("run") or {}
    if run.get("state") == "alert":
        out.append({"key": f"bankchain:run:{run.get('asof')}", "lv": "alert", "tone": "risk", "tab": "stability",
                    "zh": "銀行存款明顯流出：連鎖倒閉鏈的分水嶺亮紅燈", "en": "Bank deposits leaving fast (bank-run gate red)",
                    "detail": run.get("now", "") + "。看金融穩定監測頁「銀行連鎖倒閉鏈」。"})
    lt = (fv or {}).get("latest") or {}
    today = today or tpe_today()
    if lt.get("assets", 0) >= 1000 and lt["date"] >= (today - timedelta(days=10)).isoformat():
        out.append({"key": f"bankchain:fail:{lt['date']}:{lt['name']}", "lv": "alert" if lt["assets"] >= BIG_FAIL else "watch",
                    "tone": "risk", "tab": "stability", "zh": f"FDIC 接管 {lt['name']}（資產 {lt['assets'] / 100:,.1f} 億美元，{lt['date']}）",
                    "en": f"FDIC closed {lt['name']} ({lt['date']})",
                    "detail": f"近 12 個月共 {fv['n12']} 家、資產 {fv['assets12'] / 100:,.1f} 億美元。看金融穩定監測頁「銀行連鎖倒閉鏈」。"})
    return out


def _view(eng):
    from wsb.data import fdic_failures as FF
    from tools.site_stability import _fsr
    fv = FF.view()
    bk = (_fsr(eng) or {}).get("bank")
    kr = kre_rel(getattr(eng, "market", None)) if getattr(eng, "market", None) is not None else None
    return fv, bk, kr, steps(eng, fv, bk, kr)


def history_line(fv: Dict) -> str:
    by = fv.get("by_year") or {}
    if not by:
        return ""
    pk = fv.get("peak")
    bits = [f"{y} 年 {by[y]['n']} 家" for y in (2008, 2009, 2010) if y in by]
    y23 = by.get(2023)
    return ("<p class=\"small\"><b>拿歷史比</b>：金融海嘯 " + "、".join(bits)
            + (f"（最多是 {pk[0]} 年 {pk[1]['n']} 家）" if pk else "")
            + (f"；2023 年只倒 {y23['n']} 家，但資產合計 {y23['assets'] / 100:,.0f} 億美元（矽谷、Signature、第一共和），"
               "比 2008～2010 年三年加起來的家數少得多，衝擊卻一樣大——<b>看資產規模，不要只看家數</b>。" if y23 else "。")
            + "</p>")


def sec_bank_chain(eng) -> str:
    try:
        fv, bk, kr, ss = _view(eng)
    except Exception:  # noqa: BLE001
        return ""
    if sum(1 for s in ss if s["state"] != "na") < 3:
        return ""
    from wsb.data.fdic_failures import RES
    summ = f"看近 12 個月倒閉的銀行（{fv.get('n12', 0)} 家）、和歷史比、和台灣的關係"
    rows = "".join(f'<tr><td class="nw">{EMO[s["state"]]} <b>{i}. {esc(s["zh"])}</b></td><td>{s["now"]}'
                   f'<div class="small muted">{esc(s["why"])}</div></td><td class="small muted nw">{esc(str(s.get("asof") or "—"))}</td></tr>'
                   for i, s in enumerate(ss, 1))
    fails = "".join(f'<tr><td>{esc(r["date"])}</td><td>{esc(r["name"])}</td><td class="small">{esc(r["city"])}</td>'
                    f'<td class="r">{r["assets"]:,.0f}</td><td class="r">{num(r.get("cost"), 0)}</td>'
                    f'<td class="small">{esc(RES.get(r["res"], r["res"]))}</td></tr>'
                    for r in (fv.get("last12") or [])[:30])
    tw = ('<p class="small"><b>和台灣的關係</b>：美國銀行出事，第一個傳過來的是美元資金變貴（台灣的銀行和壽險公司借美元做避險的成本上升）'
          '和美國公司債、商用不動產證券跌價（壽險公司持有很多）；股市上通常是金融股先被賣。台灣本地銀行自己的逾放與房貸壓力，'
          '看台灣頁「台灣家庭與銀行壓力」。</p>')
    body = (f'<p class="rimp big2"><b>{T("一句話看懂：" + lead(ss), "")}</b></p>'
            f'<p>{T("一家銀行倒閉要變成「連環爆」，通常照這個順序走：利率上升 → 手上債券跌價 → 沒保險的大戶起疑提款 → 銀行被迫賣債、損失變真的 → 向聯準會借急錢 → 倒閉 → 大家去檢查下一家長得像的銀行。下面每一環都用本站正在抓的資料亮燈。", "")}</p>'
            f'<div class="scroll"><table class="mini"><thead><tr><th>環節</th><th>現在</th><th>資料日</th></tr></thead><tbody>{rows}</tbody></table></div>'
            f'<details class="sgx"><summary>{T(summ, "Details")}</summary>'
            + (f'<div class="scroll"><table class="mini"><thead><tr><th>倒閉日</th><th>銀行</th><th>地點</th><th class="r">資產（百萬美元）</th>'
               f'<th class="r">FDIC 估計損失（百萬美元）</th><th>處理方式</th></tr></thead><tbody>{fails}</tbody></table></div>' if fails else "")
            + history_line(fv) + tw
            + '<p class="small">更細的資料：金絲雀燈號（貼現窗口、存款、資金市場）、'
              '<a href="#stability" data-jump="st-fsr">官方點名的四個壓力點</a>（銀行債券帳面損失）、企業危機雷達（個別銀行）、銀行放款調查。</p>'
            + '</details>'
            + '<p class="note">燈號規則：①升息定價燈（期貨押第三次會議後至少再升一碼＝🟡、兩碼＝🔴）；②債券帳面損失占股東權益落在 2010 年以來最大 10%，'
              '或一年內多 3 個百分點以上＝🟡；③沒保險存款比例在自己歷史第 80 百分位以上＝🟡；④銀行存款 4 週變化的金絲雀燈，'
              '或 KRE 比標普 3 個月落在 5 年最差 5%＝🟡，存款燈紅＝🔴；⑤貼現窗口、SOFR−IORB、逆回購任一亮燈＝🟡，貼現窗口紅燈＝🔴；'
              '⑥近 12 個月倒閉資產 ≥ 100 億美元或 ≥ 10 家＝🟡、≥ 500 億美元＝🔴；⑦私募信貸贖回與 CCC−BB 利差任一亮燈＝🟡、兩個都紅＝🔴。'
              '只有④和⑥（分水嶺）會進網站鈴鐺。資料：<a href="https://www.fdic.gov/bank-failures/failed-bank-list" target="_blank" rel="noopener">FDIC 倒閉銀行名單</a>'
              '（BankFind API，每天更新）、FDIC 全體銀行季報、FRED（H.8 銀行存款、H.4.1 貼現窗口、SOFR、10 年期美債）、CME 期貨、Yahoo（KRE、SPY）。'
              '描述現況，不是預測；亮燈代表條件在累積，不代表一定會倒。</p>')
    return card("銀行連鎖倒閉鏈：一家倒，會不會傳到下一家", "Bank contagion chain", body, "wide")
