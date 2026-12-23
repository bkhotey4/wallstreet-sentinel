"""當沖情報分頁（2026-12-13）：開盤區間突破掃描＋時光機、四個市場的歷史回測、美國眾議員交易申報。

使用者 12-13：「有辦法推到網站嗎?」→ 資訊類放公開網站；個人的單、價位、預算、績效只放登入保護的私人分頁（/me/trader，
Cloudflare Access，只有本人能看，資料從他的電腦直接上傳，不經過公開 repo）。這裡只讀 wsb/daytrade/public.py 在建站時算好的
公開資料。描述規則與申報，不是投資建議。"""
from __future__ import annotations

import logging
from typing import Dict, List

from tools.sitekit import T, card, esc, fold_rows

log = logging.getLogger(__name__)
MK = (("tw", "台股"), ("jp", "日股"), ("hk", "港股"), ("us", "美股"))
SIDE = {"buy": "向上突破", "sell": "向下跌破"}
CG_TYPE = {"買進": "買入", "賣出": "賣掉", "部分賣出": "部分賣掉", "交換": "交換"}   # site wording rule


def _state() -> Dict:
    from wsb.daytrade import public as PB
    return PB.load()


def _pct(x) -> str:
    return "—" if x is None else f"{x:.0%}"


def _r(x) -> str:
    if x is None:
        return "—"
    c = "up" if x > 0.005 else "dn" if x < -0.005 else ""
    return f'<span class="{c}">{x:+.2f}R</span>'


def _tabs(prefix: str, panes: List[tuple]) -> str:
    """Market tabs (same .tabs / .tab look as the rest of the site); first pane shown."""
    btn = "".join(f'<button class="tab{" on" if i == 0 else ""}" type="button" '
                  f'onclick="var c=this.closest(\'section\');c.querySelectorAll(\'.{prefix}p\').forEach(function(p,j){{p.style.display=j=={i}?\'\':\'none\'}});'
                  f'c.querySelectorAll(\'.{prefix}b .tab\').forEach(function(b,j){{b.classList.toggle(\'on\',j=={i})}})">{esc(z)}</button>'
                  for i, (z, _h) in enumerate(panes))
    body = "".join(f'<div class="{prefix}p"{"" if i == 0 else " style=display:none"}>{h}</div>' for i, (_z, h) in enumerate(panes))
    return f'<div class="tabs {prefix}b">{btn}</div>{body}'


# ------------------------------------------------------------------ 1. 開盤區間突破＋時光機
def _scan_pane(r: Dict) -> str:
    if not r:
        return '<p class="muted small">還沒有掃描資料（下一次建站會補上）。</p>'
    if r.get("why") and not r.get("of"):
        return f'<p class="muted small">這個市場這次沒有掃描：{esc(r["why"])}。</p>'
    hits = r.get("hits") or []
    head = ("<tr><th>股票</th><th>方向</th><th>時間</th><th>開盤 15 分鐘區間</th><th>突破那根收盤</th><th>幅度</th><th>量能</th>"
            "<th>時光機：先到 1R／先到停損</th><th>扣成本平均</th><th>這檔過去觸發</th></tr>")
    rows = []
    for h in hits:
        tm = h.get("tm") or {}
        if tm.get("replays"):
            t1 = f'{_pct(tm["target"])}／{_pct(tm["stop"])}'
            avg = _r(tm.get("avg_r_net"))
            hist = (f'{tm["hist_fired"]} 次（1R {tm["hist_target"]}、停損 {tm["hist_stop"]}）'
                    + (f'，{_r(tm["hist_avg_r_net"])}' if tm.get("hist_avg_r_net") is not None else ""))
        else:
            t1, avg, hist = ("—", "—", esc(tm.get("why") or "—"))
        mark = ' <span title="符合回測驗證過的條件">✅</span>' if h.get("rule_ok") else ""
        rows.append(f'<tr><td class="nw"><b>{esc(h.get("name") or h["sym"])}</b>{mark} <span class="muted small">{esc(h["sym"])}</span></td>'
                    f'<td class="nw">{SIDE.get(h["side"], h["side"])}</td><td>{esc(h.get("time") or "")}</td>'
                    f'<td class="r nw">{h["or_lo"]:g}–{h["or_hi"]:g}</td><td class="r">{h["entry"]:g}</td>'
                    f'<td class="r">{(h["edge_pct"] if h["side"] == "buy" else -h["edge_pct"]):+.2f}%</td><td class="r">{(str(h["rvol"]) + " 倍") if h.get("rvol") else "—"}</td>'
                    f'<td class="r nw">{t1}</td><td class="r">{avg}</td><td class="small">{hist}</td></tr>')
    top = (f'<p class="small">{esc(r.get("date") or "")}{"（盤中，還在更新）" if not r.get("final") else "（收盤後）"}：'
           f'掃了 {r.get("scanned", 0)}／{r.get("of", 0)} 檔，{len(hits)} 檔突破開盤區間，'
           f'其中量能 1.5 倍以上的 {sum(1 for h in hits if (h.get("rvol") or 0) >= 1.5)} 檔（依量能排序）。'
           f'時光機只跑量能最大的前 5 檔。</p>'
           + _rule_line(r))
    return top + _scan_chart(hits) + (fold_rows(rows, 12, head, "檔") if rows else '<p class="muted small">這一盤沒有股票突破開盤區間。</p>')


def _scan_chart(hits: List[Dict]) -> str:
    """12-23 chart: the breakouts of this session, right = closed above the opening range, left = closed below it, by how far
    (percent past the range edge); the volume multiple sits beside each bar.  Same order as the table (largest volume first)."""
    from tools import viz as VZ
    bars = []
    for h in hits[:12]:
        v = h.get("edge_pct")
        if v is None:
            continue
        v = v if h["side"] == "buy" else -v
        vol = f'量能 {h["rvol"]} 倍' if h.get("rvol") else "量能 —"
        bars.append((f'<b>{esc(h.get("name") or h["sym"])}</b>{" ✅" if h.get("rule_ok") else ""} <span class="muted small">{esc(h["sym"])}</span>', v,
                     f'{h.get("name") or h["sym"]} {h["sym"]}|{"向上突破" if h["side"] == "buy" else "向下跌破"}・{h.get("time") or ""}|超出開盤區間 {v:+.2f}%|{vol}',
                     f'<b>{v:+.2f}%</b><span class="muted small">・{vol}</span>'))
    g = VZ.divbars(bars, unit="", fmt="+.1f", cls_="v-rw2") if len(bars) >= 2 else ""
    if not g:
        return ""
    return ('<h4>突破了多少：往右＝向上突破、往左＝向下跌破（超出開盤區間的百分比'
            + (f"，量能最大的 {len(bars)} 檔" if len(hits) > len(bars) else "") + '）</h4>' + g)


def _rule_line(r: Dict) -> str:
    rs = r.get("rules") or {}
    parts = [f'{"做多" if k == "buy" else "放空"}：{esc(v)}' for k, v in rs.items() if v]
    n = sum(1 for h in r.get("hits") or [] if h.get("rule_ok"))
    if not parts:
        return ('<p class="small muted">回測裡還沒有一組條件在「後 1/3 的日子」也站得住，所以這裡不標任何股票'
                '（見下面「開盤區間突破歷史回測」的規則實驗室）。</p>')
    return f'<p class="small">✅＝符合回測驗證過的條件（{"；".join(parts)}），這一盤有 {n} 檔。條件是規則的歷史紀錄，不是推薦。</p>'


def sec_dt_orb(eng=None) -> str:
    st = _state()
    sc = st.get("scan") or {}
    if not sc:
        return ""
    body = (_tabs("dto", [(z, _scan_pane(sc.get(k) or {})) for k, z in MK])
            + f'<details class="sgx"><summary>{T("規則、時光機怎麼算、限制", "Method & limits")}</summary>'
              '<p class="small"><b>名單</b>：每個市場近 20 個交易日成交金額最大的 80 檔（本站全市場名單）。</p>'
              '<p class="small"><b>規則</b>：開盤後 15 分鐘的最高與最低是「開盤區間」；之後第一根 5 分 K 收盤站上區間高點＝向上突破，'
              '收盤跌破區間低點＝向下跌破。量能＝到突破那根為止的成交量 ÷ 過去幾天同一段時間的平均。</p>'
              '<p class="small"><b>時光機</b>：用同一套通用規則（停損放在區間中點、賺到 1 倍風險就出場、收盤競價前一定出場），'
              '把這檔自己近 60 天的 5 分 K 隨機重組重演 2,000 次（固定亂數種子 19，任何人重跑結果一樣），'
              '再把同一條規則套在這檔過去每個交易日。R＝賺賠相對於一開始承擔的風險；「扣成本」扣掉一手的來回手續費與稅。</p>'
              '<p class="small"><b>限制</b>：Yahoo 5 分 K 免費但可能延遲、缺 K；沒有財報、停牌、漲跌停鎖死、跳空這類事件；'
              '模擬不是預測。這裡不放任何人的交易計畫或價位。</p></details>'
            + f'<p class="note">更新：{esc(st.get("ts") or "—")}（台北）。盤中每次建站重掃。列出來的是符合規則的股票，不是推薦。</p>')
    return card("開盤區間突破掃描＋時光機（台股、日股、港股、美股）", "Opening-range breakouts + time machine", body, "wide")


# ------------------------------------------------------------------ 2. 歷史回測
def _bt_pane(b: Dict) -> str:
    if not b or not b.get("days"):
        return '<p class="muted small">還沒有回測資料（第一次會補 60 天，之後每天收盤後加一天）。</p>'
    head = "<tr><th>規則</th><th>筆數</th><th>勝率</th><th>平均（扣成本）</th><th>平均賺</th><th>平均賠</th><th>累積</th></tr>"
    rows = []
    for side, z in (("buy", "向上突破做多"), ("sell", "向下跌破放空")):
        sd = (b.get("sides") or {}).get(side) or {}
        for t, tz in (("t1", "賺 1R 出場"), ("t2", "賺 2R 出場")):
            a = sd.get(t) or {}
            if not a.get("n"):
                continue
            rows.append(f'<tr><td class="nw">{z}・{tz}</td><td class="r">{a["n"]:,}</td><td class="r">{_pct(a["win"])}</td>'
                        f'<td class="r">{_r(a["avg_r"])}</td><td class="r">{_r(a.get("avg_win"))}</td><td class="r">{_r(a.get("avg_loss"))}</td>'
                        f'<td class="r">{a["total_r"]:+,.1f}R</td></tr>')
    sd = (b.get("sides") or {}).get("buy") or {}
    bt = [f'<tr><td class="nw">{esc(x["k"])}</td><td class="r">{x["n"]:,}</td><td class="r">{_pct(x.get("win"))}</td>'
          f'<td class="r">{_r(x.get("avg_r"))}</td></tr>' for x in sd.get("by_time") or [] if x.get("n")]
    best = "、".join(f'{esc(x["sym"])}（{x["avg_r"]:+.2f}R，{x["n"]} 筆）' for x in sd.get("best") or [])
    worst = "、".join(f'{esc(x["sym"])}（{x["avg_r"]:+.2f}R，{x["n"]} 筆）' for x in sd.get("worst") or [])
    a1 = (sd.get("t1") or {})
    one = ""
    if a1.get("n"):
        one = (f'<p class="rimp"><b>一句話：{esc(b["from"])} 到 {esc(b["to"])}（{b["days"]} 個交易日、{b["syms"]} 檔），'
               f'向上突破做多、賺 1R 出場，扣完成本平均每筆 {a1["avg_r"]:+.2f}R，勝率 {_pct(a1["win"])}'
               + ("，扣完成本是賺的。" if a1["avg_r"] > 0.02 else "，扣完成本是賠的。" if a1["avg_r"] < -0.02 else "，扣完成本差不多打平。")
               + (f'成本平均吃掉 {sd["cost_r"]:.2f}R。' if sd.get("cost_r") is not None else "") + "</b></p>")
    from tools import viz as VZ

    def _bar(lab, x):
        return (esc(lab), x["avg_r"], f'{lab}|{x["n"]:,} 筆|勝率 {_pct(x.get("win"))}|扣成本平均 {x["avg_r"]:+.2f}R',
                f'<b>{x["avg_r"]:+.2f}R</b><span class="muted small">・勝率 {_pct(x.get("win"))}</span>')
    rules = []
    for side, z in (("buy", "向上突破做多"), ("sell", "向下跌破放空")):
        for t, tz in (("t1", "賺 1R 出場"), ("t2", "賺 2R 出場")):
            x = (((b.get("sides") or {}).get(side) or {}).get(t)) or {}
            if x.get("n") and x.get("avg_r") is not None:
                rules.append(_bar(f"{z}・{tz}", x))
    times = [_bar(str(x["k"]), x) for x in sd.get("by_time") or [] if x.get("n") and x.get("avg_r") is not None]
    charts = ""
    if rules:
        charts += '<h4>四種做法，扣完成本平均每筆賺或賠多少（R＝一開始承擔的風險）</h4>' + VZ.divbars(rules, unit="R", fmt="+.2f", cls_="v-wide v-rw2")
    if len(times) >= 2:
        charts += '<h4>幾點突破的結果比較好（做多、賺 1R 出場）</h4>' + VZ.divbars(times, unit="R", fmt="+.2f", cls_="v-rw2")
    return (one + charts + f'<div class="scroll"><table class="mini">{head}{"".join(rows)}</table></div>'
            + _exits(sd) + _lab(sd.get("lab") or {}, "做多") + _lab(((b.get("sides") or {}).get("sell") or {}).get("lab") or {}, "放空")
            + (f'<p class="small"><b>依突破時間（做多・1R）</b></p><table class="mini"><tr><th>時間</th><th>筆數</th><th>勝率</th><th>平均</th></tr>{"".join(bt)}</table>' if bt else "")
            + (f'<p class="small">做多・1R 平均最好的：{best}</p>' if best else "")
            + (f'<p class="small">平均最差的：{worst}</p>' if worst else ""))


def _exits(sd: Dict) -> str:
    xs = [x for x in sd.get("exits") or [] if x.get("n")]
    if not xs:
        return ""
    rows = "".join(f'<tr><td class="nw">{esc(x["name"])}</td><td class="r">{x["n"]:,}</td><td class="r">{_pct(x.get("win"))}</td>'
                   f'<td class="r">{_r(x.get("avg_r"))}</td></tr>' for x in xs)
    return ('<p class="small"><b>出場方式比較（做多、不加條件、扣成本）</b></p><table class="mini"><tr><th>出場</th><th>筆數</th><th>勝率</th><th>平均</th></tr>'
            f'{rows}</table>')


def _lab(lb: Dict, zh: str) -> str:
    if not lb:
        return ""
    if lb.get("why"):
        return f'<p class="small muted">規則實驗室（{zh}）：{esc(lb["why"])}。</p>'
    def row(x, tag=""):
        i, o = x["is"], x["oos"]
        return (f'<tr><td>{tag}{esc(x["name"])}</td><td class="r">{i["n"]}</td><td class="r">{_r(i.get("avg_r"))}</td>'
                f'<td class="r">{o.get("n", 0)}</td><td class="r">{_r(o.get("avg_r"))}</td><td class="r">{_pct(o.get("win"))}</td></tr>')
    rows = "".join(row(x) for x in lb.get("best") or [])
    base = row(lb["base"], "基準：") if lb.get("base") else ""
    held = lb.get("held")
    verdict = (f'在後 {lb["oos_days"]} 天也站得住的：<b>{esc(held["name"])}</b>（後段 {held["oos"]["n"]} 筆，平均 {held["oos"]["avg_r"]:+.2f}R）。'
               '樣本還短，下個月可能就不成立。' if held else
               f'前 {lb["is_days"]} 天挑出來最好的幾組，到了後 {lb["oos_days"]} 天都沒有站得住（扣成本後平均不到 +0.1R 或筆數太少），'
               '代表目前看到的優勢多半是運氣，照著做不代表會賺。')
    return (f'<p class="small"><b>規則實驗室（{zh}）</b>：試了 {lb["tested"]} 組條件×出場，用前 {lb["is_days"]} 天（到 {esc(lb["split"])} 前）挑最好的 3 組，'
            f'再看它們在後 {lb["oos_days"]} 天的表現。{verdict}</p>'
            '<div class="scroll"><table class="mini"><tr><th>條件；出場</th><th>前段筆數</th><th>前段平均</th><th>後段筆數</th><th>後段平均</th><th>後段勝率</th></tr>'
            f'{base}{rows}</table></div>')            # 12-23: six columns ran ~28 px past a 390 px phone screen


def sec_dt_backtest(eng=None) -> str:
    from wsb.daytrade import public as PB
    st = _state()
    bt = PB.summary(st)
    if not bt:
        return ""
    body = (_tabs("dtb", [(z, _bt_pane(bt.get(k) or {})) for k, z in MK])
            + f'<details class="sgx"><summary>{T("回測怎麼做、限制", "Method & limits")}</summary>'
              '<p class="small">每個市場固定一批成交金額最大的 30 檔，每個完整交易日都套同一條開盤區間突破規則：開盤 15 分鐘區間、'
              '停損放在區間中點、賺 1R 或 2R 出場、沒碰到就在收盤競價前出場（美 15:55、台 13:20、港 15:50、日 15:20）。'
              '同一根 K 同時碰到停損和停利算停損（保守）。成本是一手的來回手續費與稅（台股當沖證交稅 0.15%、港股印花稅等），換算成 R 扣掉。</p>'
              '<p class="small">Yahoo 的 5 分 K 只提供最近 60 天，所以第一次回補 60 天，之後每天收盤後加新的一天，樣本會一天天變長（最多留 400 天）。'
              '名單在第一次回測時固定，避免事後挑股票。放空要看各市場是否可當沖放空（台股有平盤下限制、港股只有指定證券可放空）。</p>'
              '<p class="small"><b>規則實驗室</b>：條件有量能倍數（到突破那根為止的量 ÷ 前 4 天同一段時間）、成本占風險的比例、'
              '是否在開盤後 1 小時內突破、開盤跳空方向是否和突破同向；出場有 6 種（停損放區間中點或區間另一端 × 賺 1R、2R 或抱到收盤前）。'
              '所有組合只用前 2/3 的交易日排名，後 1/3 的日子完全不看，用來檢查是不是事後挑出來的運氣；'
              '後段扣成本平均至少 +0.1R、至少 15 筆才算站得住。台股手續費用牌告 0.1425% 計，'
              '有折扣的人實際成本比較低。</p>'
              '<p class="small">限制：樣本短時結論很不穩；沒有滑價、漲跌停鎖死與跳空的額外損失；過去的結果不代表未來。</p></details>'
            + '<p class="note">規則的歷史紀錄，不是投資建議。</p>')
    return card("開盤區間突破歷史回測（四個市場，每天加一天）", "Opening-range breakout backtest", body, "wide")


# ------------------------------------------------------------------ 3. 美國眾議員交易
def sec_dt_congress(eng=None) -> str:
    cg = _congress()
    if not cg or not cg.get("rows"):
        return ""
    rows = []
    for r in cg["rows"]:
        typ = CG_TYPE.get(r.get("type") or "", r.get("type") or "")
        late = r.get("days")
        rows.append(f'<tr><td class="nw small">{esc(r.get("filed") or "")}</td>'
                    f'<td class="nw"><a href="{esc(r.get("url") or "")}" target="_blank" rel="noopener">{esc(r.get("name") or "")}</a>'
                    f' <span class="muted small">{esc(r.get("district") or "")}</span></td>'
                    f'<td class="nw"><b>{esc(r["ticker"])}</b>{" ⭐" if r.get("watch") else ""}<div class="small muted">{esc(r.get("asset") or "")}</div></td>'
                    f'<td class="nw">{esc(typ)}{"（選擇權）" if r.get("kind") == "OP" else ""}</td><td class="nw small">{esc(r.get("date") or "")}</td>'
                    f'<td class="nw small">{esc(r.get("amount") or "")}</td><td class="small">{esc(r.get("owner") or "")}</td>'
                    f'<td class="r small{" warn" if (late or 0) > 45 else ""}">{"—" if late is None else str(late) + " 天"}</td></tr>')
    head = "<tr><th>申報日</th><th>議員</th><th>股票</th><th>交易</th><th>交易日</th><th>金額區間</th><th>誰的帳戶</th><th>隔多久申報</th></tr>"
    top = "、".join(f'{esc(t["ticker"])}（買入 {t["buy"]}、賣掉 {t["sell"]}，{t["who"]} 位）' for t in cg.get("top") or [])
    from tools import viz as VZ
    tops = cg.get("top") or []
    chart = ""
    if tops:
        chart = ('<h4>最常出現的股票：幾筆買入、幾筆賣掉</h4>' + VZ.legend([("ac", "box", "買入（筆）"), ("a2", "box", "賣掉（筆）")])
                 + VZ.stack([{"label": f'<b>{esc(t["ticker"])}</b>', "parts": [(t["buy"], "ac", "買入"), (t["sell"], "a2", "賣掉")],
                              "text": f'{t["who"]} 位議員', "tip": f'{t["ticker"]}|買入 {t["buy"]} 筆、賣掉 {t["sell"]} 筆|{t["who"]} 位議員'}
                             for t in tops], cls_="v-nar"))
    body = (f'<p class="rimp"><b>一句話：最近 {cg["days"]} 天眾議員申報了 {cg["n"]} 筆有股票代號的交易'
            + (f"；最常出現：{top}" if top else "") + "。</b></p>"
            + chart
            + VZ.fold(f'每一筆申報（共 {len(rows)} 筆）', fold_rows(rows, 15, head, "筆"))
            + (f'<p class="small muted">還有 {cg["pending"]} 份申報還沒讀完（每次建站讀 25 份）。</p>' if cg.get("pending") else "")
            + f'<details class="sgx"><summary>{T("資料怎麼來、限制", "Source & limits")}</summary>'
              '<p class="small">來源：美國眾議院書記處公開的定期交易報告（STOCK Act 規定 45 天內申報），程式下載每份 PDF 讀出交易列。'
              '⭐＝本站追蹤池的股票。金額只有法定區間，不是實際金額；「隔多久申報」超過 45 天標橘色。'
              '手寫掃描的 PDF 讀不出來；參議院另有系統，這裡沒有。議員交易不代表任何建議。</p></details>'
            + f'<p class="note">更新：{esc(_tpe(cg.get("ts")))}（台北）。描述公開申報，不是投資建議。</p>')
    return card("美國眾議員股票交易申報（最近 30 天）", "US House members' stock trades", body, "wide")


def _tpe(ts) -> str:
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(float(ts), ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return "—"


def _congress() -> Dict:
    try:
        from wsb.daytrade import public as PB
        from wsb.data import congress_ptr as CG
        st = CG.load_state(PB._path("econ_congress.json"))
        if not st:
            return {}
        watch = {}
        try:
            from tools import sec_push as SP
            watch = {v[0]: v[1] for v in SP.watch_list().values()}
        except Exception:  # noqa: BLE001
            pass
        return PB.congress_public(st, watch)
    except Exception:  # noqa: BLE001
        log.exception("congress card")
        return {}


# ------------------------------------------------------------------ 4. 私人分頁入口
def sec_dt_private(eng=None) -> str:
    body = ('<p class="small">個人的模擬單、交易計畫、預算和績效檢討放在另一個需要登入的頁面，只有站長本人能看：'
            '<a href="/me/trader" rel="nofollow">我的當沖（需登入）</a>。資料從站長自己的電腦直接上傳到受保護的空間，'
            '不在這個公開頁面、也不在公開的程式碼倉庫。只有 pages.dev 版有這個頁面。</p>')
    return card("我的當沖（私人，需登入）", "Private day-trade page", body)
