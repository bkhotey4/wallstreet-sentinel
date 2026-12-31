"""航道監測卡（能源通膨分頁）：IMF PortWatch 每日船隻通過數 → 先動的資產 → 傳到哪些產業。數字全部由 wsb.data.chokepoints 算出。"""
from __future__ import annotations

import re
from typing import Dict, Optional

import pandas as pd

from tools.sitekit import T, card, cls, esc, line_chart, num, tpe_today

ICON = {"red": "🔴", "yellow": "🟡", "green": "🟢"}
WORD = {"red": "大幅減少", "yellow": "偏少", "green": "正常"}


def _px_since(eng, sym: str, day: Optional[str]) -> Optional[Dict]:
    """Price now and its % change since the trading day before `day` (None if the series does not reach back)."""
    try:
        s = eng.market.series(sym).dropna()
    except Exception:  # noqa: BLE001
        return None
    if not day or len(s) < 2:
        return None
    before = s[s.index < pd.Timestamp(day)]
    if not len(before) or (pd.Timestamp(day) - before.index[-1]).days > 10:
        return None
    if float(before.iloc[-1]) <= 0:  # a zero/negative base (e.g. a bad print, oil futures 2020-04) has no meaningful % change
        return None
    return {"now": float(s.iloc[-1]), "then": float(before.iloc[-1]), "chg": (float(s.iloc[-1]) / float(before.iloc[-1]) - 1) * 100,
            "then_date": before.index[-1].strftime("%Y-%m-%d")}


def _pct_less(r: Dict) -> str:
    return f"少了 {(1 - r['ratio']) * 100:.0f}%" if r["ratio"] < 1 else f"多了 {(r['ratio'] - 1) * 100:.0f}%"


# 2026-11-29 (backlog): the spill-over list follows the routes that are actually off — Panama low water is not Hormuz.
SPILL = {
    "oil": "油價：航空（燃油是最大成本之一）、塑化與化工原料、貨運卡車；台灣的中油牌價由平穩機制吸收一部分。",
    "asia_oil": "亞洲進口油價：中日韓台的原油多走麻六甲，繞道或保費上升會先墊高亞洲煉油與電力成本。",
    "box": "運費與航程：亞洲到歐洲的貨櫃改繞好望角，歐洲零售與汽車業的進口零件晚到、庫存成本上升；貨櫃航運公司運價收入增加。",
    "cape": "好望角船變少：可能是紅海恢復通航、不必再繞道（運價壓力下降），也可能是全球貿易轉弱；要和曼德海峽一起看。",
    "panama": "巴拿馬運河：美國穀物與液化天然氣往亞洲要繞道，美東到亞洲運價與到貨時間拉長。",
    "taiwan": "台灣海峽：東亞貨櫃與原料航線、船舶保險費率，以及半導體供應鏈的交期風險。",
    "rates": "通膨與利率：運輸成本最後反映到商品價格，央行降息的空間變小，這條線接到本頁的「能源傳導鏈」卡。",
}
ROUTE_SPILL = {"chokepoint6": ["oil", "rates"], "chokepoint5": ["asia_oil", "oil", "rates"], "chokepoint4": ["box", "rates"],
               "chokepoint1": ["box", "rates"], "chokepoint7": ["cape"], "chokepoint2": ["panama", "rates"], "chokepoint11": ["taiwan"]}


def spill_html(ids) -> str:
    keys = []
    for pid in ids:
        for k in ROUTE_SPILL.get(pid, []):
            if k not in keys:
                keys.append(k)
    if "rates" in keys:                                  # the rates line closes the chain
        keys = [k for k in keys if k != "rates"] + ["rates"]
    if not keys:
        return ""
    return '<h3>接著會傳到哪裡</h3><ul class="small">' + "".join(f"<li>{SPILL[k]}</li>" for k in keys) + "</ul>"


PLA_PAGE = "https://portoflosangeles.org/business/statistics/container-statistics"


def freight_line(blocked: bool, d: Optional[Dict] = None) -> str:
    """11-30 backlog 「航道加運價」: ships counted on one side, what shipping costs on the other (SCFI, the 產業體檢 card's data).
    Only the week's move is judged (the site has kept SCFI only since 2026-11-13): ±5% in a week is this site's own line."""
    if d is None:
        try:
            from wsb.data import freight as FRT
            d = FRT.load()
        except Exception:  # noqa: BLE001
            d = {}
    h = (d or {}).get("scfi") or []
    if len(h) < 2 or not h[-2][1]:
        return ""
    (d0, v0), (d1, v1) = h[-2], h[-1]
    wk = (v1 / v0 - 1) * 100
    if wk >= 5:
        say = "運費這週明顯跳升，" + ("航道的問題可能正在傳到運費。" if blocked else "但航道本身沒有異常，原因要看其他消息。")
    elif wk <= -5:
        say = "運費這週明顯下跌，" + ("貨櫃市場沒有把航道問題當成新的衝擊。" if blocked else "航運公司的獲利會先受影響。")
    else:
        say = "運費這週沒有大動" + ("：貨櫃市場這週沒有把航道偏低當成新的衝擊。" if blocked else "。")
    return (f'<p>📦 <b>貨櫃運費</b>（上海出口集裝箱運價指數 SCFI，{esc(d1)}）：{v1:,.0f} 點，比上週（{esc(d0)}）{wk:+.1f}%。{say}'
            '<span class="small muted">（荷姆茲主要走油輪，貨櫃船主要受紅海、曼德海峽影響；運價和航運股的對照在產業體檢的「貨櫃運價 SCFI × 航運股」卡。'
            '一週 ±5% 是本站自訂的線，本站 2026-11-13 才開始存運價，還不能和長期比。）</span></p>')


WHY_ZH = (("consumer spending", "消費者持續花錢"), ("replenishing inventor", "零售商補庫存"), ("trade policy", "貿易政策改變"),
          ("tariff", "關稅"), ("shipping routes", "其他國際航線受阻"), ("front-load", "搶在政策前進貨"), ("holiday", "節慶備貨"))


def why_zh(why: str) -> str:
    """The port's own reasons, phrase by phrase; any part this table does not know is shown in English, quoted."""
    parts = [p.strip() for p in re.split(r",\s*(?:and\s+)?|\s+and\s+", why or "") if p.strip()]
    out = []
    for p in parts:
        z = next((zh for k, zh in WHY_ZH if k in p.lower()), None)
        out.append(z or f"「{p}」")
    return "、".join(dict.fromkeys(out))


def port_line(v: Optional[Dict] = None, today=None) -> str:
    """11-30 backlog 「LA/Long Beach 港口吞吐量」: the US end of the same ships — Port of LA loaded imports (wsb/data/port_la)."""
    if v is None:
        try:
            from wsb.data import port_la as PLA
            v = PLA.view()
        except Exception:  # noqa: BLE001
            v = None
    if not v or v.get("li_yoy") is None:
        return ""
    mo = int(v["ym"][5:])
    rk = f'{v["since"]} 年以來 {mo} 月最多' if v["rank"] == 1 else f'{v["since"]} 年以來 {mo} 月第 {v["rank"]} 多（共 {v["n_years"]} 年）'
    s3 = "" if v.get("s3_yoy") is None else f'；近 3 個月合計 {v["s3_yoy"]:+.1f}%'
    ex = "" if v.get("le_yoy") is None else f'；滿櫃出口 {v["le_yoy"]:+.1f}%'
    big = v["li_yoy"] >= 10
    say = ("進口明顯變多：美國這一端還在大量買亞洲的貨（對台灣出口、航運股是支撐）" if big else
           "進口明顯變少：美國這一端買得少了（台灣出口、航運股要留意）" if v["li_yoy"] <= -10 else "進口和去年差不多")
    why = why_zh(v.get("why") or "")
    w = (f'港方（<a href="{esc(v["rel_url"])}" target="_blank" rel="noopener">{esc(v["rel_date"])} 新聞稿</a>）說原因是：{esc(why)}。'
         if why else "")
    tail = ("若是補庫存或搶在政策前進貨，之後幾個月可能回落，要看下個月。" if big and ("貿易政策" in why or "關稅" in why or "補庫存" in why) else "")
    from wsb.data.port_la import due_month
    due = due_month(today or tpe_today())
    late = f'⚠️ {int(due[5:])} 月的數字港方照慣例應該已經公布，本站還沒讀到，先顯示 {mo} 月。' if v["ym"] < due else ""
    return (f'<p>🇺🇸 <b>美國這一端</b>（洛杉磯港，{esc(v["ym"])}）：滿櫃進口 {v["li"] / 1e4:,.1f} 萬 TEU，比去年同月 {v["li_yoy"]:+.1f}%，{rk}{s3}{ex}。'
            f'{say}。{w}{tail}{late}'
            f'<span class="small muted">（TEU＝一個 20 呎貨櫃。資料：<a href="{PLA_PAGE}" target="_blank" rel="noopener">洛杉磯港統計頁</a>，每月中旬更新上個月；'
            '長灘港的統計頁擋自動讀取，沒有放。比去年 ±10% 是本站自訂的線。）</span></p>')


def sec_chokepoints(eng) -> str:
    try:
        from wsb.data import chokepoints as CP
        v = CP.view()
    except Exception:  # noqa: BLE001
        v = None
    if not v:
        return ""
    rows = v["rows"]
    bad = [r for r in rows if r["st"] != "green" and r["ratio"] is not None]
    worst = min(bad, key=lambda r: r["ratio"]) if bad else None
    if worst:
        lead = (f'{worst["zh"]}最近 7 天平均每天 {worst["cur"]:.0f} 艘船通過，平常約 {worst["base"]:.0f} 艘（{_pct_less(worst)}）'
                + (f'，從 {worst["since"]} 起一直偏低' if worst.get("since") else "") + "。"
                + ("".join(f'{r["zh"]}也{WORD[r["st"]]}（平常的 {r["ratio"] * 100:.0f}%' + (f'，{r["since"]} 起' if r.get("since") else "") + '）。'
                     for r in bad if r is not worst)))
    else:
        lead = f'{len(rows)} 條主要航道的船隻通過數都在平常範圍內。'
    dt = v.get("detour") or {}
    if dt.get("on"):
        lead += f'紅海的船改走非洲南端：好望角是平常的 {dt["cape"] * 100:.0f}%，航程多 1～2 週。'

    chain = []
    for r in sorted(bad, key=lambda r: r["ratio"]):
        line = f'<li><b>{esc(r["zh"])}</b>（{esc(r["what"])}）→ 先動的：{esc(r["first"])}。'
        if r["id"] in ("chokepoint6", "chokepoint5"):
            p = _px_since(eng, "BZ=F", r.get("since"))
            if p:
                line += (f'布蘭特原油在 {p["then_date"]} 是 {p["then"]:.1f} 美元，現在 {p["now"]:.1f} 美元'
                         f'（<span class="{cls(p["chg"])}">{p["chg"]:+.0f}%</span>）。')
            if r.get("tk") is not None and r.get("tk_base"):
                line += f'油輪每天 {r["tk"]:.1f} 艘，平常 {r["tk_base"]:.0f} 艘。'
        chain.append(line + "</li>")
    spill = spill_html([r["id"] for r in bad])

    trs = "".join(
        f'<tr{" class=hl" if r["st"] != "green" else ""}><td>{ICON[r["st"]]} {T(r["zh"], r["en"])}</td>'
        f'<td class="r"><b>{r["cur"]:.0f}</b></td><td class="r">{num(r["base"], 0)}</td><td class="r">{num(r["yoy"], 0)}</td>'
        f'<td class="r {cls((r["ratio"] or 1) - 1)}">{num(r["ratio"] * 100 if r["ratio"] is not None else None, 0)}%</td>'
        f'<td class="r">{r["pct"]:.0f}</td><td class="r small">{num(r["tk"], 1)}／{num(r["tk_base"], 0)}</td>'
        f'<td class="small muted">{esc(r["since"] or "—")}</td></tr>' for r in rows)
    table = (f'<div class="scroll"><table class="mini"><thead><tr><th>{T("航道", "Chokepoint")}</th>'
             f'<th class="r">{T("最近 7 天／天", "7-day avg")}</th><th class="r">{T("平常", "Normal")}</th><th class="r">{T("去年同期", "Year ago")}</th>'
             f'<th class="r">{T("是平常的", "vs normal")}</th><th class="r">{T("2019 年來排名", "Pctile")}</th>'
             f'<th class="r">{T("油輪 現在／平常", "Tankers")}</th><th>{T("偏低起始日", "Low since")}</th></tr></thead><tbody>{trs}</tbody></table></div>')
    pick = worst or rows[0]
    chart = line_chart("cp_" + pick["id"], pick["weekly"], f'{pick["zh"]}：每天通過船數（7 天平均，每週一點）', 0,
                       fixed=(0.0, float(pick["weekly"].max()) * 1.1 or 1.0))     # ship counts start at zero
    what = "".join(f'<li><b>{esc(r["zh"])}</b>：{esc(r["what"])}。</li>' for r in rows)
    note = (f'資料：<a href="{CP.PAGE}" target="_blank" rel="noopener">IMF PortWatch</a>，用衛星收到的船舶 AIS 訊號計數，2019 年起每天一筆；'
            f'最新資料日 {esc(v["date"])}（PortWatch 約每週更新，通常落後 3～7 天）。「平常」是一年前以前所有 7 天平均的中位數；曼德海峽、蘇伊士運河、好望角改用 2023-11 胡塞武裝攻擊商船之前的中位數，否則 2024 年起的長期繞道會被當成「平常」。'
            '燈號是本站自訂：比平常少一半以上是 🔴，少 25% 以上或落在 2019 年以來最低 10% 是 🟡。'
            '限制：只數有開 AIS 的船，戰區船隻常關掉訊號，所以數字可能比實際少；船少不一定是封鎖，也可能是船公司自己避開。描述現況，不是預測。')
    g = v.get("gscpi")
    gline = ""
    if g:
        lvl = {"red": "很高，供應鏈明顯塞住", "yellow": "偏高，供應鏈有點塞", "green": "在正常範圍"}[g["st"]]
        trend = "" if g["chg3"] is None else (f'，3 個月前是 {g["v"] - g["chg3"]:+.2f}（' + ("變更塞" if g["chg3"] > 0.2 else "變順" if g["chg3"] < -0.2 else "差不多") + "）")
        gline = (f'<p>{ICON[g["st"]]} <b>整體供應鏈壓力</b>（紐約聯準會 GSCPI，{esc(g["month"])}）：{g["v"]:+.2f}，{lvl}{trend}。'
                 f'{g["start"]} 年以來排第 {g["pct"]:.0f} 百分位；最高是 {esc(g["peak_m"])}' + ("（疫情塞港）" if str(g["peak_m"])[:4] in ("2020", "2021", "2022") else "") + f' 的 {g["peak"]:+.1f}。'
                 '<span class="small muted">（數字是「比長期平均高幾個標準差」，0 是平常；把運費、交貨時間、積壓訂單合起來算，'
                 f'<a href="{CP.GSCPI_PAGE}" target="_blank" rel="noopener">紐約聯準會</a>每月初更新。≥1 黃、≥2 紅是本站自訂。）</span></p>')
    body = (f'<p class="rimp big2"><b>{esc(lead)}</b></p>'
            + (f'<ul>{"".join(chain)}</ul>' if chain else "")
            + gline + freight_line(bool(bad)) + port_line()
            + chart
            + f'<details class="sgx"><summary>{T("看七條航道的數字、各走什麼貨、會傳到哪些產業", "Details")}</summary>'
            + table + spill + f'<h3>每條航道走的是什麼</h3><ul class="small">{what}</ul></details>'
            + f'<p class="note">{note}</p>')
    return card("航道監測：船還過得去嗎", "Shipping chokepoints: are ships getting through", body, "wide")
