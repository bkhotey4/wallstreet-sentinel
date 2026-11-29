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
    assert "美元兌新台幣（-0.8%） 動得比平常一天大 2 倍以上" in h                 # only k ≥ 2 is called out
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
