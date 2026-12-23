"""反彈體檢（2026-12-04，使用者問「我們有辦法判別誘多警報嗎」）：台股跌一段後的反彈，過去哪一種比較容易失敗。

「誘多」當下無法確定，只能事後確認；這張卡做的是把歷史上每一次反彈列出來，量哪些條件下反彈比較常被跌破。
  * 反彈：加權指數先比前 70 天內的高點跌超過 6%，然後 5 個交易日內漲 3% 以上（同一波只算一次；上一波失敗後才算新的一波）。
  * 失敗（事後看是誘多）：反彈之後 20 個交易日內，收盤跌破反彈起點（反彈前 5 天的最低收盤）。
  * 條件：反彈前跌多深、反彈 5 天融資餘額增減（散戶有沒有借錢追）、反彈 5 天成交金額對前 20 天、是否在 200 日線下。
資料：證交所每日加權指數與成交金額（2016-11 起，wsb/data/tw_bubble）、融資餘額（2018 起，wsb/data/tw_mg_daily）。
樣本只有幾十次，比率只能當背景，不是訊號。"""
from __future__ import annotations

from typing import Dict, List, Optional

from tools.sitekit import T, card, esc, fold_rows

RALLY, DD_MIN, HORIZON, MIN_GAP = 0.03, 0.06, 20, 15
SRC = "https://www.twse.com.tw/zh/trading/historical/fmtqik.html"


def events(rows: List[list], mg: Dict[str, float], inst: Optional[Dict[str, Dict]] = None) -> List[Dict]:
    """rows = [[date, amount(億), close], …] in date order; mg = {date: margin balance (億)}; inst = {date: {f, t, d}} (億)."""
    inst = inst or {}
    D, AMT, PX = [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows]
    out: List[Dict] = []
    last, last_lo = -99, None
    for i in range(200, len(PX)):
        if i - last < MIN_GAP and not (last_lo is not None and min(PX[last + 1:i + 1]) < last_lo):
            continue                                   # same wave, unless the previous bounce has already failed
        r5 = PX[i] / PX[i - 5] - 1
        hi = max(PX[i - 70:i - 4])
        dd = min(PX[i - 10:i + 1]) / hi - 1
        if r5 < RALLY or dd > -DD_MIN:
            continue
        lo5 = min(PX[i - 5:i + 1])
        last, last_lo = i, lo5
        m0, m1 = mg.get(D[i - 5]), mg.get(D[i])
        base = sum(AMT[i - 25:i - 5]) / 20
        fut = PX[i + 1:i + 1 + HORIZON]
        broke = next((D[i + 1 + k] for k, p in enumerate(fut) if p < lo5), None)
        out.append({"d": D[i], "px": PX[i], "lo": lo5, "r5": r5 * 100, "dd": dd * 100,
                    "below200": PX[i] < sum(PX[i - 199:i + 1]) / 200,
                    "vol": (sum(AMT[i - 4:i + 1]) / 5) / base if base else None,
                    "mchg": (m1 / m0 - 1) * 100 if m0 and m1 else None,
                    "days5": D[i - 4:i + 1],
                    "fx5": sum(inst[k]["f"] for k in D[i - 4:i + 1]) if all(k in inst for k in D[i - 4:i + 1]) else None,
                    "broke": broke, "done": len(fut) == HORIZON or broke is not None, "left": HORIZON - len(fut),
                    "fwd": (fut[-1] / PX[i] - 1) * 100 if len(fut) == HORIZON else None})
    return out


CHECKS = [   # key, label, test on an event → True / False / None
    ("deep", "反彈前跌超過 15%（賣壓比較可能已經出清）", lambda e: e["dd"] < -15),
    ("chase", "反彈 5 天融資增加超過 1%（散戶借錢追）", lambda e: None if e["mchg"] is None else e["mchg"] > 1),
    ("hot", "反彈 5 天成交金額 ≥ 前 20 天的 1.2 倍（量能急放）", lambda e: None if e["vol"] is None else e["vol"] >= 1.2),
    ("below200", "反彈時還在 200 日線下", lambda e: e["below200"]),
    ("fsell", "反彈 5 天外資合計賣超（常說的「外資賣、散戶買」）", lambda e: None if e.get("fx5") is None else e["fx5"] < 0),
]


def stats(evs: List[Dict]) -> Dict:
    done = [e for e in evs if e["done"]]
    out = {"n": len(done), "fail": sum(1 for e in done if e["broke"]), "by": {}}
    for k, _, f in CHECKS:
        yes = [e for e in done if f(e) is True]
        no = [e for e in done if f(e) is False]
        out["by"][k] = {"yes": (sum(1 for e in yes if e["broke"]), len(yes)), "no": (sum(1 for e in no if e["broke"]), len(no))}
    return out


def _rate(t) -> str:
    return f"{t[0]}/{t[1]}（{t[0] / t[1] * 100:.0f}%）" if t[1] else "—"


def now_text(evs: List[Dict], st: Dict, last_date: str, last_px: float) -> tuple:
    """(lead sentence, checklist html) for the newest bounce if it began within the last 20 trading days."""
    cur = evs[-1] if evs and not evs[-1]["done"] else None
    if not cur:
        recent = evs[-1] if evs else None
        tail = (f"上一次是 {recent['d']}（{'之後跌破起點，事後看是失敗的反彈' if recent['broke'] else '之後沒有跌破起點'}）。" if recent else "")
        return f"最近 20 個交易日沒有符合條件的反彈（先跌 6% 以上、再 5 天漲 3% 以上）。{tail}", ""
    gap = (last_px / cur["lo"] - 1) * 100
    lead = (f"{cur['d']} 起算的這波反彈還在觀察期（剩 {cur['left']} 個交易日）：現在 {last_px:,.0f} 點，"
            f"比反彈起點 {cur['lo']:,.0f} 高 {gap:.1f}%，還沒跌破。過去 {st['n']} 次反彈有 {st['fail']} 次在 20 天內跌破起點。")
    items = []
    for k, label, f in CHECKS:
        v = f(cur)
        b = st["by"][k]
        mine = b["yes"] if v else b["no"]
        val = {"deep": f"跌 {abs(cur['dd']):.1f}%", "chase": "—" if cur["mchg"] is None else f"融資 {cur['mchg']:+.1f}%",
               "hot": "—" if cur["vol"] is None else f"{cur['vol']:.2f} 倍", "below200": "是" if cur["below200"] else "否",
               "fsell": "—" if cur.get("fx5") is None else f"外資 {cur['fx5']:+,.0f} 億元"}[k]
        mark = "資料不足" if v is None else ("符合" if v else "不符合")
        items.append(f'<li>【{mark}】{esc(label)}：<b>{esc(val)}</b> <span class="small muted">歷史上{"符合" if v else "不符合"}這條的反彈，'
                     f'失敗 {_rate(mine)}；另一邊 {_rate(b["no"] if v else b["yes"])}</span></li>')
    return lead, f'<ul class="lines">{"".join(items)}</ul>'


def fail_chart(evs: List[Dict], st: Dict) -> str:
    """12-24 chart: for each of the five conditions, how often the bounces that met it failed against those that did not,
    two dots on one 0-100% line.  The sentence list under it says the same thing in words."""
    from tools import viz as VZ
    cur = evs[-1] if evs and not evs[-1]["done"] else None
    rows = []
    for k, label, f in CHECKS:
        b = st["by"][k]
        (fy, ny), (fn, nn) = b["yes"], b["no"]
        if not ny or not nn:
            continue
        ry, rn = fy / ny * 100, fn / nn * 100
        v = f(cur) if cur else None
        here = "" if v is None else f'這次：{"符合" if v else "不符合"}'
        rows.append({"label": f"<b>{esc(label)}</b>", "sub": here, "lo": 0, "hi": 100, "lo_txt": "0%", "hi_txt": "100% 都失敗",
                     "pts": [(ry, "a2", f"符合這條的反彈|失敗 {fy}/{ny}（{ry:.0f}%）"), (rn, "ac", f"不符合的反彈|失敗 {fn}/{nn}（{rn:.0f}%）")],
                     "right": f'<b>{ry:.0f}%</b><span class="muted small"> 對 {rn:.0f}%</span>'})
    if len(rows) < 2:
        return ""
    return ('<h4>五個條件：符合和不符合的反彈，各有多少在 20 天內跌破起點</h4>'
            + VZ.legend([("a2", "dot", "符合這條的反彈"), ("ac", "dot", "不符合的反彈")]) + VZ.dumbbell(rows))


def build(rows: List[list], mg: Dict[str, float], extra: Optional[List[str]] = None, inst: Optional[Dict[str, Dict]] = None) -> str:
    if len(rows) < 260:
        return ""
    evs = events(rows, mg, inst)
    st = stats(evs)
    if st["n"] < 10:
        return ""
    last_date, last_px = rows[-1][0], rows[-1][2]
    lead, checklist = now_text(evs, st, last_date, last_px)
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>'
    body += (f'<p>「誘多」只能事後確認：反彈當下沒有人知道會不會被跌破。這張卡把 {evs[0]["d"][:4]} 年以來每一次「先跌一段、再急彈」列出來，'
             '看哪一種反彈比較常失敗。比率來自幾十次樣本，只是背景，不是訊號。</p>')
    body += fail_chart(evs, st) + checklist
    cur = evs[-1] if evs and not evs[-1]["done"] else None
    if cur and inst and all(k in inst for k in cur["days5"]):
        f, t_, d = (sum(inst[k][x] for k in cur["days5"]) for x in ("f", "t", "d"))
        who = (f"三大法人合計賣超 {abs(f + t_ + d):,.0f} 億元，指數卻漲了 {cur['r5']:.1f}%：撐起反彈的是三大法人以外的錢（散戶現股、政府基金等，證交所這張表不分開列）。"
               if f + t_ + d < 0 else f"三大法人合計買超 {f + t_ + d:,.0f} 億元。")
        body += (f'<p class="small"><b>這波反彈誰在買</b>（{esc(cur["days5"][0])}～{esc(cur["days5"][-1])}）：外資 {f:+,.0f}、投信 {t_:+,.0f}、'
                 f'自營商 {d:+,.0f} 億元。{esc(who)}</p>')
    deep, chase = st["by"]["deep"], st["by"]["chase"]
    learn = []
    if deep["yes"][1] and deep["no"][1]:
        learn.append(f"跌得深之後的反彈失敗 {_rate(deep['yes'])}，跌得淺的是 {_rate(deep['no'])}")
    if chase["yes"][1] and chase["no"][1]:
        learn.append(f"反彈時融資跟著增加的失敗 {_rate(chase['yes'])}，融資沒增加的是 {_rate(chase['no'])}")
    fs = st["by"]["fsell"]
    if fs["yes"][1] >= 5 and fs["no"][1] >= 5:
        learn.append(f"反彈時外資在賣的失敗 {_rate(fs['yes'])}，外資在買的是 {_rate(fs['no'])}"
                     + ("——「外資賣、散戶買就是誘多」在這段歷史裡不成立" if fs["yes"][0] / fs["yes"][1] <= fs["no"][0] / fs["no"][1] else ""))
    if learn:
        body += f'<p class="small"><b>歷史上看到的</b>：{esc("；".join(learn))}。</p>'
    fails = [e for e in evs if e["broke"]]
    if fails:
        f = fails[-1]
        why = []
        if f["dd"] < -15:
            why.append("跌得夠深")
        if f["mchg"] is not None and f["mchg"] <= 1:
            why.append("融資沒有追")
        if why:
            body += (f'<p class="small">反例要記得：{esc(f["d"])} 那次反彈{esc("、".join(why))}，照上面的規律應該比較撐得住，'
                     f'結果 {esc(f["broke"])} 還是跌破起點。規律會失靈，尤其遇到突發的強迫賣壓。</p>')
    for x in extra or []:
        body += x
    head = ('<tr><th>反彈日</th><th class="r">5 天漲幅</th><th class="r">之前跌幅</th><th class="r">融資 5 天</th><th class="r">量能</th>'
            '<th class="r">200 日線下</th><th class="r">外資 5 天</th><th>20 天內跌破起點</th><th class="r">之後 20 天</th></tr>')
    trs = [f'<tr><td>{esc(e["d"])}</td><td class="r">{e["r5"]:+.1f}%</td><td class="r">{e["dd"]:.1f}%</td>'
           f'<td class="r">{"—" if e["mchg"] is None else format(e["mchg"], "+.1f") + "%"}</td>'
           f'<td class="r">{"—" if e["vol"] is None else format(e["vol"], ".2f") + "×"}</td><td class="r">{"是" if e["below200"] else "否"}</td>'
           f'<td class="r">{"—" if e.get("fx5") is None else format(e["fx5"], "+,.0f") + " 億"}</td>'
           f'<td>{("❌ " + esc(e["broke"])) if e["broke"] else ("觀察中" if not e["done"] else "沒有")}</td>'
           f'<td class="r">{"—" if e["fwd"] is None else format(e["fwd"], "+.1f") + "%"}</td></tr>' for e in reversed(evs)]
    det = ('<h4>每一次反彈</h4>' + fold_rows(trs, 12, head, "次")
           + '<p class="small muted">算法：加權指數先比前 70 天內高點跌超過 6%，再 5 個交易日內漲 3% 以上算一次反彈；同一波只算一次，上一波跌破起點後才算新的一波。'
             '「跌破起點」＝之後 20 個交易日內收盤低於反彈前 5 天的最低收盤。融資 2018 年起才有每日資料，之前顯示「—」。'
             '外資＝證交所三大法人買賣金額統計表的「外資及陸資」加「外資自營商」買賣差額，只抓每一波反彈那 5 天。</p>')
    body += f'<details class="sgx"><summary>{T("看每一次反彈與算法", "Details")}</summary>{det}</details>'
    body += (f'<p class="note">資料到 {esc(last_date)}。來源：<a href="{SRC}" target="_blank" rel="noopener">證交所</a>（每日加權指數、成交金額、融資餘額、三大法人買賣金額）。'
             '過去的統計不代表未來，也不是投資建議。</p>')
    h = card("反彈體檢：這波反彈像不像過去失敗的那種", "Taiwan rebound check", body, "wide",
             sub="「誘多」只能事後確認；這裡量過去每次反彈的失敗率")
    return h.replace('<section class="card', '<section id="twrebound" class="card', 1)


def load_inst() -> Dict[str, Dict]:
    from wsb.data import tw_inst_day as TID
    return TID.load().get("days") or {}


def refresh_inst(max_n: int = 40) -> int:
    """Fetch BFI82U for every bounce's 5 days plus the latest 10 trading days (build stage + PC relay)."""
    from wsb.data import tw_inst_day as TID
    rows, mg = load_rows()
    want = {k for e in events(rows, mg) for k in e["days5"]} | {r[0] for r in rows[-10:]}
    return len(TID.refresh(want, max_n=max_n).get("days") or {})


def load_rows() -> tuple:
    from wsb.data import tw_bubble as B
    from wsb.data import tw_mg_daily as M
    fm = B.load().get("fm") or {}
    rows = [r for k in sorted(fm) for r in fm[k] if len(r) >= 3 and isinstance(r[2], (int, float))]
    mg = {k: v[0] for k, v in (M.load().get("days") or {}).items() if v}
    return rows, mg


def alert_items(rows: List[list], mg: Dict[str, float], recent: int = 3) -> List[Dict]:
    """Bell items: a bounce that just qualified (watch), or one that just fell back below its start (the after-the-fact 誘多)."""
    if len(rows) < 260:
        return []
    evs = events(rows, mg)
    st = stats(evs)
    days = [r[0] for r in rows][-recent:]
    out = []
    for e in evs[-2:]:
        base = f"過去 {st['n']} 次反彈有 {st['fail']} 次在 20 天內跌破起點"
        if e["broke"] and e["broke"] in days:
            out.append({"key": f"twrebound:broke:{e['d']}", "lv": "alert", "tone": "risk", "tab": "taiwan",
                        "zh": f"台股反彈失敗：{e['d']} 起的反彈在 {e['broke']} 跌破起點 {e['lo']:,.0f} 點（事後看是誘多）",
                        "en": f"TAIEX bounce from {e['d']} broke its start ({e['lo']:,.0f})",
                        "detail": f"{base}；這是第 {st['fail']} 次。看台股頁「反彈體檢」。"})
        elif e["d"] in days and not e["done"]:
            out.append({"key": f"twrebound:start:{e['d']}", "lv": "watch", "tone": "watch", "tab": "taiwan",
                        "zh": f"台股反彈進入觀察期：先跌 {abs(e['dd']):.1f}%、5 天反彈 {e['r5']:+.1f}%，起點 {e['lo']:,.0f} 點",
                        "en": f"TAIEX bounce +{e['r5']:.1f}% after a {e['dd']:.1f}% fall: 20-day watch",
                        "detail": f"{base}；跌得深（超過 15%）的反彈失敗 {_rate(st['by']['deep']['yes'])}。看台股頁「反彈體檢」。"})
    return out


def sec_tw_rebound(eng) -> str:
    try:
        rows, mg = load_rows()
    except Exception:  # noqa: BLE001
        return ""
    extra = []
    try:                                               # context with no backtest history: who is trading the bounce right now
        from wsb.data import tw_bubble_otc as BO
        o = {x["key"]: x for x in BO.view().get("inds") or []}.get("otc_dt")
        if o and o.get("pct") is not None:
            extra.append(f'<p class="small"><b>現在誰在交易</b>：上櫃當沖占成交金額 {o["now"]:.1f}%，在近 3 年第 {o["pct"]} 百分位（{esc(o["date"])}）。'
                         + ("當天進出的短線錢占比很高時，反彈靠的是短線資金，比較容易一轉頭就退。" if o["pct"] >= 80 else "") + '</p>')
    except Exception:  # noqa: BLE001
        pass
    try:
        inst = load_inst()
    except Exception:  # noqa: BLE001
        inst = {}
    try:
        return build(rows, mg, extra, inst)
    except Exception:  # noqa: BLE001
        return ""
