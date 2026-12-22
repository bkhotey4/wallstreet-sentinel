"""港股・日股分頁（2026-12-16，使用者選的第 1 項）：南向資金、日股投資部門別、日銀會議與美日利差。資料在 wsb/data/hkjp.py。"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Optional

from tools.sitekit import card, esc, fold_rows, tpe_today

NOTE_HK = ("南向資金＝中國大陸的投資人經「滬港通」「深港通」買賣港股的錢。港交所每天收盤後公布買入與賣掉的成交額（百萬港元），"
           "本站算「淨買入＝買入－賣掉」，滬、深兩邊相加。大陸資金連續大量淨買入時，常是撐住騰訊、美團、阿里巴巴、銀行股與高股息股的力量；"
           "轉成淨賣超時，港股少了一個主要買方。這是官方成交統計，不是預測，也不是買賣建議。來源：港交所滬深港通每日統計。")
NOTE_JP = ("日本交易所集團（JPX）每週四公布上一週各類投資人在東證買賣股票的金額。「海外投資家」約占東證成交七成，是日股方向最常被看的一群；"
           "個人投資者常在下跌時逢低買、上漲時獲利了結；信託銀行多半代表退休金的再平衡；事業法人（上市公司自己）買入多半是庫藏股。"
           "單位：億日圓，淨額＝買－賣。這是官方統計，不是預測，也不是買賣建議。來源：JPX 投資部門別株式売買状況（週報 xlsx）。")
NOTE_BOJ = ("日銀每年開 8 次金融政策決定會合（兩天，第二天中午前後公布），1、4、7、10 月那次同時發布「展望報告」（經濟與物價預測）。"
            "美日利差＝美國 2 年期公債殖利率－日本 2 年期公債殖利率：利差大，借日圓去買美元資產的「套利交易」就有利可圖；"
            "利差快速縮小（日銀升息或聯準會降息）時，套利部位可能被迫平倉，2024 年 8 月就是這樣造成日股單日重挫 12%。"
            "來源：日銀官方會議日程、FRED DGS2、日本財務省公債殖利率。不是預測，也不是買賣建議。")


def _yi_hkd(mn: Optional[float]) -> str:
    """HKD million → 億港元 text."""
    return "—" if mn is None else f"{mn / 100:+,.1f} 億港元"


def hk_lead(v: Dict) -> str:
    side = "淨買入" if v["net"] > 0 else "淨賣超"
    s = (f"一句話看懂：{v['day'][5:].replace('-', '/')} 南向資金{side} {abs(v['net']) / 100:,.1f} 億港元"
         f"（滬港通 {_yi_hkd(v['sse'])}、深港通 {_yi_hkd(v['szse'])}），已連續 {v['streak']} 個交易日{side}；"
         f"近 {v['n5']} 日合計 {_yi_hkd(v['s5'])}，近 {v['n20']} 日合計 {_yi_hkd(v['s20'])}。")
    if v.get("pct") is not None:
        s += f"這一天的淨額在本站存檔（{v['first']} 起，{v['n_hist']} 天）裡排第 {v['pct']} 百分位。"
    return s


def sec_hk_southbound(eng=None) -> str:
    try:
        from wsb.data import hkjp as H
        v = H.hk_view(H.load())
    except Exception:  # noqa: BLE001
        return ""
    if not v:
        return ""
    rows = [f'<tr><td class="nw">{esc(x["code"])}</td><td>{esc(x["name"])}</td><td class="r">{x["net"]:+,.1f}</td><td class="r">{x["turn"]:,.1f}</td></tr>'
            for x in v["top"]]
    head = '<tr><th>代號</th><th>公司</th><th class="r">淨買入（百萬港元）</th><th class="r">成交額（百萬港元）</th></tr>'
    days = [f'<tr><td class="nw">{esc(k)}</td><td class="r">{x / 100:+,.1f}</td></tr>' for k, x in reversed(v["series"])]
    from tools import viz as VZ
    g_top = ""
    if v["top"]:
        g_top = ('<h4>成交最多的股票：大陸資金淨買還是淨賣（億港元）</h4>'
                 + VZ.divbars([(f'<b>{esc(x["name"])}</b> <span class="muted small">{esc(x["code"])}</span>', x["net"] / 100,
                                f'{x["name"]}|淨買入 {x["net"] / 100:+,.1f} 億港元|成交額 {x["turn"] / 100:,.1f} 億港元',
                                f'<b>{x["net"] / 100:+,.1f}</b> 億・成交 {x["turn"] / 100:,.0f} 億') for x in v["top"][:12]],
                              unit=" 億", fmt="+,.1f", cls_="v-rw2"))
    g_days = ""
    if len(v["series"]) >= 5:
        g_days = (f'<h4>每天的南向淨買入（億港元，最近 {len(v["series"])} 個交易日）</h4>'
                  + VZ.cols([(k[5:].replace("-", "/"), x / 100, f'{k}|淨買入 {x / 100:+,.1f} 億港元') for k, x in v["series"]], unit=" 億", fmt="+,.0f"))
    body = (f'<p class="rimp big2"><b>{esc(hk_lead(v))}</b></p>'
            f'<p class="small">當天南向總成交 {v["turn"] / 100:,.0f} 億港元，其中 ETF {(v.get("etf") or 0) / 100:,.0f} 億港元。'
            '下表是滬、深兩邊南向成交最多的股票（同一檔兩邊相加），淨買入為負代表大陸資金在賣這檔。</p>'
            + g_top
            + VZ.fold(f'這 {len(rows)} 檔的完整數字', fold_rows(rows, 10, head, "檔"))
            + g_days
            + '<details><summary>每天的南向淨買入（億港元）</summary>'
            + fold_rows(days, 20, '<tr><th>日期</th><th class="r">淨買入</th></tr>', "天") + '</details>'
            + f'<p class="note">{NOTE_HK}</p>')
    return card("港股南向資金：大陸資金今天買還是賣港股", "Hong Kong southbound flows", body, "wide",
                sub="港交所每日統計：滬港通＋深港通的買入、賣掉與成交最多的股票")


def jp_lead(v: Dict) -> str:
    x = v["last"]
    f = x.get("foreign")
    if f is None:
        return "一句話看懂：最新一週的海外投資家資料讀不到。"
    side = "淨買入" if f > 0 else "淨賣超"
    s = (f"一句話看懂：{x['start'][5:].replace('-', '/')}～{str(x['end'])[5:].replace('-', '/')} 這週，海外投資家在東證 Prime 市場{side} "
         f"{abs(f):,.0f} 億日圓（連續 {v['streak']} 週{side}）；")
    if v.get("f4") is not None and v["n4"] >= 2:
        s += f"近 {v['n4']} 週合計 {v['f4']:+,.0f} 億日圓。"
    who = [(k, x.get(k)) for k in ("individual", "trust", "trust_bank", "biz") if x.get(k) is not None]
    zh = {"individual": "個人", "trust": "投信", "trust_bank": "信託銀行（多半是退休金）", "biz": "事業法人（多半是庫藏股）"}
    if who:
        s += "同一週" + "、".join(f"{zh[k]} {val:+,.0f} 億" for k, val in who) + "。"
    return s


def sec_jp_investors(eng=None) -> str:
    try:
        from wsb.data import hkjp as H
        v = H.jp_view(H.load())
    except Exception:  # noqa: BLE001
        return ""
    if not v:
        return ""
    cols = (("foreign", "海外投資家"), ("individual", "個人"), ("margin", "其中信用交易"), ("trust", "投信"),
            ("trust_bank", "信託銀行"), ("biz", "事業法人"), ("prop", "證券自營"))
    head = "<tr><th>週</th>" + "".join(f'<th class="r">{z}</th>' for _k, z in cols) + "</tr>"
    rows = []
    for x in reversed(v["rows"]):
        cells = "".join(f'<td class="r">{"—" if x.get(k) is None else f"{x[k]:+,.0f}"}</td>' for k, _z in cols)
        link = f'<a href="{esc(x["url"])}" target="_blank" rel="noopener">{esc(x["start"][5:])}～{esc(str(x["end"])[5:])}</a>' if x.get("url") else esc(x["start"])
        rows.append(f'<tr><td class="nw">{link}</td>{cells}</tr>')
    body = (f'<p class="rimp big2"><b>{esc(jp_lead(v))}</b></p>'
            '<p class="small">東證 Prime 市場，每週淨額（億日圓，買－賣）。本站從 '
            f'{esc(v["first"])} 開始存，存檔只增不減（JPX 網頁只列最近 5 週）。</p>'
            + fold_rows(rows, 8, head, "週") + f'<p class="note">{NOTE_JP}</p>')
    return card("日股投資人：外資這週在東京買還是賣", "Japan trading by investor type", body, "wide",
                sub="JPX 每週投資部門別：海外投資家、個人、投信、信託銀行、事業法人")


def spread_view(us2: Optional[List], jp2: Optional[List]) -> Optional[Dict]:
    """us2 / jp2 = [(date, %)] sorted; the latest common day's spread and its change over ~3 months (63 shared days)."""
    if not us2 or not jp2:
        return None
    j = dict(jp2)
    both = [(d, u - j[d]) for d, u in us2 if d in j]
    if len(both) < 2:
        return None
    d, s = both[-1]
    back = both[-64] if len(both) >= 64 else both[0]
    lo = min(x for _d, x in both[-756:])
    hi = max(x for _d, x in both[-756:])
    return {"day": d, "spread": round(s, 2), "chg": round(s - back[1], 2), "back_day": back[0], "lo3y": round(lo, 2), "hi3y": round(hi, 2)}


def _series(eng, which: str) -> List:
    try:
        if which == "us":
            s = eng.fred.get("DGS2")
        else:
            s = eng.global_yields.get("2Y")
        s = s.dropna()
        return [(k.strftime("%Y-%m-%d"), float(v)) for k, v in s.items()]
    except Exception:  # noqa: BLE001
        return []


def boj_lead(nm: Optional[Dict], sp: Optional[Dict], today: date) -> str:
    s = "一句話看懂："
    if nm:
        end = date.fromisoformat(nm["end"])
        n = (end - today).days
        when = "今天" if n == 0 else "明天" if n == 1 else f"{n} 天後"
        s += (f"下一次日銀會議是 {nm['start'][5:].replace('-', '/')}～{nm['end'][5:].replace('-', '/')}，{when}公布決定"
              + ("（同時發布展望報告）" if nm.get("outlook") else "") + "。")
    if sp:
        s += (f"美日 2 年期利差 {sp['spread']:.2f} 個百分點（{sp['day'][5:].replace('-', '/')}），"
              f"比 3 個月前{'縮小' if sp['chg'] < 0 else '擴大'} {abs(sp['chg']):.2f} 個百分點；近 3 年在 {sp['lo3y']:.2f}～{sp['hi3y']:.2f} 之間。"
              + ("利差正在縮小，套利交易的吸引力變低，日圓急升的風險跟著變大。" if sp["chg"] <= -0.3 else ""))
    return s


def sec_boj(eng=None) -> str:
    try:
        from wsb.data import hkjp as H
        d = H.load()
    except Exception:  # noqa: BLE001
        return ""
    today = tpe_today()
    nm = H.next_boj(d, today)
    sp = spread_view(_series(eng, "us"), _series(eng, "jp")) if eng is not None else None
    if not nm and not sp:
        return ""
    meet = [m for m in d.get("boj") or [] if m["end"] >= today.isoformat()][:8]
    rows = [f'<tr><td class="nw">{esc(m["start"])}～{esc(m["end"][5:])}</td><td>{"✔ 展望報告" if m.get("outlook") else ""}</td></tr>' for m in meet]
    body = (f'<p class="rimp big2"><b>{esc(boj_lead(nm, sp, today))}</b></p>'
            + (fold_rows(rows, 8, '<tr><th>會議日期（日本時間）</th><th>同時發布</th></tr>', "次") if rows else "")
            + '<p class="small">日圓與套利交易的完整讀法（美元兌日圓、CFTC 投機部位、日圓急升後美股的歷史）在「金融穩定監測」頁的日圓套利交易卡。</p>'
            + f'<p class="note">{NOTE_BOJ}</p>')
    return card("日銀會議與美日利差：套利交易的引信", "BOJ meetings and the US–Japan rate gap", body, "wide",
                sub="日銀官方會議日程＋美國與日本 2 年期公債殖利率的差距")


def upcoming(d: Dict, today: date, days: int) -> List[Dict]:
    """BOJ decision days in the next `days` days for upcoming.json (date only: the decision time is not fixed)."""
    end = (today + timedelta(days=days)).isoformat()
    return [{"kind": "jp_macro", "key": "boj", "zh": "日本央行利率決策（日銀會議第二天）", "et": "", "tpe": m["end"] + " 23:59",
             "date_only": True, "src": "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm"}
            for m in d.get("boj") or [] if today.isoformat() <= m["end"] <= end]
