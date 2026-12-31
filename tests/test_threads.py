"""主線追蹤（11-21 盲點檢討）。Run: python -m tests.test_threads"""
import time

from wsb.analytics import threads as T


def test_match_and_view():
    assert T.match("Joint Investigation Report: China is Trying to Get U.S. Companies Addicted to Chinese AI Models") == ["uscn_tech"]
    assert T.match("Could Iran reverse its stated policy of a civil-only nuclear program?") == ["energy_geo"]   # geopolitics, not AI power
    assert T.match("Trump says U.S. launched a ‘precision strike’ against Cuba") == ["energy_geo"]                 # 12-28
    assert T.match("Mark Cuban Compared a Stock With No Dividend to a Baseball Card") == []
    assert T.match("Here's Why CoreWeave Faces Heavy Short Selling") == ["ai_capex"]
    assert T.match("金管會宣布全面禁止平盤以下放空") == ["tw_leverage"] and T.match("Amazon signs nuclear power deal for data centers") == ["ai_capex", "ai_power"]
    assert T.match("BIS annual report on bank capital") == [] and T.match("日銀總裁暗示12月升息") == ["japan_yen"]
    now = 1_795_300_000.0
    old = [{"t": f"Huawei chip story {i}", "u": f"https://x/{i}", "s": "A", "ts": now - 86400 * (3 + i)} for i in range(3)]   # ~1.5 per 48 h? no: 3 in 12 days
    new = [{"t": "TSMC tightens China AI chip curbs", "u": "https://x/a", "s": "B", "ts": now - 3600},
           {"t": "Cursor weighs phasing out Chinese AI models", "u": "https://x/b", "s": "C", "ts": now - 7200},
           {"t": "Joint Investigation Report: Chinese AI Models", "u": "https://x/c", "s": "眾議院", "ts": now - 9000, "off": True}]
    arch = T.archive(new + old + [{"t": "dup", "u": "https://x/a", "ts": now}], now, old=[], save=False)
    assert len(arch) == 6
    v = T.view(arch, now)
    u = next(t for t in v["threads"] if t["id"] == "uscn_tech")
    assert u["n48"] == 3 and u["state"] == "升溫" and u["official"] == ["https://x/c"] and u["base"] == 0.5
    assert next(t for t in v["threads"] if t["id"] == "japan_yen")["state"] == "安靜"
    young = T.view(new, now)                                   # 2.5 hours of archive: no baseline → not 升溫, the official one still shows
    assert next(t for t in young["threads"] if t["id"] == "uscn_tech")["state"] == "官方新文件"
    fed = T.view([{"t": "Federal Reserve announces College Fed Challenge winners", "u": "https://f", "s": "聯準會", "o": "fed", "ts": now - 60, "off": True}], now)
    assert next(t for t in fed["threads"] if t["id"] == "fed_path")["state"] == "有消息"     # routine central-bank post ≠ 官方新文件
    gone = T.archive([], now + 40 * 86400, old=arch, save=False)
    assert gone == []


def test_crypto_and_encryption():
    # 12-04: bitcoin hit a 2-year low on the US AI-encryption warning and no thread caught it
    assert T.match("Bitcoin plunges to 2-year low as AI encryption warnings spark ‘panic’") == ["cyber", "crypto"]
    assert "crypto" in T.match("比特幣跌破兩年低點 加密貨幣市場恐慌")
    assert "crypto" not in T.match("Microsoft outlines new cloud strategy") and "crypto" not in T.match("Gold mining stocks rally")
    assert T.match("NSA warns post-quantum cryptography timelines must move up") == ["cyber"]


def test_push_rules():
    import tools.sec_push as P
    d = {"days": 2, "threads": [{"id": "uscn_tech", "zh": "美中科技脫鉤", "state": "升溫", "n48": 3, "base": 0.5, "why": "w", "items": []},
                                {"id": "fed_path", "zh": "聯準會", "state": "官方新文件", "n48": 1, "base": 1, "why": "w",
                                 "items": [{"t": "FOMC statement", "u": "https://fed", "s": "聯準會", "ts": 1.79e9, "off": True}]}]}
    todo = P.threads_todo(d, {}, 1.8e9)
    assert [t["id"] for t in todo] == ["fed_path"]                     # 升溫 waits for 5 days of history; official doesn't
    d["days"] = 6
    assert [t["id"] for t in P.threads_todo(d, {"thread:fed_path": 1.8e9 - 3600}, 1.8e9)] == ["uscn_tech"]
    e = P.thread_embed(todo[0], ["・相關行情現在：x"])
    assert "官方新文件" in e["title"] and "📄 [FOMC statement](https://fed)" in e["description"] and "相關行情" in e["description"]


def test_card():
    from tools import site_threads as S
    now = time.time()
    S.VIEW.clear()
    S.VIEW.update(T.view([{"t": "TSMC tightens China AI chip curbs", "u": "https://x/a", "s": "B", "ts": now - 60}], now))

    class E:
        class market:
            @staticmethod
            def q(sym):
                return {"chg_pct": -10.7} if sym == "^SOX" else None
    h = S.sec_threads(E())
    assert "主線追蹤" in h and "美中科技脫鉤" in h and "費城半導體 -10.7%" in h and "資料從開始累積" in h
    import json
    import tempfile
    from pathlib import Path
    from unittest.mock import patch
    f = Path(tempfile.mkdtemp()) / "threads_read.json"
    f.write_text(json.dumps({"threads": {"uscn_tech": {"hypothesis": "從晶片擴大到模型", "for": ["三層收緊"], "against": ["只是研究"],
                                                       "confirm": ["法案"], "sources": [{"name": "報告", "url": "https://house.gov/r"}]}}}), encoding="utf-8")
    with patch.object(S, "READ", f):
        h = S.sec_threads(E())
    assert "📝 讀過原文的判斷" in h and "從晶片擴大到模型" in h and "只是研究" in h and 'href="https://house.gov/r"' in h and "<details class=\"sgx\" open>" in h


def test_china_econ_catches_market_headlines():
    """11-27: the China thread had 0 items in a week; curly-apostrophe and market headlines now match."""
    assert "china_econ" in T.match("Gold Deluge Keeps China’s $1 Trillion Trade Surplus in Check")
    assert "china_econ" in T.match("China’s $1.7 Trillion AI Rout Turns Hot Trade Into Losing Bet")
    assert "uscn_tech" in T.match("The Alice Huang Associate Accused of Funneling Nvidia Chips to China")
    assert "uscn_tech" in T.match("雙黃間諜與晶片走私醜聞延燒")
    assert "uscn_tech" not in T.match("Police arrest migrant smuggling ring")
    # 11-28: the State Council's midday market-support statement
    assert "china_econ" in T.match("Beijing's State Council pledges national team support for equities")
    assert "china_econ" in T.match("國務院：發揮中央匯金類平準基金作用")


def test_nvda_probe():
    """12-05: the Huang probe / NT 10-Q story had no thread of its own."""
    for h in ("Nvidia delays SEC quarterly report as it probes Huang's affairs",
              "Nvidia Delays Quarterly Report Due to Material Weaknesses in Internal Controls",
              "輝達財報出事了！10-Q報告無法準時交 並認了財務內控有重大缺失",
              "Nvidia’s Huang Vague on Megaspeed and Affairs, Transcript Shows"):
        assert "nvda_probe" in T.match(h), h
    assert "nvda_probe" not in T.match("Nvidia unveils new Rubin GPU at keynote")


def test_false_heat_and_hearing():
    """12-11: two threads were 升溫 on unrelated headlines, and the hearing / retained-ownership news missed its own thread."""
    for h in ("Stock Market Today, Dec. 9: Micron Jumps as CHIPS Act Buyback Restriction Expires",
              "Micron shares jump 10% as CHIPS Act ban on share buybacks expires"):
        assert "s232_chips" not in T.match(h), h
    assert "s232_chips" in T.match("美國晶片法案還有續集？國會議員預告CHIPS 2.0")
    for h in ("王品兩岸店數拚500家！明年加碼三大品類", "王品：明年第二季兩岸破500店"):
        assert "cross_strait" not in T.match(h), h
    assert "cross_strait" in T.match("國台辦：兩岸關係面臨嚴峻挑戰") and "cross_strait" in T.match("李逸洋：深化合作維護台海和平")
    for h in ("Huang says Nvidia will overhaul chip sales model amid smuggling concerns",
              "US lawmakers blast Nvidia CEO after classified hearing",
              "Nvidia To Tighten Grip On AI Hardware, Retaining Ownership To Curb China Chip Smuggling",
              "輝達為應對黃仁勳醜聞 將改變海外供應方式", "黃仁勳再赴國會閉門聽證會 美議員批晶片供應鏈保護漏洞百出"):
        assert "nvda_probe" in T.match(h), h


def test_company_capex_budget_is_not_politics():
    got = T.match("南亞科（2408）：本公司董事會決議通過116年度資本支出預算案")
    assert "us_politics" not in got and {"ai_capex", "memory"} <= set(got), got
    assert "us_politics" in T.match("川普送出2027年度預算案，國防支出大增")


def test_mops_same_filing_one_row():
    """12-09: one 南亞科 filing came back under 5 links (the `i=` list position shifts); keep one row."""
    def u(i, t="160701", subj="%A4%BD%A7%69"):
        return (f"https://mopsov.twse.com.tw/mops/web/t05st02?step=1&off=1&firstin=1&TYPEK=sii&i={i}"
                f"&h{i}0=%AB%6E&h{i}1=2408&h{i}2=20261209&h{i}3={t}&h{i}4={subj}&h{i}5=1&pgname=t05st02")
    now = 1796819338.0
    rows = [{"t": "南亞科（2408）：公告本公司廠房興建工程", "u": u(i), "s": "公開資訊觀測站", "ts": now - 60, "off": True}
            for i in (6, 25, 36, 51, 77)]
    assert len(T.archive(rows, now=now, old=[], save=False)) == 1
    # a different filing the same day (another time) stays separate; old archives with duplicates are merged too
    other = dict(rows[0], u=u(80, t="173000"))
    assert len(T.archive([other], now=now, old=rows, save=False)) == 2
    assert T._key("https://example.com/a?i=3") == "https://example.com/a?i=3"


def test_ai_credit():
    # 12-12: the headlines of the 12-11 AI-financing selloff, which no thread followed
    for h in ("Elon Musk Warns AI Debt Crisis Is ‘Already Here’ as Neoclouds Struggle to Fund Data Center Buildout",
              "不妙？馬斯克示警AI債務危機「已經來了」 這類業者融資幾乎無望",
              "費半早盤漲逾1％ 分析師：晶片管制與融資缺口夾擊 AI股仍承壓",
              "MetLife, Prudential Slide as Private Credit Fears Spread to Life Insurers"):
        assert "ai_credit" in T.match(h), h
    for h in ("Prudential plc names new CEO", "Bitcoin Below $47,000 as Fed Rate Hike Sends Risk Assets Tumbling",
              "Nvidia unveils new Rubin GPU at keynote"):
        assert "ai_credit" not in T.match(h), h


def test_cutting_edge():
    """12-30: "cutting-edge AI" is not edge computing; China's AI law belongs to the US–China tech thread."""
    from wsb.analytics import threads as T
    assert "physical_ai" not in T.match("Google says cutting-edge AI code stolen in Christmas hack")
    assert "physical_ai" in T.match("Advantech bets on edge AI for factories")
    assert "uscn_tech" in T.match("中國人工智慧法草案首次送審") and "uscn_tech" in T.match("What China’s AI law draft says")


def test_physical_ai():
    # 12-20: archive headlines of the 12-08 / 12-15 / 12-18 industrial-PC and robot moves; chatbots and vacuums must stay out
    for h in ("邊緣運算商機爆發 工業電腦族群成台股新寵", "瑞昱整合型乙太網路交換器 搶攻實體 AI 商機",
              "Micron Says One Humanoid Could Need Over 100GB of DRAM. Robot Fleets Would Compete With AI Servers for Its Wafers",
              "研華揮軍德國 SPS 2026大展 聚焦邊緣 AI 與軟體定義自動化三大策略"):
        assert "physical_ai" in T.match(h), h
    for h in ("銀行推出 AI 聊天機器人客服", "掃地機器人雙 11 銷量創高", "Robinhood Wants AI Chatbots to Pick Up the Slack From Crypto",
              "Battle of the bots: SpaceX's Grok Bot wins early AI agent ranking over Meta's Muse"):
        assert "physical_ai" not in T.match(h), h


def test_cross_strait_no_false_blockade():
    # 12-15: US chip-rule headlines with 「封鎖」 and a Canadian drill marked 兩岸與台海 升溫
    for h in ("華倫再提AI鐵腕管制！不只禁賣中國晶片 連設備也要封鎖",
              "圍剿黃仁勳只是第1步？微軟、Anthropic掀AI監管戰 開源模型恐遭「實名封鎖」",
              "加拿大防長淡化美國限制軍演威脅 強調防務合作如常"):
        assert "cross_strait" not in T.match(h), h
    for h in ("解放軍宣布對台軍演 海上封鎖演練", "美專家：人口結構影響中國作戰意願 若發生台海戰爭恐損失重大",
              "China's PLA launches drills around Taiwan", "共軍聯合利劍演習第二天"):
        assert "cross_strait" in T.match(h), h
    # sibling: bare 「融資」 inside 「金融資安」 and AI-company financing marked 台股槓桿
    for h in ("因應近期金融資安事件，金管會督促業者加速檢視防護並加快應變步調",
              "不妙？馬斯克示警AI債務危機「已經來了」 這類業者融資幾乎無望"):
        assert "tw_leverage" not in T.match(h), h
    for h in ("搶救台股！ 融資擔保維持率 擬降至120%", "融資餘額連三增 散戶槓桿升溫"):
        assert "tw_leverage" in T.match(h), h


# 12-15: short Chinese keywords match inside other words (「融資」 in 「金融資安」, 「封鎖」 in chip-rule stories).
# Each 1–2 character keyword was checked against the headline archive; a new one must be checked the same way
# (tools: list archive headlines containing it, confirm the thread fits) before it is added here.
SHORT_ZH_REVIEWED = {
    "華為", "中芯", "中共", "美中", "雲端", "輝達", "鮑爾", "日銀", "日圓", "日元", "斷頭", "追繳", "限空", "放空", "融券", "借券",
    "當沖", "權證", "人行", "降準", "刺激", "陸股", "港股", "恆生", "恒生", "台海", "共軍", "海警", "立委", "罷免", "公投", "稀土",
    "鎵", "鍺", "銻", "電網", "核能", "核電", "電價", "油價", "原油", "伊朗", "關稅", "經貿", "駭客", "遭駭", "資安", "網攻", "盜轉",
    "國會", "白宮", "撥款", "古巴", "幣安", "挖礦", "礦商", "星鏈",
}


def test_personal_data_leak():
    """12-31: Taiwan's MyData leak (45.9 萬戶) matched nothing; bare 個資 would match 「18 個資料中心」."""
    assert "cyber" in T.match("MyData逾45萬戶戶籍資料疑外洩 數發部致歉、明起開放查詢")
    assert "cyber" in T.match("洲網路商城遭網攻 1.8萬筆顧客個資可能外洩")
    assert "cyber" not in T.match("德州電網取消 18 個資料中心專案的接電資格")


def test_white_house_wording():
    """12-31: the copper tariff proclamation never says tariff."""
    assert "tariffs" in T.match("Further Strengthening Actions Taken to Adjust Imports of Copper into the United States")
    assert "tariffs" not in T.match("Nominations Sent to the Senate")


def test_short_zh_keywords_reviewed():
    new = sorted({w for _tid, _zh, ws, _a, _w in T.THREADS for w in ws if not T.ASCII.match(w) and len(w) <= 2} - SHORT_ZH_REVIEWED)
    assert not new, f"short Chinese keywords not reviewed against the archive: {new}"


if __name__ == "__main__":
    test_white_house_wording()
    test_personal_data_leak()
    test_short_zh_keywords_reviewed()
    test_cross_strait_no_false_blockade()
    test_ai_credit()
    test_cutting_edge()
    test_physical_ai()
    test_false_heat_and_hearing()
    test_mops_same_filing_one_row()
    test_nvda_probe()
    test_china_econ_catches_market_headlines()
    test_match_and_view()
    test_crypto_and_encryption()
    test_push_rules()
    test_card()
    print("ok threads")
