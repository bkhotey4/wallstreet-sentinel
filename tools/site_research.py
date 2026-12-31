"""學術研究 page: the literature review on early-warning methods (tools/static/research_*.md, dated) rendered as cards,
plus a status card saying which of its recommendations the site already follows.  The review is a dated document, not
live data: its header says when it was compiled and its numbers are the papers' (or marked as the site's own)."""
from __future__ import annotations

import html
import re
from pathlib import Path
from typing import List, Tuple

from tools.sitekit import T, card, guard_safe, tpe_today

STATIC = Path(__file__).parent / "static"
FILE = "research_risk_2026-10.md"
COMPILED = "2026-10-23"

# which of the review's recommendations the site already does (kept by hand: update with each change)
STATUS = [
    ("回測頁改版：命中率與精確率附 95% 信賴區間", "部分完成", "危機預警成績單已列出命中率與精確率的 95% 區間（Wilson）；隨機亮燈基準、擴張視窗選門檻、block bootstrap 尚未做。"),
    ("Excess Bond Premium 與 Fed 衰退機率", "已完成", "「美債」頁；每天抓一次，另存每天看到的最新值（聯準會會回溯修正）。"),
    ("累積脆弱度層（R-zone、家庭債務、SLOOS、利差過低反向燈）", "已完成", "「全方位風險」頁；門檻用擴張視窗，標明抓不準時點。"),
    ("明尼亞波利斯 Fed 選擇權隱含大跌機率", "已完成", "「全方位風險」頁；每週資料，標明是風險中性機率。"),
    ("SSI 加 CISS 式相關性聚合版本並列", "尚未", "沒有勝過現行做法的樣本外證據，只並列、不取代。"),
    ("BDC 燈號加入 PIK 與帳面虧損", "已完成", "金絲雀「私募信貸」組；非應計放款沒有標準化財報欄位，改用投資組合帳面增減值占淨值。"),
    ("信用利差：同步不領先、高水位才有預警力", "已完成", "「美債」頁「信用與利率：現在的關係」每週重算。"),
    ("信用背離不是可靠前兆（加註回測）", "已完成", "衝擊雷達的股債背離列出回測機率。"),
    ("VRP、尾端風險放抄底區而非警報區", "已符合", "抄底四訊號與崩跌警報分開呈現。"),
]


def _inline(s: str) -> str:
    s = html.escape(guard_safe(s), quote=False)   # AI-written research notes: banned words reworded
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', s)
    return s


def md_html(md: str) -> str:
    """Just what the review uses: paragraphs, pipe tables, bold, code, links."""
    out, i, lines = [], 0, md.splitlines()
    while i < len(lines):
        ln = lines[i].rstrip()
        if ln.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s\-:|]+\|$", lines[i + 1].strip()):
            head = [c.strip() for c in ln.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            out.append('<div class="scroll"><table class="mini"><thead><tr>' + "".join(f"<th>{_inline(h)}</th>" for h in head)
                       + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows)
                       + "</tbody></table></div>")
            continue
        if ln.strip():
            out.append(f"<p>{_inline(ln.strip())}</p>")
        i += 1
    return "".join(out)


def sections() -> List[Tuple[str, str]]:
    """[(title, markdown body)] — the H1 with its lead paragraph first, then each H2."""
    try:
        md = (STATIC / FILE).read_text(encoding="utf-8")
    except OSError:
        return []
    out, title, buf = [], None, []
    for ln in md.splitlines():
        m = re.match(r"^(#{1,2})\s+(.*)$", ln)
        if m:
            if title is not None:
                out.append((title, "\n".join(buf)))
            title, buf = m.group(2).strip(), []
        else:
            buf.append(ln)
    if title is not None:
        out.append((title, "\n".join(buf)))
    return [(("結論" if t == "Conclusion" else t), b) for t, b in out]


# the review in six points: what the research says, and what it implies (compiled with the review, see COMPILED)
POINTS = [
    ("壓力指標是溫度計，不是預言機",
     ["各國央行的壓力指數（OFR、NFCI、聖路易、堪薩斯）彼此高度重疊，本質上都是「同步」反映現在有多緊。",
      "這類指標預測崩跌的準確度，學界實測大約就是 AUC 0.7；本站崩跌模型的即時樣本外成績列在「風險模型」頁的模型體檢。",
      "機器學習在事件少的美股樣本裡，常常樣本外輸給簡單的邏輯迴歸。"],
     "沒有任何模型能精準預告崩盤。值得看的是「現在的風險是平常的幾倍」，不是「會不會崩」的是非題。"),
    ("真正能提前 1–3 年的，是信用循環",
     ["危機前常見的組合：利差異常低、借款快速擴張、資產價格大漲（Greenwood 等 2022：同時出現後 3 年內危機機率約 40–45%，平常約 7%）。",
      "聯準會的超額債券溢酬 EBP 偏低＝投資人對風險要求太少，研究顯示 1–2 年後經濟較易轉弱。"],
     "最危險的時候往往看起來最平靜。利差很低不是「市場很健康」，反而可能是燃料在累積；但它抓不準時點，可能燃燒好幾年才出事。"),
    ("利差暴衝是「確認」，不是「預告」",
     ["Krishnamurthy & Muir（2025）：利差突然大跳，多半代表危機已經開始，而不是提前警告。",
      "本站自己的回測也一樣：信用利差和股市是同一週一起動，提前 1–8 週幾乎看不出關係。"],
     "等到利差暴衝才反應，通常已經在下跌的路上了。真正有用的是「利差水位」和「壓力從低評等擴散到投資級」的過程。"),
    ("恐慌指標多半預告的是「之後報酬偏高」",
     ["變異數風險溢酬（VIX 減實際波動）、尾端風險指標偏高時，之後幾個月的報酬平均較高（Bollerslev 等 2009；Kelly & Jiang 2014）。",
      "CBOE SKEW 這類「黑天鵝指數」沒有可靠的崩跌預測力；CAPE 只說明長期報酬，不能抓時點。"],
     "恐慌高點歷史上常落在相對低點附近，所以本站把這類指標放在「抄底四訊號」，不放進崩跌警報。這是歷史統計，不是買賣建議。"),
    ("看到「準確率九成」先看誤報與樣本數",
     ["本站「歷史危機」頁的預警成績單同時列出命中次數、95% 信賴區間、升溫後真的出事的比例與隨機對照組，數字每次建置重算。",
      "近年不少論文宣稱崩跌預測 AUC 0.86–0.89，但多半只在單一段期間測試、事件極少，換個期間就可能失效。"],
     "預警指標一定在「漏掉危機」和「狼來了」之間取捨。好的呈現方式是同時講命中、誤報和不確定性，本站正照這個標準調整。"),
    ("官方 2025–2026 年在擔心的地方，已經不在傳統銀行",
     ["聯準會、IMF、BIS 近期報告的重點：避險基金槓桿與美債基差交易（最新規模與在歷史上的位置，見「金融穩定監測」分頁的基差交易卡，每週依 CFTC 資料更新）、私募信貸、AI 權值股集中、政府債務與債市的連動。",
      "這些領域的公開資料大多有延遲或不透明，很難做成即時燈號。"],
     "下一次壓力可能從「看不太到」的地方冒出來，例如美債市場的流動性或私募信貸的贖回，所以本站持續追蹤私募信貸 BDC 與美債市場相關指標。"),
]


# bond research: established, citable findings (compiled with the review, see COMPILED); each with what it means here
BOND_POINTS = [
    ("殖利率曲線倒掛常領先衰退",
     "Estrella & Mishkin（1998）等研究：長短天期利差轉負（倒掛）之後，美國常在 1 年左右進入衰退；紐約聯準會的衰退機率模型就是用 10 年減 3 個月利差。",
     "倒掛到衰退的間隔從幾個月到兩年都有，不是精準的時鐘；本站「美債」頁的曲線與衰退機率就是這個方法。"),
    ("長期利率＝預期的短期利率＋期限溢酬",
     "Adrian、Crump & Moench（2013）把 10 年期殖利率拆成「市場預期的未來短率」和「期限溢酬」（紐約聯準會每天公布）。期限溢酬是投資人為了長期借錢給政府多要的補償。",
     "期限溢酬上升通常和財政赤字、通膨不確定、長債買家變少有關；本站「AI 視角看債券」會在它處於歷史高檔時提醒。"),
    ("外國官方買盤會壓低美債利率",
     "Warnock & Warnock（2009）估計，2000 年代中期外國資金大量買美債，讓 10 年期殖利率低了約 0.8 個百分點。",
     "反過來說，日本、中國等大持有者減碼時，美國長債少了買家，利率比較容易往上；本站用 TIC 與日本財務省週資料追蹤這股資金。"),
    ("超額債券溢酬能預告景氣",
     "Gilchrist & Zakrajšek（2012）把公司債利差裡「違約風險以外」的部分（EBP）分離出來，發現它升高之後，經濟活動常轉弱。",
     "EBP 代表投資人的風險胃口；本站「美國公司債」頁有聯準會公布的 EBP。"),
    ("信用市場太放心之後，常常反轉",
     "López-Salido、Stein & Zakrajšek（2017）：公司債利差很低、低評等公司大量發債的時期，之後約兩年利差常擴大、經濟成長放慢。",
     "利差低不等於安全，可能是燃料在累積；本站把「公司債利差在歷史低檔」標成「利差偏低（不等於安全）」，而不是「健康」。"),
    ("利差暴衝多半是確認，不是預告",
     "Krishnamurthy & Muir 等研究：信用利差突然大跳，多半代表壓力已經發生，跳得越大，之後的衰退通常越深。",
     "等利差暴衝才反應通常已經晚了；比較值得看的是壓力是不是從最弱的 CCC 等級，往 B、BB 再往投資級擴散，本站的公司債頁就是照這個順序排列。"),
]


def sec_research_bonds(eng) -> str:
    pts = "".join(f'<div class="rpt"><h3>{k}. {T(t, t)}</h3><p>{T(b, b)}</p><p class="rimp"><b>{T("隱含意義", "So what")}</b>：{T(i, i)}</p></div>'
                  for k, (t, b, i) in enumerate(BOND_POINTS, 1))
    head = T(f"一句話看懂：債券市場比股市更早反映景氣、通膨與財政的擔心；這 {len(BOND_POINTS)} 個研究結論是本站債券與公司債頁面的判讀依據（整理日期 {COMPILED}）。", "")
    return card("債券研究重點：學界怎麼看債券市場", "Bond research: key findings",
                f'<p class="rimp big2"><b>{head}</b></p><details class="sgx"><summary>{T("點開看研究重點", "Show")}</summary>{pts}</details>'
                f'<p class="note">{T("只列出學界已經有大量實證、被央行廣泛引用的結論；每週新發表的債券研究會出現在下面的「最新學術動態」。不是投資建議。", "")}</p>', "wide")


def _fr_data():
    try:
        from wsb.data import fed_research as FR
        return FR.load()
    except Exception:  # noqa: BLE001
        return {}


def _rank(vals, v):
    return sum(x < v for x in vals) / len(vals) * 100 if vals else None


MPD_MAX_D = 21                                        # weekly data + holiday slack; older than this is not "now"


def mpd_stale(day: str, today=None) -> bool:
    """12-30: the options layer still read a 11-18 number as today's, six weeks after the Minneapolis Fed file stopped."""
    from datetime import date
    return ((today or tpe_today()) - date.fromisoformat(day[:10])).days > MPD_MAX_D


def credit_words(since: str, ebp_p, spreads_low: bool) -> str:
    """12-31: 「第 47 百分位：信用定價非常樂觀」 — the optimistic verdict came from the other gauge (spreads), which was not named."""
    ebp = f"超額債券溢酬在 {since} 年以來第 {ebp_p:.0f} 百分位" if ebp_p is not None else ""
    if ebp_p is not None and ebp_p <= 20:
        return ebp + ("，公司債利差也在歷史低檔" if spreads_low else "") + "：信用定價非常樂觀。"
    if spreads_low:
        return "公司債利差在歷史低檔，代表信用定價偏樂觀" + (f"；{ebp}，沒有同樣的訊號，兩個指標不一致。" if ebp else "。")
    return ebp + "：信用定價正常。"


def now_reading(eng) -> list:
    """Today's data read through the review's lens: rules on live numbers, no fixed text about the market."""
    out = []
    ssi = getattr(getattr(eng, "stress", None), "score", None)
    fr = _fr_data()
    mp = (fr.get("mpd") or {}).get("sp6m") or []
    mpd_p = _rank([r[1] for r in mp[:-1]], mp[-1][1]) if len(mp) > 20 else None
    mpd_old = mp[-1][0] if mpd_p is not None and mpd_stale(mp[-1][0]) else None
    if mpd_old:
        mpd_p = None                                  # an old reading is not today's layer
    eb = fr.get("ebp") or []
    ebp_p = _rank([r[2] for r in eb[:-1]], eb[-1][2]) if len(eb) > 24 else None
    vu = {}
    try:
        from wsb.analytics import vulnerability as VU
        vu = VU.build(eng, eb)
    except Exception:  # noqa: BLE001
        pass
    hot = {x["k"] for x in vu.get("lights") or [] if x["state"] == "hot"}
    tense = ssi is not None and ssi >= 55
    prec = None
    try:                                              # live share of SSI warnings followed by a real ≥10% fall
        from wsb.analytics import crisis_track as CT
        ct = getattr(eng, "_crisis_track", None) or CT.build(eng)
        sm = (ct.get("summary") or {})
        prec = (sm.get(55) or next(iter(sm.values()), {})).get("prec")
    except Exception:  # noqa: BLE001
        pass
    calm_opts = mpd_p is not None and mpd_p <= 30
    fear_opts = mpd_p is not None and mpd_p >= 70
    rich_credit = (ebp_p is not None and ebp_p <= 20) or "spreads" in hot
    if ssi is not None:
        out.append(("即時層（溫度計）", f"壓力指數 SSI {ssi:.0f}，" + ("偏高：市場已經在緊張。" if tense else "在常態範圍。")))
    if mpd_p is not None:
        out.append(("選擇權層（大家花多少錢買保險）", f"選擇權定價標普 6 個月內跌 20% 以上的機率 {mp[-1][1]:.1f}%，在 {mp[0][0][:4]} 年以來第 {mpd_p:.0f} 百分位，"
                    + ("偏低：多數人不認為會大跌。" if calm_opts else "偏高：市場在為大跌付高價。" if fear_opts else "中等。")))
    if mpd_old:
        out.append(("選擇權層（大家花多少錢買保險）", f"明尼亞波利斯聯準銀行的資料停在 {mpd_old}，來源還沒更新，所以不列入今天的判斷。"))
    if ebp_p is not None or "spreads" in hot:
        out.append(("信用層（借錢給企業的人有多放心）", credit_words(eb[0][0][:4] if eb else "", ebp_p, "spreads" in hot)))
    if vu.get("lights"):
        out.append(("累積層（底下的燃料）", f"{vu['n']} 盞燈中 {vu['n_hot']} 盞過熱"
                    + ("，而且信用與資產同時過熱（R-zone）。" if "rzone" in hot else "，但沒有出現信用與資產同時過熱的 R-zone。")))
    if tense and calm_opts and rich_credit:
        m = ("壓力指數在升溫，但選擇權和信用市場都還很放心。這種「溫度計說熱、保險和借貸市場說沒事」的分歧，代表兩種可能："
             "一是壓力只是局部的（例如集中在低評等債或少數產業），之後會自己消退；二是大市場還沒反應，一旦信用跟著轉弱，修正會比較急。"
             + (f"歷史上 SSI 升溫後真正跌 10% 以上的約 {prec:.0f}%，所以不必恐慌；" if prec is not None else "SSI 升溫後的實際準確率暫時算不出來；")
             + "要盯的是分歧開始收斂的訊號："
             "投資級利差跟著擴大、選擇權大跌機率升到第 70 百分位以上、超額債券溢酬由負轉正。")
    elif tense and fear_opts:
        m = "壓力指數和選擇權市場同時緊張：各層訊號一致，屬於全面的風險趨避，歷史上這時波動通常會放大。"
    elif ssi is not None and not tense and (rich_credit or "rzone" in hot):
        m = ("即時壓力不高，但信用定價樂觀、燃料在累積：這正是研究說的「最危險的平靜」。它抓不準時點，可能持續好幾年，"
             "但代表一旦出事，跌幅可能比平常深。")
    elif not tense and (ssi is None or sum(x is not None for x in (mpd_p, ebp_p)) < 1):
        k = sum(x is not None for x in (ssi, mpd_p, ebp_p))       # missing layers are not calm layers
        m = f"資料不足：三層（即時壓力、選擇權、信用）只有 {k} 層有讀數，還不能說各層平靜。"
    elif not tense:
        m = "各層大致平靜：即時壓力、選擇權和信用市場都沒有明顯警訊。"
    else:
        m = "壓力指數偏高，其他層沒有一致方向：先看壓力是否擴散到信用與選擇權市場。"
    out.append(("合起來怎麼看", m))
    return out


def sec_research_now(eng) -> str:
    """Top of the page: today's data read the way the research reads it."""
    now = now_reading(eng)
    if not now:
        return ""
    rows = "".join(f'<tr><td class="nw"><b>{T(a, a)}</b></td><td>{T(b, b)}</td></tr>' for a, b in now[:-1])
    last = now[-1][1]
    note = T("用今天的資料、照學界與央行研究的判讀邏輯自動解讀，每次網站更新都會重算。這是對現況的描述，不是預測，也不是投資建議。",
             "Recomputed each build. Not a forecast or advice.")
    body = (f'<table class="mini"><tbody>{rows}</tbody></table>'
            f'<p class="rimp"><b>{T("合起來怎麼看", "Putting it together")}</b>：{T(last, last)}</p><p class="note">{note}</p>')
    return card("學界的眼光看現在的市場：各層訊號在說什麼", "Today through the research lens", body, "wide")


def sec_research_points(eng) -> str:
    """The six takeaways behind that reading, folded away."""
    pts = ""
    for k, (t, bullets, imp) in enumerate(POINTS, 1):
        lis = "".join(f"<li>{T(b, b)}</li>" for b in bullets)
        pts += (f'<div class="rpt"><h3>{k}. {T(t, t)}</h3><ul class="brief">{lis}</ul>'
                f'<p class="rimp"><b>{T("隱含意義", "So what")}</b>：{T(imp, imp)}</p></div>')
    head = T(f"上面的判讀根據學界與各國央行（聯準會、ECB、BIS、IMF、英格蘭銀行）研究的 6 個共識，整理日期 {COMPILED}。",
             f"Six takeaways behind the reading, compiled {COMPILED}.")
    return card("判讀依據：學界的 6 個共識", "Why: six takeaways from the research",
                f'<p class="note">{head}</p><details class="sgx"><summary>{T("點開看 6 個重點", "Show the six takeaways")}</summary>{pts}</details>', "wide")


def sec_research(eng) -> str:          # kept for callers of the old name
    return sec_research_now(eng) + sec_research_points(eng)


CSS = ".rpt{margin:4px 0 14px}.rpt h3{margin:8px 0 4px;font-size:15px}.rimp{margin:4px 0 0;padding:8px 10px;border-left:3px solid var(--ac);background:var(--wash)}"


def sec_research_status(eng) -> str:
    cls = {"已完成": "up", "已符合": "up", "部分完成": "muted", "尚未": "dn"}
    rows = "".join(f'<tr><td>{T(a, a)}</td><td><b class="{cls[s]}">{T(s, s)}</b></td><td class="small">{T(n, n)}</td></tr>' for a, s, n in STATUS)
    body = (f'<table class="mini"><thead><tr><th>{T("研究建議", "Recommendation")}</th><th>{T("本站狀態", "Status")}</th>'
            f'<th>{T("說明", "Notes")}</th></tr></thead><tbody>{rows}</tbody></table>'
            f'<p class="note">{T("每做完一項就更新這張表。", "Updated as items are done.")}</p>')
    return card("研究建議的落實進度", "Progress on the recommendations", body, "wide")


# ------------------------------------------------------------------ 最新學術動態 (written weekly by a cloud routine)
FEED = Path(__file__).resolve().parents[1] / "research_feed" / "feed.json"   # public site repo root only, never synced over


def load_feed() -> list:
    import json
    try:
        d = json.loads(FEED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for it in (d.get("items") if isinstance(d, dict) else None) or []:
        if not isinstance(it, dict):
            continue
        url = str(it.get("url") or "")
        if not (url.startswith("https://") or url.startswith("http://")) or not it.get("title") or not it.get("summary"):
            continue                                            # a malformed entry is skipped, never breaks the page
        out.append(it)
    out.sort(key=lambda x: str(x.get("added") or x.get("published") or ""), reverse=True)
    return out


def sec_research_feed(eng) -> str:
    items = load_feed()[:10]
    if not items:
        return ""
    esc_ = lambda x: html.escape(guard_safe(str(x or "")))  # noqa: E731
    rows = ""
    for it in items:
        tp = f'<span class="pill">{esc_(it["topic"])}</span> ' if it.get("topic") else ""
        rows += (f'<div class="rpt"><h3>{tp}<a href="{esc_(it["url"])}" target="_blank" rel="noopener">{esc_(it["title"])}</a></h3>'
                 f'<p class="small muted">{esc_(it.get("source"))}・{esc_(it.get("authors"))}・{esc_(it.get("published"))}</p>'
                 f'<p>{esc_(it["summary"])}</p>'
                 + (f'<p class="rimp"><b>隱含意義</b>：{esc_(it.get("implication"))}</p>' if it.get("implication") else "")
                 + (f'<p class="small">與本站的關係：{esc_(it.get("site_relevance"))}</p>' if it.get("site_relevance") else "") + "</div>")
    note = ("每週一由 AI 研究任務搜尋聯準會、BIS、IMF、NBER、ECB、日本央行、台灣央行等新發表的研究（風險預警與債券兩大主題），挑出和本站相關的整理成中文重點。"
            "每篇都附原文連結，請以原文為準；AI 摘要可能有誤，也不是投資建議。")
    return card("最新學術動態（每週自動整理）", "Latest research (weekly)", rows + f'<p class="note">{note}</p>', "wide")
