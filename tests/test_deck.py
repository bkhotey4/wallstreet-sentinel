"""一週重點簡報 deck.html（11-29）：即時頁＋週報故事頁、卡片連結解析、圖表、沒有禁用詞。Run: python -m tests.test_deck"""
from datetime import datetime


def main():
    from tools import site_deck as D
    page_html = ('<section id="c-overview-7" class="card wide"><h2>每日深度研判：拿掉情緒 <span>#01-08</span></h2></section>'
                 '<section id="twregime" class="card"><h2>台股進場環境：現在</h2></section>')
    ids = D.card_ids(page_html)
    assert D.resolve("card:每日深度研判", ids) == D.SITE + "#c-overview-7"
    assert D.resolve("card:不存在的卡", ids) == D.SITE and D.resolve("https://x.org/a", ids) == "https://x.org/a"
    deck = {"week": "2026-11-23～11-29", "updated": "2026-11-29 12:30 台北", "title": "測試週", "one": "一句話。",
            "slides": [{"kicker": "故事一", "title": "台股", "one": "漲了。", "chart": "tw_days", "points": ["a"], "sowhat": "代表 x。",
                        "src": [{"name": "本站", "url": "card:台股進場環境"}]},
                       {"kicker": "故事二", "title": "外資", "one": "賣了。", "chart": "foreign_months", "points": [], "sowhat": "", "src": []}]}
    voice = {"updated": "2026-11-29 13:35 台北", "edition": "盤中", "one": "公投通過後的第一班。"}
    hist = [{"updated": "2026-11-28 06:35 台北", "edition": "早班", "one": "舊的。"}]
    dash = [{"sym": "^TWII", "zh": "台股加權", "kind": "pct", "last": 39308.08, "d1": 0.4, "d5": 9.1, "k": 0.2, "date": "11-27"},
            {"sym": "^TNX", "zh": "美國 10 年期殖利率", "kind": "bp", "last": 4.936, "d1": 8.8, "d5": -11.6, "k": 1.9, "date": "11-27"},
            {"sym": "TWD=X", "zh": "美元兌新台幣", "kind": "pct", "last": 32.92, "d1": -0.82, "d5": -0.33, "k": 2.7, "date": "11-27"}]
    up = [{"kind": "macro", "zh": "ISM 製造業 PMI", "tpe": "2026-12-01 23:00"}, {"kind": "earnings", "zh": "BHP財報", "tpe": "2026-12-02 05:05", "unconfirmed": True}]
    tw = [(f"2026-11-{d:02d}", 1.0, 36000 + d * 100.0) for d in range(10, 28)]
    fm = {"2026-10": -5000.0, "2026-11": -11216.3, "2026-09": 1200.0}
    h = D.page(deck, voice, hist, dash, "2026-11-29 11:32", up, tw, fm, page_html, datetime(2026, 11, 29, 14, 0, tzinfo=D.TPE))
    assert h.count('<section class="slide') == 7, h.count('<section class="slide')     # cover, now, after, 2 stories, calendar, end
    assert "公投通過後的第一班" in h and "舊的" not in h.split("週報之後又發生了什麼")[1].split("</section>")[0]
    assert "新台幣升值 0.8%，動得比平常一天大 2 倍以上" in h                 # only k ≥ 2 is called out
    assert "+9 個基點" in h or "+9 個基點" in h.replace("+8.8", "+9")
    assert "日期未確認" in h and h.count('class="bu"') + h.count('class="bd"') >= 10 and "2026-11（當月可能還沒結束）" in h
    assert D.SITE + "#twregime" in h and "2026-11-23～11-29 週報" in h
    for w in ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "加碼參考區", "進場參考區"):
        assert w not in h, w
    assert D.page({}, {}, [], [], "", [], [], {}) and D.build.__doc__
    assert D.editions_after(voice, hist, D._ts("2026-11-29 12:30")) == [{"t": D._ts("2026-11-29 13:35"), "updated": voice["updated"],
                                                                         "edition": "盤中", "one": voice["one"]}]
    import json
    from pathlib import Path
    real = Path(__file__).resolve().parents[1] / "research_feed" / "deck.json"    # public repo only
    if real.exists():
        txt = real.read_text(encoding="utf-8")
        json.loads(txt)
        for w in ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "加碼參考區", "進場參考區"):
            assert w not in txt, w
    print("ok deck")


if __name__ == "__main__":
    main()

def test_redo():
    """11-29 redo: questions with charts, Wall Street views, Taiwan impact, outlook from the scored forecasts."""
    import pandas as pd
    from tools import site_deck as D
    idx = pd.to_datetime([f"2026-11-{d:02d}" for d in (13, 14, 17, 18, 19, 20, 21, 23, 24, 25, 26, 27)])
    data = {"NVDA": [150, 148, 146, 147, 146, 125.5, 125.5, 165, 155, 149, 149, 150.5], "^SOX": list(range(100, 112)),
            "^GSPC": [7000 + i for i in range(12)], "^TWII": [40000 - i * 100 for i in range(12)], "^TNX": [4.9] * 12,
            "XLK": [100 + i for i in range(12)], "XLE": [100 - i * 0.1 for i in range(12)], "2408.TW": [50 + i for i in range(12)]}
    px = D.Px(series=lambda s_: pd.Series(data[s_], index=idx) if s_ in data else pd.Series(dtype=float))
    assert D.week_bounds("2026-11-23～11-29") == ("2026-11-23", "2026-11-29")
    assert round(D.week_chg(px, "NVDA", "2026-11-23", "2026-11-29"), 1) == 19.9
    assert round(D.day_chg(px, "NVDA", "2026-11-23"), 1) == 31.5
    deck = {"week": "2026-11-23～11-29", "updated": "2026-11-29 14:30 台北", "title": "t", "one": "o", "cover_chart": "week",
            "misses": "VIX 錯三次。",
            "days": [{"d": "2026-11-23", "t": "黃仁勳回任"}, {"d": "2026-11-28", "t": "公投通過"}],
            "slides": [{"kicker": "問題一", "title": "輝達？", "one": "x", "chart": "nvda", "points": ["a"],
                        "views": [{"side": "看多", "who": "花旗", "view": "調高", "why": "疑慮消除", "src": {"name": "Y", "url": "https://y"}},
                                  {"side": "看空", "who": "StoneX", "view": "風險還在", "why": "調查"}],
                        "tw": "台積電看輝達", "ahead": "聽證會"},
                       {"kicker": "問題三", "title": "台股？", "one": "y", "chart": ["margin"], "points": []},
                       {"kicker": "問題五", "title": "產業", "one": "z", "chart": "sectors",
                        "industries": [{"name": "記憶體", "why": "價格", "tw": "南亞科", "syms": [["2408.TW", "南亞科"]]}]}]}
    fus = {"updated": "2026-11-26 07:04", "paths": [{"name": "震盪", "prob": 45, "what": "來回。從 40% 升到 45%。"}, {"name": "升級", "prob": 30, "what": "擴散。"}]}
    ftw = {"updated": "2026-11-28 08:20", "paths": [{"name": "劇烈震盪", "prob": 53, "what": "區間。"}],
           "hypothesis": {"name": "2027 泡沫", "status": "還是修正。細節", "for": ["M1B 低於 M2。"], "against": ["領先指標上升。"], "watch": "領先指標。"}}
    h = D.page(deck, {"updated": "2026-11-29 13:35 台北", "one": "今天"}, [], [], "", [], [(f"2026-11-{d:02d}", 1, 36000.0 + d) for d in range(20, 28)],
               {}, "", px=px, mratio={"date": "20261127", "ratio": 158.4}, floor=120, fus=fus, ftw=ftw)
    assert "這一週的時間軸" in h and "黃仁勳回任" in h and "標普 +" in h
    assert "華爾街怎麼說" in h and "花旗" in h and "對台灣代表什麼" in h and "往後看" in h
    assert "大盤平均 158%" in h and "現行追繳線 120%" in h and 'class="danger"' in h
    assert "南亞科 +" in h and "記憶體" in h and "未來一個月可能怎麼走" in h and "震盪（45%）" in h and "從 40% 升到" not in h
    assert "美股最可能是「震盪」（45%）、台股最可能是「劇烈震盪」（53%）" in h and "還是修正。" in h
    assert "這週：VIX 錯三次。" in h and h.index("這一週的時間軸") < h.index("輝達？") < h.index("未來一個月") < h.index("關於這份簡報")
    for w in ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點"):
        assert w not in h, w


if __name__ == "__main__":
    test_redo()
    print("ok deck redo")


def test_talk():
    """11-29 使用者：「討論的時候，我不可能拿整份網站跟他聊天」→ 聊天小抄＋即時分析師頁都在簡報裡。"""
    from tools import site_deck as D
    mm = {"ts": 1795938167.0, "regime": {"name": "過熱", "why": "成長和通膨一起升。"},
          "pillars": [{"key": "rates", "zh": "利率與聯準會", "state": 0, "facts": ["期貨市場押 12-09 會議：升息 99%"]},
                      {"key": "treasury", "zh": "美債供需與定價", "state": 1, "facts": ["10 年期 1 個月 -11 個基點＝實質利率 +12＋通膨預期 -23"]},
                      {"key": "credit", "zh": "金融條件與信用", "state": 1, "facts": ["高收益債利差 1 個月 +59 個基點"]},
                      {"key": "growth", "zh": "經濟成長與就業", "state": -1, "facts": ["薩姆衰退指標 0.00"]}],
          "conflicts": ["名目殖利率在降，但實質利率在升。"], "worse": ["美債供需與定價"], "better": ["經濟成長與就業"],
          "ahead": [{"tpe": "2026-12-04 21:30", "zh": "非農就業（NFP）", "pillar": "經濟成長與就業"}]}
    deck = {"week": "2026-11-23～11-29", "updated": "2026-11-29 16:30 台北", "title": "t", "one": "o", "slides": [{"title": "s"}],
            "thesis": {"view": "估值修正，不是衰退。", "for": ["實質利率升"], "against": ["就業還好"], "flip": ["非農轉弱"], "ask": ["誰在買長債？"]},
            "reads": {"rates": "12/9 不是意外。", "regime": "過熱最傷高本益比。"}}
    h = D.page(deck, {}, [], [], "", [], [], {}, mm=mm)
    assert "五分鐘聊天小抄" in h and "最強的反方" in h and "誰在買長債？" in h and 'data-copy="【一週簡報' in h
    assert h.index("五分鐘聊天小抄") < h.index("分析師視角") < h.index("現在是哪個階段：過熱")
    assert "期貨市場押聯準會 12-09 會議：升息 99%。" in h and "12/9 不是意外。" in h and "過熱最傷高本益比。" in h
    assert "壓力上升" in h and "壓力下降" in h and "名目殖利率在降" in h and "非農就業（NFP）" in h
    assert "五分鐘聊天小抄" not in D.page({**deck, "thesis": {}}, {}, [], [], "", [], [], {})
    assert "分析師視角" not in D.page(deck, {}, [], [], "", [], [], {})


if __name__ == "__main__":
    test_talk()
    print("ok deck talk")


def test_lenses():
    """11-29 使用者：「AI 泡沫跟何時入場…納進去」→ 即時泡沫頁與入場環境頁；禁用詞一律改寫。"""
    from tools import site_deck as D
    lz = {"bubble": {"us": "🟢 AI 族群不符合歷史泡沫條件", "el": "🟠 大錢在減碼：S&P 500", "tw": "跌超過 20%。", "tw_replay": "燈多跌比較深。",
                     "early": "兩個不同假設。"},
          "entry": {"tw": "6 項裡 2 項有利。", "tw_items": [("🔴", "趨勢：加權指數在 10 個月平均之上", "離 200 日線 -5.7%")],
                    "tw_extra": [("🟢", "估值：本益比", "第 16 百分位")], "tw_verdict": "不能拿來抓時點。", "us": "AI 時點模型：不採計。",
                    "us_lines": ["分批買的是不後悔。"]}}
    deck = {"week": "2026-11-23～11-29", "title": "t", "one": "o", "slides": [{"title": "s", "one": "高估值的公司"}],
            "reads": {"bubble": "美國不算泡沫候選。", "entry": "環境差不是時點訊號。"}}
    h = D.page(deck, {}, [], [], "", [], [], {}, lz=lz)
    assert "AI 泡沫：現在在哪個階段？" in h and "美國不算泡沫候選。" in h and "大錢在減碼" in h and "兩個不同假設。" in h
    assert "想進場的人在看什麼" in h and "離 200 日線 -5.7%" in h and "不能拿來抓時點。" in h and "分批買的是不後悔。" in h
    assert "高估" not in h and "估值偏高的公司" in h                       # guard_safe on routine-written text
    assert "AI 泡沫：現在在哪個階段？" not in D.page(deck, {}, [], [], "", [], [], {})


if __name__ == "__main__":
    test_lenses()
    print("ok deck lenses")
