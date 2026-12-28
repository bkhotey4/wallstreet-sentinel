"""台股頁：台股泡沫觀察卡。資料與燈號規則見 wsb/data/tw_bubble.py。
每項指標和自己的歷史比（z 分數），不用寫死的門檻；另外把「台股 2027 下半年泡沫破裂」這個假設拆成可以每月檢查的條件。"""
from __future__ import annotations

from typing import Dict, List, Optional

import pandas as pd

from tools.sitekit import T, card, esc, fold_rows, num, spark


def _v(eng) -> Dict:
    c = getattr(eng, "_twbubble_view", None)
    if c is None:
        try:
            from wsb.data import tw_bubble as B
            c = B.view(eng)
        except Exception:  # noqa: BLE001
            c = {}
        try:
            eng._twbubble_view = c
        except Exception:  # noqa: BLE001
            pass
    return c


def _ser(rows) -> pd.Series:
    return pd.Series([r[1] for r in rows], index=pd.to_datetime([r[0] for r in rows]))


def _fmt(x: Dict) -> str:
    return f'{x["now"]:,.{x["dg"]}f}{"%" if x["unit"] == "%" else " " + x["unit"]}'


def fall_text(pk: Dict) -> str:
    """Plain line about the move since the 3-year high (20 % down is the usual 'bear market' line)."""
    if not pk:
        return ""
    if pk["dd"] <= -20:
        tag = "跌幅已超過 20%，達到一般說的「空頭市場」"
    elif pk["dd"] <= -10:
        tag = "跌幅超過 10%，屬於「修正」"
    elif pk["dd"] < -3:
        tag = "小幅回落"
    else:
        return f"加權指數 {pk['now']:,.0f} 點，在近 3 年高點附近（高點 {pk['high']:,.0f}，{pk['date']}）。"
    return f"加權指數從 {pk['date']} 的近 3 年高點 {pk['high']:,.0f} 點，回落到 {pk['now']:,.0f} 點（{pk['dd']:.1f}%，{pk['days']} 天），{tag}。"


def lead(v: Dict) -> str:
    n = v.get("scored") or 0
    if not n:
        return "一句話看懂：台股熱度指標的歷史還在累積，暫時不亮燈。"
    hot, red = v.get("hot") or [], v.get("red") or []
    if red:
        tail = f"其中 {'、'.join(red)} 已經比自己的歷史平均高出 2 個標準差以上，是歷史上少見的熱度。"
    elif hot:
        tail = f"偏熱的是 {'、'.join(hot)}，還沒有一項到「少見」的程度。"
    else:
        tail = "目前沒有一項明顯偏熱。"
    return f"一句話看懂：{fall_text(v.get('peak') or {})}{n} 項熱度指標裡，{len(hot)} 項偏熱（🟡 或 🔴）。{tail}"


def _row(x: Dict) -> str:
    z = "—" if x["z"] is None else f'{x["z"]:+.1f}'
    pct = "歷史不足" if x["pct"] is None else f'第 {x["pct"]} 百分位'
    return (f'<tr><td>{x["light"]} <b>{esc(x["name"])}</b><div class="small muted">{esc(x["why"])}</div></td>'
            f'<td class="r"><b>{esc(_fmt(x))}</b><div class="small muted">{esc(x["date"])}</div></td>'
            f'<td class="r">{z}</td><td class="r">{pct}<div class="small muted">{esc(x["since"][:7])} 起 {x["n"]} 筆</div></td>'
            f'<td class="r">{x["max"]:,.{x["dg"]}f}<div class="small muted">{esc(x["max_date"])}</div></td>'
            f'<td><a href="{esc(x["src"])}" target="_blank" rel="noopener">{"櫃買中心" if "tpex" in x["src"] else "證交所"}</a></td></tr>')


def otc_section(ov: Dict) -> tuple:
    """(visible line, details) for the TPEx (上櫃) heat set (wsb/data/tw_bubble_otc, 12-04): small caps often overheat first."""
    inds = (ov or {}).get("inds") or []
    if not inds:
        return "", ""
    sc = [x for x in inds if x["z"] is not None]
    hot = [x for x in sc if x["z"] >= 1]
    top = max(sc, key=lambda x: x["z"]) if sc else None
    pk = ov.get("peak") or {}
    fall = (f"櫃買指數 {pk['now']:,.2f}，比近 3 年高點（{pk['date'][5:].replace('-', '/')}）{pk['dd']:+.1f}%；" if pk.get("dd") is not None and pk["dd"] <= -5 else "")
    if not sc:
        line = f'<p class="small"><b>上櫃（中小型股）</b>：{esc(fall)}歷史還在累積，暫時不亮燈。</p>'
    else:
        what = (f"最熱的是{top['name']} {_fmt(top)}（第 {top['pct']} 百分位）" if top and top["z"] >= 1 and top.get("pct") is not None else "目前沒有一項明顯偏熱")
        dt_hot = any(x["key"] == "otc_dt" for x in hot)
        if dt_hot and pk.get("dd") is not None and pk["dd"] <= -20:
            so = (f"指數已經跌了 {abs(pk['dd']):.0f}%，當沖比重卻在自己歷史的高段：還在買賣的多是當天進出的短線錢，"
                  "不是願意抱著的長期買盤，所以反彈和下跌都容易又急又快。")
        elif any(x["key"] in ("otc_dt", "otc_mg") for x in hot):
            so = "中小型股的短線或借錢交易偏熱：這類資金遇到下跌時最先被迫賣出。"
        else:
            so = ""
        line = (f'<p class="small"><b>上櫃（中小型股）</b>：{esc(fall)}{len(sc)} 項裡 {len(hot)} 項偏熱，{esc(what)}。{esc(so)}</p>')
    head = ('<tr><th>上櫃指標</th><th class="r">現在</th><th class="r">z</th><th class="r">在自己歷史的位置</th>'
            '<th class="r">期間最高</th><th>來源</th></tr>')
    det = ('<h4>上櫃（櫃買中心）同一組指標</h4>' + fold_rows([_row(x) for x in inds], 10, head, "項")
           + '<p class="small muted">櫃買中心每日資料：成交金額與櫃買指數、當日沖銷統計（買進成交金額占市場比重，和證交所同一個定義）、'
             '上櫃融資金餘額、上櫃普通股本益比中位數。規則和上市相同。</p>')
    return line, det


def _wan(n: float) -> str:
    return f"{n / 1e4:.1f} 萬"


def accounts_section(av: Dict) -> tuple:
    """(visible line, details) for retail account openings (wsb/data/tw_accounts, TWSE monthly table, 待辦 #209)."""
    last = (av or {}).get("last")
    if not last:
        return "", ""
    ym = last["ym"]
    t = f"散戶新開戶：{int(ym[5:])} 月淨增 {_wan(last['new'])}人"
    so = ""
    if av.get("pct") is not None:
        mx = av["max"]
        t += f"，{av['since']} 以來每月平均 {_wan(av['avg'])}、這個月在第 {av['pct']} 百分位；最高是 {mx['ym']} 的 {_wan(mx['new'])}"
        if av["pct"] >= 80:
            so = "新手大量進場代表追價的錢多，回檔時這群人也最容易一起退場。"
        elif mx["ym"] != ym and last["new"] <= mx["new"] * 0.5:
            so = f"開戶潮已經退了一大半（只剩高峰的 {last['new'] / mx['new'] * 100:.0f}%）：新進場的散戶資金在放慢，追價的燃料變少。"
    t += "。"
    if av.get("y12"):
        t += f"近 12 個月共 {_wan(av['y12'])}人。"
    if av.get("young_1y") is not None:
        t += f"30 歲以下占全部開戶 {last['young_share']:.1f}%（一年前 {av['young_1y']:.1f}%）。"
    if ym[5:] == "01":
        t += "1 月每年都有 50 歲以上集中開戶的季節性，和其他月份比要打折看。"
    line = f'<p class="small"><b>{esc(t.split("：")[0])}</b>：{esc(t.split("：", 1)[1])}{esc(so)}</p>'
    rows = [f'<tr><td>{esc(x["ym"])}</td><td class="r">{x["new"]:,}</td><td class="r">{x["total"]:,}</td>'
            f'<td class="r">{x["young_share"]:.1f}%</td></tr>' for x in reversed(av["series"])]
    from wsb.data.tw_accounts import PAGE
    det = ('<h4>散戶開戶人數（每月）</h4>'
           + fold_rows(rows, 12, '<tr><th>月份</th><th class="r">淨新增</th><th class="r">累計開戶人數</th><th class="r">30 歲以下占比</th></tr>', "個月")
           + f'<p class="small muted">來源：<a href="{PAGE}" target="_blank" rel="noopener">證交所投資人開戶數年齡分布統計表</a>（每月初公布上個月底）。'
             '淨新增＝本月累計減上月累計，銷戶會抵掉一部分；各年齡層相減不等於新開戶的年齡（人會長大跨到下一層），所以只看占比。</p>')
    return line, det


def _yi(n: float) -> str:
    return f"{n / 1e4:.2f} 兆元" if abs(n) >= 1e4 else f"{n:,.0f} 億元"


def cash_section(v: Dict) -> tuple:
    """(visible line, details) for the money parked at brokers (wsb/data/tw_broker_cash, central bank monthly table, 12-28)."""
    if not v:
        return "", ""
    mo, up = int(v["ym"][5:]), v["avg_chg"] >= 0
    t = f"平均 {_yi(v['avg'])}，比前一個月{'多' if up else '少'} {_yi(abs(v['avg_chg']))}（{v['pct']:+.1f}%）"
    if v["biggest"]:
        t += f"，是 {v['since'][:4]} 年有紀錄以來金額最大的單月減少" + (f"；換成百分比是第 {v['rank_pct']} 大" if v["rank_pct"] > 1 else "")
    t += "。"
    if v["from_peak"] < -5:
        t += f"離 {v['peak']} 的高點少了 {abs(v['from_peak']):.0f}%。"
    so = ("股市的「子彈」變少：可能是錢轉走了，也可能是已經換成股票；不管哪一種，下跌時能馬上接手的錢都比較薄。" if v["pct"] <= -5 else
          "場邊等著買股票的錢變多，回檔時有人接手的機會較高；但熱錢多也常出現在漲很久之後。" if v["pct"] >= 5 else "")
    line = f'<p class="small"><b>券商帳戶裡等著買股票的錢（證券劃撥存款）</b>：{mo} 月{esc(t)}{esc(so)}</p>'
    a = v.get("ahead") or {}
    rep = ""
    if a and v["pct"] <= -10:
        rep = "過去單月少 10% 以上的月份，之後台股（月平均指數）：" + "；".join(
            f"{h} 個月後中位數 {x['med']:+.1f}%、上漲 {x['up']:.0f}%（{x['n']} 次；所有月份是 {x['all_med']:+.1f}%、{x['all_up']:.0f}%）" for h, x in a.items()) + "。次數很少，只能當參考，不是預測。"
    rows = [f'<tr><td>{esc(x["ym"])}</td><td class="r">{x["avg"]:,.0f}</td><td class="r">{x["avg_chg"]:+,.0f}</td><td class="r">{x["end"]:,.0f}</td>'
            f'<td class="r">{x["margin"]:,.0f}</td></tr>' for x in reversed(v["series"])]
    from wsb.data.tw_broker_cash import PAGE
    det = ('<h4>證券劃撥存款（每月，億元）</h4>'
           + (f'<p class="small">{esc(rep)}</p>' if rep else "")
           + f'<p class="small">借錢買股（融資）月底餘額是劃撥存款的 {v["ratio"]:.1f}%，比歷史上 {v["ratio_rank"]}% 的月份高。</p>'
           + fold_rows(rows, 12, '<tr><th>月份</th><th class="r">月平均</th><th class="r">比上月</th><th class="r">月底</th><th class="r">融資餘額</th></tr>', "個月")
           + f'<p class="small muted">來源：<a href="{PAGE}" target="_blank" rel="noopener">中央銀行證券劃撥存款月表</a>（每月 20 幾日公布上個月）。'
             '官方註解：這筆錢包含證券自營商自有資金和交割專戶，不全是散戶的錢；減少也可能是買了股票、還沒賣，不一定是離開股市。</p>')
    return line, det


def _score_rows(score: Dict) -> List[str]:
    return [f'<tr><td>{esc(m)}</td><td class="r">{s.get("hot", 0)} / {s.get("of", 0)}</td><td class="r">{s.get("red", 0)}</td>'
            f'<td class="small muted">{esc(s.get("date", ""))}</td></tr>' for m, s in sorted(score.items(), reverse=True)]


def breadth_line(bv: Dict, dd: Optional[float]) -> str:
    """⑤ checked with numbers (11-29): whole-market and AI-chain monthly revenue breadth, TSMC's growth, vs the index's fall."""
    al, ai, ts = bv.get("all") or [], bv.get("ai") or [], [x for x in bv.get("tsmc") or [] if x[1] is not None]
    if len(al) < 4:
        return ""
    a, a12 = al[-1], (al[-13] if len(al) >= 13 else None)
    slow_ai = len(ai) >= 4 and ai[-1].get("med3") is not None and ai[-4].get("med3") is not None and ai[-1]["med3"] < ai[-4]["med3"] - 5
    t3 = sum(y for _, y in ts[-3:]) / 3 if len(ts) >= 6 else None
    p3 = sum(y for _, y in ts[-6:-3]) / 3 if len(ts) >= 6 else None
    slow_ts = t3 is not None and p3 is not None and t3 < p3 - 5
    slow = slow_ai or slow_ts
    fell = dd is not None and dd <= -10
    parts = []
    if ts:
        parts.append(f"台積電 {ts[-1][0][5:].lstrip('0')} 月營收年增 {ts[-1][1]:+.1f}%"
                     + (f"（近 3 個月平均 {t3:+.1f}%，前 3 個月 {p3:+.1f}%）" if t3 is not None else ""))
    if ai:
        parts.append(f"AI 供應鏈 {ai[-1]['n']} 家有 {ai[-1]['pos']:.0f}% 正成長、中位數 {ai[-1]['med']:+.1f}%"
                     + (f"（近 3 個月平均 {ai[-1]['med3']:+.1f}%）" if ai[-1].get("med3") is not None else ""))
    parts.append(f"全體上市櫃 {a['n']:,} 家有 {a['pos']:.0f}% 正成長、中位數 {a['med']:+.1f}%"
                 + (f"（一年前 {a12['pos']:.0f}%、{a12['med']:+.1f}%）" if a12 else ""))
    verdict = ("營收放慢，股價也在跌：基本面和價格一起轉弱，比⑤描述的更進一步。" if slow and fell
               else "⑤成立：營收放慢，股價還在高檔附近（基本面和價格分岔）。" if slow
               else f"股價從高點跌了 {abs(dd):.0f}%，營收卻沒有放慢：是價格先修正、基本面還沒轉弱，和⑤要找的「營收放慢、股價還在漲」相反，⑤目前不成立。" if fell
               else "營收和股價都還強：⑤目前不成立。")
    return (f'<p class="small"><b>⑤的數字（公開資訊觀測站月營收，{esc(a["ym"])}）</b>：' + "；".join(esc(x) for x in parts) + f"。<b>{esc(verdict)}</b>"
            "「放慢」＝近 3 個月平均年增比前 3 個月低 5 個百分點以上；1、2 月受農曆年影響，看 3 個月平均。</p>")


def _breadth() -> Dict:
    import json
    from pathlib import Path
    from wsb.data import tw_desk as D
    seed = {}
    try:
        seed = json.loads((Path(__file__).resolve().parents[1] / "research_feed" / "tw_rev_seed.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    try:
        return D.breadth_view(seed=seed)
    except Exception:  # noqa: BLE001
        return {}


def hypothesis(v: Dict) -> str:
    n, hot, red = v.get("scored") or 0, v.get("hot_n") or 0, v.get("red_n") or 0
    now = (f"現在 {n} 項裡 {hot} 項偏熱、{red} 項到 🔴。" if n else "指標歷史還在累積。") + fall_text(v.get("peak") or {})
    pk = v.get("peak") or {}
    early = ""
    if pk.get("dd") is not None and pk["dd"] <= -20:
        early = ('<p class="small"><b>要先面對的事實</b>：指數已經從高點跌了 20% 以上。'
                 '「2027 下半年破裂」和「破裂其實已經開始」是兩個不同的假設；後者的判準是：'
                 '反彈站不回 200 日均線、融資餘額持續下降、外資持續賣超。如果這三樣接下來幾個月都成立，'
                 '比較像泡沫已經在消風，而不是還在等明年。</p>')
    return (
        '<h3>檢驗一個假設：「台股 2027 年下半年泡沫破裂」</h3>'
        '<p class="small"><b>這是假設，不是本站的預測。</b>歷史上泡沫破裂的時間幾乎沒有人能事先定到半年內；'
        '比較可靠的做法是列出「如果這個假設是對的，之前應該會先看到什麼」，每個月對一次。</p>'
        f'<p class="small"><b>事實（本卡數據）</b>：{now}</p>{early}'
        '<p class="small"><b>如果假設越來越像真的，通常會依序看到</b>：'
        '①熱度指標（當沖、成交熱度、離均線距離、估值）多數 🟡→🔴，而且連續好幾個月不退；'
        '②融資餘額創新高後開始快速下降（借錢的人被迫賣）；③外資連續賣超、新台幣急升或急貶；'
        '④央行升息或加強選擇性信用管制、金管會出手限制放空或調整信用交易；⑤台積電與 AI 供應鏈的月營收年增率開始放慢，股價卻還在漲（基本面和價格分岔）。</p>'
        + breadth_line(_breadth(), pk.get("dd")) +
        '<p class="small"><b>反過來，下面這些會讓假設變弱</b>：熱度指標回到 🟢 而指數沒有大跌（慢慢消化）；'
        'AI 供應鏈營收持續高成長、估值靠獲利追上；融資餘額隨成交量正常增減，沒有暴衝。</p>'
        '<p class="small"><b>更早破裂的可能</b>也要一起看：信用或流動性的裂縫常常先出現（例如外資單日大賣、融資追繳、限空措施），'
        '觸發點不一定等到 2027 年下半年。本卡每月記錄亮燈數，2027-06 起回頭檢查這條假設。</p>')


def replay_text(r: Optional[Dict]) -> str:
    """What the light count meant before (replay with only the data each month end could see)."""
    if not r or not r["many"]["n"] or not r["jump"]["n"]:
        return ""
    a, m, j = r["all"], r["many"], r["jump"]
    deeper = m["dd3"] is not None and a["dd3"] is not None and m["dd3"] < a["dd3"]
    return ('<h4>亮燈多的時候，之後真的比較會跌嗎？</h4>'
            f'<p class="small"><b>一句話看懂：燈多代表熱{"、跌起來比較深" if deeper else "，但跌幅沒有比較深"}，不能拿來抓什麼時候跌。</b>'
            f'回放 {esc(r["from"])}～{esc(r["to"])} 每個月底（只用當時看得到的資料重算燈號）：'
            f'亮燈 ≥ {r["many_at"]} 項的 {m["n"]} 個月，之後約 3 個月加權指數平均 {m["r3"]:+.1f}%、期間最大跌幅平均 {m["dd3"]:.1f}%；'
            f'全部 {a["n"]} 個月是 {a["r3"]:+.1f}%、{a["dd3"]:.1f}%。'
            + ("燈多時跌起來比較深。" if deeper else "燈多時跌幅沒有比較深。")
            + f'亮燈數一個月多 2 項以上的 {j["n"]} 次，之後 3 個月平均 {j["r3"]:+.1f}%'
            + ("——燈變多常發生在漲勢裡，所以本站不把「燈變多」當成要跌的提醒。" if (j["r3"] or 0) > 0 else "。")
            + '樣本只有幾年、幾次多頭與修正，不能當成規律。</p>')


def concentration(cv: Dict) -> tuple:
    """(visible line, details html) for 台積電占上市總市值 and 外資持股市值比 (wsb/data/tw_mktcap, 12-04)."""
    if not cv or cv.get("tsmc_pct") is None:
        return "", ""
    t, f = cv["tsmc_pct"], cv["foreign_pct"]
    tp, fp = cv.get("tsmc_p"), cv.get("foreign_p")
    pos = lambda p: f"，{cv['since']} 年以來每月底的第 {p:.0f} 百分位" if p is not None else ""
    y1 = cv.get("tsmc_1y")
    so = ("一家公司就占大盤四成以上：台股漲跌越來越由台積電決定，指數創高不代表多數股票在漲" if t >= 40
          else "台積電占大盤三成以上：指數的漲跌有很大一塊是台積電一家的表現" if t >= 30 else "台積電權重還不到三成")
    line = (f'<p class="small"><b>集中度</b>：台積電占上市總市值 <b>{t:.1f}%</b>{pos(tp)}'
            + (f"（一年前 {y1:.1f}%）" if y1 is not None else "") + f"——{esc(so)}。"
            f'外資持有上市股票市值的 <b>{f:.1f}%</b>{pos(fp)}'
            + (f"（一年前 {cv['foreign_1y']:.1f}%）" if cv.get("foreign_1y") is not None else "")
            + (f"——比例越高，外資資金進出對指數的影響越大。" if f >= 45 else "。")
            + f'<span class="muted">（{esc(cv["date"])}）</span></p>')
    rows = [f'<tr><td>{esc(k)}</td><td class="r">{a:.1f}%</td><td class="r">{b:.1f}%</td></tr>'
            for (k, a), (_, b) in reversed(list(zip(cv.get("tsmc") or [], cv.get("foreign") or [])))]
    det = ('<h4>集中度與外資持股（每月底）</h4>'
           f'<div class="g3"><div><div class="small muted">台積電占上市總市值（%）</div>{spark(_ser(cv["tsmc"]), 160, 36)}</div>'
           f'<div><div class="small muted">外資持股市值比（%）</div>{spark(_ser(cv["foreign"]), 160, 36)}</div></div>'
           + (f'<p class="small">期間最低 {cv["tsmc_min"][1]:.1f}%（{esc(cv["tsmc_min"][0])}）、最高 {cv["tsmc_max"][1]:.1f}%（{esc(cv["tsmc_max"][0])}）。</p>'
              if cv.get("tsmc_min") else "")
           + fold_rows(rows, 12, '<tr><th>日期</th><th class="r">台積電占總市值</th><th class="r">外資持股市值比</th></tr>', "個月")
           + '<p class="small muted">本站自算：證交所「外資及陸資投資持股統計」每檔的發行股數與外資持股數 × 「每日收盤行情」收盤價，'
             f'只算上市普通股（{cv.get("n", 0):,} 檔，不含 ETF、特別股）；和證交所月報的官方數字可能差一點，趨勢可比。'
             f'<a href="https://www.twse.com.tw/zh/trading/foreign/mi-qfiis.html" target="_blank" rel="noopener">證交所</a></p>')
    return line, det


def heat_bars(inds: List[Dict]) -> str:
    """12-23 chart: every indicator on one scale — how many standard deviations it sits from its own average.  The shaded
    middle is ±1 (nothing unusual); the bar turns amber at +1 and red at +2, the same rule as the lights."""
    from tools import viz as VZ
    items = []
    for x in inds:
        z = x.get("z")
        kind = "na" if z is None else "dn" if z >= 2 else "warn" if z >= 1 else "ac"
        val = esc(_fmt(x))
        text = f'<b>{val}</b><span class="muted small">・{"z " + format(z, "+.1f") if z is not None else "歷史累積中"}</span>'
        pct = "" if x.get("pct") is None else f'|在自己歷史的第 {x["pct"]} 百分位'
        tip = f'{x["name"]}|現在 {_fmt(x)}|{"離平均 " + format(z, "+.1f") + " 個標準差" if z is not None else "歷史還不夠長，先不亮燈"}{pct}|{x["date"]}'
        items.append({"label": f'{x["light"]} <b>{esc(x["name"])}</b>', "sub": esc(x["date"]), "z": z, "text": text, "kind": kind, "tip": tip})
    return ('<h4>每項指標離自己的歷史平均多遠（單位：標準差；往右＝比平常熱）</h4>' + VZ.zbars(items, clip=3.0, unit="個標準差")
            + VZ.legend([("ac", "box", "平常範圍"), ("warn", "box", "偏熱（+1 以上）"), ("dn", "box", "少見的熱（+2 以上）"), ("mid", "band", "灰底＝±1 個標準差內")]))


def sec_tw_bubble(eng) -> str:
    from wsb.data import tw_bubble as B
    v = _v(eng) or {}
    inds = v.get("inds") or []
    if not inds:
        return ""
    body = f'<p class="rimp big2"><b>{T(lead(v), "")}</b></p>'
    body += ('<p>台股這幾年漲很多，大家擔心是不是泡沫。這張卡不猜時間，只把常見的泡沫徵兆一項一項量出來：'
             '每項都拿來和<b>自己過去幾年</b>比，高出平均 1 個標準差亮 🟡、2 個標準差亮 🔴。</p>')
    body += heat_bars(inds)
    try:                                           # 12-04: 台積電權重與外資持股市值比（證交所兩張日表自算）
        from wsb.data import tw_mktcap as TMC
        cline, cdet = concentration(TMC.view())
    except Exception:  # noqa: BLE001
        cline, cdet = "", ""
    body += cline
    try:                                           # 12-04: 上櫃（櫃買）同一組熱度
        from wsb.data import tw_bubble_otc as BO
        oline, odet = otc_section(BO.view())
    except Exception:  # noqa: BLE001
        oline, odet = "", ""
    body += oline
    try:                                           # 12-04: 散戶新開戶（證交所月表，待辦 #209）
        from wsb.data import tw_accounts as TAC
        aline, adet = accounts_section(TAC.view())
    except Exception:  # noqa: BLE001
        aline, adet = "", ""
    body += aline
    try:                                           # 12-28: 證券劃撥存款（央行月表）
        from wsb.data import tw_broker_cash as TBC
        kline, kdet = cash_section(TBC.view())
    except Exception:  # noqa: BLE001
        kline, kdet = "", ""
    body += kline
    head = ('<tr><th>指標</th><th class="r">現在</th><th class="r">z（離平均幾個標準差）</th><th class="r">在自己歷史的位置</th>'
            '<th class="r">期間最高</th><th>來源</th></tr>')
    det = fold_rows([_row(x) for x in inds], 10, head, "項")
    vn = v.get("val_now") or {}
    if vn.get("pe30") is not None:
        det += (f'<p class="small">本益比超過 30 倍的上市股票占 {vn["pe30"]:.1f}%（有本益比的 {vn.get("n", 0)} 檔裡）；'
                f'殖利率中位數 {num(vn.get("dy_med"), 2)}%、台積電淨值比 {num(vn.get("tsmc_pb"), 2)} 倍。</p>')
    sp = "".join(f'<div><div class="small muted">{esc(x["name"])}（{esc(x["unit"])}）</div>{spark(_ser(x["hist"]), 160, 36)}</div>'
                 for x in inds if len(x.get("hist") or []) > 5)
    if sp:
        det += f'<div class="g3">{sp}</div>'
    try:
        det += replay_text(B.replay(B.load()))
    except Exception:  # noqa: BLE001
        pass
    det += cdet + odet + adet + kdet
    det += hypothesis(v)
    sc = _score_rows(v.get("score") or {})
    if sc:
        det += ('<h4>每月亮燈紀錄</h4>' + fold_rows(sc, 12, '<tr><th>月份</th><th class="r">偏熱 / 有燈號</th><th class="r">🔴</th><th>記錄日</th></tr>', "個月"))
    if v.get("pending"):
        det += f'<p class="small muted">歷史還在補的指標（先顯示數字、不亮燈）：{esc("、".join(v["pending"]))}。每次更新最多向證交所補抓 {B.BUDGET} 筆，避免連太快被擋。</p>'
    body += f'<details class="sgx"><summary>{T("看全部指標、走勢與假設檢驗", "Details")}</summary>{det}</details>'
    body += ('<p class="note">燈號規則：和自己過去的平均差幾個標準差（z），z ≥ 2 → 🔴、z ≥ 1 → 🟡，歷史少於 24 筆不亮燈。'
             '指數與成交看近 3 年每日；當沖與融資每週一筆、近 3 年；估值每月一筆、近 5 年。'
             '本益比與淨值比用全體上市普通股的中位數，不受台積電權重影響；融資與成交金額會隨市場長大，要一起看。'
             '新開戶數是證交所月表（每月初公布上個月），只當背景，不進燈號。'
             '資料：臺灣證券交易所（每日成交、當日沖銷、信用交易、本益比殖利率淨值比、外資持股統計、投資人開戶數）、證券櫃檯買賣中心（上櫃同一組）。描述現況，不是預測，也不是投資建議。</p>')
    h = card(f"{'🔴' if v.get('red_n') else '🟡' if v.get('hot_n') else '🟢'} 台股泡沫觀察：熱度、槓桿、估值和自己的歷史比",
             "Taiwan bubble watch", body, "wide", sub="當沖比重、融資餘額、成交熱度、離均線距離、本益比與淨值比")
    return h.replace('<section class="card', '<section id="twbubble" class="card', 1)
