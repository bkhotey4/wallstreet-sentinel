"""總經口播 3 小時掃描（11-29）。Run: python -m tests.test_voice_scan"""
from tools import voice_scan as V


def main():
    t0 = V.since_ts({"updated": "2026-11-28 06:35 台北"})
    assert t0 and V.since_ts({}) is None
    q = {"ES=F": {"now": 101.2, "then": 100.0}, "^TNX": {"now": 4.95, "then": 4.90}, "BTC-USD": {"now": 95.0, "then": 100.0},
         "TWD=X": {"now": 30.0, "then": None}}
    r = V.market_reasons(q)
    assert len(r) == 2 and r[0].startswith("美股期貨（標普 500） +1.20%") and "比特幣 -5.00%" in r[1]      # 10-year +5 bp is under 8
    news = {"bursts": [{"first": t0 + 60, "label": "伊朗＋油價", "n": 5}, {"first": t0 - 60, "label": "舊", "n": 5},
                       {"first": t0 + 60, "label": "SpaceX（SPCX）", "n": 2, "kind": "co"},           # 11-29: 2-outlet company story
                       {"first": t0 + 60, "label": "輝達（NVDA）", "n": 3, "kind": "co"}],
            "items": [{"ts": t0 + 10, "off": True, "s": "聯準會", "t": "Minutes", "tags": ["利率"]},
                      {"ts": t0 + 10, "off": True, "s": "歐洲央行", "t": "Interview", "tags": []}, {"ts": t0 + 10, "off": False, "s": "CNBC", "t": "x"},
                      {"ts": t0 - 10, "off": True, "s": "日本央行", "t": "old"}]}
    assert V.news_reasons(news, t0) == ["多家媒體同時報導：伊朗＋油價（5 家）", "多家媒體同時報導：輝達（NVDA）（3 家）", "官方發布：聯準會「Minutes」"]
    ev = {"items": [{"ts": t0 + 10, "s": "自由時報財經", "t": "核電公投破7百萬票闖關成功"}, {"ts": t0 + 20, "s": "中央社財經", "t": "廢除非核家園公投通過"},
                    {"ts": t0 + 30, "s": "中央社財經", "t": "公投後經濟部回應"}, {"ts": t0 - 10, "s": "BBC 中文", "t": "軍演"},
                    {"ts": t0 + 5, "s": "BBC 中文", "t": "軍演 開始"}]}
    r = V.event_reasons(ev, t0)                                    # 11-29: the referendum passed and the 10:35 scan missed it
    assert len(r) == 1 and r[0].startswith("重大事件（公投）：2 家媒體"), r               # one outlet (軍演) is not enough
    assert V.event_reasons(ev, t0, covered="核電公投過關，政府只說尊重") == []         # the last edition already covered it
    up = {"items": [{"kind": "macro", "zh": "ISM", "tpe": "2026-11-28 10:00"}, {"kind": "macro", "zh": "NFP", "tpe": "2026-12-04 21:30"}]}
    sec = {"items": [{"ts": t0 + 5, "sev": 3, "sym": "XYZ", "t": "CEO resigns"}, {"ts": t0 + 5, "sev": 1, "sym": "ABC", "t": "minor"}]}
    o = V.other_reasons(sec, {"fire": False}, up, t0, t0 + 6 * 3600)
    assert o == ["SEC 重大申報：XYZ「CEO resigns」", "數據已公布：ISM（11-28 10:00）"]
    assert V.decide(t0, t0 + 3600, ["x"])["changed"] is False            # 1 h after an edition: never a duplicate
    assert V.decide(t0, t0 + 4 * 3600, [])["changed"] is False and V.decide(t0, t0 + 4 * 3600, ["x"])["changed"] is True
    print("ok voice scan")


if __name__ == "__main__":
    main()
