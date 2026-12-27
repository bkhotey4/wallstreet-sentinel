"""總經情蒐、判斷與預測補強的網站卡片（2026-12-08，使用者：「1～10 都做」）。

總覽：預判可信度（程式對答案、機率校準、AI／市場／模型三方對照）。
財經日曆：經濟驚奇指數、高頻景氣、預測市場、CPI 公布前估算與「首次公布值」誤差。
風險模型：總經象限轉換機率。美債：褐皮書與會議紀錄用詞。AI 視角看台灣：台灣出口估算。
另寫 forecast_feedback.json（一個月預判 routine 下判斷前先讀）。數字由程式依固定規則算出，不是 AI 判讀。"""
from __future__ import annotations

import json
import logging
from typing import Dict, List, Optional

import pandas as pd

from tools import viz as VZ
from tools.sitekit import T, card, esc, line_chart, tpe_today

log = logging.getLogger(__name__)
LAST: Dict = {}            # one computation per build (several cards read the same results)


def _intel() -> Dict:
    from wsb.data import macro_intel as MID
    return MID.load()


def _nc() -> Dict:
    from wsb.data import nowcast as NCD
    return NCD.load()


def _pct(p: Optional[float]) -> str:
    return "—" if p is None else f"{p * 100:.0f}%"


def _fx(v, fmt: str, na: str = "—") -> str:
    return na if v is None else fmt.format(v)


def _g(v) -> str:
    return _fx(v, "{:g}", "")


def _p(xs: List[str]) -> str:
    return "".join(f'<p class="small">{esc(x)}</p>' for x in xs)


# ───────────────────────── 預判可信度（第 2、3 項） ─────────────────────────
def _calls() -> List[Dict]:
    from tools import site_forecast as SF
    return [c for c in (SF.load().get("calls") or []) if isinstance(c, dict) and c.get("call")]


def feedback(eng) -> Dict:
    if "feedback" in LAST:
        return LAST["feedback"]
    from wsb.analytics import forecast_score as FS
    try:
        fb = FS.feedback(_calls(), eng.market, eng.fred, getattr(eng, "fedwatch_view", None) or {}, tpe_today())
    except Exception:  # noqa: BLE001
        log.exception("forecast feedback failed")
        fb = {}
    LAST["feedback"] = fb
    return fb


def public_feedback(eng) -> Dict:
    fb = feedback(eng)
    if not fb:
        return {}
    cal = dict(fb.get("calibration") or {})
    return {k: fb.get(k) for k in ("asof", "lessons", "auto_scored", "live", "scoreboard", "how")} | {"calibration": cal}


def sec_forecast_trust(eng) -> str:
    fb = feedback(eng)
    if not fb:
        return ""
    cal = fb.get("calibration") or {}
    body = ""
    if cal.get("n"):
        body += (f'<p class="rimp"><b>過去成績：{cal["n"]} 題對 {cal["hits"]} 題（{cal["hit_rate"] * 100:.0f}%），當時平均估 {cal["avg_prob"]:.0f}%。</b>'
                 + (f' Brier 分數 {cal["brier"]:.2f}（0 最好；永遠報 50% 是 0.25）。' if cal.get("brier") is not None else "")
                 + (f' 其中 {cal["auto_n"]} 題由程式自動對答案。' if cal.get("auto_n") else "") + "</p>")
        rows = []
        for b in cal.get("bins") or []:
            # The final bucket is inclusive at 100, unlike the other upper bounds.
            upper = b["hi"] if b["hi"] == 100 else b["hi"] - 1
            kind = "dn" if b["gap"] < -0.1 else "up" if b["gap"] > 0.1 else ""
            rows.append(f'<tr><td>{b["lo"]}～{upper}%</td><td class="r">{b["n"]}</td>'
                        f'<td class="r">{_pct(b["avg_prob"])}</td>'
                        f'<td class="r {kind}" data-col="實際命中">{_pct(b["hit"])}{VZ.probability(b["hit"], b["avg_prob"])}</td>'
                        f'<td class="muted">{"" if b["enough"] else "樣本太少"}</td></tr>')
        if rows:
            body += (VZ.legend([("ac", "box", "實際命中率"), ("mid", "tick", "平均預估機率")])
                     + '<div class="scroll"><table class="mini vz-probs v-cal"><thead><tr><th>估的機率</th><th class="r">題數</th><th class="r">平均估</th>'
                     f'<th class="r">實際命中</th><th></th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
                     '<p class="small muted">機率估得準的話，「平均估」和「實際命中」會很接近；命中明顯較低代表太有自信。</p>')
    else:
        body += '<p class="small">還沒有可判定對錯的題目。</p>'
    les = fb.get("lessons") or []
    if les:
        body += '<p class="small"><b>下一次預判要修正的地方</b>（會自動交給寫預判的 AI）：</p><ul class="small">' + "".join(f"<li>{esc(x)}</li>" for x in les) + "</ul>"
    live = [x for x in fb.get("live") or [] if x.get("mkt") is not None or x.get("model") is not None]
    if live:
        rows = ""
        for x in live:
            gap = x.get("gap")
            flag = ' <span class="pill warn">分歧</span>' if gap is not None and abs(gap) >= 0.2 else ""
            # 12-16: calls written after 12-08 carry only "call" (no "name"); esc(None) broke the whole card in the build
            title, sub = (x.get("name") or x.get("call") or ""), (x.get("call") if x.get("name") else "")
            ai, mkt, model = x.get("ai"), x.get("mkt"), x.get("model")
            rows += (f'<tr><td>{esc(title)}{flag}<div class="small muted">{esc(sub or "")}</div></td>'
                     f'<td class="r" data-col="AI"><b>{_pct(ai)}</b>{VZ.probability(ai)}</td>'
                     f'<td class="r" data-col="市場定價">{_pct(mkt)}{VZ.probability(mkt, kind="a2")}'
                     f'<div class="small muted">{esc(x.get("mkt_src") or "")}</div></td>'
                     f'<td class="r" data-col="歷史模型">{_pct(model)}{VZ.probability(model, kind="a3")}</td>'
                     f'<td class="r" data-col="到期">{esc(str(x.get("by") or "")[5:])}</td></tr>')
        body += ('<h3>三方對照：同一題，三種機率</h3>'
                 '<p class="small muted">每格滿格為 100%，「—」表示該方沒有估計。AI 與其他有資料各方的平均相差至少 20 個百分點時標示分歧。</p>'
                 '<div class="scroll"><table class="mini vz-probs v-three"><thead><tr><th>題目</th><th class="r">AI</th>'
                 f'<th class="r">市場定價</th><th class="r">歷史模型</th><th class="r">到期</th></tr></thead><tbody>{rows}</tbody></table></div>'
                 '<p class="small muted">市場定價：標普與 VIX 題目有到期日相近（3 天內）的選擇權時，用整條報價曲線（含下跌比上漲貴的偏斜）算「到期時落在範圍內」的機率；'
                 '其他用選擇權的隱含波動率（標普看 VIX、原油看 OVX、美債看 MOVE）或聯邦基金期貨換算，假設沒有漂移。歷史模型：過去 10 年同樣天數的實際漲跌，套在今天的價位上，有幾成會落在範圍內。</p>')
    sb = fb.get("scoreboard") or {}
    if (sb.get("ai") or {}).get("n"):
        parts = [f'{zh} {sb[k]["n"]} 題 Brier {sb[k]["brier"]:.2f}' for k, zh in (("ai", "AI"), ("mkt", "市場定價"), ("model", "歷史模型"))
                 if (sb.get(k) or {}).get("n")]
        head = sb.get("head")
        verdict = ""
        if head and head["n"] >= 10:
            verdict = (f'同樣 {head["n"]} 題比下來，' + ("AI 比市場定價準。" if head["ai"] < head["mkt"] - 0.01 else
                                                    "市場定價比 AI 準。" if head["mkt"] < head["ai"] - 0.01 else "AI 和市場定價差不多。"))
        elif head:
            verdict = f'AI 和市場都有意見的題目只有 {head["n"]} 題，還不能說誰比較準（至少要 10 題）。'
        body += f'<p class="small"><b>到期後的成績（Brier 越低越準）</b>：{"；".join(parts)}。{verdict}</p>'
    auto = fb.get("auto_scored") or []
    if auto:
        body += ('<details class="sgx"><summary>程式自動對答案的題目（' + str(len(auto)) + ' 題）</summary>'
                 + "".join(f'<p class="small"><b>{esc(a.get("name") or a.get("call") or "")}</b> <b class="{"up" if a["result"] == "對" else "dn"}">{esc(a["result"])}</b>：{esc(a.get("note") or "")}</p>' for a in auto)
                 + "</details>")
    body += ('<p class="note">只對答案「某資產某天收在某範圍」這類題目；經濟數據題由寫預判的 AI 自己查官方數字。每一題第一次出現時記下三方當時的機率，'
             '到期後各自計分。不構成投資建議。</p>')
    return card("預判可信度：對答案、機率校準與三方對照", "Forecast calibration", body, "wide")


# ───────────────────────── 經濟驚奇指數（第 5 項） ─────────────────────────
def _surprise(eng) -> Optional[Dict]:
    if "surprise" in LAST:
        return LAST["surprise"]
    out = None
    try:
        from wsb.analytics import macro_events as ME
        from wsb.analytics import macro_intel as MI
        ec = getattr(eng, "econ", None)
        if ec is not None and ec.days:
            out = MI.surprise(ME.all_events(ec.days, ec.ff), tpe_today())
    except Exception:  # noqa: BLE001
        log.exception("surprise index failed")
    LAST["surprise"] = out
    return out


def sec_surprise(eng) -> str:
    s = _surprise(eng)
    if not s or not ((s.get("growth") or {}).get("now") is not None or (s.get("infl") or {}).get("now") is not None):
        return ""
    from wsb.analytics import macro_intel as MI
    charts = ""
    for g, zh in (("growth", "景氣驚奇"), ("infl", "物價驚奇")):
        h = (s.get(g) or {}).get("hist") or []
        if len(h) >= 12:
            ser = pd.Series({pd.Timestamp(d): v for d, v in h})
            charts += f'<p class="small"><b>{zh}</b></p>' + line_chart(f"surp_{g}", ser, zh, 2, bands=[(0, 9, "#2a9d8f"), (-9, 0, "#e76f51")])
    top = s.get("top") or []
    rows = "".join(f'<tr><td>{esc(r["date"][5:])}</td><td>{esc(r["zh"])}<div class="small muted">{esc(r.get("label") or "")}</div></td>'
                   f'<td class="r">{_g(r.get("a"))}</td><td class="r">{_g(r.get("c"))}</td>'
                   f'<td class="r {"up" if r["z"] > 0 else "dn"}">{r["z"]:+.1f}</td></tr>' for r in top)
    body = (_p(MI.surprise_read(s)) + charts
            + (('<div class="scroll"><table class="mini"><thead><tr><th>日期</th><th>數據</th><th class="r">公布</th><th class="r">預期</th>'
                f'<th class="r">意外（標準差）</th></tr></thead><tbody>{rows}</tbody></table></div>') if rows else "")
            + f'<p class="note">每個數據的「公布值減市場預期」，除以它自己過去意外幅度的標準差（{esc(s["since"][:7])} 起 {s["n"]} 筆），'
              '方向統一成「越高＝景氣越好或物價越熱」（初領失業金反過來），再用 30 天半衰期加權平均最近 90 天。'
              '景氣：非農、零售、ISM、職缺、初領、GDP、密大信心、耐久財、工業生產；物價：CPI、PCE、PPI。概念同花旗經濟驚奇指數，算法是本站自己的。</p>')
    return card("經濟驚奇指數：數據比預期好還是差", "Economic surprise index", body, "wide")


# ───────────────────────── 高頻景氣（第 6 項） ─────────────────────────
def sec_highfreq(eng) -> str:
    from wsb.analytics import macro_intel as MI
    try:
        h = MI.highfreq(_intel(), _nc())
    except Exception:  # noqa: BLE001
        log.exception("highfreq failed")
        return ""
    if not h:
        return ""
    chart = ""
    w = h.get("wei")
    if w and len(w.get("hist") or []) >= 20:
        chart = line_chart("hf_wei", pd.Series({pd.Timestamp(d): v for d, v in w["hist"]}), "WEI", 2)
    body = (_p(MI.highfreq_read(h)) + chart
            + '<p class="note">WEI：紐約聯準會用 10 個每週數據（零售、失業金、鋼鐵產量、用電、鐵路運量、燃料銷售等）合成，'
              '數值約等於「和去年同期比的 GDP 成長率」，比每季 GDP 早兩三個月看到轉折（FRED WEI）。機場安檢人數：美國 TSA 官網每日表格。'
              '初領失業金：FRED ICSA。</p>')
    return card("高頻景氣：每週就看得到的經濟溫度", "High-frequency economy", body, "wide")


# ───────────────────────── 預測市場（第 4 項） ─────────────────────────
def sec_predmkt(eng) -> str:
    from wsb.analytics import macro_intel as MI
    pm = MI.predmkt(_intel(), tpe_today())
    if not pm["kalshi"] and not pm["poly"]:
        return ""
    body = ""
    for g in pm["kalshi"]:
        bars = VZ.hbars([{"label": esc(str(r.get("sub") or r.get("title") or r.get("ticker"))), "v": r["p"] * 100, "kind": "ac", "text": f'{r["p"] * 100:.0f}%',
                          "tip": f'{r.get("sub") or r.get("title") or r.get("ticker")}|機率 {r["p"] * 100:.0f}%'} for r in g["rows"]], mx=100)
        body += (f'<h3>{esc(g["label"])}<span class="muted small">（Kalshi，{esc(g.get("close") or "")} 結算）</span></h3>'
                 f'<p class="small muted">{esc(g.get("title") or "")}</p>' + bars)
    if pm["poly"]:
        rows = "".join(f'<tr><td>{esc(m["q"])}</td><td class="r"><b>{m["p"] * 100:.0f}%</b></td><td class="r small">{esc(m.get("end") or "")}</td>'
                       f'<td class="r small">{m["vol"] / 1e6:,.1f}M</td></tr>' for m in pm["poly"])
        bars = VZ.hbars([{"label": esc(m["q"]), "v": m["p"] * 100, "kind": "a2", "text": f'{m["p"] * 100:.0f}%',
                          "tip": f'{m["q"]}|「是」的機率 {m["p"] * 100:.0f}%|成交額 {m["vol"] / 1e6:,.1f}M 美元'} for m in pm["poly"][:12]], mx=100, cls_="v-wide")
        body += ('<h3>Polymarket</h3>' + bars
                 + VZ.fold(f'全部 {len(pm["poly"])} 題的結算日與成交額',
                           '<div class="scroll"><table class="mini"><thead><tr><th>問題</th><th class="r">「是」的機率</th><th class="r">結算</th>'
                           f'<th class="r">成交額（美元）</th></tr></thead><tbody>{rows}</tbody></table></div>'))
    fw = getattr(eng, "fedwatch_view", None) or {}
    if fw.get("available") and pm["kalshi"]:
        body += '<p class="small">同一場聯準會會議，聯邦基金期貨的機率在「財經日曆 → FOMC」卡，兩者差很多時代表其中一邊定價可能落後。</p>'
    body += ('<p class="note">機率＝合約價格（買價與賣價的中間，沒有報價時用最後成交價）。預測市場是一群人用真錢下注的結果，'
             '成交量小的題目容易被少數人影響，只能當第二意見。Kalshi 受美國 CFTC 監管；Polymarket 美國以外為主。</p>')
    return card("預測市場：群眾怎麼押聯準會、通膨與衰退", "Prediction markets", body, "wide")


# ───────────────────────── CPI 估算與首次公布值誤差（第 8、9 項） ─────────────────────────
def sec_nowcast_plus(eng) -> str:
    from wsb.analytics import macro_intel as MI
    nc, intel = _nc(), _intel()
    try:
        c = MI.cpi(nc, intel)
    except Exception:  # noqa: BLE001
        log.exception("cpi nowcast failed")
        c = None
    try:
        fp = MI.first_print(nc, intel)
    except Exception:  # noqa: BLE001
        log.exception("first print failed")
        fp = []
    if not c and not fp:
        return ""
    body = ""
    if c:
        for k in ("core", "head"):
            x = c.get(k)
            if not x:
                continue
            note = ""
            if k == "head" and x.get("gas_weeks") is not None and x["gas_weeks"] < 4:
                note = f"（當月汽油價只有 {x['gas_weeks']} 週資料，月底前會再變）"
            body += (f'<p class="small"><b>{esc(x["zh"])} {esc(x["month"][5:].lstrip("0"))} 月</b>：估月增 <b>{x["mm"]:.2f}%</b>'
                     + (f"、年增約 {x['yy']:.1f}%" if x.get("yy") is not None else "")
                     + f'，平常誤差約 ±{x["rmse"]:.2f} 個百分點{esc(note)}。</p>')
        body += ('<p class="small muted">核心 CPI＝近 3 個月平均月增＋上個月住房分項；整體 CPI 再加當月汽油零售價變動（FRED GASREGW）。'
                 '2012 年起、排除疫情月份估係數，誤差是最近 36 個月走步樣本外測試。克里夫蘭聯準會也有自己的即時估算，可以對照。</p>')
    if fp:
        rows = "".join(f'<tr><td>{esc(r["zh"])}</td><td class="r">{_fx(r["rev"], "±{:g}")}</td>'
                       f'<td class="r"><b>{_fx(r["first"], "±{:g}")}</b></td>'
                       f'<td class="r">{_fx(r.get("ratio"), "{:.1f} 倍", "")}</td><td class="r">{r["n"]}</td></tr>' for r in fp)
        body += ('<h3>誠實的誤差：對照「第一次公布的數字」</h3>'
                 '<div class="scroll"><table class="mini"><thead><tr><th>估算</th><th class="r">對照修正後數字</th><th class="r">對照首次公布</th>'
                 f'<th class="r">相差</th><th class="r">月數</th></tr></thead><tbody>{rows}</tbody></table></div>'
                 '<p class="small muted">公布當天市場看到的是第一次公布的數字，之後還會修正好幾次。用 ALFRED（聖路易聯準會的歷史版本資料庫）'
                 '取出每個月第一次公布的值重新量誤差，才是當天真正會遇到的誤差。估算用的其他數據仍是修正後版本，所以實際誤差可能再大一點。</p>')
    return card("CPI 公布前估算，與估算的真實誤差", "CPI nowcast & first-print errors", body, "wide")


# ───────────────────────── 象限轉換機率（第 10 項） ─────────────────────────
def _trans(eng) -> Optional[Dict]:
    if "trans" in LAST:
        return LAST["trans"]
    out = None
    try:
        from wsb.analytics import macro_intel as MI
        out = MI.transitions(MI.quad_history(eng.market, eng.fred), eng.market)
    except Exception:  # noqa: BLE001
        log.exception("quadrant transitions failed")
    LAST["trans"] = out
    return out


SHORT = {"金髮女孩 Goldilocks": "金髮女孩", "再通膨 Reflation": "再通膨", "停滯性通膨 Stagflation": "停滯性通膨", "通縮衰退 Deflationary Bust": "通縮衰退"}


def sec_quad_trans(eng) -> str:
    t = _trans(eng)
    if not t:
        return ""
    cur = t["current"]
    r1, r3 = t["m1"][cur], t["m3"][cur]
    def cells(r):
        return "".join(f'<td class="r">{_fx(r["p"][b], "{:.0%}")}</td>' for b in t["names"])
    head = "".join(f'<th class="r">{esc(SHORT[b])}</th>' for b in t["names"])
    tbl = ('<div class="scroll"><table class="mini"><thead><tr><th>從「' + esc(SHORT[cur]) + '」出發</th>' + head + '<th class="r">樣本</th></tr></thead><tbody>'
           f'<tr><td>1 個月後</td>{cells(r1)}<td class="r">{r1["n"]}</td></tr><tr><td>3 個月後</td>{cells(r3)}<td class="r">{r3["n"]}</td></tr></tbody></table></div>')
    stay1 = r1["p"].get(cur)
    lead = (f'現在是<b>{esc(SHORT[cur])}</b>（成長 z {t["g"]:+.2f}、通膨 z {t["i"]:+.2f}），已經連續 {t["run"]} 個月。'
            + (f'過去在這個象限時，下個月仍留在原地的比例 {stay1 * 100:.0f}%' if stay1 is not None else "")
            + (f'，一段停留的中位數約 {t["stay_med"]:.0f} 個月（{t["stays"]} 段）' if t.get("stay_med") else "") + "。")
    nxt = sorted(((b, p) for b, p in r3["p"].items() if b != cur and p), key=lambda kv: -kv[1])
    if nxt:
        lead += f'如果要換，三個月後最常換到「{esc(SHORT[nxt[0][0]])}」（{nxt[0][1] * 100:.0f}%）。'
    frows = "".join(f'<tr><td>{esc(SHORT[a])}</td><td class="r">{v["n"]}</td><td class="r">{_fx(v.get("med"), "{:+.1f}%")}</td>'
                    f'<td class="r">{_fx(v.get("up"), "{}%")}</td></tr>' for a, v in (t.get("fwd") or {}).items())
    body = (f'<p class="rimp">{lead}</p>' + tbl
            + (('<h3>每個象限之後 3 個月的標普 500</h3><div class="scroll"><table class="mini"><thead><tr><th>象限</th><th class="r">次數</th>'
                f'<th class="r">中位數報酬</th><th class="r">上漲比例</th></tr></thead><tbody>{frows}</tbody></table></div>') if frows else "")
            + f'<p class="note">用和「總經象限」卡一樣的規則（銅金比、非必需/必需消費、小型/大型股、殖利率變化 → 成長；通膨預期、油價、商品 → 通膨），'
              f'每 21 個交易日回推一次，{esc(str(t.get("since") or "")[:7])} 起共 {t["n"]} 個月。月份彼此重疊、樣本不大，是歷史頻率不是預測；不構成投資建議。</p>')
    return card("總經象限：接下來最可能換到哪裡", "Regime transition odds", body, "wide")


# ───────────────────────── 褐皮書與會議紀錄（第 7 項） ─────────────────────────
def sec_fed_text(eng) -> str:
    from wsb.analytics import macro_intel as MI
    ft = MI.fed_text(_intel())
    if not ft:
        return ""
    body = _p(MI.fed_text_read(ft))
    for part, zh, fmt in (("beige", "褐皮書（每期，每萬字出現次數）", lambda k: f"{k[:4]}/{k[4:]}"),
                          ("minutes", "FOMC 會議紀錄（會議日，每萬字出現次數）", lambda k: f"{k[:4]}/{k[4:6]}/{k[6:]}")):
        x = ft.get(part)
        if not x:
            continue
        ws = list(x["labels"])
        head = "".join(f'<th class="r">{esc(x["labels"][w])}</th>' for w in ws)
        rows = "".join(f'<tr><td>{esc(fmt(r["id"]))}</td>' + "".join(f'<td class="r">{_fx(r.get(w), "{:.1f}")}</td>' for w in ws) + "</tr>"
                       for r in reversed(x["rows"]))
        body += f'<h3>{esc(zh)}</h3><div class="scroll"><table class="mini"><thead><tr><th>期別</th>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
    body += ('<p class="note">程式直接讀聯準會官網全文，數固定的英文字詞（例如 slowed、softened、declined 算「放緩」，further firming、upside risks to inflation 算「偏緊」），'
             '再除以總字數。只看用詞多寡的變化，不讀語氣細節；整句意思要看原文。褐皮書一年 8 期，會議紀錄在每次會議後三週公布。</p>')
    return card("褐皮書與會議紀錄：聯準會用詞的變化", "Beige Book & minutes wording", body, "wide")


# ───────────────────────── 台灣出口估算（第 8 項） ─────────────────────────
def sec_tw_exports(eng) -> str:
    from wsb.analytics import macro_intel as MI
    try:
        from wsb.data import twmacro as TWD
        from wsb.data import korea_exports as KEX
        try:
            kr = KEX.view().get("rows")
        except Exception:  # noqa: BLE001
            kr = None
        x = MI.tw_exports(TWD.load(), eng.market.series("^SOX"), kr)
    except Exception:  # noqa: BLE001
        log.exception("TW export nowcast failed")
        return ""
    if not x:
        return ""
    kline = ""
    if x.get("korea"):
        k = x["korea"]
        kline = (f'<p class="small">對照：韓國關稅廳 {esc(k["key"])} 出口快報年增 {k["yoy"]:+.1f}%'
                 + (f'（晶片 {k["chip_yoy"]:+.1f}%）' if k.get("chip_yoy") is not None else "") + "，比台灣早兩三週公布，方向通常一致。</p>")
    inp = x["inputs"]
    body = (f'<p class="rimp">估 {esc(x["month"][:4])} 年 {int(x["month"][5:])} 月台灣海關出口年增約 <b>{x["yy"]:+.1f}%</b>，平常誤差約 ±{x["rmse"]:.1f} 個百分點。'
            f'上個月（{esc(x["last_month"][5:].lstrip("0"))} 月）實際 {x["last"]:+.1f}%。</p>' + kline
            + f'<p class="small muted">用上月出口年增（{inp.get("lag", 0):+.1f}%）'
            + (f'、上月外銷訂單動向指數（{inp["orders"]:.1f}）' if "orders" in inp else "")
            + f'、當月費城半導體指數年增（{inp.get("sox", 0):+.1f}%）推算；2012 年起估係數，誤差是最近 36 個月走步樣本外測試。</p>'
            + '<p class="note">海關出口由財政部每月 7～9 日公布。描述用的估算，不是預測保證。</p>')
    return card("台灣出口公布前估算", "Taiwan exports nowcast", body, "wide")


def write_json(out, eng) -> None:
    try:
        (out / "forecast_feedback.json").write_text(json.dumps(public_feedback(eng), ensure_ascii=False,
                                                              default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("forecast_feedback.json failed")
