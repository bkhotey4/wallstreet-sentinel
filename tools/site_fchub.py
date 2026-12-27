"""預測中心分頁（2026-12-21，SK「我們的工具要變成金融情報分析與情報判斷，做出預測」，選「19 項分批做」的第一批）。

四張卡：本站總預測（ensemble_fc）、歷史相似期（analog_fc）、泰勒法則（taylor）、10 年期美債合理殖利率（ust_fair）。
計算都在 wsb/analytics，這裡只排版。"""
from __future__ import annotations

from typing import Dict, Optional

import pandas as pd

from tools import viz as VZ
from tools.sitekit import card, esc, fold_rows, line_chart, tpe_today

ZH3 = {"bear": "悲觀", "base": "基本", "bull": "樂觀"}
CLS3 = {"bear": "dn", "base": "", "bull": "up"}
LEG_ORDER = ("mkt", "hist", "model", "analog", "fair", "base")


def _p(x: Optional[float]) -> str:
    return "—" if x is None else "<1%" if x < 0.01 else ">99%" if x > 0.99 else f"{x * 100:.0f}%"


def _pp(x: Optional[float], d: int = 2) -> str:
    return "—" if x is None else f"{x:+.{d}f}"


def _ens(eng):
    memo = getattr(eng, "_fc_memo", None)
    key = tpe_today().isoformat()
    if memo and memo[0] == key:
        return memo[1]
    try:
        from wsb.analytics import ensemble_fc as E
        v = E.build(eng, tpe_today())
    except Exception:  # noqa: BLE001
        v = None
    try:
        eng._fc_memo = (key, v)
    except Exception:  # noqa: BLE001
        pass
    return v


# ---------------------------------------------------------------- 本站總預測
def _wtxt(w: Dict[str, float]) -> str:
    from wsb.analytics.ensemble_fc import LEG_ZH
    return "、".join(f"{LEG_ZH.get(k, k)} {v * 100:.0f}%" for k, v in sorted(w.items(), key=lambda kv: LEG_ORDER.index(kv[0]) if kv[0] in LEG_ORDER else 9)
                    if v >= 0.005)


def _brier_gain(bt: Dict) -> Optional[float]:
    base, mix = (bt.get("own") or {}).get("base"), bt.get("mix")
    return (1 - mix / base) * 100 if mix is not None and base is not None and base > 0 else None


def _skill(bt: Dict) -> str:
    d = _brier_gain(bt)
    if d is None:
        return '<span class="muted">回測資料不足，先平均分配</span>'
    own, mix = bt["own"], bt["mix"]
    word = f"比一律報平均準 {d:.0f}%" if d >= 0.5 else "跟一律報平均差不多" if d > -0.5 else f"比一律報平均差 {-d:.0f}%"
    return f'{mix:.3f} vs {own["base"]:.3f}（{word}，{bt.get("n", 0)} 個月）'


def _backtest_chart(targets) -> str:
    bars = []
    for t in targets:
        bt = t["bt"]
        gain = _brier_gain(bt)
        if gain is None:
            continue
        label = f'{t["name"]} {t["hz"]}'
        n = bt.get("n", 0)
        tip = f'{label}|組合 {bt["mix"]:.4f}，歷史平均 {bt["own"]["base"]:.4f}|{n} 個月'
        bars.append((esc(label), gain, tip, f'<b>{gain:+.1f}%</b> <span class="muted">· {n} 個月</span>'))
    chart = VZ.divbars(bars, unit="%", fmt="+.1f")
    if not chart:
        return ""
    return ('<h4>回測誤差比一律報歷史平均減少多少？</h4>'
            '<p class="small muted">同一目標的 Brier 分數降幅＝1 − 組合分數 ÷ 歷史平均分數。正值代表誤差減少，負值代表誤差增加。'
            '這批資料也用來選權重，上線後的成績另列。</p>' + chart)


def ens_lead(v: Dict) -> str:
    parts = []
    for t in v["targets"]:
        if t["kind"] == "3" and t["h"] == 91:
            e = t["ens"]
            parts.append(f'{t["name"]} 3 個月：樂觀 {_p(e["bull"])}、基本 {_p(e["base"])}、悲觀 {_p(e["bear"])}')
        elif t["kind"] == "2":
            parts.append(f'10 年期美債殖利率 3 個月後比現在高的機率 {_p(t["ens"])}')
    s = "本站總預測——" + "；".join(parts) + "。"
    if v.get("rec") is not None:
        s += f' 12 個月內美國衰退機率 {v["rec"]:.0f}%（紐約聯準會殖利率曲線模型）。'
    return s


def sec_fc_ensemble(eng) -> str:
    v = _ens(eng)
    if not v:
        return ""
    from wsb.analytics.ensemble_fc import LEG_ZH
    head = ('<tr><th>目標</th><th class="r">悲觀／下降</th><th class="r">基本</th><th class="r">樂觀／上升</th>'
            '<th>各方權重</th><th>回測：合起來的 Brier（越低越準）</th></tr>')
    rows, detail = [], []
    for t in v["targets"]:
        src = {"live": "（上線後成績）", "backtest": "", "equal": "（平均分配）"}[t["wsrc"]]
        if t["kind"] == "3":
            e = t["ens"]
            rng = f'±{t["hi"] * 100:.0f}%'
            rows.append(f'<tr><td><b>{esc(t["name"])}</b> {t["hz"]}<div class="small muted">漲跌超過 {rng} 算樂觀／悲觀</div></td>'
                        f'<td class="r dn" data-col="悲觀"><b>{_p(e["bear"])}</b></td><td class="r" data-col="基本"><b>{_p(e["base"])}</b></td><td class="r up" data-col="樂觀"><b>{_p(e["bull"])}</b></td>'
                        f'<td class="small" data-col="各方權重">{esc(_wtxt(t["w"]))}{src}</td><td class="small" data-col="回測 Brier（越低越準）">{_skill(t["bt"])}</td></tr>')
            legs = "".join(f'<tr><td>{esc(LEG_ZH.get(k, k))}</td>' + "".join(f'<td class="r">{_p(p.get(c))}</td>' for c in ("bear", "base", "bull"))
                           + f'<td class="r">{t["w"].get(k, 0) * 100:.0f}%</td><td class="r muted">{(t["bt"].get("own") or {}).get(k, "—")}</td></tr>'
                           for k in LEG_ORDER if (p := t["legs"].get(k)))
            detail.append(f'<p class="small"><b>{esc(t["name"])} {t["hz"]}</b></p><div class="scroll"><table class="mini"><thead><tr><th>方</th>'
                          '<th class="r">悲觀</th><th class="r">基本</th><th class="r">樂觀</th><th class="r">權重</th><th class="r">回測 Brier</th>'
                          f'</tr></thead><tbody>{legs}</tbody></table></div>')
        else:
            e = t["ens"]
            rows.append(f'<tr><td><b>{esc(t["name"])}</b> {t["hz"]}<div class="small muted">現在 {t["ref"]:.2f}%（{t["ref_day"][5:].replace("-", "/")}）</div></td>'
                        f'<td class="r dn" data-col="下降"><b>{_p(1 - e)}</b></td><td class="r muted" data-col="基本">—</td><td class="r up" data-col="上升"><b>{_p(e)}</b></td>'
                        f'<td class="small" data-col="各方權重">{esc(_wtxt(t["w"]))}{src}</td><td class="small" data-col="回測 Brier（越低越準）">{_skill(t["bt"])}</td></tr>')
            legs = "".join(f'<tr><td>{esc(LEG_ZH.get(k, k))}</td><td class="r">{_p(1 - p)}</td><td class="r">{_p(p)}</td>'
                           f'<td class="r">{t["w"].get(k, 0) * 100:.0f}%</td><td class="r muted">{(t["bt"].get("own") or {}).get(k, "—")}</td></tr>'
                           for k in LEG_ORDER if (p := t["legs"].get(k)) is not None)
            detail.append(f'<p class="small"><b>{esc(t["name"])} {t["hz"]}</b></p><div class="scroll"><table class="mini"><thead><tr><th>方</th>'
                          f'<th class="r">下降</th><th class="r">上升</th><th class="r">權重</th><th class="r">回測 Brier</th></tr></thead><tbody>{legs}</tbody></table></div>')
    bars = []                                            # 12-22: the three scenarios as one split bar per target
    for t in v["targets"]:
        e = t["ens"]
        if t["kind"] == "3":
            parts = [(e["bear"] * 100, "dn", "悲觀", _p(e["bear"])), (e["base"] * 100, "mid", "基本", _p(e["base"])), (e["bull"] * 100, "up", "樂觀", _p(e["bull"]))]
            sub = f'漲跌超過 ±{t["hi"] * 100:.0f}% 算樂觀／悲觀'
        else:
            parts = [((1 - e) * 100, "dn", "下降", _p(1 - e)), (e * 100, "up", "上升", _p(e))]
            sub = f'現在 {t["ref"]:.2f}%（{t["ref_day"][5:].replace("-", "/")}）'
        bars.append((f'{esc(t["name"])} {t["hz"]}<div class="vz-sub">{sub}</div>', VZ.seg(parts, f'{t["name"]} {t["hz"]}')))
    body = (f'<p class="rimp big2"><b>{esc(ens_lead(v))}</b></p>'
            + VZ.legend([("dn", "box", "▼ 悲觀／下降"), ("mid", "box", "基本"), ("up", "box", "▲ 樂觀／上升")]) + VZ.rows(bars)
            + _backtest_chart(v["targets"]))
    table = (f'<div class="scroll"><table class="mini vz-probs v-ensemble"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table></div>'
             f'<h3>每一方各自怎麼說</h3>{"".join(detail)}')
    sc = v.get("score") or {}
    live = [(k, o) for k, o in sc.items() if o["n"] >= 5]
    if live:
        names = {t["k"]: f'{t["name"]} {t["hz"]}' for t in v["targets"]}
        lr = "".join(f'<tr><td>{esc(names.get(k, k))}</td><td class="r">{o["n"]}</td><td class="r">{o["hits"] / o["n"] * 100:.0f}%</td>'
                     f'<td class="r"><b>{o["brier"].get("ens", "—")}</b></td><td class="r">{o["brier"].get("base", "—")}</td></tr>' for k, o in live)
        body += ('<h3>上線後對答案</h3><div class="scroll"><table class="mini vz-live"><thead><tr><th>目標</th><th class="r">已到期</th>'
                 '<th class="r">最高機率命中</th><th class="r">本站總預測 Brier</th><th class="r">一律報平均</th></tr></thead>'
                 f'<tbody>{lr}</tbody></table></div>')
    else:
        body += (f'<p class="small muted">對答案：從 2026-12-21 開始每天記錄（已記 {v.get("days_logged", 0)} 筆），'
                 '3 個月的第一批在 2027 年 3 月下旬到期，之後這裡會列出上線後的真實成績；累積 60 筆後權重改用上線後成績重算。</p>')
    note = ("權重怎麼來：2006 年以來每個月底，用「當時已知」的資料把每一方重算一次，找出合起來最準的比例（每 5% 一格窮舉），"
            "再往平均分配拉一半，避免照著過去過度擬合；每 7 天重算一次"
            + (f'（這次 {v["w_day"]}）' if v.get("w_day") else "") + "。選擇權那一方沒有歷史可重算，固定分到平均的一份。"
            "Brier 分數：三個情境的機率跟實際結果的差距平方和（10 年債兩個方向也換成同一個尺度），0 是全對，越低越準；"
            "「一律報平均」＝每次都報歷史上各情境的比例，是最基本的對照。三個月後的股市本來就很難預測，"
            "合起來只比平均準一點是正常的，比平均差的那一方會被自動降權。統計描述，不是買賣建議。")
    body += VZ.fold("看各方權重、回測成績與算法", table + f'<p class="note">{note}</p>')
    return card("本站總預測：各模型合起來的一個機率，成績好的說話大聲", "House forecast (skill-weighted ensemble)", body, "wide",
                sub="標普、台股 3 個月與 12 個月三種情境，加上 10 年期美債 3 個月方向；權重來自 2006 年以來逐月實測，每天記錄、到期對答案")


# ---------------------------------------------------------------- 歷史相似期
def _ret(x: Optional[float], bp: bool = False) -> str:
    if x is None:
        return '<td class="r muted">—</td>'
    if bp:
        return f'<td class="r {"up" if x > 0 else "dn" if x < 0 else ""}">{x:+.0f}bp</td>'
    return f'<td class="r {"up" if x > 0 else "dn" if x < 0 else ""}">{x * 100:+.1f}%</td>'


LIC = '<span class="muted small">授權資料，只列標準分數</span>'


def _lic(key: str) -> bool:
    """12-24: the Baa − 10-year spread is FRED BAA10Y (Moody's), listed in settings fred_restricted: the page may show
    percentiles, standard scores, directions and changes built from it, never the spread itself."""
    from wsb.data import fred as FRD
    return key == "baa" and FRD.restricted("BAA10Y")


def _nolvl(text: str) -> str:
    """Weekly-call sentences written before 12-24 carried the Baa spread level（現在 1.56）; the page drops it."""
    import re
    return re.sub(r"(Baa 公司債利差[^（]*)（現在 [\d.]+）", r"\1", text)


def _fv(f: Dict) -> str:
    if _lic(f["key"]):
        return LIC
    u = f["unit"]
    return f'{f["now"]:.2f}{"%" if u == "%" else ""}' if f["key"] not in ("vix",) else f'{f["now"]:.1f}'


def _ticks(lo: float, hi: float, fmt) -> list:
    """Round axis ticks that cover lo..hi (about five of them)."""
    from tools.sitekit import nice_ticks
    return [(t, fmt(t)) for t in nice_ticks(lo, hi, 5)]


def _analog_chart(v: Dict, st: Dict) -> str:
    """12-22: what happened after each similar month, one dot per month, on a shared axis (stocks in %, the yield in bp)."""
    from wsb.analytics.analog_fc import ASSETS, HZ
    out = ""
    for bp, keys in ((False, ("spx", "twii")), (True, ("y10",))):
        k = 1.0 if bp else 100.0
        f = (lambda x: f"{x:+.0f}bp") if bp else (lambda x: f"{x:+.1f}%")
        items, vals = [], []
        for key, _sym, zh in ASSETS:
            if key not in keys:
                continue
            for h, (_n, _m, lab) in HZ.items():
                s = st.get(f"{key}:{h}")
                if not s:
                    continue
                dots = [(a[f"{key}:{h}"] * k, f'{a["date"]} 之後 {lab}|{zh} {f(a[f"{key}:{h}"] * k)}') for a in v["analogs"] if a.get(f"{key}:{h}") is not None]
                vals += [s["p10"] * k, s["p90"] * k] + [d[0] for d in dots]
                word = "上升" if bp else "上漲"
                items.append({"label": f'{esc(zh.replace("加權指數", ""))} {lab}', "band": (s["p10"] * k, s["p90"] * k), "med": s["med"] * k, "dots": dots,
                              "tip": f'{zh} {lab}|10%～90% 範圍 {f(s["p10"] * k)}～{f(s["p90"] * k)}', "mtip": f'{zh} {lab}|中位數 {f(s["med"] * k)}',
                              "right": f'{word} <b>{_p(s["up"])}</b>・平常 {_p(s["base_up"])}'})
        if not items:
            continue
        lo, hi = min(vals + [0.0]), max(vals + [0.0])
        ticks = _ticks(lo, hi, (lambda t: f"{t:+.0f}bp" if t else "0") if bp else (lambda t: f"{t:+.0f}%" if t else "0%"))
        out += VZ.strip(items, min(lo, ticks[0][0]), max(hi, ticks[-1][0]), ticks)
    if not out:
        return ""
    return (VZ.legend([("ac", "dot", "一個相似月份之後的實際結果"), ("", "tick", "中位數"), ("ac", "band", "10%～90% 範圍")]) + out)


def sec_fc_analog(eng) -> str:
    try:
        from wsb.analytics import ensemble_fc as E
        v = E.analog_view(eng, tpe_today())
    except Exception:  # noqa: BLE001
        v = None
    if not v or not v.get("stats"):
        return ""
    from wsb.analytics.analog_fc import ASSETS, HZ
    st = v["stats"]
    s3 = st.get("spx:91") or {}
    t3 = st.get("twii:91") or {}
    y3 = st.get("y10:91") or {}
    lead = (f'和今天最像的 {v["k"]} 個月份（{v["since"][:4]} 年以來 {v["n_cand"]} 個月裡挑）之後 3 個月：'
            f'標普中位數 {s3.get("med", 0) * 100:+.1f}%、上漲機率 {_p(s3.get("up"))}（平常 {_p(s3.get("base_up"))}）；'
            f'台股 {t3.get("med", 0) * 100:+.1f}%、上漲 {_p(t3.get("up"))}（平常 {_p(t3.get("base_up"))}）；'
            f'10 年期殖利率中位數 {y3.get("med", 0):+.0f}bp、上升機率 {_p(y3.get("up"))}（平常 {_p(y3.get("base_up"))}）。')
    head = ('<tr><th>資產</th><th>之後</th><th class="r">中位數</th><th class="r">上漲／上升機率</th><th class="r">平常</th>'
            '<th class="r">10%～90% 範圍</th></tr>')
    rows = ""
    for key, _sym, zh in ASSETS:
        for h, (_n, _m, lab) in HZ.items():
            s = st.get(f"{key}:{h}")
            if not s:
                continue
            bp = key == "y10"
            f = (lambda x: f"{x:+.0f}bp") if bp else (lambda x: f"{x * 100:+.1f}%")
            rows += (f'<tr><td>{esc(zh)}</td><td>{lab}</td><td class="r"><b>{f(s["med"])}</b></td><td class="r"><b>{_p(s["up"])}</b></td>'
                     f'<td class="r muted">{_p(s["base_up"])}</td><td class="r">{f(s["p10"])}～{f(s["p90"])}</td></tr>')
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>' + _analog_chart(v, st)
    more = f'<div class="scroll"><table class="mini"><thead>{head}</thead><tbody>{rows}</tbody></table></div>'
    fx = "".join(f'<tr><td>{esc(f["zh"])}</td><td class="r">{_fv(f)}</td><td class="r">'
                 + ("—" if _lic(f["key"]) else f'{f["analog"]:.1f}' if f["key"] == "vix" else f'{f["analog"]:.2f}{"%" if f["unit"] == "%" else ""}')
                 + f'</td><td class="r">{f["z"]:+.1f}</td><td class="r">{f["z_an"]:+.1f}</td></tr>' for f in v["feats"])
    more += ('<h3>今天跟這些月份像在哪裡</h3><div class="scroll"><table class="mini"><thead><tr><th>指標</th><th class="r">現在</th>'
             '<th class="r">相似月份平均</th><th class="r">現在的標準分數</th><th class="r">相似月份的標準分數</th></tr></thead>'
             f'<tbody>{fx}</tbody></table></div>')
    ah = ('<tr><th>月份</th><th class="r">相似度</th><th class="r">標普 3 個月</th><th class="r">標普 12 個月</th>'
          '<th class="r">台股 3 個月</th><th class="r">台股 12 個月</th><th class="r">10 年期 3 個月</th></tr>')
    ar = [f'<tr><td class="nw">{a["date"]}</td><td class="r">比 {a["sim"]:.1f}% 的月份像</td>' + _ret(a.get("spx:91")) + _ret(a.get("spx:365"))
          + _ret(a.get("twii:91")) + _ret(a.get("twii:365")) + _ret(a.get("y10:91"), bp=True) + "</tr>" for a in v["analogs"]]
    more += "<h3>最像的月份，之後真的怎麼走</h3>" + fold_rows(ar, 10, ah, "個月份")
    body += VZ.fold(f'看數字表、{v["k"]} 個相似月份與相似在哪裡', more)
    how = ""
    wf = v.get("wf") or {}
    if wf:
        lines = []
        for key, _sym, zh in ASSETS:
            for h in (91, 365):
                o = wf.get(f"{key}:{h}")
                if not o:
                    continue
                if "brier3" in o:
                    d = (1 - o["brier3"] / o["brier3_base"]) * 100
                    word = f"準 {d:.0f}%" if d >= 0.5 else "差不多" if d > -0.5 else f"差 {-d:.0f}%"
                    lines.append(f'{zh} {"3 個月" if h == 91 else "12 個月"} 三種情境：{o["brier3"]:.3f} vs 一律報平均 {o["brier3_base"]:.3f}（{word}）')
                else:
                    d = (1 - o["brier"] / o["brier_base"]) * 100
                    word = f"準 {d:.0f}%" if d >= 0.5 else "差不多" if d > -0.5 else f"差 {-d:.0f}%"
                    lines.append(f'{zh} {"3 個月" if h == 91 else "12 個月"} 方向：{o["brier"]:.3f} vs {o["brier_base"]:.3f}（{word}）')
        n = next(iter(wf.values()))
        how += (f'<p class="small"><b>逐月實測（{n["since"]} 起每個月底，只用當時已知的資料重做，約 {n["n"]} 次；Brier 越低越準）</b></p>'
                 '<ul class="small">' + "".join(f"<li>{esc(x)}</li>" for x in lines) + "</ul>")
    note = ("11 個指標：10 年期殖利率、10 年－3 個月利差、聯邦基金利率、核心 CPI 年增、失業率 12 個月變化、Baa 公司債利差、VIX、"
            "標普 12 個月漲跌、標普距 200 日均線、美元指數 12 個月漲跌、芝加哥金融狀況指數。每個指標用「當時已公布」的數字（CPI、失業率晚 40 天），"
            "換成標準分數後算距離，同權重；挑出的月份彼此至少隔 3 個月，離今天不到 24 個月的不算。上漲機率加了 10 個「平常」的虛擬樣本，"
            "避免樣本少時出現 0% 或 100%。逐月實測裡比一律報平均差的項目，在「本站總預測」會自動降權。"
            "跟「歷史危機」頁的相似期不同：那張只比幾段有名的危機開始時，這張每個月份都比，並看之後的漲跌分布。統計描述，不是買賣建議。")
    body += VZ.fold("看逐月實測與算法", how + f'<p class="note">{note}</p>')
    return card("歷史相似期：過去最像現在的月份，之後怎麼走", "Historical analogs", body, "wide",
                sub="11 個利率、通膨、景氣、信用、波動與行情指標，1996 年以來每個月份都比；看之後 1、3、12 個月標普、台股、10 年債")


# ---------------------------------------------------------------- 泰勒法則
def _taylor(eng):
    def run():
        from wsb.analytics import taylor as TY
        return TY.build(eng, today=tpe_today())
    return _memo(eng, "taylor", run)


def _ust(eng):
    def run():
        from wsb.analytics import ust_fair as UF
        return UF.build(eng, today=tpe_today())
    return _memo(eng, "ust_fair", run)


def sec_fc_taylor(eng) -> str:
    v = _taylor(eng)
    if not v:
        return ""
    from wsb.analytics.taylor import BUCKETS, RULES
    pi_zh = "核心 PCE" if v["pi_src"] == "PCE" else "核心 CPI（核心 PCE 還沒抓到，暫代）"
    far = (v["path"] or [None])[-1]
    lead = (f'照現在{pi_zh}年增 {v["pi"]:.1f}%、失業率 {v["u"]:.1f}%，四條規則說聯邦基金利率應在 {v["rule_lo"]:.2f}%～{v["rule_hi"]:.2f}%；'
            f'目前 {v["i_now"]:.3f}'.rstrip("0").rstrip(".") + "%（目標區間中點），" + f'比平衡法{"低" if v["gap"] < 0 else "高"} {abs(v["gap"]):.2f} 個百分點。')
    if far:
        lead += f' 利率期貨預期 {far["ym"]} 平均 {far["rate"]:.2f}%。'
    rr = "".join(f'<tr><td>{z}</td><td class="r"><b>{v["rules"][k]:.2f}%</b></td><td class="r">{v["i_now"] - v["rules"][k]:+.2f}</td></tr>'
                 for k, z in RULES if v["rules"].get(k) is not None)
    body = (f'<p class="rimp big2"><b>{esc(lead)}</b></p>' + _taylor_chart(v, RULES) + '<div class="scroll"><table class="mini"><thead><tr><th>規則</th>'
            f'<th class="r">利率應在</th><th class="r">現在比它高／低</th></tr></thead><tbody>{rr}</tbody></table></div>')
    sens = "、".join(f'r* {k:.1f}% → {x:.2f}%' for k, x in v["sens"].items())
    body += f'<p class="small">中性實質利率 r* 沒有人確定：平衡法在 {esc(sens)}。</p>'
    st = v["stats"]
    br = ""
    for i, b in enumerate(st["buckets"]):
        mark = ' style="background:var(--wash)"' if i == v["bucket"] else ""
        if not b["n"]:
            br += f'<tr{mark}><td>{esc(b["zh"])}{"（現在）" if i == v["bucket"] else ""}</td><td class="r">0</td><td colspan="3" class="muted">沒有這種月份</td></tr>'
            continue
        yrs = b["years"]
        yr = f'{yrs[0]}–{yrs[-1]}' if len(yrs) > 1 else str(yrs[0])
        br += (f'<tr{mark}><td>{esc(b["zh"])}{"（<b>現在</b>）" if i == v["bucket"] else ""}<div class="small muted">{yr}</div></td>'
               f'<td class="r">{b["n"]}</td><td class="r">{b["med"]:+.2f}</td><td class="r">{_p(b["cut"])}</td><td class="r">{_p(b["hike"])}</td></tr>')
    body += ('<h3>歷史上同樣情況，之後 12 個月聯邦基金利率怎麼變</h3><div class="scroll"><table class="mini"><thead><tr><th>實際利率 vs 平衡法</th>'
             '<th class="r">月數</th><th class="r">利率變化中位數（百分點）</th><th class="r">降息比例</th><th class="r">升息比例</th></tr></thead>'
             f'<tbody>{br}</tbody></table></div>')
    if st.get("hit_moved") is not None:
        body += (f'<p class="small">{st["since"]} 以來，實際利率跟平衡法差 0.5 個百分點以上、之後 12 個月利率真的有動的 {st["n_moved"]} 個月裡，'
                 f'<b>{_p(st["hit_moved"])}</b> 是往規則的方向動（亂猜是 50%）。</p>')
    h = v.get("hist")
    if h is not None and len(h) > 24:
        body += '<p class="small"><b>實際利率減平衡法（百分點，正＝比規則緊）</b></p>' + line_chart("fc_taylor_gap", h["gap"], "實際利率減平衡法", 2)
    if v["path"]:
        pr = "".join(f'<td class="r">{p["rate"]:.2f}%</td>' for p in v["path"])
        ph = "".join(f'<th class="r">{p["ym"][2:].replace("-", "/")}</th>' for p in v["path"])
        body += ('<p class="small"><b>利率期貨定價的每月平均利率</b></p><div class="scroll"><table class="mini"><thead><tr>'
                 f'{ph}</tr></thead><tbody><tr>{pr}</tr></tbody></table></div>')
    note = ("規則跟聯準會《貨幣政策報告》列的一樣：泰勒（1993）、平衡法、慣性法、一階差分法。產出缺口用歐肯法則從失業率換算"
            "（2 ×（自然失業率 − 失業率）），自然失業率用國會預算辦公室的估計"
            + ("" if v["ustar_src"] == "NROU" else "（還沒抓到，暫用 4.2%）") + f"；r* 用 {v['r_star']:.1f}%。"
            "規則的係數是固定的，沒有拿歷史去擬合；但 r* 固定一個數，1990 年代真正的 r* 比較高，那時的「比規則高」要打折看。"
            "這是一把常用的尺，不是說聯準會一定會這樣做。統計描述，不是買賣建議。")
    body += f'<p class="note">{note}</p>'
    return card("泰勒法則：照通膨與失業率，利率應該在哪裡", "Taylor rules vs the fed funds rate", body, "wide",
                sub="四條聯準會自己也在看的規則、利率期貨的預期，以及歷史上同樣差距之後 12 個月利率怎麼變")


# ---------------------------------------------------------------- 10 年期美債合理殖利率
def sec_fc_ust_fair(eng) -> str:
    v = _ust(eng)
    if not v:
        return ""
    g = v["gap"]
    state = "跟合理值差不多" if abs(g) < 0.25 else ("比合理值高" if g > 0 else "比合理值低")
    lead = (f'10 年期殖利率 {v["y10"]:.2f}%（{v["y10_day"][5:].replace("-", "/")}），五個基本面算出的合理值 {v["fair"]:.2f}%，'
            f'偏離 {g:+.2f} 個百分點（{state}；{v["wf_since"][:4]} 年以來第 {v["gap_pct"]:.0f} 百分位）。')
    rv = v.get("revert") or {}
    r3, r6 = rv.get(3) or {}, rv.get(6) or {}
    if r3.get("toward") is not None:
        lead += (f' 歷史上偏離超過 0.25 個百分點時，之後 3 個月往合理值靠的比例 {_p(r3["toward"])}、6 個月 {_p(r6.get("toward"))}。')
    cr = "".join(f'<tr><td>{esc(c["zh"])}</td><td class="r">{c["now"]:.2f}{"%" if c["key"] != "debt" else "%"}</td>'
                 f'<td class="r">{c["coef"]:+.3f}</td><td class="r">{c["pp"]:+.2f}</td></tr>' for c in v["contrib"])
    cr += f'<tr><td class="muted">常數</td><td></td><td></td><td class="r">{v["const"]:+.2f}</td></tr>'
    cr += f'<tr><td><b>合理值</b></td><td></td><td></td><td class="r"><b>{v["fair"]:.2f}%</b></td></tr>'
    body = (f'<p class="rimp big2"><b>{esc(lead)}</b></p><div class="scroll"><table class="mini"><thead><tr><th>基本面</th>'
            f'<th class="r">現在</th><th class="r">係數</th><th class="r">貢獻（百分點）</th></tr></thead><tbody>{cr}</tbody></table></div>')
    if r3.get("same_n"):
        body += (f'<p class="small">偏離跟今天相近的 {r3["same_n"]} 個月裡，3 個月後殖利率上升的比例 <b>{_p(r3["p_up"])}</b>、'
                 f'變化中位數 {r3["same_med"]:+.0f}bp；6 個月後上升 {_p(r6.get("p_up"))}。</p>')
    h = v.get("hist")
    if h is not None and len(h) > 24:
        body += ('<p class="small"><b>實際減合理值（百分點；每個點都是當時就算得出來的）</b></p>'
                 + line_chart("fc_ust_gap", h["gap"], "10 年期實際減合理值", 2, bands=[(-0.25, 0.25, "#888")]))
    note = (f"五個基本面：聯邦基金利率、核心 CPI 年增、失業率、德國 10 年期公債殖利率（全球利率）、聯邦債務占 GDP。"
            f"係數用 {v['since']} 到上個月的月資料估（{v['n_fit']} 個月）；圖上 {v['wf_since']} 以後的合理值是逐月重算的，"
            "每個月只用當時以前的資料，所以不是事後擬合。月資料照公布時間延後 40～90 天才算知道。"
            "各基本面彼此相關，單一係數（例如通膨的係數）不要單獨解讀，看合起來的合理值。"
            "合理值不含期限溢價、避險需求與市場情緒，偏離大不代表一定會回去。統計描述，不是買賣建議。")
    body += f'<p class="note">{note}</p>'
    return card("10 年期美債合理殖利率：基本面說它該在哪裡", "10-year Treasury fair value", body, "wide",
                sub="五個基本面逐月重算的合理值、現在偏離多少，以及歷史上偏離之後 3、6 個月殖利率怎麼走")


# ============================================================ 第 2 批（12-21）：領先落後、情緒、就業、通膨、錢荒、墮落天使
def _memo(eng, key: str, fn):
    """One computation per Taipei day per engine (the build renders a card twice: page + search index)."""
    day = tpe_today().isoformat()
    store = getattr(eng, "_fc2_memo", None)
    if not isinstance(store, dict) or store.get("_day") != day:
        store = {"_day": day}
        try:
            eng._fc2_memo = store
        except Exception:  # noqa: BLE001
            pass
    if key not in store:
        try:
            store[key] = fn()
        except Exception:  # noqa: BLE001
            store[key] = None
    return store[key]


def _pct(x: Optional[float], d: int = 1) -> str:
    return "—" if x is None else f"{x * 100:+.{d}f}%"


def _md(day: Optional[str]) -> str:
    return (day or "")[5:10].replace("-", "/")


def _leadlag_chart(rows) -> str:
    """12-24 chart: for each stable lead-lag pair, how often the direction call was right out of sample (the bar) against
    always calling the more common direction (the tick)."""
    its = []
    for r in rows:
        o = r.get("oos") or {}
        if o.get("hit") is None or o.get("base") is None:
            continue
        edge = (o["hit"] - o["base"]) * 100
        its.append({"label": f'<b>{esc(r["lead_zh"])}</b> → {esc(r["targ_zh"])}', "sub": esc(r["hz"]), "v": o["hit"] * 100, "base": o["base"] * 100,
                    "kind": "up" if edge >= 5 else "ac", "text": f'<b>{o["hit"] * 100:.0f}%</b><span class="muted small">・多 {edge:+.0f} 百分點</span>',
                    "tip": f'{r["lead_zh"]} → {r["targ_zh"]}（{r["hz"]}）|樣本外命中 {o["hit"] * 100:.0f}%|一律猜多數 {o["base"] * 100:.0f}%|相關 {r["r"]:+.2f}'})
    if len(its) < 2:
        return ""
    its.sort(key=lambda i: -(i["v"] - i["base"]))
    first, rest = its[:10], its[10:]
    out = ('<h4>樣本外猜方向的命中率（直線＝一律猜多數的命中率；超過直線越多越有用）</h4>' + VZ.hbars(first, mx=100, cls_="v-rw2")
           + VZ.legend([("up", "box", "比一律猜多數準 5 個百分點以上"), ("ac", "box", "差距不到 5 個百分點"), ("mid", "tick", "一律猜多數")]))
    if rest:
        out += VZ.fold(f"看其餘 {len(rest)} 組的圖", VZ.hbars(rest, mx=100, cls_="v-rw2"))
    return out


def sec_fc_leadlag(eng) -> str:
    def run():
        from wsb.analytics import leadlag as LL
        return LL.build(eng)
    v = _memo(eng, "leadlag", run)
    if not v:
        return ""
    rows = v["rows"]
    good = [r for r in rows if r.get("oos") and r["oos"]["hit"] - r["oos"]["base"] >= 0.05]
    lead = (f'{v["n_tests"]} 組「誰先動、誰跟著動」裡，三個時期都同方向、而且夠顯著的有 {len(rows)} 組；'
            f'2018 年以後樣本外猜方向比「一律猜多數」準 5 個百分點以上的有 {len(good)} 組。')
    now_lines = []
    for r in good[:6]:
        nw = r.get("now") or {}
        if not nw or nw.get("p_up") is None or abs(nw.get("z", 0)) < 1:
            continue
        mv = f'{nw["move"]:+.2f} 個百分點' if r["level"] else _pct(nw["move"])
        tail = "（目標已經交易過，這次的影響可能已經反映）" if nw.get("played") else ""
        now_lines.append(f'<li>{esc(r["lead_zh"])} 近 {esc(r["hz"])} {mv}（約 {abs(nw["z"]):.1f} 個標準差），歷史上同樣大小的移動之後，'
                         f'{esc(r["targ_zh"])}接下來 {esc(r["hz"])} 上漲的比例 <b>{_p(nw["p_up"])}</b>（平常 {_p(nw["base_up"])}，{nw["n_sim"]} 次）{tail}</li>')
    head = ('<tr><th>先動</th><th>跟著動</th><th>期間</th><th class="r">相關</th><th class="r">t 值</th>'
            '<th class="r">樣本外命中</th><th class="r">一律猜多數</th><th class="r">現在</th></tr>')
    trs = []
    for r in rows:
        o, nw = r.get("oos") or {}, r.get("now") or {}
        mv = "—" if not nw else (f'{nw["move"]:+.2f}' if r["level"] else _pct(nw["move"]))
        trs.append(f'<tr><td>{esc(r["lead_zh"])}</td><td>{esc(r["targ_zh"])}</td><td>{esc(r["hz"])}</td><td class="r">{r["r"]:+.2f}</td>'
                   f'<td class="r">{r["t"]:+.1f}</td><td class="r">{_p(o.get("hit"))}</td><td class="r">{_p(o.get("base"))}</td><td class="r">{mv}</td></tr>')
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>'
    if now_lines:
        body += '<p class="small"><b>現在有比較大的移動：</b></p><ul class="small">' + "".join(now_lines) + "</ul>"
    else:
        body += '<p class="small muted">現在這些領先者都沒有超過 1 個標準差的移動。</p>'
    body += _leadlag_chart(rows) + fold_rows(trs, 12, head, "組")
    body += ('<p class="note">做法：日收盤，2005 年起。領先者「到今天為止」的漲跌，對上目標「明天起」同樣天數的漲跌；美股收盤在台股收盤之後，'
             '所以不會偷看答案。只取不重疊的期間，三個時期（2005–2012、2013–2019、2020 起）都同號而且 |t| ≥ 3 才列（一次比很多組，門檻拉高）。'
             '樣本外：用 2018 年以前估關係，看 2018 年以後領先者動超過 1 個標準差時猜方向的命中率。相關不代表因果，關係也可能變。'
             '統計描述，不是買賣建議。</p>')
    return card("領先落後地圖：誰先動、台股和標普跟著動", "Lead-lag map", body, "wide",
                sub="17 個市場 × 台股、台積電、標普 × 1 天／1 週／4 週，只列三個時期都穩定的組合，附樣本外命中率")


def _season_chart(s, up) -> str:
    """12-24 chart: the share of each sector's reported companies that beat estimates (tick = the whole index), then how much
    index weight reports in each coming week.  Same numbers as the two tables under it."""
    from tools import viz as VZ
    out = ""
    secs = sorted((x for x in (s.get("sectors") or []) if x.get("beat") is not None and x.get("n")), key=lambda x: -x["beat"])
    base = s.get("beat")
    if len(secs) >= 3:
        its = []
        for x in secs:
            its.append({"label": f'<b>{esc(x["sec"])}</b>', "sub": f'已公布 {x["n"]} 家', "v": x["beat"] * 100, "base": None if base is None else base * 100,
                        "kind": "up" if base is None or x["beat"] >= base else "a2",
                        "text": f'<b>{_p(x["beat"])}</b><span class="muted small">・驚喜 {x["med"]:+.1f}%</span>',
                        "tip": f'{x["sec"]}|已公布 {x["n"]} 家|超出預期 {_p(x["beat"])}|驚喜中位數 {x["med"]:+.1f}%'})
        out += ('<h4>各產業有多少公司超出預期（直線＝標普 500 整體）</h4>' + VZ.hbars(its, mx=100, cls_="v-rw2")
                + VZ.legend([("up", "box", "比整體高"), ("a2", "box", "比整體低"), ("mid", "tick", "標普 500 整體")]))
    wk = [u for u in (up or []) if u.get("w") is not None]
    if len(wk) >= 2:
        its = [{"label": f'<b>{_md(u["week"])} 那一週</b>', "sub": esc("、".join(u["big"][:3])), "v": u["w"], "kind": "ac",
                "text": f'<b>{u["w"]:.1f}%</b><span class="muted small">・{u["n"]} 家</span>',
                "tip": f'{_md(u["week"])} 那一週|{u["n"]} 家公布|占標普 500 權重 {u["w"]:.1f}%|' + "、".join(u["big"])} for u in wk]
        out += '<h4>接下來每一週有多少權重要公布（條越長越是重頭戲）</h4>' + VZ.hbars(its, cls_="v-rw2")
    return out


def _sent_chart(v) -> str:
    """12-24 chart: the S&P 500's median move three months after each sentiment extreme, against any ordinary day (the marked
    tick).  Same numbers as the table under it."""
    from tools import viz as VZ
    b = v["base"][63]
    if b.get("med") is None:
        return ""
    bars = []
    for side, zh in (("fear", "恐慌側"), ("greed", "過熱側")):
        for r in [x for x in v["rows"] if x["side"] == side]:
            st = r["stats"][63]
            if st.get("med") is None:
                continue
            bell = "🔔 " if r["on"] else ""
            up_ = "" if st.get("up") is None else f'・上漲 {_p(st["up"])}'
            bars.append((f'<b>{bell}{esc(r["zh"])}</b><div class="vz-sub">{zh}・{r["n_ep"]} 次</div>', st["med"] * 100,
                         f'{r["zh"]}|{zh}，歷史上 {r["n_ep"]} 次|之後 3 個月中位數 {_pct(st["med"])}|上漲比例 {_p(st.get("up"))}（平常 {_p(b.get("up"))}）',
                         f'<b>{_pct(st["med"])}</b><span class="muted small">{up_}</span>'))
    if len(bars) < 2:
        return ""
    return ('<h4>訊號出現之後 3 個月，標普 500 漲跌的中位數（🔔＝現在亮著）</h4>'
            + VZ.divbars(bars, unit="", fmt="+.1f", mark=(b["med"] * 100, f'平常 {_pct(b["med"])}'), cls_="v-rw2"))


def _taylor_chart(v, RULES) -> str:
    """12-24 chart: where each rule says the policy rate should be, against where it is (the marked tick); then, for each
    size of gap in history, how often the rate was cut, left alone or raised over the next 12 months."""
    from tools import viz as VZ
    bars = []
    for k, z in RULES:
        x = v["rules"].get(k)
        if x is None:
            continue
        d = v["i_now"] - x
        bars.append((f"<b>{z}</b>", x, f'{z}|利率應在 {x:.2f}%|現在 {v["i_now"]:.2f}%，比它{"高" if d > 0 else "低"} {abs(d):.2f} 個百分點',
                     f'<b>{x:.2f}%</b><span class="muted small">・現在{"高" if d > 0 else "低"} {abs(d):.2f}</span>'))
    out = ""
    if len(bars) >= 2:
        out += ('<h4>四條規則說利率應該在哪裡（%，直線＝現在的利率）</h4>'
                + VZ.divbars(bars, unit="", fmt=".2f", kp="ac", kn="ac", mark=(v["i_now"], f'現在 {v["i_now"]:.2f}%'), cls_="v-rw2"))
    mix = []
    for i, b in enumerate(v["stats"]["buckets"]):
        if not b["n"] or b.get("cut") is None or b.get("hike") is None:
            continue
        cut, hike = b["cut"] * 100, b["hike"] * 100
        now = "（現在）" if i == v["bucket"] else ""
        mix.append((f'<b>{esc(b["zh"])}{now}</b><div class="vz-sub">{b["n"]} 個月</div>',
                    VZ.seg([(cut, "up", "降息", f"{cut:.0f}%"), (max(100 - cut - hike, 0), "mid", "沒變", f"{max(100 - cut - hike, 0):.0f}%"),
                            (hike, "dn", "升息", f"{hike:.0f}%")], b["zh"])))
    if len(mix) >= 2:
        out += ('<h4>歷史上同樣的差距，之後 12 個月利率往哪裡走</h4>' + VZ.legend([("up", "box", "降息"), ("mid", "box", "沒變"), ("dn", "box", "升息")])
                + VZ.rows(mix))
    return out


def sec_fc_sentiment(eng) -> str:
    def run():
        from wsb.analytics import sentiment_fc as SF
        return SF.build(eng, today=tpe_today())
    v = _memo(eng, "sentiment", run)
    if not v:
        return ""
    b = v["base"]
    on = v["on_fear"] + v["on_greed"]
    if v["on_fear"] and not v["on_greed"]:
        lead = "恐慌側訊號亮著：" + "、".join(r["zh"] for r in v["on_fear"]) + "。歷史上這種時候之後的報酬多半比平常好。"
    elif v["on_greed"] and not v["on_fear"]:
        lead = "過熱側訊號亮著：" + "、".join(r["zh"] for r in v["on_greed"]) + "。過熱不代表馬上跌，看下表之後的走勢。"
    elif on:
        lead = "恐慌和過熱的訊號同時有亮：" + "、".join(r["zh"] for r in on) + "。"
    else:
        lead = "現在沒有情緒極端的訊號：散戶、VIX、RSI、離 200 日均線都在一般範圍。"
    head = ('<tr><th>訊號</th><th class="r">現在</th><th class="r">次數</th><th class="r">1 個月</th><th class="r">3 個月</th>'
            '<th class="r">6 個月</th><th class="r">3 個月上漲比例</th><th class="r">3 個月內先跌 5%</th></tr>')
    def fmt_now(r):
        k = r["kind"]
        x = r["now"]
        s = (f"{x * 100:+.0f} 點" if k == "aaii_spread" else f"{x * 100:.0f}%" if k == "aaii_bull"
             else f"{x * 100:+.1f}%" if k == "ext200" else f"{x:.1f}")
        if r["stale"]:
            s += f'<br><span class="muted small">{_md(r["day"])}，舊資料</span>'
        return ("<b>🔔 " + s + "</b>") if r["on"] else s
    trs = []
    for side, zh in (("fear", "恐慌側"), ("greed", "過熱側")):
        trs.append(f'<tr><td colspan="8" class="muted">{zh}</td></tr>')
        for r in [x for x in v["rows"] if x["side"] == side]:
            st = r["stats"]
            trs.append(f'<tr><td>{esc(r["zh"])}</td><td class="r">{fmt_now(r)}</td><td class="r">{r["n_ep"]}</td>'
                       + "".join(f'<td class="r">{_pct(st[n]["med"])}</td>' for n in (21, 63, 126))
                       + f'<td class="r">{_p(st[63]["up"])}</td><td class="r">{_p(st["dd5"])}</td></tr>')
    trs.append(f'<tr><td><b>任何一天（比較基準）</b></td><td></td><td class="r">{b[21]["n"]}</td>'
               + "".join(f'<td class="r">{_pct(b[n]["med"])}</td>' for n in (21, 63, 126))
               + f'<td class="r">{_p(b[63]["up"])}</td><td class="r">{_p(b["dd5"])}</td></tr>')
    body = (f'<p class="rimp big2"><b>{esc(lead)}</b></p>' + _sent_chart(v) + f'<div class="scroll"><table class="mini"><thead>{head}</thead>'
            f'<tbody>{"".join(trs)}</tbody></table></div>')
    if v.get("fg"):
        body += f'<p class="small">CNN 恐懼貪婪指數 {v["fg"]["v"]:.0f}（{_md(v["fg"]["day"])}）。</p>'
    note = ("數字是標普 500 之後漲跌的中位數。每次訊號只算一段（前 20 個交易日沒亮過才算新的一段），所以次數不多，"
            "看方向就好。AAII 是美國散戶協會每週調查（週四公布），超過 14 天沒更新就不算「現在亮著」。"
            "「抄底四訊號」卡只看恐慌那一邊，這張兩邊都看。NAAIM 經理人曝險要付費，沒有放。統計描述，不是買賣建議。")
    if v.get("aaii_day"):
        note = f"AAII 最新一筆 {v['aaii_day']}。" + note
    body += f'<p class="note">{esc(note)}</p>'
    return card("情緒反指標：大家太悲觀或太樂觀之後", "Sentiment extremes", body, "wide",
                sub="散戶調查、VIX、RSI、離 200 日均線：極端時之後 1／3／6 個月標普怎麼走，跟平常比")


def _ml(eng):
    def run():
        from wsb.analytics import macro_lead as ML
        return ML.build(eng, today=tpe_today())
    return _memo(eng, "macro_lead", run)


def _labour_chart(v) -> str:
    """12-24 chart: the labour lead indicators as tiles, each with a small meter where a warning line exists (claims vs the
    20% rule, the Sahm rule vs 0.5).  The sentences under it carry the dates and the history."""
    from tools import viz as VZ
    t = []
    pr = v.get("payroll")
    if pr:
        t.append({"label": "下一次非農（三個月平均）", "value": f'{pr["pred"]:+.0f}K', "sub": f'八成區間 {pr["lo"]:+.0f}～{pr["hi"]:+.0f}K・現在 {pr["avg3"]:+.0f}K'})
    cl = v.get("claims")
    if cl and cl.get("now") is not None:
        x = cl["now"] * 100
        t.append({"label": "初領失業金比一年低點高", "value": f"{x:.0f}%", "sub": "直線＝20% 警戒線", "meter": max(x, 0) / 30 * 100, "base": 20 / 30 * 100,
                  "kind": "dn" if x >= 20 else "warn" if x >= 12 else "up"})
    ih = v.get("indeed")
    if ih and ih.get("peak"):
        t.append({"label": "Indeed 職缺指數", "value": f'{ih["v"]:.1f}', "sub": f'3 個月 {_pct(ih["c3"])}・12 個月 {_pct(ih["c12"])}・滿格＝高點 {ih["peak"]:.0f}',
                  "meter": ih["v"] / ih["peak"] * 100, "kind": "ac"})
    hr = v.get("hires")
    if hr:
        d = hr["v"] - hr["yago"]
        t.append({"label": "JOLTS 招聘率", "value": f'{hr["v"]:.2f}%', "sub": f'一年前 {hr["yago"]:.2f}%（{d:+.2f}）'})
    sm = v.get("sahm")
    if sm:
        x = sm["v"]
        t.append({"label": "薩姆規則（即時版）", "value": f"{x:.2f}", "sub": f'直線＝0.5 衰退線・一年前 {sm["yago"]:.2f}', "meter": max(x, 0) / 0.75 * 100,
                  "base": 0.5 / 0.75 * 100, "kind": "dn" if x >= 0.5 else "warn" if x >= 0.3 else "up"})
    if len(t) < 2:
        return ""
    return '<h4>就業領先指標現在的位置</h4>' + VZ.tiles(t)


def _fallen_chart(v) -> str:
    """12-24 chart: where each spread sits in its own history, how often the Baa spread widened from this level against any
    month, and how much it widened in past recessions.  BAA10Y (Moody's) and the ICE indices are licensed (settings
    fred_restricted, site_legal): percentiles, shares and changes only, never a spread level."""
    from tools import viz as VZ
    b = v["baa"]
    nb, al = b.get("near") or {}, b["all"]
    out = ""
    t = [{"label": f'Baa 公司債 − 10 年美債（{b["since"]} 年起）', "value": f'第 {b["pct"] * 100:.0f} 百分位', "pos": b["pct"] * 100, "sub": f'{_md(b["date"])}・穆迪授權資料，只列百分位'}]
    g, q = v.get("gap"), v.get("qual")
    if g:
        t.append({"label": f'BB − BBB 差距（{g["since"][:4]} 年起）', "value": f'第 {g["pct"] * 100:.0f} 百分位', "pos": g["pct"] * 100,
                  "sub": "比中位數寬" if g["now"] > g["med"] else "比中位數窄"})
        t.append({"label": "BBB 利差（近 3 年）", "value": f'第 {g["bbb_pct"] * 100:.0f} 百分位', "pos": g["bbb_pct"] * 100, "sub": "ICE 授權資料，只列百分位"})
    if q:
        t.append({"label": f'Baa − Aaa（{q["since"]} 年起）', "value": f'{q["now"]:.2f}', "pos": q["pct"] * 100, "sub": f'第 {q["pct"] * 100:.0f} 百分位・中位數 {q["med"]:.2f}'})
    if len(t) >= 2:
        out += '<h4>各種利差在自己歷史的位置（越右邊越寬＝市場越擔心）</h4>' + VZ.tiles(t)
    if nb and nb.get("up12") is not None and al.get("up12") is not None:
        its = [{"label": "<b>之後 12 個月利差擴大</b>", "sub": f'同樣位置的 {nb["n"]} 個月', "v": nb["up12"] * 100, "base": al["up12"] * 100, "kind": "warn",
                "text": f'<b>{_p(nb["up12"])}</b><span class="muted small">・全部月份 {_p(al["up12"])}</span>',
                "tip": f'利差在同樣位置的 {nb["n"]} 個月|之後 12 個月擴大的比例 {_p(nb["up12"])}|全部月份 {_p(al["up12"])}'}]
        if nb.get("wide12") is not None and al.get("wide12") is not None:
            its.append({"label": "<b>12 個月內曾擴大 0.5 個百分點以上</b>", "sub": f'同樣位置的 {nb["n"]} 個月', "v": nb["wide12"] * 100, "base": al["wide12"] * 100, "kind": "warn",
                        "text": f'<b>{_p(nb["wide12"])}</b><span class="muted small">・全部月份 {_p(al["wide12"])}</span>',
                        "tip": f'12 個月內某個時候擴大 0.5 個百分點以上|同樣位置 {_p(nb["wide12"])}|全部月份 {_p(al["wide12"])}'})
        out += '<h4>利差在現在這個位置時，之後 12 個月怎麼走（直線＝全部月份）</h4>' + VZ.hbars(its, mx=100, cls_="v-rw2")
    rec = [r for r in (v.get("rec") or []) if r.get("low") is not None and r.get("peak") is not None]
    if len(rec) >= 2:
        rise = [(r, r.get("rise", r["peak"] - r["low"])) for r in rec]
        mx = max(x for _r, x in rise) * 1.05
        its = [{"label": f'<b>{r["start"][:4]} 年衰退</b>', "sub": f'高點 {r["peak_date"]}', "v": x, "kind": "dn",
                "text": f'<b>+{x:.2f}</b> 個百分點', "tip": f'{r["start"][:4]} 年衰退|衰退前 6 個月低點到衰退中高點（{r["peak_date"]}）|利差擴大 {x:.2f} 個百分點'} for r, x in rise]
        out += '<h4>過去幾次衰退，Baa 利差從低點擴大了多少（個百分點）</h4>' + VZ.hbars(its, mx=mx, cls_="v-rw2")
    return out


def sec_fc_labour(eng) -> str:
    v = (_ml(eng) or {}).get("labour")
    if not v:
        return ""
    parts, items = [], []
    pr = v.get("payroll")
    if pr:
        parts.append(f'下一次非農就業三個月平均估 <b>{pr["pred"]:+.0f}K</b>（八成區間 {pr["lo"]:+.0f}～{pr["hi"]:+.0f}K；'
                     f'現在三個月平均 {pr["avg3"]:+.0f}K）')
        better = pr["mae"] is not None and pr["mae_naive"] is not None and pr["mae"] < pr["mae_naive"]
        items.append(f'<li>非農推估用「初領失業金年增」和「近三個月平均」；{pr["n_oos"]} 個月樣本外平均誤差 {pr["mae"]:.0f}K，'
                     f'直接用近三個月平均是 {pr["mae_naive"]:.0f}K（{"有比較準，但差不多" if better and pr["mae_naive"] - pr["mae"] < 15 else "比較準" if better else "沒有比較準"}）。</li>')
    cl = v.get("claims")
    if cl and cl.get("now") is not None:
        ev = cl.get("events") or []
        known = [e for e in ev if e.get("rec12") is not None]
        hit = sum(1 for e in known if e["rec12"])
        trig = cl["now"] >= 0.20
        items.append(f'<li>初領失業金四週平均 {cl["c4"] / 1000:.0f}K（{_md(cl["day"])}），比 52 週低點 {cl["low"] / 1000:.0f}K 高 {cl["now"] * 100:.0f}%'
                     f'（20% 為警戒線，{"<b>已越過</b>" if trig else "還沒到"}）。1996 年以來越線 {len(ev)} 次'
                     + (f'，其中 {hit}/{len(known)} 次之後 12 個月內進入衰退' if known else "")
                     + "：" + "、".join(e["day"][:7] for e in ev) + "。</li>")
        parts.append(f'初領失業金比一年低點高 {cl["now"] * 100:.0f}%（警戒 20%）')
    ih = v.get("indeed")
    if ih:
        items.append(f'<li>Indeed 職缺指數 {ih["v"]:.1f}（2020/2/1 = 100，{_md(ih["day"])}），3 個月 {_pct(ih["c3"])}、12 個月 {_pct(ih["c12"])}；'
                     f'高點 {ih["peak"]:.0f}（{ih["peak_day"]}）。職缺通常比就業人數早幾個月轉向。</li>')
    for k, zh in (("hires", "JOLTS 招聘率"), ("sahm", "薩姆規則（即時版）")):
        x = v.get(k)
        if x:
            unit = "%" if k == "hires" else " 個百分點"
            items.append(f'<li>{zh} {x["v"]:.2f}{unit}（{x["day"]}；一年前 {x["yago"]:.2f}{unit}）'
                         + ("。薩姆規則到 0.5 歷史上幾乎都是衰退已經開始。" if k == "sahm" else "。") + "</li>")
    lead = "；".join(parts) + "。" if parts else "就業領先指標。"
    body = f'<p class="rimp big2">{lead}</p>' + _labour_chart(v) + f'<ul class="small">{"".join(items)}</ul>'
    body += ('<p class="note">非農推估每個月只用當時已公布的資料重算（初領失業金晚 5 天才算知道），2020 年 3～8 月疫情月份不列入誤差。'
             '初領失業金規則：四週平均比過去 52 週最低點高 20% 就算越線，回到 10% 以內才重新計算下一次。'
             '資料：FRED（ICSA、PAYEMS、IHLIDXUS、JTSHIR、SAHMREALTIME、USREC）。統計描述，不是買賣建議。</p>')
    return card("就業領先指標：職缺、失業金與下一次非農", "Labour lead indicators", body, "wide",
                sub="Indeed 職缺、初領失業金 20% 規則、非農三個月平均推估（附樣本外誤差）")


def sec_fc_inflation(eng) -> str:
    v = (_ml(eng) or {}).get("infl")
    if not v:
        return ""
    items, lead = [], []
    c = v.get("core")
    if c:
        lead.append(f'核心 CPI 年增 {c["now"]:.1f}%（{c["month"]}），6 個月後推估 <b>{c["pred"]:.1f}%</b>（八成區間 {c["lo"]:.1f}～{c["hi"]:.1f}%）')
        items.append(f'<li>推估用三個數：核心 CPI 年增 {c["now"]:.2f}%、近 6 個月年化 {c["c6"]:.2f}%、CPI 房租年增 {c["rent"]:.2f}%。'
                     f'{c["n_oos"]} 個月樣本外平均誤差 {c["mae"]:.2f} 個百分點，「6 個月後還是現在這樣」是 {c["mae_naive"]:.2f}。</li>')
    r = v.get("rent")
    if r:
        end = r.get("end") or {}
        lead.append(f'新簽約租金領先 CPI 房租約 {r["lag"]} 個月，照它推 CPI 房租年增 {end.get("m", "")} 約 {end.get("v", float("nan")):.1f}%')
        items.append(f'<li>Zillow 新簽約租金（ZORI）年增 {r["zori_yoy"]:.1f}%（{r["zori_m"]}）；CPI 房租年增 {r["cpi_rent_yoy"]:.1f}%（{r["cpi_m"]}）。'
                     f'兩者在落後 {r["lag"]} 個月時最相關（相關 {r["r"]:.2f}，{r["n"]} 個月）。'
                     f'照這個關係，CPI 房租年增 {end.get("m", "")} 約 <b>{end.get("v", float("nan")):.1f}%</b>（±{r["sd"]:.1f}）。房租約占核心 CPI 四成。</li>')
    if not lead:
        return ""
    body = f'<p class="rimp big2">{"；".join(lead)}。</p><ul class="small">{"".join(items)}</ul>'
    if r and r.get("path"):
        s = pd.Series([p["v"] for p in r["path"]], index=pd.to_datetime([p["m"] + "-01" for p in r["path"]]))
        if len(s) >= 10:
            body += '<p class="small"><b>CPI 房租年增推估路徑（%）</b></p>' + line_chart("fc_rent_path", s, "CPI 房租年增推估", 1)
    body += ('<p class="note">核心 CPI 推估 2002 年起逐月重算，每個月只用當時已知的資料；時薪年增和密大一年通膨預期試過，'
             '加進去反而比較不準，所以沒用。房租：CPI 的房租是所有在租的人，合約一年才換，新簽約的租金會先動。'
             '資料：FRED（CPILFESL、CUSR0000SEHA）、Zillow ZORI。統計描述，不是買賣建議。</p>')
    return card("通膨領先指標：房租與核心 CPI 推估", "Inflation lead indicators", body, "wide",
                sub="新簽約租金領先 CPI 房租多久、核心 CPI 6 個月後推估（附樣本外誤差）")


def sec_fc_funding(eng) -> str:
    def run():
        from wsb.analytics import funding_fc as FF
        fr = getattr(eng, "fred", None)
        return FF.build(fr.get, tpe_today()) if fr is not None else None
    v = _memo(eng, "funding", run)
    if not v:
        return ""
    emo = ("🟢", "🟡", "🔴")[v["level"]]
    st = ("目前沒有錢荒跡象", "有點緊，要盯", "明顯偏緊")[v["level"]]
    lead = (f'{emo} {st}。銀行準備金 {v["res_gdp"]:.1f}% GDP（{_md(v["res_date"])}），2019 年錢荒那週是 {v["lvl19"]:.1f}%；'
            + (f'照近 13 週速度約 <b>{v["weeks_to19"]:.0f} 週</b>碰到那個水準。' if v.get("weeks_to19") else "近 13 週沒有在往下。"))
    items = []
    if v.get("why"):
        items += [f"<li>{esc(w)}</li>" for w in v["why"]]
    items.append(f'<li>準備金 ${v["res_bn"]:,.0f}B；近 13 週變化 {v["pace13"]:+.2f} 個百分點 GDP。2021 年高點 {v["peak"]:.1f}%（{v["peak_date"][:7]}）。</li>')
    if v.get("tga") is not None:
        items.append(f'<li>財政部帳戶（TGA）${v["tga"]:,.0f}B，近 13 週 {v["tga_chg13"]:+,.0f}B（TGA 變大＝錢從銀行抽走）。</li>')
    ex, nx = v.get("expect"), v["next"]
    if ex:
        items.append(f'<li><b>下一個{nx["kind"]}（{_md(nx["date"])}，還有 {nx["days"]} 天）</b>：最近 10 天 SOFR − IORB 中位數 {ex["base"]:+.0f}bp；'
                     f'過去 {ex["n"]} 次{nx["kind"]}平均跳 {ex["mid"] - ex["base"]:+.0f}bp、最多 {ex["hi"] - ex["base"]:+.0f}bp，'
                     f'所以預期高點約 <b>{ex["mid"]:+.0f}bp</b>、最壞 {ex["hi"]:+.0f}bp。</li>')
    me = v.get("me") or {}
    trs = "".join(f'<tr><td>{k}</td><td class="r">{me[k]["n"]}</td><td class="r">{me[k]["jump_med"]:+.0f}</td><td class="r">{me[k]["jump_max"]:+.0f}</td>'
                  f'<td class="r">{me[k]["peak_max"]:+.0f}</td><td class="r">{(me[k].get("last") or {}).get("month", "")}：{(me[k].get("last") or {}).get("peak", 0):+.0f}</td></tr>'
                  for k in ("月底", "季底", "年底") if k in me)
    body = f'<p class="rimp big2"><b>{lead}</b></p><ul class="small">{"".join(items)}</ul>'
    if trs:
        body += ('<div class="scroll"><table class="mini"><thead><tr><th>SOFR − IORB（bp）</th><th class="r">次數</th><th class="r">平常跳多少</th>'
                 f'<th class="r">最多跳</th><th class="r">最高</th><th class="r">上一次高點</th></tr></thead><tbody>{trs}</tbody></table></div>')
    h = v.get("hist")
    if h and len(h) > 50:
        s = pd.Series([x[1] for x in h], index=pd.to_datetime([x[0] for x in h]))
        body += ('<p class="small"><b>準備金占 GDP（%），虛線區是 2019 年錢荒的水準</b></p>'
                 + line_chart("fc_res_gdp", s, "準備金占 GDP", 1, bands=[(v["lvl19"] - 0.25, v["lvl19"] + 0.25, "#c33")]))
    body += ('<p class="note">「金融穩定」分頁的 SOFR 卡講今天，這張講接下來。2019 年 9 月準備金降到 GDP 的 6.5% 左右時，回購利率一天飆到 10%，'
             '聯準會被迫緊急注資。逆回購（RRP）是貨幣基金停在聯準會的錢，2022 年有 2 兆多美元可以先流出來補，現在幾乎用光。'
             '月底效應：2021 年 7 月有 IORB 以來，每個月最後兩個營業日加下個月第一天的 SOFR − IORB 最高值，減掉前 10 天的中位數。'
             'GDP 晚 4 個月才算知道。速度推算是直線外推，聯準會停止縮表或買短債就會改變。資料：FRED（WRESBAL、GDP、RRPONTSYD、WTREGEN、SOFR、IORB）。'
             '統計描述，不是買賣建議。</p>')
    return card("錢荒預警：準備金還夠不夠、月底會不會又緊", "Funding squeeze early warning", body, "wide",
                sub="準備金占 GDP 離 2019 年錢荒還有多遠、逆回購緩衝、下一個月底／季底／年底 SOFR 預期高點")


def sec_fc_fallen(eng) -> str:
    def run():
        from wsb.analytics import fallen_fc as FA
        fr = getattr(eng, "fred", None)
        return FA.build(fr.get, tpe_today()) if fr is not None else None
    v = _memo(eng, "fallen", run)
    if not v:
        return ""
    b = v["baa"]
    nb, al = b.get("near") or {}, b["all"]
    # 12-24: BAA10Y is in settings fred_restricted (Moody's): the level, the recession lows and highs and the history line are
    # gone from this card; percentiles, shares and how much the spread moved (changes) stay.
    lead = (f'{v["emoji"]} {v["state"]}。Baa 公司債比 10 年美債多付的利差（{_md(b["date"])}）在'
            f'{b["since"]} 年以來第 {b["pct"] * 100:.0f} 百分位。')
    if nb:
        lead += (f'過去利差在同樣位置的 {nb["n"]} 個月，之後 12 個月擴大的比例 {_p(nb["up12"])}（全部月份 {_p(al["up12"])}），'
                 f'中位數 {nb["f12"]:+.2f} 個百分點。')
    items = []
    if nb:
        items.append(f'<li>12 個月內某個時候擴大 ≥ 0.5 個百分點的比例：同樣位置 {_p(nb["wide12"])}、全部月份 {_p(al["wide12"])}。'
                     f'6 個月後變化中位數 {nb["f6"]:+.2f}（全部 {al["f6"]:+.2f}）。</li>')
    g = v.get("gap")
    if g:
        # 12-24: this line printed the two ICE spreads and their difference; the site's data statement (site_legal) says ICE
        # index data is shown as percentiles and directions only, so the raw numbers are gone and the reading stays
        items.append(f'<li>BB 級（垃圾債最高一級）利差減 BBB 級（投資級最低一級）利差：{g["since"][:4]} 年以來<b>第 {g["pct"] * 100:.0f} 百分位</b>、'
                     f'比中位數{"寬" if g["now"] > g["med"] else "窄"}'
                     f'（{"很窄：市場幾乎沒替被降評定價" if g["pct"] <= 0.2 else "偏寬：市場有在替被降評定價" if g["pct"] >= 0.8 else "一般"}）。'
                     f'BBB 利差在近 3 年第 {g["bbb_pct"] * 100:.0f} 百分位。</li>')
    q = v.get("qual")
    if q:
        items.append(f'<li>Baa − Aaa 品質利差 {q["now"]:.2f}（{q["since"]} 年以來第 {q["pct"] * 100:.0f} 百分位，中位數 {q["med"]:.2f}）。</li>')
    rec = v.get("rec") or []
    if rec:
        items.append("<li>過去幾次衰退，Baa 利差從衰退前 6 個月低點到高點擴大了幾個百分點："
                     + "、".join(f'{r["start"][:4]} 年 +{r.get("rise", r["peak"] - r["low"]):.2f}（高點 {r["peak_date"]}）' for r in rec) + "。</li>")
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>' + _fallen_chart(v) + f'<ul class="small">{"".join(items)}</ul>'
    h = b.get("hist")
    if h and len(h) > 60:
        lv = [x[1] for x in h]
        # each month against every month before it (same rule as the analytics); the levels themselves never reach the page
        pc = [100.0 * sum(1 for y in lv[:i] if y < lv[i]) / i for i in range(60, len(lv))]
        s = pd.Series(pc, index=pd.to_datetime([x[0] + "-01" for x in h[60:]]))
        body += ('<p class="small"><b>Baa 利差在自己歷史的第幾百分位（月底；越高＝利差越寬、市場越擔心）</b></p>'
                 + line_chart("fc_baa10y", s, "Baa 利差百分位", 0, fixed=(0, 100)))
    body += ('<p class="note">墮落天使＝從投資級被降成垃圾級的公司債。美國投資級公司債約一半是 BBB，很多基金規定不能抱垃圾債，'
             '一被降評就得賣，所以景氣轉弱時 BBB 利差常常一次跳很多（2008、2020）。真正的降評名單是付費資料，這張用免費的價格訊號。'
             '百分位只用當時以前的資料算；「同樣位置」＝當時百分位跟今天差 10 點以內的月份。ICE 的 BB／BBB 指數 FRED 只給近 3 年。Baa 減 10 年美債（穆迪）和 ICE 指數都是授權資料，這裡只列百分位、比例和變化幅度，不列利差本身的數字。'
             '資料：FRED（BAA10Y、BAMLC0A4CBBB、BAMLH0A1HYBB、DAAA、DBAA、USREC）。統計描述，不是買賣建議。</p>')
    return card("墮落天使風險：BBB 被降成垃圾債，市場準備好了嗎", "Fallen-angel risk", body, "wide",
                sub="Baa 利差在歷史的位置、之後 6／12 個月怎麼走，以及從投資級掉到垃圾級要多付多少")


# ============================================================ 第 3 批（12-21）：併購套利、S&P 納入、財報品質、內部人與庫藏股、情境壓力測試
def _b(x: Optional[float]) -> str:
    return "—" if x is None else f"${x / 1e9:,.0f}B" if abs(x) >= 1e9 else f"${x / 1e6:,.1f}M"


def sec_fc_merger(eng) -> str:
    def run():
        from wsb.analytics import merger_arb as MA
        return MA.view()
    v = _memo(eng, "merger", run)
    if not v or not v["live"]:
        return ""
    live = v["live"]
    cash = [d for d in live if d["terms"]["kind"] == "cash" and d["m"].get("prob") is not None]
    wide = [d for d in live if d["m"]["spread"] >= 0.05]
    lead = f'追蹤中的併購案 {len(live)} 件'
    if cash:
        pm = sorted(d["m"]["prob"] for d in cash)[len(cash) // 2]
        lead += f'；全現金案市場隱含談成機率中位數 {_p(pm)}'
    if wide:
        lead += f'；價差 5% 以上的有 {len(wide)} 件（市場比較擔心談不成或要等很久）'
    lead += "。"
    head = ('<tr><th>目標公司</th><th>條件</th><th class="r">收購價值</th><th class="r">現價</th><th class="r">價差</th>'
            '<th class="r">預計完成</th><th class="r">年化</th><th class="r">隱含談成機率</th><th>申報</th></tr>')
    trs = []
    for d in live:
        t, m = d["terms"], d["m"]
        cond = ("現金 $%.2f" % t["cash"] if t.get("cash") else "") + (" ＋ " if t.get("cash") and t.get("ratio") else "") + \
               (f'{t["ratio"]:g} 股 {esc(t["acq"])}' if t.get("ratio") else "")
        f = d.get("terms_from") or {}
        ann_s = "—" if m.get("ann") is None else "%+.0f%%" % (m["ann"] * 100)
        trs.append(f'<tr><td><b>{esc(d["sym"])}</b> <span class="muted small">{esc(d["name"][:28])}</span></td><td>{cond}</td>'
                   f'<td class="r">${m["value"]:,.2f}</td><td class="r">${d["px"]:,.2f}</td><td class="r">{m["spread"] * 100:+.1f}%</td>'
                   f'<td class="r">{esc(t.get("close") or "未寫")}</td><td class="r">{ann_s}</td>'
                   f'<td class="r">{_p(m.get("prob"))}</td>'
                   f'<td><a href="{esc(f.get("url") or "")}" target="_blank" rel="noopener">{esc(f.get("form") or "")}</a></td></tr>')
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>' + fold_rows(trs, 12, head, "件")
    if v["n_scored"]:
        body += f'<p class="small">已結束 {len(v["ended"])} 件；隱含機率的 Brier 分數 {v["brier"]:.3f}（{v["n_scored"]} 件，愈低愈準，0.25 等於亂猜）。</p>'
    if v["skipped"]:
        body += (f'<p class="small muted">另有 {len(v["skipped"])} 件抓不到能算價差的條件（SPAC 合併、資產出售、條件太複雜）：'
                 + "、".join(esc(d["sym"]) for d in v["skipped"][:12]) + "。</p>")
    body += ('<p class="note">案子來源：SEC 最新申報的併購委託書（DEFM14A、PREM14A）與公開收購（SC TO-T、SC 14D9），條件從文件內文自動抓，'
             '請點申報連結確認。價差＝收購價值 ÷ 現價 − 1；換股案的收購價值跟著收購方股價變。'
             '隱含談成機率只算全現金案＝（現價 − 宣布前價格）÷（收購價值 − 宣布前價格），宣布前價格＝第一次申報前 120 天內單日大漲前一天的收盤，'
             '沒扣資金成本，也沒算可能被抬價。年化只在文件寫了預計完成季度時才算。統計描述，不是買賣建議。</p>')
    return card("併購套利監測：收購價差與市場隱含談成機率", "Merger-arb monitor", body, "wide",
                sub="宣布被收購的美股，現價離收購價還差多少、照預計完成時間換成年化，以及市場給的談成機率")


def sec_fc_spx_add(eng) -> str:
    def run():
        import json as _j
        from wsb.analytics import spx_add as SA
        from wsb.analytics.news_impact import SPY_FILE
        from wsb.data import fullmarket as FM
        from wsb.data import fundamentals as FU
        lists = FM._load_json(FM._LISTS)
        us = (lists.get("markets") or {}).get("us") or []
        spy = _j.loads(SPY_FILE.read_text(encoding="utf-8")) if SPY_FILE.exists() else {}
        try:
            from wsb.data.edgar_holdings import _MAP_FILE
            tm = _j.loads(_MAP_FILE.read_text(encoding="utf-8"))
            cik = {k.replace(".", "-"): int(v["cik"]) for k, v in tm.items()}
        except Exception:  # noqa: BLE001
            cik = {}
        ts = lists.get("ts")
        import datetime as _dt
        v = SA.build(us, spy, FU.load(), tpe_today(), _dt.datetime.fromtimestamp(float(ts)).date().isoformat() if ts else None, cik, SA.load_meta())
        lg = SA.update_log(v, spy, tpe_today())
        if v:
            v["score"] = SA.score(lg)
        return v
    v = _memo(eng, "spx_add", run)
    if not v:
        return ""
    nx = v["next"]
    top = v["top"]
    lead = (f'下一次季度調整 {nx.get("third_friday", "")[5:].replace("-", "/")}（第三個星期五）收盤後生效，'
            f'通常約 {_md(nx.get("announce"))} 前後公告。條件都符合、市值排前面的：'
            + ("、".join(f'{r["sym"]}' for r in top[:5]) if top else "目前沒有") + "。")
    head = ('<tr><th>#</th><th>公司</th><th>產業</th><th class="r">市值</th><th class="r">是門檻的幾倍</th>'
            '<th class="r">最近四季淨利</th><th class="r">最近一季淨利</th></tr>')
    trs = [f'<tr><td>{i + 1}</td><td><b>{esc(r["sym"])}</b> <span class="muted small">{esc(r["name"][:30])}</span></td><td>{esc(r["ind"])}</td>'
           f'<td class="r">{_b(r["mcap"])}</td><td class="r">{r["x"]:.1f}×</td><td class="r">{_b(r["ni"])}</td><td class="r">{_b(r["niq"])}</td></tr>'
           for i, r in enumerate(top + v["rest"])]
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>' + fold_rows(trs, 10, head, "家")
    if v["near"]:
        body += ('<p class="small"><b>市值夠、但獲利條件還沒過：</b>'
                 + "、".join(f'{esc(r["sym"])}（{_b(r["mcap"])}，{esc(r["why"])}）' for r in v["near"][:10]) + "。轉盈之後就可能進入名單。</p>")
    sc = v.get("score") or {}
    if sc.get("hits") or sc.get("miss"):
        h, m = len(sc["hits"]), len(sc["miss"])
        body += (f'<p class="small">本站成績：新加入的 {h + m} 家裡，{h} 家在加入前 30 天內就在名單前 10 名'
                 + (f'（{"、".join(x["sym"] for x in sc["hits"][:6])}）' if h else "") + "。</p>")
    elif sc.get("changes"):
        ch = sc["changes"][-1]
        body += f'<p class="small">最近一次成分股變動 {ch["day"]}：加入 {"、".join(ch["added"]) or "—"}；移出 {"、".join(ch["removed"]) or "—"}。</p>'
    body += (f'<p class="note">市值門檻 {_b(v["thr"])}（S&P 2025 年 7 月公告，每季檢討；現在成分股最小的 {_b(v["min_member"])}）。'
             '條件：美國公司（總部在美國、申報 10-K／10-Q）、最近四季淨利合計與最近一季都是正的、不是合夥企業、上市滿 12 個月；'
             '流通比例與成交量免費資料抓不到，沒有檢查。委員會有裁量權（產業平衡、有沒有空位），這是「條件符合的排隊名單」，不是保證。'
             f'市值來自全美股清單（{esc(v.get("list_asof") or "")}），成分股來自 SPY 持股（{esc(v.get("spy_asof") or "")}）。'
             f'另有 {v["n_foreign"]} 家市值夠但是外國公司或不符資格，沒有列。統計描述，不是買賣建議。</p>')
    return card("S&P 500 納入預測：下一批最可能被加進來的公司", "S&P 500 inclusion watch", body, "wide",
                sub="照 S&P 公開條件篩出的排隊名單、下一次季度調整日期，以及本站過去猜中的比例")


def sec_fc_quality(eng) -> str:
    def run():
        from wsb.analytics import quality as Q
        from wsb.data import fundamentals as FU
        try:
            import json as _j
            from wsb.data.edgar_holdings import _MAP_FILE
            tmap = _j.loads(_MAP_FILE.read_text(encoding="utf-8")) if _MAP_FILE.exists() else {}
        except (OSError, ValueError, ImportError):
            tmap = {}
        rows = Q.score_all(FU.load(), tpe_today(), tmap=tmap)
        close = getattr(getattr(eng, "stockprices", None), "close", None)
        def price(s):
            try:
                c = close[s].dropna()
                return float(c.iloc[-1]) if len(c) else None
            except Exception:  # noqa: BLE001
                return None
        lg = Q.update_log(rows, price, tpe_today())
        return {"rows": rows, "led": Q.ledger_score(lg, price, tpe_today()), "n_log": len(lg)}
    v = _memo(eng, "quality", run)
    if not v or not v["rows"]:
        return ""
    rows = v["rows"]
    scored = [r for r in rows if r["f"] is not None]
    hi = [r for r in scored if r["f"] >= 7]
    lo = [r for r in scored if r["f"] <= 3]
    mf = [r for r in rows if r["mflag"]]
    lead = (f'追蹤的 {len(rows)} 家美股裡，體質分數（F）7 分以上 {len(hi)} 家、3 分以下 {len(lo)} 家；'
            f'財報美化篩檢（M）超過警戒線的 {len(mf)} 家。')
    zh_d = {"dsri": "應收帳款增加比營收快", "gmi": "毛利率變差", "aqi": "資產品質變差", "sgi": "營收成長很快", "depi": "折舊放慢",
            "sgai": "管銷費用率變高", "lvgi": "槓桿變高", "tata": "獲利多是應計、不是現金"}
    head = '<tr><th>公司</th><th class="r">F 分數</th><th>沒過的項目</th><th class="r">M 分數</th><th>M 主要來自</th><th>財報期</th></tr>'
    def tr(r):
        miss = "、".join(k for k, x in r["tests"].items() if x is False)
        m = "—" if r["m"] is None else (f'<b>{r["m"]:.2f}</b>' if r["mflag"] else f'{r["m"]:.2f}')
        return (f'<tr><td><b>{esc(r["sym"])}</b></td><td class="r">{"—" if r["f"] is None else r["f"]}<span class="muted small">/{r["fn"]}</span></td>'
                f'<td class="small">{esc(miss)}</td><td class="r">{m}</td><td class="small">{esc("、".join(zh_d.get(k, k) for k in r["drivers"]) if r["mflag"] else "")}</td>'
                f'<td class="small">{esc(r["end"] or "")}</td></tr>')
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>'
    n_mid, n_na = len(scored) - len(hi) - len(lo), len(rows) - len(scored)
    body += ('<h3>體質分數（F）的分布</h3>'
             + VZ.seg([(len(hi), "up", "轉好（7 分以上）", f"{len(hi)} 家"), (n_mid, "mid", "中間（4～6 分）", f"{n_mid} 家"),
                       (len(lo), "dn", "轉差（3 分以下）", f"{len(lo)} 家"), (n_na, "na", "資料不足沒給分", f"{n_na} 家")], "體質分數分布")
             + VZ.legend([("up", "box", "轉好（7 分以上）"), ("mid", "box", "中間（4～6 分）"), ("dn", "box", "轉差（3 分以下）")]
                         + ([("na", "box", "資料不足沒給分")] if n_na else [])))
    fails: Dict[str, int] = {}
    for r in scored:
        for k, x in r["tests"].items():
            if x is False:
                fails[k] = fails.get(k, 0) + 1
    if fails and scored:
        body += ('<h3>九項檢查裡，最多公司沒過的是哪幾項</h3>'
                 + VZ.hbars([{"label": esc(k), "v": float(n), "kind": "ac", "text": f'<b>{n}</b> 家 <span class="muted">{n / len(scored) * 100:.0f}%</span>',
                              "tip": f'{k}|{n} 家沒過，占有分數的 {len(scored)} 家的 {n / len(scored) * 100:.0f}%'}
                             for k, n in sorted(fails.items(), key=lambda kv: -kv[1])], mx=float(len(scored))))
    if mf:
        mfs = sorted(mf, key=lambda r: -(r["m"] if r["m"] is not None else -9))[:8]
        body += ('<h3>財報美化篩檢（M）超過警戒線最多的公司</h3><p class="small muted">橫條＝比警戒線 −1.78 高出多少，最多列 8 家，全部在下面的表；高成長公司常被誤標，只是提醒去看細節。</p>'
                 + VZ.hbars([{"label": f'<b>{esc(r["sym"])}</b>', "v": float(r["m"]) + 1.78, "kind": "warn", "text": f'<b>{r["m"]:.2f}</b>',
                              "sub": esc("、".join(zh_d.get(k, k) for k in r["drivers"][:2])),
                              "tip": f'{r["sym"]}|M 分數 {r["m"]:.2f}（警戒線 −1.78）|主要來自：{"、".join(zh_d.get(k, k) for k in r["drivers"])}'}
                             for r in mfs if r["m"] is not None]))
    tb = '<p class="small"><b>體質轉好（F ≥ 7）</b></p>' + fold_rows([tr(r) for r in hi], 8, head, "家")
    tb += '<p class="small"><b>體質轉差（F ≤ 3）</b></p>' + fold_rows([tr(r) for r in lo], 8, head, "家")
    if mf:
        tb += '<p class="small"><b>財報美化篩檢超過警戒線（M > −1.78）</b></p>' + fold_rows([tr(r) for r in mf], 8, head, "家")
    rest = [r for r in rows if r not in hi and r not in lo and r not in mf]
    tb += '<p class="small"><b>其他</b></p>' + fold_rows([tr(r) for r in rest], 0, head, "家")
    body += VZ.fold(f"看每家公司的分數表（{len(rows)} 家）", tb)
    if v["led"]:
        x = v["led"][-1]
        body += (f'<p class="small">本站成績：{x["month"]} 那一批，{x["age"]} 個月後 F ≥ 7 的平均 {_pct(x["hi"])}（{x["n_hi"]} 家）、'
                 f'F ≤ 3 的 {_pct(x["lo"])}（{x["n_lo"]} 家）。</p>')
    else:
        body += '<p class="small muted">每個月記一次分數和股價，6 個月後開始比較高分組和低分組的報酬。</p>'
    body += ('<p class="note">F 分數（Piotroski，0～9）：淨利為正、營業現金流為正、資產報酬率變高、現金流大於淨利、長期負債比變低、'
             '流動比率變高、沒有增發股票、毛利率變高、資產週轉率變高，各 1 分；量的是「比一年前變好還是變差」，不是公司大小或好壞。'
             '9 項裡少於 7 項有資料就不給分。M 分數（Beneish）是篩檢做帳風險的公式，高成長公司常被誤標，只是提醒去看細節；'
             '銀行、保險不算。資料：SEC 財報（最近四季合計對一年前）。統計描述，不是買賣建議。</p>')
    return card("財報品質分：體質變好還是變差、有沒有美化跡象", "Earnings quality: Piotroski F and Beneish M", body, "wide",
                sub="追蹤的美股，用 SEC 財報算 Piotroski F 分數與 Beneish M 分數，並記帳看高分組之後有沒有比較好")


def sec_fc_insider(eng) -> str:
    def run2():
        import json as _j
        from wsb.analytics import insider_bb as IB
        from wsb.analytics.news_impact import SPY_FILE
        from wsb.config import DATA_DIR
        from wsb.data import filings_radar as FR
        from wsb.data import fundamentals as FU
        from wsb.data import fullmarket as FM
        today = tpe_today()
        cl = IB.clusters((FR.load() or {}).get("ins") or {}, today)
        spy = _j.loads(SPY_FILE.read_text(encoding="utf-8")) if SPY_FILE.exists() else {}
        ed_f = DATA_DIR / "earn_days.json"
        ed = _j.loads(ed_f.read_text(encoding="utf-8")) if ed_f.exists() else {}
        bo = IB.blackout(spy.get("w") or {}, ed, today)
        us = (FM._load_json(FM._LISTS).get("markets") or {}).get("us") or []
        mc = {r["sym"]: float(r.get("mcap") or 0) for r in us}
        bb = IB.buybacks(FU.load(), mc, {k.upper().replace(".", "-") for k in (spy.get("w") or {})})
        lg = IB.load_log()
        rat = lg.get("ratio") or {}
        return {"cl": cl, "bo": bo, "bb": bb, "sc": IB.score_log(lg), "n_ratio": len(rat)}
    v = _memo(eng, "insider", run2)
    if not v:
        return ""
    cl, bo, bb = v["cl"], v["bo"], v["bb"]
    parts = []
    if cl["rows"]:
        parts.append(f'近 30 天有 {len(cl["rows"])} 家公司出現多位內部人同時自己掏錢買股（3 人以上，或 2 人以上含執行長／財務長／董事長）')
    if cl.get("ratio") is not None:
        parts.append(f'全市場自己掏錢買的內部人 {cl["buyers"]} 人、賣的 {cl["sellers"]} 人')
    if bo:
        pk = bo["peak"]
        parts.append(f'今天標普 500 約 <b>{bo["now"] * 100:.0f}%</b> 權重在庫藏股禁止期，{_md(pk[0])} 前後最高約 {pk[1] * 100:.0f}%')
    if not parts:
        return ""
    def _who(r):
        return "、".join("%s（%s）" % (o, x["title"][:18]) for o, x in r["who"][:3])
    head = '<tr><th>公司</th><th class="r">買的人數</th><th class="r">合計金額</th><th>最近一筆</th><th>誰買</th><th class="r">同期賣股</th></tr>'
    trs = [f'<tr><td><b>{esc(r["sym"])}</b> <span class="muted small">{esc(r["name"][:26])}</span></td><td class="r">{r["n"]}{"★" if r["top"] else ""}</td>'
           f'<td class="r">{_b(r["usd"])}</td><td>{_md(r["last"])}</td>'
           f'<td class="small">{esc(_who(r))}</td><td class="r">{_b(r["sell"]) if r["sell"] else "—"}</td></tr>'
           for r in cl["rows"]]
    body = f'<p class="rimp big2">{"；".join(parts)}。</p>'
    if trs:
        body += fold_rows(trs, 10, head, "家")
    sc = v["sc"]
    if any(x["n"] for x in sc.values()):
        body += ('<p class="small">本站成績（多位內部人一起買之後，股價比標普 500 多漲多少）：'
                 + "；".join(f'{x["lab"]} 平均 {_pct(x["avg"])}、贏標普的比例 {_p(x["win"])}（{x["n"]} 次）' for x in sc.values() if x["n"]) + "。</p>")
    else:
        body += '<p class="small muted">每次出現多位內部人一起買都記帳，1 個月後開始自動對標普 500 打分數。</p>'
    if bo:
        s = pd.Series([x[1] * 100 for x in bo["path"]], index=pd.to_datetime([x[0] for x in bo["path"]]))
        body += ('<p class="small"><b>標普 500 在庫藏股禁止期的權重（%，接下來 8 週）</b></p>' + line_chart("fc_blackout", s, "禁止期權重", 0)
                 + f'<p class="small">現在還能買回的大公司：{esc("、".join(bo["open_big"][:8]))}；禁止期中：{esc("、".join(bo["shut_big"][:8]) or "—")}。'
                 f'（{bo["est_share"] * 100:.0f}% 的權重下一次財報日是用上一次加 91 天估的。）</p>')
    if bb and bb["n"]:
        top = bb["rows"][:8]
        body += (f'<p class="small">有讀到財報的 {bb["n"]} 家成分股，最近四季買回自家股票合計 {_b(bb["total"])}'
                 + (f'（一年前 {_b(bb["prev"])}）' if bb.get("prev") else "") + "；最多的："
                 + "、".join(f'{esc(r["sym"])} {_b(r["bb"])}' + (f'（市值的 {r["yield"] * 100:.1f}%）' if r.get("yield") else "") for r in top) + "。</p>")
    body += ('<p class="note">內部人資料：全部美股的 Form 4（「全市場申報雷達」同一份），只算公開市場自己掏錢買（代號 P），排除事先排定的 10b5-1 計畫，'
             '30 天內合計至少 10 萬美元；★＝有執行長、財務長或董事長。賣股常是繳稅或分散，參考價值低。'
             '庫藏股禁止期：常見估法是財報前約 5 週到財報後 2 天，各公司規定不同；財報日來自本站財報日曆。'
             '禁止期權重高時，市場少了公司自己這個買家。統計描述，不是買賣建議。</p>')
    return card("內部人集體自掏腰包與庫藏股窗口", "Insider cluster buys and the buyback blackout", body, "wide",
                sub="近 30 天多位內部人同時自己掏錢買的公司（附事後成績），以及標普 500 有多少權重暫時不能買回自家股票")


def sec_fc_whatif(eng) -> str:
    def run():
        from wsb.analytics import whatif as W
        return W.build(eng.market.series)
    v = _memo(eng, "whatif", run)
    if not v or not v["rows"]:
        return ""
    import math
    pc = lambda x: f"{(math.exp(x) - 1) * 100:+.1f}%" if x is not None else "—"  # noqa: E731
    def tbl(kind: str, keys):
        head = "<tr><th>資產</th>" + "".join(f'<th class="r">{esc(z)}</th>' for _k, z in keys) + "</tr>"
        trs = []
        for r in v["rows"]:
            cells = ""
            for k, _z in keys:
                x = r[kind].get(k)
                cells += (f'<td class="r">{pc(x["mid"])}<br><span class="muted small">{pc(x["lo"])}～{pc(x["hi"])}</span></td>' if x else "<td></td>")
            trs.append(f'<tr><td>{esc(r["zh"])}</td>{cells}</tr>')
        return fold_rows(trs, 9, head, "項")
    spx = next((r for r in v["rows"] if r["sym"] == "^GSPC"), None)
    lead = "照 2010 年以來每個月的關係推算："
    if spx:
        c = spx["combo"]
        lead += (f'「衰退恐慌」標普 500 約 {pc(c["recess"]["mid"])}、「停滯性通膨」約 {pc(c["stag"]["mid"])}、「軟著陸」約 {pc(c["soft"]["mid"])}。')
    def grid(kind: str, keys):                           # 12-22: the same cells read by colour; the 80% range is in the tooltip and the fold
        rows_ = []
        for r in v["rows"]:
            cells = []
            for k, z in keys:
                x = r[kind].get(k)
                cells.append((pc(x["mid"]), (math.exp(x["mid"]) - 1) / 0.10, f'{r["zh"]}・{z}|平均 {pc(x["mid"])}|八成區間 {pc(x["lo"])}～{pc(x["hi"])}') if x else None)
            rows_.append((esc(r["zh"]), cells))
        return VZ.heat([esc(z) for _k, z in keys], rows_, first="資產", n=9)
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>'
    body += VZ.legend([("up", "box", "通常上漲"), ("dn", "box", "通常下跌"), ("mid", "band", "顏色越深，幅度越大（±10% 以上最深）")])
    body += '<p class="small"><b>組合情境（一個月內同時發生）</b></p>' + grid("combo", v["combo"])
    body += f'<p class="small"><b>單一衝擊</b>（「VIX 升到 40」＝從現在的 {v["vix_now"]:.1f} 升上去）</p>' + grid("single", v["single"])
    more = ('<p class="small"><b>組合情境（一個月內同時發生）</b>：停滯性通膨＝殖利率 +75bp、油 +30%、美元 +3%、VIX +10；衰退恐慌＝殖利率 −75bp、油 −25%、美元 +4%、VIX +15；軟著陸＝殖利率 −25bp、油 −5%、美元 −2%、VIX −3。</p>'
            + tbl("combo", v["combo"])
            + f'<p class="small"><b>單一衝擊</b>（「VIX 升到 40」＝從現在的 {v["vix_now"]:.1f} 升上去；每格含「通常同時發生的其他事」，不要加總）</p>'
            + tbl("single", v["single"]))
    eh = "<tr><th>資產</th>" + "".join(f'<th class="r">{esc(e["name"])}<br><span class="muted small">{e["a"][2:]}～{e["b"][2:]}</span></th>' for e in v["eps"]) + "</tr>"
    names = [("^TNX", "10 年期殖利率（百分點）"), ("CL=F", "原油"), ("DX-Y.NYB", "美元指數"), ("^VIX", "VIX（點）")] + [(r["sym"], r["zh"]) for r in v["rows"]]
    etr = []
    for sym, zh in names:
        cells = ""
        for e in v["eps"]:
            x = e["mv"].get(sym)
            if x is None:
                cells += "<td></td>"
            elif sym in ("^TNX", "^VIX"):
                cells += f'<td class="r">{x:+.2f}</td>'
            else:                                        # 12-22: tinted like the grids above (±30% deepest)
                cells += f'<td class="r vz-h {"v-up" if x > 0 else "v-dn" if x < 0 else ""}" style="--h:{min(abs(x) / 0.30, 1) * 0.55 + 0.08:.2f}">{x * 100:+.0f}%</td>'
        etr.append(f"<tr><td>{esc(zh)}</td>{cells}</tr>")
    body += '<p class="small"><b>歷史重播：那幾次真的發生時</b></p>' + fold_rows(etr, 10, eh, "項", "mini vz-heat")
    body += VZ.fold("看八成區間與算法", more + f'<p class="note">做法：{v["since"]} 年以來每 21 個交易日取一段（不重疊，{v["n"]} 段），單一衝擊用簡單迴歸，組合情境用四個因子一起的多元迴歸；'
             '中間是平均會動多少，下面是八成區間。2010 年以後殖利率上升多半發生在景氣變好的時候，所以單看「殖利率 +100bp」股市反而常漲；'
             '真正的利率衝擊（像 2022 年）要看組合情境和歷史重播。台股、台積電用台幣計價。極端情境樣本少、關係會變。統計描述，不是買賣建議。</p>')
    return card("情境壓力測試：利率、油價、美元、恐慌突然大動時", "What-if stress test", body, "wide",
                sub="三個組合情境、四個單一衝擊，各市場歷史上通常跟著動多少，加上五次真實危機的重播")


# ============================================================ 第 4 批（12-21）：中國信用脈衝、財報季成績單、分歧榜、每週最有把握（都不用 AI）
def _cc(eng):
    def run():
        from wsb.analytics import analog_fc as AF
        from wsb.analytics import china_credit as CC
        get, px = AF._get_funcs(eng)
        return CC.build(get, px, tpe_today())
    return _memo(eng, "china_credit", run)


def _fa(eng):
    def run():
        from wsb.analytics import fallen_fc as FA
        fr = getattr(eng, "fred", None)
        return FA.build(fr.get, tpe_today()) if fr is not None else None
    return _memo(eng, "fallen", run)


def sec_fc_china(eng) -> str:
    v = _cc(eng)
    if not v:
        return ""
    trend = "比兩季前變大" if v["rising"] else "比兩季前變小"
    lead = (f'中國信用脈衝 {v["now"]:+.1f}%（佔 GDP，{v["q"]}，{_md(v["known"])} 左右公布），{trend}（兩季前 {v["prev2"]:+.1f}%、一年前 {v["prev4"]:+.1f}%），'
            f'{v["since"]} 年以來第 {v["pct"] * 100:.0f} 百分位。')
    good = [r for r in v["rows"] if r["stable"] and r["h"] == 12 and r.get("same_med") is not None]
    if good:
        lead += "過去同樣「" + ("變大" if v["rising"] else "變小") + "」之後 12 個月：" + "、".join(
            f'{r["zh"]}中位數 {r["same_med"] * 100:+.0f}%（全部期間 {r["all_med"] * 100:+.0f}%）' for r in good[:3]) + "。"
    else:
        lead += "2009 年以後的資料裡，信用脈衝跟市場的關係前後兩半方向不一致，這一季不做方向判斷。"
    head = ('<tr><th>之後的表現</th><th class="r">期間</th><th class="r">相關（全部）</th><th class="r">相關（2009 後）</th>'
            '<th class="r">脈衝變大後</th><th class="r">脈衝變小後</th><th>前後兩半一致？</th></tr>')
    trs = []
    for r in v["rows"]:
        f = lambda x: "—" if x is None else f"{x:+.2f}"  # noqa: E731
        m = lambda x: "—" if x is None else f"{x * 100:+.0f}%"  # noqa: E731
        trs.append(f'<tr><td>{esc(r["zh"])}</td><td class="r">{r["h"]} 個月</td><td class="r">{f(r["c_all"])}</td><td class="r">{f(r["c_post"])}</td>'
                   f'<td class="r">{m(r["up_med"])}</td><td class="r">{m(r["dn_med"])}</td>'
                   f'<td class="small">{"一致" if r["stable"] else "不一致"}（{f(r["cd_a"])}／{f(r["cd_b"])}）</td></tr>')
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>' + fold_rows(trs, 8, head, "項")
    h = v.get("hist") or []
    if len(h) > 40:
        s = pd.Series([x[1] for x in h], index=pd.to_datetime([x[0] + "-01" for x in h]))
        body += '<p class="small"><b>中國信用脈衝（佔 GDP %，每季）</b></p>' + line_chart("fc_cn_impulse", s.loc["2000":], "信用脈衝", 1)
    body += ('<p class="note">信用脈衝＝過去 4 季新增的非金融民間部門借款佔 GDP 的比例，減掉一年前同樣的比例；正的代表借錢花錢在加速。'
             '資料：國際清算銀行（BIS），經 FRED（CRDQCNAPABIS、QCNPAM770A），季資料，大約季末後 5 個月才公布，所以每一季只在「季末＋160 天」之後才拿來算，不偷看。'
             '「相關」是公布當天的脈衝和之後 6／12 個月漲跌的相關係數；「變大後／變小後」是 2009 年以後兩種狀態的中位數；'
             '「一致」＝2009 年後樣本切兩半，脈衝變化和之後漲跌的關係方向相同且都不太小。中國的官方數據常被修正，關係也會變。統計描述，不是買賣建議。</p>')
    return card("中國信用脈衝：中國借錢的速度在加快還是放慢", "China credit impulse", body, "wide",
                sub="新增借款佔 GDP 的變化，以及過去它領先銅價、港股、新興市場和台股多少")


def sec_fc_season(eng) -> str:
    def run():
        import json as _j
        from wsb.analytics import earn_season as ES
        from wsb.analytics.news_impact import SPY_FILE
        from wsb.config import DATA_DIR
        from wsb.data import fullmarket as FM
        today = tpe_today()
        ed_f = DATA_DIR / "earn_days.json"
        ed = _j.loads(ed_f.read_text(encoding="utf-8")) if ed_f.exists() else {}
        spy = _j.loads(SPY_FILE.read_text(encoding="utf-8")) if SPY_FILE.exists() else {}
        mem = {k.upper().replace(".", "-"): float(w) for k, w in (spy.get("w") or {}).items()}
        rows = ES.rows_for(ed, mem)
        s = ES.latest_season(rows, today)
        if not s:
            return None
        us = (FM._load_json(FM._LISTS).get("markets") or {}).get("us") or []
        sec = {r["sym"]: r.get("ind") or "其他" for r in us}
        sp = getattr(eng, "stockprices", None)
        cl = getattr(sp, "close", None)
        def close(sym):
            try:
                x = cl[sym].dropna() if cl is not None and sym in cl else None
            except Exception:  # noqa: BLE001
                x = None
            if x is None or not len(x):
                try:
                    x = eng.market.series(sym)
                except Exception:  # noqa: BLE001
                    x = None
            return x
        spx = close("^GSPC")
        summ = ES.summarize(rows, s, today, close, spx, sec)
        lg = ES.update_log(summ)
        return {"s": summ, "up": ES.upcoming(rows, today), "log": lg}
    v = _memo(eng, "season", run)
    if not v or not v.get("s"):
        return ""
    s = v["s"]
    done = s["left"] == 0 or (s["w_done"] or 0) >= 0.97
    lead = (f'{s["zh"]}財報季：標普 500 已公布 {s["n"]} 家（權重 {_p(s["w_done"])}），每股盈餘超出預期 {_p(s["beat"])}、低於預期 {_p(s["miss"])}；'
            f'驚喜中位數 {s["med"]:+.1f}%，用權重加權 {s["agg"]:+.1f}%。')
    if not done:
        lead += f'照目前比例，這一季最後超出預期的比例大約 {_p(s["beat_lo"])}～{_p(s["beat_hi"])}（80% 信賴區間，還有 {s["left"]} 家沒公布）。'
    re = s.get("react") or {}
    if re.get("n_b"):
        lead += (f'股價反應（扣掉同期標普 500）：超出預期 2% 以上的平均 {re["beat_avg"] * 100:+.1f}%，其中 {_p(re["beat_down"])} 不漲反跌；'
                 + (f'低於預期的平均 {re["miss_avg"] * 100:+.1f}%。' if re.get("miss_avg") is not None else ""))
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>' + _season_chart(s, v.get("up"))
    secs = s.get("sectors") or []
    if secs:
        head = '<tr><th>產業</th><th class="r">已公布</th><th class="r">超出預期</th><th class="r">驚喜中位數</th></tr>'
        trs = [f'<tr><td>{esc(x["sec"])}</td><td class="r">{x["n"]}</td><td class="r">{_p(x["beat"])}</td><td class="r">{x["med"]:+.1f}%</td></tr>' for x in secs]
        body += '<p class="small"><b>各產業</b></p>' + fold_rows(trs, 12, head, "個產業")
    top = s.get("top") or []
    if top:
        body += ('<p class="small"><b>權重最大的公司</b>：' + "、".join(f'{esc(t["sym"])} {t["s"]:+.1f}%' for t in top) + "（每股盈餘比預估多或少的百分比）。</p>")
    up = v.get("up") or []
    if up:
        head = '<tr><th>那一週（週一）</th><th class="r">成分股家數</th><th class="r">權重</th><th>權重最大的</th></tr>'
        trs = [f'<tr><td>{_md(u["week"])}</td><td class="r">{u["n"]}</td><td class="r">{u["w"]:.1f}%</td><td class="small">{esc("、".join(u["big"]))}</td></tr>' for u in up]
        body += '<p class="small"><b>接下來要公布的</b></p>' + fold_rows(trs, 8, head, "週")
    past = [(k, x) for k, x in sorted((v.get("log") or {}).items()) if k != s["season"]]
    if past:
        body += ('<p class="small"><b>過去幾季</b>：' + "；".join(f'{esc(x["zh"])} 超出 {_p(x["beat"])}、加權驚喜 {x["agg"]:+.1f}%' for _k, x in past[-6:]) + "。</p>")
    else:
        body += '<p class="small muted">每一季的總結都會記下來，下一季開始可以一季一季比。</p>'
    body += ('<p class="note">資料：本站財報日曆（每股盈餘預估與實際），只算標普 500 成分股。依財報日期歸季：10–12 月公布算第 3 季，1–3 月算前一年第 4 季。'
             '實際＞預估算超出；驚喜百分比上下限 ±50%，加權用標普 500 權重。股價反應：盤前公布用前一天到當天收盤，盤後用當天到隔天，'
             '時間不明用前一天到隔天，都扣掉同期標普 500；只算本站有股價的公司。80% 信賴區間用 Wilson 法，假設還沒公布的公司跟已公布的差不多。'
             '統計描述，不是買賣建議。</p>')
    return card(f'財報季成績單：{s["zh"]}', "Earnings season scorecard", body, "wide",
                sub="標普 500 有多少公司超出預期、超出多少、股價怎麼反應，以及接下來哪幾週是重頭戲")


def _disagree_chart(items, leg_zh: Dict, big: float) -> str:
    """12-22: each disagreement as two marks on its own scale, widest gap first (the list is already sorted)."""
    key = lambda k, t: f'<span class="nw"><i class="vz-k v-dot v-{k}"></i>{t}</span>'  # noqa: E731
    rows = []
    for it in items:
        k = it["kind"]
        if k == "legs":
            what = "上升" if it["cls"] == "up" else f'{it["cls_zh"]}情境'
            a, b = leg_zh.get(it["hi"], it["hi"]), leg_zh.get(it["lo"], it["lo"])
            rows.append({"label": esc(it["name"]), "lo": 0, "hi": 100, "lo_txt": "0%", "hi_txt": f"{what}機率 100%",
                         "pts": [(it["lo_p"] * 100, "a2", f'{b}|{what} {_p(it["lo_p"])}'), (it["hi_p"] * 100, "ac", f'{a}|{what} {_p(it["hi_p"])}')],
                         "sub": key("ac", f'{esc(a)} {_p(it["hi_p"])}') + " " + key("a2", f'{esc(b)} {_p(it["lo_p"])}'),
                         "right": f'差 <b>{it["spread"] * 100:.0f}</b> 點' + ("・分歧大" if it["spread"] >= big else "")})
        elif k == "taylor":
            xs = [it["mkt"], it["rule"], it["now"], it["lo"], it["hi"]]
            lo, hi = min(xs) - 0.25, max(xs) + 0.25
            rows.append({"label": "聯邦基金利率", "lo": lo, "hi": hi, "lo_txt": f"{lo:.2f}%", "hi_txt": f"{hi:.2f}%",
                         "band": (it["lo"], it["hi"]), "btip": f'四條規則的範圍|{it["lo"]:.2f}%～{it["hi"]:.2f}%',
                         "pts": [(it["now"], "mid", f'現在|{it["now"]:.2f}%'), (it["mkt"], "ac", f'期貨預期 {it["ym"]}|{it["mkt"]:.2f}%'),
                                 (it["rule"], "a2", f'泰勒法則（平衡法）|{it["rule"]:.2f}%')],
                         "sub": (key("ac", f'期貨預期 {it["mkt"]:.2f}%') + " " + key("a2", f'泰勒法則 {it["rule"]:.2f}%') + " "
                                 + key("mid", f'現在 {it["now"]:.2f}%')),
                         "right": f'差 <b>{it["mkt"] - it["rule"]:+.2f}</b> 個百分點'})
        elif k == "ust":
            lo, hi = min(it["y10"], it["fair"]) - 0.5, max(it["y10"], it["fair"]) + 0.5
            rows.append({"label": "10 年期美債", "lo": lo, "hi": hi, "lo_txt": f"{lo:.2f}%", "hi_txt": f"{hi:.2f}%",
                         "pts": [(it["fair"], "a2", f'合理殖利率模型|{it["fair"]:.2f}%'), (it["y10"], "ac", f'實際|{it["y10"]:.2f}%')],
                         "sub": key("ac", f'實際 {it["y10"]:.2f}%') + " " + key("a2", f'模型合理值 {it["fair"]:.2f}%'),
                         "right": f'偏離 <b>{it["gap"]:+.2f}</b> 個百分點'})
        else:
            rows.append({"label": "股市恐慌 vs 債市恐慌", "lo": 0, "hi": 100, "lo_txt": "歷史最低", "hi_txt": "歷史最高",
                         "pts": [(it["pb"] * 100, "a2", f'Baa 公司債利差|第 {it["pb"] * 100:.0f} 百分位'),
                                 (it["pv"] * 100, "ac", f'VIX {it["vix"]:.1f}|第 {it["pv"] * 100:.0f} 百分位')],
                         "sub": key("ac", f'VIX 第 {it["pv"] * 100:.0f} 百分位') + " " + key("a2", f'公司債利差第 {it["pb"] * 100:.0f} 百分位'),
                         "right": f'差 <b>{abs(it["pv"] - it["pb"]) * 100:.0f}</b> 個百分位'})
    return VZ.dumbbell(rows)


def sec_fc_disagree(eng) -> str:
    def run():
        from wsb.analytics import analog_fc as AF
        from wsb.analytics import disagree as DG
        from wsb.analytics import ensemble_fc as E
        get, px = AF._get_funcs(eng)
        return DG.build(_ens(eng), _taylor(eng), _ust(eng), px, get, E._load(E.LOG_FILE), tpe_today())
    v = _memo(eng, "disagree", run)
    if not v or not v["items"]:
        return ""
    from wsb.analytics.disagree import BIG, LEG_ZH
    lines = []
    for it in v["items"]:
        k = it["kind"]
        if k == "legs":
            hz = "上升" if it["cls"] == "up" else f'{it["cls_zh"]}情境'
            t = (f'<b>{esc(it["name"])}</b>：{esc(LEG_ZH.get(it["hi"], it["hi"]))}給{hz} {_p(it["hi_p"])}，'
                 f'{esc(LEG_ZH.get(it["lo"], it["lo"]))}只給 {_p(it["lo_p"])}，差 {it["spread"] * 100:.0f} 個百分點'
                 + ("（分歧大）" if it["spread"] >= BIG else "（差不多）") + "。")
            rec = (v.get("rec") or {}).get(it["k"])
            if rec and rec["n"] >= 10:
                best = min(rec["brier"], key=rec["brier"].get)
                t += f' 上線以來分歧大的 {rec["n"]} 天，到期後最準的是{esc(LEG_ZH.get(best, best))}。'
        elif k == "taylor":
            t = (f'<b>聯邦基金利率</b>：期貨預期 {it["ym"]} 平均 {it["mkt"]:.2f}%，泰勒法則（平衡法）說應在 {it["rule"]:.2f}%'
                 f'（四條規則 {it["lo"]:.2f}%～{it["hi"]:.2f}%），差 {it["mkt"] - it["rule"]:+.2f} 個百分點；現在 {it["now"]:.2f}%。')
        elif k == "ust":
            t = (f'<b>10 年期美債</b>：實際 {it["y10"]:.2f}%，合理殖利率模型 {it["fair"]:.2f}%，偏離 {it["gap"]:+.2f} 個百分點')
            if it.get("toward") is not None:
                t += f'；過去偏離 0.25 以上的 {it["n_big"]} 個月，3 個月內往合理值靠近的比例 {_p(it["toward"])}'
            t += "。"
        else:
            st = {"calm_v": "股市比債市平靜得多", "calm_b": "股市比債市緊張得多", "agree": "兩邊看法差不多"}[it["state"]]
            t = (f'<b>股市恐慌 vs 債市恐慌</b>：VIX {it["vix"]:.1f}（{it["since"]} 年以來第 {it["pv"] * 100:.0f} 百分位）、'
                 f'Baa 公司債利差在第 {it["pb"] * 100:.0f} 百分位——{st}。')
            g = it.get(it["state"]) if it["state"] != "agree" else None
            if g and g.get("n"):
                t += (f' 過去像這樣差 30 個百分位以上的 {g["n"]} 個月，3 個月內主要是{"VIX" if g["vix_moved"] >= 0.5 else "信用利差"}往對方靠'
                      f'（{_p(max(g["vix_moved"], 1 - g["vix_moved"]))}），標普 500 之後 3 個月中位數 {g["r3"] * 100:+.1f}%'
                      f'（全部月份 {it["all"]["r3"] * 100:+.1f}%）。')
        lines.append(f"<li>{t}</li>")
    top = v["items"][0]
    lead = f'現在分歧最大的是「{top["name"]}」。分歧不代表誰錯，但通常是之後波動的來源，到期後本站會自動記哪一方比較準。'
    body = (f'<p class="rimp big2"><b>{esc(lead)}</b></p>' + _disagree_chart(v["items"], LEG_ZH, BIG)
            + VZ.fold("看每一項的說明與排序方法", f'<ul class="small">{"".join(lines)}</ul>'
                      '<p class="note">排序用「差距 ÷ 平常會差多少」：機率差 15 個百分點、利率差 2 個百分點、殖利率差 1 個百分點、恐慌百分位差 30 點各算一個單位。'
             '各方機率來自本站總預測卡；泰勒法則與合理殖利率來自同名的卡。VIX 用月平均、Baa 用 FRED BAA10Y，百分位只用當時以前的資料算。'
             '統計描述，不是買賣建議。</p>'))
    return card("分歧榜：市場和模型意見差最多的地方", "Where markets and models disagree", body, "wide",
                sub="選擇權 vs 歷史、利率期貨 vs 泰勒法則、10 年債 vs 合理值、股市恐慌 vs 債市恐慌")


def sec_fc_weekly(eng) -> str:
    def run():
        from wsb.analytics import analog_fc as AF
        from wsb.analytics import weekly_call as WC
        get, px = AF._get_funcs(eng)
        return WC.run(_ens(eng), _cc(eng), _fa(eng), tpe_today(), px, get)
    v = _memo(eng, "weekly", run)
    if not v:
        return ""
    tw = v.get("this_week")
    if not tw:
        return ""
    lead = (f'這週（{_md(tw["day"])} 記下）最有把握的一句：{_nolvl(tw["text"])}——機率 {_p(tw["p"])}，'
            f'歷史平均 {_p(tw["base"])}（多 {(tw["p"] - tw["base"]) * 100:.0f} 個百分點），來源：{tw["src"]}。')
    body = f'<p class="rimp big2"><b>{esc(lead)}</b></p>'
    st = v["stats"]
    if st.get("n"):
        body += (f'<p class="small">本站成績：已到期 {st["n"]} 句，說中 {st["hits"]} 句（平均給的機率 {_p(st["p_avg"])}）；'
                 f'Brier {st["brier"]:.3f}，一律報歷史平均 {st["brier_base"]:.3f}（越低越準）。還有 {st["pending"]} 句沒到期。</p>')
    else:
        body += f'<p class="small muted">每週一記一句，到期自動對答案；目前 {st["pending"]} 句還沒到期。</p>'
    cands = v.get("cands") or []
    if cands:
        head = '<tr><th>候選句子</th><th class="r">機率</th><th class="r">歷史平均</th><th class="r">多幾點</th><th>來源</th></tr>'
        trs = [f'<tr><td>{esc(_nolvl(c["text"]))}</td>'
               f'<td class="r" data-col="機率">{_p(c["p"])}{VZ.probability(c["p"], c["base"])}</td>'
               f'<td class="r" data-col="歷史平均">{_p(c["base"])}</td>'
               f'<td class="r" data-col="多幾點">{c["edge"] * 100:+.0f}</td><td class="small">{esc(c["src"])}</td></tr>' for c in cands]
        body += ('<p class="small"><b>這週其他候選</b></p>'
                 + VZ.legend([("ac", "box", "模型機率"), ("mid", "tick", "歷史平均")])
                 + fold_rows(trs, len(trs), head, "句", "mini vz-probs v-weekly"))
    past = sorted(((k, e) for k, e in (v.get("log") or {}).items() if e.get("hit") is not None), reverse=True)[:6]
    if past:
        body += ('<p class="small"><b>最近到期的</b>：' + "；".join(f'{_md(e["day"])} {esc(_nolvl(e["text"]))}（{_p(e["p"])}）{"✓" if e["hit"] else "✗"}' for _k, e in past) + "。</p>")
    body += ('<p class="note">候選句子只來自有歷史驗證的模型（本站總預測、中國信用脈衝裡前後兩半一致的關係、墮落天使風險），機率都是模型算的，不是人或 AI 猜的。'
             '「多幾點」＝模型機率 − 歷史平均；選機率 60% 以上裡多最多的一句。一週記一次，記了就不改。統計描述，不是買賣建議。</p>')
    return card("每週最有把握：本站這週最敢說的一句", "This week's highest-conviction call", body, "wide",
                sub="從所有模型裡挑出比歷史平均最有把握的一句，記下來，到期自動對答案")
