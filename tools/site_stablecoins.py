"""穩定幣：加密崩跌會不會傳到美國短債（2026-12-06，金融穩定監測）。

起因：比特幣 12 月初跌到兩年低點，穩定幣總量 30 天少了 4.5%；站上只有一行「30 日變化」，沒說這是什麼、傳到哪裡。
傳導有兩條：(1) 大家把穩定幣換回美元 → 發行商賣短債、收回附買回付錢；(2) 發行商的準備金裡有比特幣和黃金，
幣價大跌會吃掉安全墊，安全墊沒了就可能脫鉤（像 2022 年 Terra），引發加密市場連環清算。
資料：DefiLlama（流通量、價格，wsb.data.stablecoins）、泰達 BDO 確信報告與 Circle 10-Q（research_feed/stablecoin_reserves.json，
Claude 讀原文後填）、美國財政部 MSPD 短債餘額（wsb.data.stability 已在抓）。泰達的安全墊只按比特幣與金價重新估，其他不動。"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from tools.sitekit import T, card, esc, tpe_today

FILE = Path(__file__).resolve().parents[1] / "research_feed" / "stablecoin_reserves.json"
EMO = {"alert": "🔴", "watch": "🟡", "ok": "🟢", "na": "⚪"}
STALE_DAYS = 120


def load(path: Optional[Path] = None) -> Dict:
    p = Path(path or FILE)
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _last(eng, sym: str):
    try:
        s = eng.market.series(sym).dropna()
        return (float(s.iloc[-1]), s.index[-1].date().isoformat()) if len(s) else (None, None)
    except Exception:  # noqa: BLE001
        return None, None


def remark(t: Dict, btc: Optional[float], gold: Optional[float]) -> Optional[Dict]:
    """Tether's buffer re-marked for bitcoin and gold only (everything else as on the report date)."""
    if not t or not btc or not gold:
        return None
    db = t["btc"] * (btc / t["btc_px"] - 1)
    dg = t["gold"] * (gold / t["gold_px"] - 1)
    return {"btc_chg": (btc / t["btc_px"] - 1) * 100, "gold_chg": (gold / t["gold_px"] - 1) * 100,
            "d_btc": db, "d_gold": dg, "buffer": t["buffer"] + db + dg}


def states(v: Dict, rm: Optional[Dict], t: Dict) -> Dict[str, str]:
    st = {}
    p = v.get("pct30")
    st["supply"] = "na" if p is None else ("alert" if p <= 1 else "watch" if p <= 5 else "ok")
    u = v.get("USDT") or {}
    st["peg"] = "na" if not u else ("alert" if u["dev"] >= 1 else "watch" if (u["dev"] >= 0.5 or u["pct"] >= 95) else "ok")
    st["buffer"] = "na" if not rm else ("alert" if rm["buffer"] < 0 else "watch" if rm["buffer"] < t["buffer"] / 2 else "ok")
    return st


def lead(v: Dict, st: Dict, rm: Optional[Dict], bills_tn: Optional[float], t_buf: float = 0.0) -> str:
    out = []
    if st["supply"] in ("alert", "watch"):
        out.append(f"加密市場的錢在撤：穩定幣 30 天少了 {abs(v['chg30_bn']) * 10:,.0f} 億美元"
                   f"（{v['chg30']:+.1f}%，{v['since']} 年以來最急的 {max(v['pct30'], 0.1):.0f}%）")
    else:
        out.append(f"穩定幣 30 天 {v['chg30']:+.1f}%，在正常範圍")
    if st["peg"] == "alert":
        out.append("泰達幣已經明顯脫鉤，這是加密市場連環清算的引信")
    elif rm and st["buffer"] == "alert":
        out.append("按現在的比特幣與金價，泰達的安全墊已經估成負的")
    else:
        out.append("但泰達幣和 USDC 仍守在 1 美元附近")
        if rm and st["buffer"] == "watch":
            out.append(f"要盯的是泰達：按現在的比特幣與金價重估，它的安全墊從 {t_buf * 10:,.1f} 億縮到約 {rm['buffer'] * 10:,.0f} 億美元")
    if bills_tn and v["from_peak"] < 0:
        out.append(f"就算 {int(v['peak'][0][:4])} 年 {int(v['peak'][0][5:7])} 月高點以來撤出的 {abs(v['from_peak']) * 10:,.0f} 億美元全部變成賣短債，"
                   f"也只占美國短債餘額 {bills_tn:.1f} 兆的 {abs(v['from_peak']) / (bills_tn * 1e3) * 100:.1f}%，傳到美債的力道小")
    return "；".join(out) + "。"


def alert_items(v: Optional[Dict], st: Dict, rm: Optional[Dict]) -> List[Dict]:
    if not v:
        return []
    out = []
    u = v.get("USDT") or {}
    if st.get("peg") == "alert":
        out.append({"key": f"stablecoin:peg:{u.get('asof')}", "lv": "alert", "tone": "risk", "tab": "stability",
                    "zh": f"泰達幣脫鉤：市價 {u['price']:.4f} 美元（偏離 {u['dev']:.2f}%）",
                    "en": f"USDT off peg ({u['price']:.4f})", "detail": "看金融穩定監測頁「穩定幣」。"})
    if st.get("buffer") == "alert" and rm:
        out.append({"key": f"stablecoin:buffer:{v['asof']}", "lv": "alert", "tone": "risk", "tab": "stability",
                    "zh": f"按現價估，泰達準備金的安全墊變成負的（約 {rm['buffer'] * 10:+,.0f} 億美元）",
                    "en": "Tether buffer re-marked below zero", "detail": "只按比特幣和金價重估；看金融穩定監測頁「穩定幣」。"})
    if st.get("supply") == "alert":
        out.append({"key": f"stablecoin:supply:{v['asof']}", "lv": "watch", "tone": "risk", "tab": "stability",
                    "zh": f"穩定幣 30 天少 {v['chg30']:+.1f}%（{v['since']} 年以來最急的 1%）",
                    "en": "Stablecoin supply falling fast", "detail": "看金融穩定監測頁「穩定幣」。"})
    return out


def _bills_tn() -> Optional[float]:
    try:
        from wsb.data import stability as STB
        b = (STB.load() or {}).get("bills") or []
        return float(b[-1][2]) if b else None
    except Exception:  # noqa: BLE001
        return None


def _view(eng):
    from wsb.data import stablecoins as SC
    v = SC.view()
    r = load()
    t = r.get("tether") or {}
    btc, bd = _last(eng, "BTC-USD") if eng is not None else (None, None)
    gold, _gd = _last(eng, "GC=F") if eng is not None else (None, None)
    rm = remark(t, btc, gold) if t else None
    if rm:
        rm["asof"] = bd
    st = states(v, rm, t) if v else {}
    return v, r, rm, st


def _reserves_chart(t, c):
    from tools import viz as VZ
    bars = []
    for issuer, rec, keys, color in (
            ("泰達", t, [("bills", "美國短債"), ("repo", "附買回"), ("gold", "黃金"), ("loans", "擔保放款"),
                       ("btc", "比特幣"), ("other", "其他投資"), ("equities", "股票")], "ac"),
            ("Circle", c, [("fund", "準備金基金"), ("tsy", "直接持有公債")], "a3")):
        for key, name in keys:
            if rec.get(key) is None or rec[key] < 0:
                continue
            amount = rec[key] * 10
            label = f"{issuer} · {name}"
            bars.append({"label": label, "v": amount, "kind": color, "text": f"{amount:,.1f} 億",
                         "tip": f'{label} · {rec.get("asof", "")}|{amount:,.1f} 億美元'})
    if not bars:
        return ""
    dates = " · ".join(f'{issuer} {esc(r["asof"])}' for issuer, r in (("泰達", t), ("Circle", c)) if r.get("asof"))
    return ('<h3>各項準備金規模（億美元）</h3>'
            + f'<p class="small muted">{dates}。採各自揭露的分類與報告日，同一刻度比較金額。</p>' + VZ.hbars(bars))


def sec_stablecoins(eng=None) -> str:
    v, r, rm, st = _view(eng)
    if not v:
        return ""
    t, c = r.get("tether") or {}, r.get("circle") or {}
    bills = _bills_tn()
    rows = []
    for x in v["coins"][:6]:
        chg = (x["now"] / x["prev"] - 1) * 100 if x["prev"] else None
        px = "" if x["price"] is None else f"{x['price']:.4f}"
        rows.append(f'<tr><td><b>{esc(x["sym"])}</b> <span class="muted small">{esc(x["name"])}</span></td>'
                    f'<td class="r">{x["now"] * 10:,.0f}</td><td class="r">{"" if chg is None else f"{chg:+.1f}%"}</td>'
                    f'<td class="r">{px}</td></tr>')
    u, uc = v.get("USDT") or {}, v.get("USDC") or {}
    lights = (f'<p>{EMO[st["supply"]]} <b>撤出速度</b>：總量 {v["total"] * 10:,.0f} 億美元，30 天 {v["chg30"]:+.1f}%'
              f'（{abs(v["chg30_bn"]) * 10:,.0f} 億），排在 {v["since"]} 年以來第 {v["pct30"]:.0f} 百分位；'
              f'比 {esc(v["peak"][0])} 的高點 {v["peak"][1] * 10:,.0f} 億少了 {abs(v["from_peak"]) * 10:,.0f} 億。'
              f'史上最急是 {esc(v["worst"][0])}（Terra 崩盤後）{v["worst"][1]:+.1f}%。</p>')
    if u:
        lights += (f'<p>{EMO[st["peg"]]} <b>有沒有脫鉤</b>：泰達幣 {u["price"]:.4f} 美元（偏離 {u["dev"]:.2f}%，比歷史上 '
                   f'{u["pct"]:.0f}% 的日子大；最大一次偏離 {u["max"]:.1f}%）'
                   + (f'，USDC {uc["price"]:.4f}（2023 年 3 月矽谷銀行倒閉時最多偏離 {uc["max"]:.1f}%）' if uc else "") + '。</p>')
    if t:
        tb = (f'<p>{EMO[st.get("buffer", "na")]} <b>泰達的安全墊</b>：{esc(t["asof"])} 資產 {t["assets"] * 10:,.0f} 億、要還給持有人的 '
              f'{t["liab"] * 10:,.0f} 億，多出 {t["buffer"] * 10:,.1f} 億。其中比特幣 {t["btc"] * 10:,.0f} 億（每顆以 {t["btc_px"]:,.0f} 美元計）、'
              f'黃金 {t["gold"] * 10:,.0f} 億。')
        if rm:
            tb += (f'按 {esc(rm["asof"] or "")} 的價格重估（比特幣 {rm["btc_chg"]:+.0f}%、黃金 {rm["gold_chg"]:+.0f}%），安全墊約 '
                   f'<b>{rm["buffer"] * 10:,.0f} 億美元</b>（只動這兩項，金價用期貨近似；9/30 之後的利息收入、贖回、買賣，以及股票裡間接持有的黃金與比特幣都沒算）。')
        tb += '</p>'
        lights += tb
    stale = ""
    if t and (tpe_today() - date.fromisoformat(t["asof"])).days > STALE_DAYS:
        stale = f'<p class="small"><b>⚠️ 泰達的準備金數字是 {esc(t["asof"])} 的，可能已經有新一季報告，待重讀。</b></p>'
    res = ""
    if t and c:
        res = (f'<p class="small"><b>準備金放在哪</b>：泰達（{esc(t["asof"])}）美國短期國債 {t["bills"] * 10:,.0f} 億、附買回 {t["repo"] * 10:,.0f} 億、'
               f'黃金 {t["gold"] * 10:,.0f} 億、擔保放款 {t["loans"] * 10:,.0f} 億、比特幣 {t["btc"] * 10:,.0f} 億、其他投資 {t["other"] * 10:,.0f} 億、'
               f'股票 {t["equities"] * 10:,.0f} 億。{esc(t["note"])} '
               f'Circle（{esc(c["asof"])}）：準備金基金 {c["fund"] * 10:,.0f} 億、直接持有公債 {c["tsy"] * 10:,.0f} 億。{esc(c["note"])}'
               + (f'泰達一家的短債就占美國短期國債餘額（{bills:.2f} 兆美元）的 {t["bills"] / (bills * 1e3) * 100:.1f}%。' if bills else "")
               + '</p>')
    chain = ('<p class="small"><b>壓力會怎麼傳</b>：比特幣大跌 → 加密市場的人把穩定幣換回美元（總量下降）→ 發行商賣短債、收回附買回付錢 → '
             '如果贖回快過短債到期、或泰達的比特幣與黃金跌到吃光安全墊，市價會跌破 1 美元 → 拿穩定幣當保證金的加密槓桿被連環清算。'
             '對美國短債市場來說，這個量太小，不會推動利率；真正會受傷的是加密市場本身和持有比特幣的上市公司。'
             '</p>')
    src = (f'<p class="note">流通量與價格：DefiLlama（每 6 小時更新，資料日 {esc(v["asof"])}）。'
           f'準備金：<a href="{esc(t.get("url", ""))}" target="_blank" rel="noopener">泰達 BDO 確信報告</a>（{esc(t.get("asof", ""))}）、'
           f'<a href="{esc(c.get("url", ""))}" target="_blank" rel="noopener">Circle 10-Q</a>（{esc(c.get("asof", ""))}）。'
           '短債餘額：美國財政部 MSPD。燈號：30 天變化排在歷史最低 5% 為黃、1% 為紅；泰達幣偏離 1 美元超過 0.5%（或比 95% 的日子大）為黃、超過 1% 為紅；'
           '重估後安全墊不到原本一半為黃、變成負的為紅。描述現況，不是預測。'
           f'整理時間：{esc(r.get("updated", ""))}。</p>')
    body = (f'<p class="rimp big2"><b>{T("一句話看懂：" + lead(v, st, rm, bills, t.get("buffer", 0.0)), "")}</b></p>' + lights + stale + _reserves_chart(t, c)
            + f'<details class="sgx"><summary>{T("看各幣種、準備金放在哪、壓力怎麼傳", "Details")}</summary>'
            + f'<div class="scroll"><table class="mini"><thead><tr><th>幣種</th><th class="r">流通量（億美元）</th><th class="r">一個月</th>'
              f'<th class="r">市價</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            + res + chain + '</details>' + src)
    return card("穩定幣：加密崩跌會不會傳到美國短債", "Stablecoins: crypto stress → T-bills?", body, "wide")
