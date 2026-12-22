"""每日總經情勢 audio card and 一個月預判 card.  Run: python -m tests.test_forecast"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點")


def dump(base: Path, name: str, d) -> None:
    (base / name).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


class FakeTTS:
    def __init__(self, text, voice):
        self.text = text

    async def save(self, path):
        Path(path).write_bytes(b"mp3")


class BrokenTTS(FakeTTS):
    async def save(self, path):
        raise OSError("no network")


def test_voice():
    from tools import site_forecast as F
    base = Path(tempfile.mkdtemp())
    dump(base, "macro_voice.json", {"date": "2026-11-07", "one": "利率是主角", "script": "第一段<b>\n\n第二段"})
    with patch.object(F, "FILE", base / "forecast.json"):
        with patch.dict(sys.modules, {"edge_tts": types.SimpleNamespace(Communicate=FakeTTS)}):
            F.make_audio(base / "market")
            h = F.sec_macro_voice(None)
            assert (base / "market" / "macro.mp3").read_bytes() == b"mp3"
            assert "一句話看懂：利率是主角" in h and "<audio controls" in h and f'market/macro.mp3?v={F.AUDIO["v"]}' in h
            assert "<p>第一段&lt;b&gt;</p><p>第二段</p>" in h and "看文字稿" in h
            (base / "market" / "macro.mp3").unlink()

            async def inside_loop():                         # the real build calls this from a running event loop
                F.make_audio(base / "market")

            asyncio.run(inside_loop())
            assert F.AUDIO["v"] and (base / "market" / "macro.mp3").exists()
        with patch.dict(sys.modules, {"edge_tts": types.SimpleNamespace(Communicate=BrokenTTS)}):
            F.make_audio(base / "market")                    # audio failure leaves the text card
        h = F.sec_macro_voice(None)
        assert "<audio" not in h and "第二段" in h
    with patch.object(F, "FILE", base / "x" / "forecast.json"):
        F.make_audio(base / "market")
        assert F.sec_macro_voice(None) == ""


def test_regions_and_reads():
    """11-21: 台灣・香港・日本・美債 sections and the articles actually read; missing parts are said, not invented."""
    from tools import site_forecast as F
    x = {"script": "主線", "regions": [{"name": "台灣", "one": "外資賣超", "text": "第一段\n第二段", "src": [{"name": "證交所", "url": "https://www.twse.com.tw/"}]},
                                     {"name": "日本", "one": "日圓走強", "text": "央行"}],
         "bonds": {"one": "長債殖利率上升", "text": "期限溢價"},
         "reads": [{"src": "BBC", "title": "Nvidia falls", "url": "https://www.bbc.com/news/x", "gist": "內文說是獲利了結", "gap": "標題沒提到出口管制只是傳聞"}]}
    h = F._regions(x)
    assert "台灣・香港・日本・美債（3 段）" in h and "<h3>台灣</h3>" in h and "<h3>美債</h3>" in h and "這班沒有寫：香港" in h
    assert "第二段" in h and 'href="https://www.twse.com.tw/"' in h
    r = F._reads(x)
    assert "這班讀過的原文（1 篇）" in r and "內文說是獲利了結" in r and "標題沒提到" in r and "只讀了 1 篇" in r
    assert "沒有附上讀過的原文" in F._reads({"script": "主線"})
    assert F._regions({"script": "主線"}) == ""


def test_outlook():
    """11-21: 接下來的總經 — the edition's view by horizon plus the two forecast cards' scenario probabilities."""
    from tools import site_forecast as F
    base = Path(tempfile.mkdtemp())
    dump(base, "forecast.json", {"updated": "2026-11-19 07:03 台北", "paths": [{"name": "偏鷹但沒出事", "prob": 53}, {"name": "風險升級", "prob": 32}]})
    dump(base, "tw_forecast.json", {"updated": "2026-11-21 07:40 台北", "paths": [{"name": "修正延長", "prob": 50}]})
    x = {"outlook": {"one": "降溫比通膨更值得擔心", "horizons": [{"name": "未來一週", "text": "看 PCE\n看融資"}, {"name": "半年到一年", "text": "泡沫假設"}],
                     "change": "PCE 高於預期", "src": [{"name": "BEA", "url": "https://www.bea.gov/"}],
                     "tw_macro": {"one": "出口強", "horizons": [{"name": "一到三個月", "text": "外銷訂單"}]},
                     "tw_market": {"one": "先清槓桿", "horizons": [{"name": "未來一週", "text": "追繳"}], "change": "融資止穩"},
                     "jp": {"one": "看日圓", "horizons": [{"name": "一到三個月", "text": "日本央行"}]}}}
    with patch.object(F, "FILE", base / "forecast.json"):
        h = F._outlook(x)
    assert "接下來的總經與股市（美國・台灣・香港・日本）：我的看法" in h and "<h3>全球與美國總經</h3>" in h and "<b>未來一週</b>：看 PCE<br>看融資" in h and "<b>半年到一年</b>" in h
    assert "PCE 高於預期" in h and "<h3>台灣總經</h3>" in h and "<b>一到三個月</b>：外銷訂單" in h
    assert "<h3>日本：總經與日股</h3>" in h and "看日圓" in h and "香港：總經與港股" not in h
    assert "<h3>台股</h3>" in h and "先清槓桿" in h and "融資止穩" in h
    assert "偏鷹但沒出事 <b>53%</b>" in h and "修正延長 <b>50%</b>" in h and "天前的版本" in h
    assert F._outlook({"script": "x"}) == ""


def test_forecast():
    from tools import site_forecast as F
    d = {"updated": "2026-11-07", "one": "偏鷹但沒壞", "paths": [{"name": "偏鷹", "prob": 55, "what": "升息"}],
         "calls": [{"name": "利率", "call": "會升息", "prob": 70, "by": "2026-12-09", "measure": "FOMC", "why": "就業強", "wrong": "CPI 轉弱", "now": "4.00%"},
                   {"name": "舊題", "call": "舊預判不再列", "prob": 80, "result": "對", "note": "收 3.5%"}, {"name": "舊題二", "call": "舊二", "prob": 60, "result": "錯"},
                   {"name": "年增題", "call": "年增不再列", "prob": 70, "result": "無法判定", "note": "BLS 沒公布年增率"},
                   {"name": "空"}],
         "nextq": {"one": "錢往供應商移動", "groups": [{"name": "AI 供應商", "trend": "上修", "read": "預估調高", "evidence": "TSM +11%"}, {"name": "空"}]},
         "sources": [{"name": "Fed", "url": "https://example.com/a"}, {"name": "壞", "url": "javascript:x"}]}
    base = Path(tempfile.mkdtemp())
    dump(base, "forecast.json", d)
    from datetime import date
    with patch.object(F, "FILE", base / "forecast.json"), patch.object(F, "tpe_today", lambda: date(2026, 11, 7)):   # call due 12-09 = live
        h = F.sec_forecast(None)
    assert "偏鷹但沒壞" in h and "<b>55%</b>" in h and "width:55.0%" in h and "升息" in h and "<td>會升息</td>" in h and "12-09" in h and "看依據" in h and "可能錯在" in h
    assert "舊預判不再列" not in h and "2 題對 1 題（50%），當時平均估 70%" in h and "AI 供應商" in h and "TSM +11%" in h and "收 3.5%" in h
    assert "年增不再列" not in h and "無法判定</b>（不計入成績）：BLS 沒公布年增率" in h
    void = {"calls": [{"name": "只有作廢", "call": "x", "prob": 70, "result": "無法判定", "note": "查無"}]}
    dump(base, "void.json", void)
    with patch.object(F, "FILE", base / "void.json"):
        hv = F.sec_forecast(None)
    assert "還沒有可判定對錯的題目" in hv and "查無" in hv and "題對" not in hv
    assert 'href="javascript' not in h and not any(w in h for w in BANNED)
    with patch.object(F, "FILE", base / "none.json"):
        assert F.sec_forecast(None) == ""


def test_stamp():
    from tools import site_forecast as F, site_stamp as ST
    base = Path(tempfile.mkdtemp())
    dump(base, "forecast.json", {"updated": "2026-11-07 21:10 台北"})
    dump(base, "macro_voice.json", {"updated": "2026-11-07"})
    now = 1794000000.0
    with patch.object(F, "FILE", base / "forecast.json"):
        st = ST.stamp(None, "sec_forecast", "overview", now)
        assert "最後更新" in st and "11-07 21:10" in st, st
        st = ST.stamp(None, "sec_macro_voice", "overview", now)       # a date alone: no invented time
        assert "最後更新" not in st and "11-07" in st, st



def test_no_base():
    """11-30: the 11-19 core-PCE call was written with 「9 月核心 PCE 數字：查無」 — flagged in the table, others not."""
    from tools import site_forecast as F
    a = {"name": "10 月核心 PCE", "call": "x", "prob": 60, "by": "2026-11-26", "now": "9 月核心 PCE 數字：查無"}
    b = {"name": "10 月 CPI", "call": "y", "prob": 70, "by": "2026-11-10", "now": "9 月 CPI 年增 3.7%"}
    assert F.no_base(a) and not F.no_base(b)
    assert F._table([a, b]).count("沒有上一期的實際數字") == 1

if __name__ == "__main__":
    test_voice()
    test_regions_and_reads()
    test_outlook()
    test_forecast()
    test_stamp()
    test_no_base()
    print("FORECAST TESTS PASSED")
