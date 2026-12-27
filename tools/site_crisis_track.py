"""危機預警成績單 card (歷史危機 page): did the SSI warn before past crises, how early, false alarms, and today's odds."""
from __future__ import annotations

from tools import viz as VZ
from tools.sitekit import T, card, esc, num


def _warning_chart(r) -> str:
    """Crisis recall and alert precision have different denominators. Intervals come from crisis_track."""
    items = []
    for by_crisis in (True, False):
        for lv in r["levels"]:
            s = r["summary"][lv]
            if by_crisis:
                label = T("危機中有亮燈", "Crises flagged")
                k, n, ci = s["hit"], s["n"], s.get("hit_ci")
            else:
                label = T("亮燈後下跌", "Alerts followed by a fall")
                k, n, ci = s["ups"] - s["false"], s["ups"], s.get("prec_ci")
            if not n or not ci or None in ci:
                continue
            pct = k / n * 100
            bounds = f'{ci[0]:.0f}%–{ci[1]:.0f}%'
            items.append({"label": f'{label}<div class="vz-sub">SSI ≥ {lv}</div>',
                          "band": ci, "tip": f"95% Wilson |{bounds}", "med": pct, "mtip": f"{k}/{n} · {pct:.0f}%",
                          "right": f'<b>{pct:.0f}%</b> · {k}/{n}<div class="vz-sub">95% CI {bounds}</div>'})
    if not items:
        return ""
    return ('<h4>' + T("兩種門檻的預警成績", "Warning thresholds") + '</h4>'
            + '<p class="small">' + T("第一組看每次危機在跌滿 10% 當天或之前是否亮燈。第二組看每次亮燈後，標普半年內是否從亮燈日再跌至少 10%。",
                                      "The first group counts crises flagged by the day of a 10% decline. The second counts alerts followed by a further 10% fall within six months.")
            + '</p>' + VZ.legend([("mid", "tick", "歷史比例"), ("ac", "band", "95% 信賴區間（Wilson）")])
            + VZ.strip(items, 0, 100, [(p, f"{p}%") for p in (0, 25, 50, 75, 100)]))


def sec_crisis_track(eng) -> str:
    from wsb.analytics import crisis_track as CT
    try:
        r = CT.build(eng)
    except Exception:  # noqa: BLE001
        return ""
    if not r.get("available"):
        return ""
    lo, hi = r["levels"][0], r["levels"][-1]
    s, s2 = r["summary"][lo], r["summary"][hi]
    head = (f"{r['since'][:4]} 年以來 {s['n']} 次標普從高點跌 {r['cfg']['min_dd']:.0f}% 以上的危機，壓力指數 SSI 在「跌滿 10% 之前」進入升溫（≥ {lo}）的有 "
            f"{s['hit']} 次，其中 {s['early']} 次提前 1 週以上（中位數提前 {s['lead_med'] or 0} 個交易日）。")
    fa = (f"但 SSI 升溫也常是虛驚：同期間 SSI 升上 {lo} 共 {s['ups']} 次，其中 {s['false']} 次之後 6 個月標普沒有跌超過 10%。"
          f"門檻提高到 {hi}（高壓）時假警報少很多（{s2['ups']} 次中 {s2['false']} 次），但 {s2['n']} 次危機只先抓到 {s2['hit']} 次。")
    if s.get("hit_ci") and s["hit_ci"][0] is not None and s.get("prec") is not None:
        fa += (f"樣本只有 {s['n']} 次危機，數字的不確定性很大：命中率的 95% 信賴區間約 {s['hit_ci'][0]:.0f}%–{s['hit_ci'][1]:.0f}%；"
               f"升溫後真的出事的比例（精確率）{s['prec']:.0f}%，95% 區間約 {s['prec_ci'][0]:.0f}%–{s['prec_ci'][1]:.0f}%（Wilson 區間）。"
               "門檻 55 是看過整段歷史後選的，所以這是樣本內結果。")
    if s.get("rand") is not None and s.get("prec") is not None:
        fa += (f"對照組：隨便挑一天亮燈，之後 6 個月標普跌超過 10% 的比例是 {s['rand']:.0f}%（隨機亮燈基準）；SSI 升溫後是 {s['prec']:.0f}%，"
               + ("比亂猜好一些" if s["prec"] > s["rand"] + 5 else "和亂猜差不多") + f"。平均每年約 {s['fa_yr']:.1f} 次假警報。")
    dd_label = T("最大跌幅", "Max fall", cls_="vz-colname")
    day_label = T("跌滿 10% 那天", "Day it hit -10%", cls_="vz-colname")
    max_label = T("之前最高 SSI", "Max SSI before", cls_="vz-colname")
    rows = ""
    for x in r["rows"]:
        if not x["scored"]:
            why = T("壓力指數資料從 " + r["since"] + " 開始，無法評估", "before the SSI history") if not x["ongoing"] else T("進行中", "ongoing")
            rows += (f'<tr class="muted"><td>{esc(x["name"])}</td><td class="small nw">{esc(x["peak"])} → {esc(x["trough"])}</td>'
                     f'<td class="r">{dd_label}{num(x["dd"], 0, pct=True)}</td><td colspan="4" class="small">{why}</td></tr>')
            continue
        cells = ""
        for lv in r["levels"]:
            ld = x["lead"][lv]
            label = T(f"SSI ≥ {lv} 提前", f"SSI ≥ {lv} lead", cls_="vz-colname")
            cells += (f'<td class="r">{label}' + (f'<span class="muted">⚠ {T("跌滿 10% 當天才亮", "same day")}</span>' if ld == 0 else
                                           f'<b class="{"up" if ld >= r["cfg"]["early_days"] else "muted"}">✅ {ld} {T("天前", "d")}</b>' if ld is not None
                                           else f'<span class="dn">✗ {T("沒先亮", "missed")}</span>') + "</td>")
        rows += (f'<tr><td>{esc(x["name"])}</td><td class="small nw">{esc(x["peak"])} → {esc(x["trough"])}</td><td class="r">{dd_label}{num(x["dd"], 0, pct=True)}</td>'
                 f'<td class="small nw">{day_label}{esc(x["t10"])}</td><td class="r">{max_label}{num(x["max_ssi"], 0)}</td>{cells}</tr>')
    od = r["odds"]
    band_txt = f"SSI ≥ {r['band']:.0f} 時"
    orows = "".join(f'<tr><td>{T(f"6 個月內跌 ≥ {th}%", f"Fall ≥ {th}% within 6 months")}</td><td class="r"><b>{num(od[th]["cond"], 0)}%</b></td>'
                    f'<td class="r">{num(od[th]["base"], 0)}%</td><td class="r">{num(od[th]["cond"] / od[th]["base"] if od[th]["cond"] is not None and od[th]["base"] else None, 1)}×</td></tr>'
                    for th in (10, 15, 20))
    stamp = "、".join(sorted({x for x in (r.get("ssi_asof"), r.get("asof")) if x}))
    now_txt = (f"目前（資料到 {stamp or '—'}）SSI {r['now']:.0f}，標普離 52 週高點 {r['dd_now']:+.1f}%。SSI 已經高於 {r['n_scored']} 次危機中 {r['beats']} 次在「跌滿 10% 之前」的最高值。"
               f"歷史上 SSI ≥ {r['band']:.0f} 的 {od[10]['n']:,} 個交易日，之後 6 個月的表現：")
    note = T("危機＝標普從 52 週高點下跌 15% 以上，直到回到高點 5% 以內才算結束。「提前」＝從危機前 3 個月起，到標普第一次跌滿 10% 那天為止，SSI 第一次到達門檻比那天早幾個交易日。"
             "假警報＝SSI 由下往上穿越門檻（之前至少 20 天在門檻下）後 6 個月內，標普沒有從當天再跌 10%。"
             "條件機率用的是每一天（相鄰日子會重疊），所以是歷史頻率，不是獨立的勝率。SSI 的指標是事後挑選的，這是回測，不是即時紀錄，也不是預測。",
             "Back-test with stated rules; not an out-of-sample record or a forecast.")
    body = (f'<p class="lead"><b>{T(head, head)}</b></p>{_warning_chart(r)}<p>{T(fa, fa)}</p>'
            f'<div class="scroll"><table class="mini vz-crises"><thead><tr><th>{T("危機", "Crisis")}</th><th>{T("高點 → 低點", "Peak → trough")}</th>'
            f'<th class="r">{T("最大跌幅", "Max fall")}</th><th>{T("跌滿 10% 那天", "Day it hit -10%")}</th><th class="r">{T("之前最高 SSI", "Max SSI before")}</th>'
            + "".join(f'<th class="r">{T(f"SSI ≥ {lv} 提前", f"SSI ≥ {lv} lead")}</th>' for lv in r["levels"]) + f'</tr></thead><tbody>{rows}</tbody></table></div>'
            f'<h3>{T("現在離危機多近", "How close are we now")}</h3><p>{T(now_txt, now_txt)}</p>'
            f'<table class="mini vz-wrap-head"><thead><tr><th>{T("之後 6 個月", "Next 6 months")}</th><th class="r">{T(band_txt, "When SSI is this high")}</th>'
            f'<th class="r">{T("任何一天", "Any day")}</th><th class="r">{T("倍數", "Ratio")}</th></tr></thead><tbody>{orows}</tbody></table>'
            f'<p class="note">{note}</p>')
    return card("危機預警成績單：壓力指數過去有沒有先示警", "Early-warning record: did the stress index warn before past crises", body, "wide")
