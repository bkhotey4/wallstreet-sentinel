"""利率衝擊雷達 card — Treasury yields → AI / tech stocks, with plain-language readings from fixed rules."""
from __future__ import annotations

from typing import Dict, List

from tools.sitekit import T, card, cls, esc, num


def _dist(w: Dict) -> str:
    """Yields: distance in bp; everything else: % of the line."""
    if w["t"] in ("^TNX", "^TYX"):
        return f"{abs(w['dist']) * 100:.0f}bp"
    return f"{abs(w['dist_pct']):.1f}%"


def readings(r: Dict) -> List[Dict]:
    """🔑 what the numbers add up to (descriptive; thresholds stated in the note)."""
    out: List[Dict] = []
    d = r.get("decomp") or {}
    if d.get("d_nominal") is not None and abs(d["d_nominal"]) >= 0.25:
        drv = d.get("driver")
        why = {"real": ("實質利率（投資人要求的真實報酬）", "real yields"), "breakeven": ("通膨預期", "inflation expectations")}.get(drv, ("", ""))
        out.append({"lv": "alert" if d["d_nominal"] > 0 else "info",
                    "zh": f"10 年期殖利率 3 個月{'上升' if d['d_nominal'] > 0 else '下降'} {abs(d['d_nominal']) * 100:.0f}bp，主要來自{why[0]}"
                          + (f"（{d['d_real'] * 100:+.0f}bp）；通膨預期只變動 {d['d_breakeven'] * 100:+.0f}bp" if drv == "real" else "")
                          + "。",
                    "en": f"10-year {d['d_nominal'] * 100:+.0f}bp in 3 months, driven by {why[1]}."})
    for b in r.get("beta") or []:
        if b["t"] in ("^SOX", "QQQ") and b.get("beta_pct") is not None and b["beta_pct"] <= 10 and b["beta"] < 0:
            out.append({"lv": "alert", "zh": f"{b['zh']}對殖利率特別敏感：近半年殖利率每升 10bp，平均{'跌' if b['beta'] < 0 else '漲'} {abs(b['beta']):.2f}%，"
                                             f"敏感度在自己歷史最極端的 {max(1, round(b['beta_pct']))}%——現在利率的每一次跳動，都會直接打到這類股票。",
                        "en": f"{b['en']} is unusually rate-sensitive: {b['beta']:+.2f}% per +10bp (bottom {b['beta_pct']:.0f}% of its history)."})
            break
    g = r.get("gap") or {}
    if g.get("erp") is not None and g.get("erp_pct") is not None and g["erp_pct"] <= 10:
        out.append({"lv": "alert", "zh": f"股票風險溢酬只剩 {g['erp']:.2f} 個百分點（企業盈餘殖利率 {g['ey']:.2f}% − 10 年實質利率），是 {g['erp_since']} 年有資料以來第 {g['erp_pct']:.0f} 百分位："
                                         "買股票比買抗通膨公債多拿的報酬，在這段資料裡幾乎是最少——估值對利率上升的緩衝很薄。",
                    "en": f"Equity risk premium {g['erp']:.2f}pp — {g['erp_pct']:.0f}th percentile since {g['erp_since']}."})
    if g.get("gap") is not None and g["gap"] < 0 and g.get("y1987") is not None:
        out.append({"lv": "watch", "zh": f"「像 1987」的量化檢查：10 年期殖利率（{g['nominal']:.2f}%）高於股票盈餘殖利率（{g['ey']:.2f}%），差距 {g['gap']:+.2f} 個百分點，方向和 1987 年一樣；"
                                         f"但 1987 年 7 月的差距是 {g['y1987']:+.2f}" + (f"、2000 年初是 {g['y2000']:+.2f}" if g.get("y2000") is not None else "") + ("，現在小得多。" if abs(g["gap"]) < abs(g["y1987"]) * 0.5 else "，現在已經接近那時候的程度。")
                                         + (f"而且有資料以來有 {g['neg_share']:.0f}% 的季度差距都是負的，" if g.get("neg_share") is not None else "")
                                         + "所以它代表「股票相對公債偏貴」，不是崩盤的時間點。",
                    "en": f"'Like 1987' check: bond yield above the earnings yield ({g['gap']:+.2f}pp) — same sign as 1987 ({g['y1987']:+.2f}) but far smaller; "
                          + (f"negative in {g['neg_share']:.0f}% of quarters since 1962, " if g.get("neg_share") is not None else "")
                          + "so it is a valuation statement, not timing."})
    j = r.get("joint") or {}
    if j.get("now"):
        fm = (f"之後 20 個交易日費半的中位數 {j['fwd_med']:+.1f}%，和所有時候（{j['base_med']:+.1f}%）差不多，"
              if j.get("fwd_med") is not None else "")
        out.append({"lv": "alert", "zh": f"利率上升正同時打到半導體：到 {j['asof'][5:].replace('-', '/')} 為止的 3 個交易日，10 年期殖利率 {j['dy_bp']:+.0f}bp"
                                         f"（平常 3 天約 ±{j['sy_bp']:.0f}bp）、費半 {j['rs']:+.1f}%（平常約 ±{j['ss']:.1f}%），兩邊都超過平常的 {j['k']:g} 倍。"
                                         f"{j['since']} 年以來這種情況約每年 {j['per_yr']:.1f} 次；{fm}所以它說明「現在發生什麼」，不預告接下來。",
                    "en": f"Rates shock hitting chips: 10-year {j['dy_bp']:+.0f}bp and SOX {j['rs']:+.1f}% over 3 days (both > {j['k']:g}× usual); "
                          f"~{j['per_yr']:.1f}/yr since {j['since']}, no edge for the next 20 days."})
    near = [w for w in (r.get("watch") or []) if not w["hit"] and w["dist_pct"] <= 5]
    hit = [w for w in (r.get("watch") or []) if w["hit"]]
    if hit:
        out.append({"lv": "alert", "zh": "已觸及的警戒線：" + "、".join(f"{w['zh']} {w['now']:,.2f}（線 {w['line']}）" for w in hit) + "。",
                    "en": "Lines crossed: " + ", ".join(w["en"] for w in hit)})
    if near:
        out.append({"lv": "watch", "zh": "接近警戒線（5% 以內）：" + "、".join(f"{w['zh']} {w['now']:,.2f}，距離 {_dist(w)}" for w in near) + "。",
                    "en": "Near a watch line: " + ", ".join(w["en"] for w in near)})
    f = r.get("fiscal") or {}
    if f.get("pct") is not None and f["pct"] >= 70:
        out.append({"lv": "watch", "zh": f"聯邦利息支出已占稅收 {f['ratio']:.1f}%（{f['since']} 年以來第 {f['pct']:.0f} 百分位；歷史最高 {f['max']:.0f}% 在 {f['max_q']} 年）：利息支出越高，赤字越大、需要發行的公債就越多，市場要消化的供給也越多。",
                    "en": f"Federal interest = {f['ratio']:.1f}% of tax receipts ({f['pct']:.0f}th pctile since {f['since']})."})
    gl = r.get("global") or {}
    if gl.get("together"):
        by = {x["key"]: x for x in gl.get("rows") or []}
        out.append({"lv": "alert", "zh": "美國與日本長債同步上衝：" + "、".join(f"{by[k]['zh']} {by[k]['chg_bp']:+.0f}bp" for k in ("us10", "jp10", "jp30") if k in by)
                                         + f"（{gl['step']} 個交易日，都在各自歷史變化的前 {100 - gl['hot_pct']:.0f}%）。長債賣壓跨國一起出現時，常是全球資金在重新配置，不只是單一國家的消息。",
                    "en": "US and Japanese long bonds selling off together (each 20-day rise in the top of its own history)."})
    hd = gl.get("hedged") or {}
    if hd.get("pickup") is not None and hd["pickup"] < 0:
        out.append({"lv": "watch", "zh": f"日本投資人買美債避險後只剩約 {hd['hedged']:.2f}%，比直接買日本 10 年債（{hd['jgb10']:.2f}%）少 {abs(hd['pickup']):.2f} 個百分點："
                                         "日本是美債最大的海外買家之一，這個差距為負時，買盤更可能留在日本。",
                    "en": f"Yen-hedged US 10-year ≈ {hd['hedged']:.2f}% vs JGB 10-year {hd['jgb10']:.2f}% — buying at home pays more."})
    order = {"alert": 0, "watch": 1, "info": 2}
    return sorted(out, key=lambda x: order[x["lv"]])


def _rate_map(rows, window):
    from tools import viz as VZ
    from math import isfinite
    rows = [r for r in rows if r.get("beta") is not None and isfinite(r["beta"])]
    if not rows:
        return ""
    moves = (-20, -10, 10, 20)
    scale = max(abs(r["beta"]) * 2 for r in rows) or 1.0
    data = []
    for r in rows:
        ticker = r.get("t") or r["zh"]
        cells = []
        for bp in moves:
            change = r["beta"] * bp / 10
            value = f"{change:+.2f}%" if abs(change) >= 0.005 else "0.00%"
            cells.append((value, change / scale, f"{ticker} · {bp:+} bp|{value}"))
        data.append((esc(ticker), cells))
    return (f'<p class="small">{T(f"美國 10 年債殖利率變動時，股價通常怎麼走？近 {window} 個交易日的線性估算，顏色越深代表幅度越大。", f"Estimated co-movement with US 10Y yields over {window} trading days. Darker shading means a larger move.")}</p>'
            + VZ.heat([f"{x:+} bp" for x in moves], data, "vz-compact", first="10Y")
            + f'<p class="small muted">{T("只描述歷史連動，無法單靠利率預測股價。下表保留原始係數與歷史排名。", "Historical sensitivity only. Benchmark coefficients and ranks follow.")}</p>')


def sec_rates_radar(eng) -> str:
    r = getattr(eng, "rates_radar", None) or {}
    if not r.get("available"):
        return ""
    from tools.site_quant import _takeaways
    body = _takeaways(readings(r))
    d = r.get("decomp") or {}
    if d:
        def row(zh, en, v, dv):
            return (f'<tr><td>{T(zh, en)}</td><td class="r"><b>{num(v, 2)}%</b></td>'
                    f'<td class="r {cls(dv)}">{(num(dv * 100, 0, sign=True) + " bp") if dv is not None else "—"}</td></tr>')
        body += (f'<h3>{T("1. 殖利率為什麼漲", "1. Why yields moved")}</h3><div class="scroll"><table class="mini"><thead><tr><th></th><th class="r">{T("目前", "Now")}</th>'
                 f'<th class="r">{T("3 個月變化", "3-month change")}</th></tr></thead><tbody>'
                 + row("10 年期名目殖利率", "10-year nominal", d.get("nominal"), d.get("d_nominal"))
                 + row("＝ 實質利率", "= real yield", d.get("real"), d.get("d_real"))
                 + row("＋ 通膨預期", "+ breakeven inflation", d.get("breakeven"), d.get("d_breakeven"))
                 + row("期限溢酬（長債的額外報酬要求）", "Term premium", d.get("term_premium"), d.get("d_term_premium"))
                 + f'</tbody></table></div><p class="small muted">{T("資料日", "As of")} {esc(d.get("date", ""))}</p>')
    g = r.get("gap") or {}
    if g:
        body += (f'<h3>{T("2. 股票 vs 公債（含 1987 對照）", "2. Stocks vs bonds (with 1987)")}</h3><div class="kv">'
                 f'<div><span class="muted">{T("企業盈餘殖利率", "Earnings yield")}</span><b>{num(g["ey"], 2)}%</b></div>'
                 f'<div><span class="muted">{T("− 10 年期殖利率", "− 10-year yield")}</span><b class="{cls(g["gap"])}">{num(g["gap"], 2, sign=True)}</b></div>'
                 + (f'<div><span class="muted">{T("股票風險溢酬（− 實質利率）", "Equity risk premium")}</span><b>{num(g["erp"], 2)}</b>'
                    f'<span class="small muted">{T("第", "pctile")} {num(g.get("erp_pct"), 0)} {T("百分位", "")}</span></div>' if g.get("erp") is not None else "")
                 + f'<div><span class="muted">{T("1987 年 7 月", "Jul 1987")}</span><b>{num(g.get("y1987"), 2, sign=True)}</b></div>'
                 f'<div><span class="muted">{T("2000 年初", "Early 2000")}</span><b>{num(g.get("y2000"), 2, sign=True)}</b></div></div>'
                 f'<p class="small muted">{T("盈餘殖利率＝非金融企業稅後盈餘 ÷ 其股票市值（官方 Z.1 與 BEA 季資料，市值用標普漲跌推到今天）", "Earnings yield = non-financial corporate after-tax profits ÷ their equity value (Z.1/BEA, rolled forward with the S&P)")}'
                 f'・{T("盈餘季度", "profits quarter")} {esc(g.get("ey_q", ""))}</p>')
    bt = r.get("beta") or []
    rate_map = _rate_map(bt + (r.get("ai_beta") or []), r.get("beta_window", 126))
    if bt:
        rows = "".join(f'<tr><td>{T(b["zh"], b["en"])}</td><td class="r"><b class="{cls(b["beta"])}">{num(b["beta"], 2, sign=True)}%</b></td>'
                       f'<td class="r">{num(b.get("beta_pct"), 0)}</td><td class="r">{num(b.get("corr"), 2)}</td></tr>' for b in bt)
        body += (f'<h3>{T("3. 科技股對利率有多敏感", "3. How rate-sensitive tech is")}</h3>{rate_map}<div class="scroll"><table class="mini"><thead><tr><th></th>'
                 f'<th class="r">{T("殖利率每 +10bp", "per +10bp")}</th><th class="r">{T("歷史百分位", "pctile")}</th><th class="r">{T("相關係數", "corr")}</th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div>')
    elif rate_map:
        body += rate_map
    wl = r.get("watch") or []
    if wl:
        rows = "".join(f'<tr><td>{T(w["zh"], w["en"])}</td><td class="r"><b>{num(w["now"], 2)}</b></td><td class="r">{w["line"]}（{T("向上" if w["side"] == "above" else "向下", w["side"])}）</td>'
                       f'<td class="r {"dn" if w["hit"] else ""}">{T("已觸及", "crossed") if w["hit"] else _dist(w)}</td></tr>' for w in wl)
        body += (f'<h3>{T("4. 警戒線距離", "4. Distance to watch lines")}</h3><div class="scroll"><table class="mini"><thead><tr><th></th><th class="r">{T("目前", "Now")}</th>'
                 f'<th class="r">{T("警戒線", "Line")}</th><th class="r">{T("距離", "Distance")}</th></tr></thead><tbody>{rows}</tbody></table></div>'
                 f'<p class="small muted">{T("MOVE 125、IXG 125 是財經媒體引用的警戒線；10 年 5.25%、30 年 5.5% 是本站自訂的整數參考線。全部可以在 settings.yaml 的 rates_radar.watch 調整。這裡用即時報價，上方第 1 項用 FRED 的收盤資料，所以殖利率可能差幾個 bp。", "MOVE/IXG lines are those cited in the media; the yield lines are round-number references set here (editable).")}</p>')
    f = r.get("fiscal") or {}
    if f:
        body += (f'<h3>{T("5. 美國財政壓力", "5. US fiscal strain")}</h3><div class="kv">'
                 f'<div><span class="muted">{T("利息支出 ÷ 稅收", "Interest ÷ tax receipts")}</span><b>{num(f["ratio"], 1)}%</b><span class="small muted">{T("一年前", "1y ago")} {num(f.get("ratio_1y"), 1)}%</span></div>'
                 f'<div><span class="muted">{T("年化利息支出", "Interest (annual)")}</span><b>{num(f["interest_bn"] / 1000, 2)} {T("兆美元", "tn USD")}</b></div>'
                 + (f'<div><span class="muted">{T("聯邦債務總額", "Total public debt")}</span><b>{num(f["debt_tn"], 1)} {T("兆美元", "tn USD")}</b><span class="small muted">{esc(f.get("debt_q", ""))}</span></div>' if f.get("debt_tn") else "")
                 + f'</div><p class="small muted">{T("BEA 季資料（年化），資料季度", "BEA quarterly (annualised), quarter")} {esc(f["q"])}</p>')
    au = r.get("auctions") or []
    if au:
        rows = "".join(f'<tr><td>{esc(a.get("date", ""))}</td><td>{esc(a.get("term", ""))}</td><td class="r">{num(a.get("high_yield"), 3)}%</td>'
                       f'<td class="r">{num(a.get("btc"), 2)}</td><td class="r">{num(a.get("indirect"), 1)}%</td><td>{esc(a.get("verdict") or "—")}</td></tr>' for a in au)
        body += (f'<h3>{T("6. 長天期美債標售", "6. Long-end auctions")}</h3><div class="scroll"><table class="mini"><thead><tr><th>{T("日期", "Date")}</th><th>{T("年期", "Term")}</th>'
                 f'<th class="r">{T("得標利率", "Yield")}</th><th class="r">{T("投標倍數", "Bid/cover")}</th><th class="r">{T("海外法人", "Indirect")}</th>'
                 f'<th>{T("和近期比", "vs recent")}</th></tr></thead><tbody>{rows}</tbody></table></div>')
    ai = [a for a in (r.get("ai") or []) if a.get("cost") is not None or a.get("debt_growth") is not None]
    if ai:
        def per(a):
            de = a.get("debt_end")
            return esc(a.get("end") or "") + (f'（{T("負債", "debt")} {esc(de)}）' if de and de != a.get("end") else "")
        rows = "".join(f'<tr><td><b>{esc(a["sym"])}</b></td><td class="r">{T(num(a["debt_bn"] * 10, 0) + " 億", num(a["debt_bn"], 1) + " bn") if a.get("debt_bn") else "—"}</td>'
                       f'<td class="r">{(num(a["cost"], 1) + "%") if a.get("cost") is not None else "—"}</td><td class="r">{num(a.get("debt_growth"), 0, sign=True, pct=True)}</td>'
                       f'<td class="r">{(num(a["int_burden"], 1) + "%") if a.get("int_burden") is not None else "—"}</td><td class="small muted">{per(a)}</td></tr>' for a in ai)
        body += (f'<h3>{T("7. AI 公司的借錢成本", "7. What AI companies pay to borrow")}</h3><div class="scroll"><table class="mini"><thead><tr><th></th>'
                 f'<th class="r">{T("總負債（美元）", "Total debt (USD)")}</th><th class="r">{T("平均借款成本", "Avg cost of debt")}</th><th class="r">{T("負債年增", "Debt y/y")}</th><th class="r">{T("利息／營業利益", "Interest/EBIT")}</th><th>{T("財報期", "Period")}</th></tr></thead>'
                 f'<tbody>{rows}</tbody></table></div><p class="small muted">{T("平均借款成本＝近 12 個月利息支出 ÷ 目前負債，反映的是舊債與新債的平均；新發債的利率通常更高。", "Average cost = TTM interest ÷ debt; new issues usually cost more.")}</p>')
    gl = r.get("global") or {}
    if gl.get("rows"):
        rows = "".join(f'<tr><td>{T(x["zh"], x["en"])}</td><td class="r"><b>{num(x["now"], 2)}%</b></td>'
                       f'<td class="r {cls(x["chg_bp"])}">{num(x["chg_bp"], 0, sign=True)} bp</td><td class="r">{num(x.get("chg_pct"), 0)}</td>'
                       f'<td class="r">{num(x.get("lvl_pct"), 0)}</td><td class="small muted">{esc(x["since"])}–{esc(x["asof"])}</td></tr>' for x in gl["rows"])
        body += (f'<h3>{T("8. 全球長債：美、日、英、德", "8. Global long bonds: US, Japan, UK, Germany")}</h3><div class="scroll"><table class="mini"><thead><tr><th></th>'
                 f'<th class="r">{T("殖利率", "Yield")}</th><th class="r">{T("近期變化", "Recent change")}</th><th class="r">{T("變化百分位", "chg pctile")}</th>'
                 f'<th class="r">{T("水準百分位", "level pctile")}</th><th>{T("資料期間", "Data")}</th></tr></thead><tbody>{rows}</tbody></table></div>'
                 f'<p class="small muted">{T("近期變化：日資料看 " + str(gl.get("step", 20)) + " 個交易日，英、德是 OECD 月資料看 1 個月。日本來自財務省，其他來自 FRED。", "Daily rows: change over the step in trading days; UK/Germany: monthly OECD data, month on month.")}</p>')
        hd = gl.get("hedged") or {}
        if hd:
            body += (f'<div class="kv"><div><span class="muted">{T("美債 10 年", "US 10-year")}</span><b>{num(hd["us10"], 2)}%</b></div>'
                     f'<div><span class="muted">{T("− 日圓避險成本（約美日 1 年利差）", "− yen hedge (≈ 1y rate gap)")}</span><b>{num(hd["hedge_cost"], 2)}</b></div>'
                     f'<div><span class="muted">{T("＝ 日本投資人避險後收益", "= yen-hedged yield")}</span><b>{num(hd["hedged"], 2)}%</b></div>'
                     f'<div><span class="muted">{T("對比日本 10 年債", "vs JGB 10-year")}</span><b class="{cls(hd["pickup"])}">{num(hd["pickup"], 2, sign=True)}</b>'
                     f'<span class="small muted">{T("第", "pctile")} {num(hd.get("pickup_pct"), 0)} {T("百分位", "")}（{esc(hd["since"])}–）</span></div></div>'
                     f'<p class="small muted">{T("避險成本用美日 1 年期公債利差近似，實際的換匯成本還包含基差，通常更高。", "Hedge cost approximated by the 1-year rate gap; actual FX-swap cost adds a basis.")}</p>')
    note = T("把「美債殖利率 → AI 科技股」這條鏈放在一起看：殖利率為什麼漲、股票相對公債貴不貴、科技股對利率多敏感、離媒體常說的警戒線多遠、政府付利息的壓力、長債有沒有人買、AI 公司借錢有多貴。"
             "全部來自官方與市場數據（FRED、財政部、SEC、Yahoo）；🔑 重點是固定規則的解讀，不是預測，也不是投資建議。"
             "「利率上升同時打到半導體」：同樣 3 個交易日內 10 年期殖利率上升、費半下跌，都超過各自過去一年 3 天變動標準差的 1.5 倍才出現（近 5 個交易日內發生過就顯示），歷史次數與之後 20 天每次建置重算。",
             "The Treasury → tech chain in one place, from official and market data. Readings are fixed rules, not forecasts or advice.")
    return card("利率衝擊雷達：美債殖利率 → AI 科技股", "Rates shock radar: Treasury yields → AI / tech", body + f'<p class="note">{note}</p>', "wide")


def _rp(eng) -> Dict:
    c = getattr(eng, "_rate_pressure", None)
    if c is None:
        try:
            from wsb.data import rate_pressure as RP
            fr, mk = getattr(eng, "fred", None), getattr(eng, "market", None)
            c = RP.view(lambda k: fr.get(k) if fr is not None else None, lambda t: mk.series(t) if mk is not None else None)
        except Exception:  # noqa: BLE001
            c = {}
        try:
            eng._rate_pressure = c
        except Exception:  # noqa: BLE001
            pass
    return c


def sec_rate_pressure(eng) -> str:
    """利率回到 5% 附近，壓力傳到哪裡：殖利率 → 房貸 → 公司借錢 → 靠借錢擴張的 AI 算力公司。"""
    v = _rp(eng) or {}
    links = {l["key"]: l for l in v.get("links") or []}
    if "rate" not in links or len(links) < 3:
        return ""
    r, w = links["rate"], v.get("worst")
    lead = (f"一句話看懂：10 年期殖利率 {r['now']:.2f}%（一年內最高 {r['hi']:.2f}%，{r['hi_date']}）。"
            + (f"四個環節裡，目前壓力最大的是「{w['zh']}」（自己歷史第 {w['pct']:.0f} 百分位）。" if w else ""))
    cells = [f'<div class="cch"><span class="cst">利率</span>10 年期 {r["now"]:.2f}%<span class="cmt">3 個月 {num(r["chg3"], 0, sign=True)}bp・{r["since"]} 年以來第 {num(r["pct"], 0)} 百分位</span></div>']
    h = links.get("home")
    if h:
        cells.append(f'<div class="cch"><span class="cst">一般人</span>房貸利率 {h["now"]:.2f}%'
                     f'<span class="cmt">3 個月 {num(h["chg3"], 0, sign=True)}bp・第 {num(h["pct"], 0)} 百分位</span></div>')
    c = links.get("credit")
    if c:
        cells.append(f'<div class="cch"><span class="cst">公司借錢</span>'
                     + "；".join(f'{esc(x["zh"])} {x["dir"]}' for x in c["rows"])
                     + f'<span class="cmt">最緊的在 {c["rows"][0]["since"]} 年以來第 {num(c["pct"], 0)} 百分位</span></div>')
    a = links.get("ai")
    if a:
        cells.append(f'<div class="cch"><span class="cst">AI 借錢擴張</span>算力公司 3 個月比那斯達克 {a["rel"]:+.0f} 個百分點'
                     f'<span class="cmt">本站選定 4 家・壓力第 {num(a["pct"], 0)} 百分位（越高越差）</span></div>')
    body = (f'<p class="rimp big2"><b>{T(lead, "")}</b></p>'
            '<p>利率升高時，壓力不是一下子打到所有人，而是沿著一條鏈傳下去：先是借錢買房的人，再來是要借新債的公司，'
            '最後是本來就靠借錢擴張、現金流還不夠付利息的公司。下面四格就是這條鏈，每格都和自己的歷史比。</p>'
            '<div class="cchain">' + '<span class="car">→</span>'.join(cells) + "</div>")
    det = ""
    if h:
        det += (f'<p class="small"><b>房貸</b>：照現在的 {h["now"]:.2f}%，借 30 萬美元、30 年，每月約付 {h["pay"]:,.0f} 美元'
                + (f'，3 個月前是 {h["pay3"]:,.0f} 美元（一個月差 {h["pay"] - h["pay3"]:+,.0f}）' if h.get("pay3") else "")
                + (f'。住宅建商股 3 個月比標普 {h["stock"]:+.0f} 個百分點：房貸變貴，買房的人變少，建商最先感受到' if h.get("stock") is not None else "")
                + f'（房貸利率資料日 {esc(h["date"])}）。</p>')
    if c:
        det += ('<p class="small"><b>公司借錢</b>：利差是公司借錢要比政府多付的利息。'
                + "；".join(f'{esc(x["zh"])}近 3 個月{x["dir"]}，在 {x["since"]} 年以來第 {num(x["pct"], 0)} 百分位（{esc(x["date"])}）' for x in c["rows"])
                + '。利差擴大代表借錢給公司的人開始擔心還不出來。（指數授權限制，這裡只顯示百分位與方向。）</p>')
    if a:
        det += (f'<p class="small"><b>AI 算力公司</b>：{"、".join(a["names"])} 平均 3 個月比那斯達克 {a["rel"]:+.0f} 個百分點'
                + (f'；借錢給中型公司的私募信貸（BIZD）比標普 {a["bizd"]:+.0f} 個百分點' if a.get("bizd") is not None else "")
                + '。這些公司先花錢買晶片、蓋機房，兩年後才收得到租金，中間靠借錢撐，利率越高越吃力（資料日 '
                + esc(a["date"]) + '）。</p>')
    det += ('<p class="small"><b>連帶影響</b>：房貸變貴，買房與換屋變少，家具、家電、裝修跟著慢；公司借錢變貴，'
            '投資和招人會放慢；AI 算力公司如果借不到便宜的錢，晶片和電力設備的訂單也會跟著延後，台灣的 AI 供應鏈會感受到。</p>')
    body += f'<details class="sgx"><summary>{T("看每一環的數字與連帶影響", "Details")}</summary>{det}</details>'
    body += (f'<p class="note">{T("資料：FRED（10 年期公債 1962 年起、30 年房貸利率、ICE BofA 公司債利差近 3 年）、Yahoo（XHB、AI 算力公司、BIZD）。百分位都是和自己的歷史比，壓力最大的一環是四格裡百分位最高的（利率本身不算在內）。描述現況，不是預測，也不是投資建議。", "")}</p>')
    h2 = card(f"10 年期殖利率 {r['now']:.2f}%：壓力傳到哪裡", "Where high rates bite", body, "wide", sub="殖利率 → 房貸 → 公司借錢 → 靠借錢擴張的 AI 公司")
    return h2.replace('<section class="card', '<section id="ratepress" class="card', 1)
