"""台股申報雷達（12-10）：重大訊息分類、大股東／董監／私募／資金貸與的變化、seed、AI 待讀、卡片。Run: python -m tests.test_tw_filings"""
import json
import tempfile
from datetime import date, datetime
from pathlib import Path

from wsb.data import tw_filings as F
from wsb.data import twq as Q

BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區")
NOW = datetime(2026, 12, 15, 10, 0, tzinfo=F.TPE).timestamp()      # after the 12th → monthly 資金貸與 pages are fetched


def test_classify():
    cases = {"公告本公司資安長異動": ("mgmt", 2), "公告本公司部分資訊系統遭受網路入侵事件": ("ops", 2),
             "公告本公司董事會決議更換會計師事務所及簽證會計師": ("auditor", 2), "公告本公司重編之115年第3季財務報告": ("restate", 2),
             "公告本公司國內第二次無擔保轉換公司債到期還本暨終止上櫃事宜": ("raise_end", 1), "公告本公司115年11月份自結合併營業收入": ("routine", 0),
             "本公司受邀參加法人說明會": ("routine", 0), "代表本公司董事長異動": ("mgmt", 2), "本公司接獲臺北地方法院檢察署搜索": ("legal", 2),
             "公告本公司董事會決議買回本公司股份": ("buyback", 1), "某某公司對本公司股票進行公開收購": ("control", 2)}
    for s, want in cases.items():
        assert F.classify(s) == want, (s, F.classify(s), want)
    assert F.classify("代子公司公告", "說明：子公司董事會決議私募普通股") == ("raise", 1)
    # 12-11: the 金管會 sweep of 12-10 put ten NT$2–4 million bank fines in the AI queue; small fines are listed, not read
    assert F.fine_wan("代子公司台北富邦銀行公告受金管會核處罰鍰200萬元整") == 200 and F.fine_wan("核處新臺幣400萬元罰鍰乙案") == 400
    assert F.fine_wan("罰鍰新臺幣1.5億元") == 15000 and F.fine_wan("公告受金管會裁罰案說明") is None
    tpl = "5.處分情形：行政罰鍰\n6.是否遭裁處罰鍰：是\n7.裁罰金額(元)：新台幣 2,000,000 元\n8.預計可能損失或影響：無"   # the 重訊 template
    assert F.fine_wan(tpl) == 200 and F.fine_wan("5.處分情形：核處新臺幣2,000,000元罰鍰") == 200
    assert F.fine_wan("罰鍰1000萬元並予以4項監理要求\n7.裁罰金額(元)：新台幣 10,000,000 元") == 1000
    assert F.demote_small_fine("legal", 2, "核處罰鍰200萬元") == 1
    assert F.demote_small_fine("legal", 2, "處新臺幣300萬元罰鍰並命令解任經理") == 2, "a dismissal order stays important"
    assert F.demote_small_fine("legal", 2, "核處罰鍰新臺幣1,200萬元") == 2 and F.demote_small_fine("legal", 2, "裁罰案") == 2
    fines = [{"公司代號": "2881", "公司名稱": "富邦金", "發言日期": "1151210", "發言時間": t, "主旨 ": s, "說明": ""}
             for t, s in (("170000", "代子公司台北富邦銀行公告受金管會核處罰鍰200萬元整"), ("170500", "本公司代子公司公告受金管會裁罰案說明"),
                          ("171000", "本公司代子公司公告受金管會裁罰案說明"))]
    ev = F.parse_news(fines, "上市")
    assert [e["lv"] for e in ev] == [1, 2, 2], ev
    q = F.ai_queue({"events": ev}, set(), date(2026, 12, 11))
    assert len(q) == 1, "the same notice filed twice is read once"
    rows = [{"公司代號": "1234", "公司名稱": "乙公司", "發言日期": "1151212", "發言時間": "173005", "主旨 ": "公告本公司國內第一次轉換公司債到期終止櫃檯買賣", "說明": "x"},
            {"公司代號": "1234", "公司名稱": "乙公司", "發言日期": "1151212", "發言時間": "080000", "主旨 ": "本公司受邀參加法人說明會", "說明": ""}]
    ev = F.parse_news(rows, "上市")
    assert len(ev) == 1 and ev[0]["cat"] == "raise" and ev[0]["date"] == "2026-12-12" and ev[0]["time"] == "17:30", ev


def test_parsers_and_diffs():
    assert F.parse_dirs([{"公司代號": "1234", "公司名稱": "乙", "資料年月": "11510", "職稱": "董事長", "目前持股": "1,000,000", "設質股數": "0"},
                         {"公司代號": "1234", "公司名稱": "乙", "資料年月": "11510", "職稱": "董事之法人代表人", "目前持股": "9,999,999"}]) == \
        ("202610", {"1234": {"name": "乙", "own": 1000000.0, "pledge": 0.0}})
    ev = F.dirs_events({"1234": {"own": 1000000}}, {"1234": {"name": "乙", "own": 900000}}, "202611", "2026-12-12")
    assert len(ev) == 1 and ev[0]["cat"] == "dirs_cut" and ev[0]["pct"] == 10.0
    assert F.big10_events({}, {"1234": ["甲"]}, "2026-12-12", {}) == [], "first snapshot is the baseline"
    ev = F.big10_events({"1234": ["甲"]}, {"1234": ["甲", "丙投資"]}, "2026-12-12", {"1234": "乙"})
    assert [e["cat"] for e in ev] == ["big10_in"] and "丙投資" in ev[0]["subject"]
    old = [{"code": "1234", "name": "乙", "kind": "普通股", "cells": []}]
    ev = F.priv_events(old, old + [{"code": "1234", "name": "乙", "kind": "普通股", "cells": []}], "2026-12-12")
    assert len(ev) == 1 and "第 2 件" in ev[0]["subject"]
    assert F.priv_events(old, old, "2026-12-12") == []
    pg = ("<html>民國 115 年 11 月 <table><tr><td>本公司</td><td>有</td><td>資金貸放餘額</td><td>500,000</td><td>100,000</td><td>2,000,000</td></tr>"
          "<tr><td>本公司</td><td>有</td><td>背書保證資訊</td><td>300,000</td><td>800,000</td><td>4,000,000</td></tr>"
          "<tr><td>各子公司</td><td>無</td><td>資金貸放餘額</td></tr></table>")
    x = F.parse_lg(pg)
    assert x["ym"] == "202611" and x["loan_parent"] == [500000.0, 100000.0, 2000000.0] and x["loan_sub"] == [0.0, 0.0, None], x
    ev = F.lg_events("1234", "乙", x, {}, 1_000_000.0, "2026-12-15")       # equity 10 億 (仟元)
    assert len(ev) == 2 and all(e["cat"] == "lg_jump" for e in ev), ev


def test_refresh_seed_queue_card():
    from tools import site_tw_filings as S
    tmp = Path(tempfile.mkdtemp())
    real = (F.FILE, F.SEED, F._pool, Q.FEED, Q.SEED, Q.pool, Q.FILE)
    try:
        F.FILE, F.SEED, Q.FEED, Q.SEED, Q.FILE = tmp / "f.json", tmp / "tw_filings_seed.json", tmp / "twq_deep.json", tmp / "q_seed.json", tmp / "q.json"
        F._pool = lambda: {"1234": "乙公司"}
        Q.pool = lambda: {"1234": "乙公司"}
        Q.SEED.write_text(json.dumps({"rows": {"1234": {"v": {"eq": 10.0}}}}), encoding="utf-8")   # 10 億
        state = {"b10": [{"公司代號": "1234", "公司名稱": "乙公司", "大股東名稱": "甲"}]}

        def get_json(u):
            if "ap04" in u:
                return [{"公司代號": "1234", "公司名稱": "乙公司", "發言日期": "1151214", "發言時間": "180000",
                         "主旨 ": "公告本公司董事會決議更換會計師事務所", "說明": "因事務所內部調整"},
                        {"公司代號": "5678", "公司名稱": "丙公司", "發言日期": "1151214", "發言時間": "090000",
                         "主旨 ": "公告本公司董事會決議買回本公司股份", "說明": ""}] if "twse" in u else []
            if "ap02" in u:
                return state["b10"] if "twse" in u else []
            if "ap38" in u:
                return [{"公司代號": "5678", "公司名稱": "丙公司", "股東常(臨時)會日期-日期": "1160120", "股東常(臨時)會日期-常或臨時": "臨時會",
                         "擬現金增資金額(元)": "500,000,000"}]
            return []

        def post(u, data):
            if "t116" in u:
                return b"<table><tr><td>1234</td><td>\xe4\xb9\x99</td><td>\xe6\x99\xae\xe9\x80\x9a\xe8\x82\xa1</td></tr></table>"
            return ("<html>民國 115 年 11 月 <table><tr><td>本公司</td><td>有</td><td>背書保證資訊</td><td>200,000</td><td>500,000</td><td>4,000,000</td></tr>"
                    "</table>").encode("utf-8")
        import time as _t
        sleep, _t.sleep = _t.sleep, (lambda s: None)
        try:
            d = F.refresh(get_json, post, now=NOW)
            state["b10"] = state["b10"] + [{"公司代號": "1234", "公司名稱": "乙公司", "大股東名稱": "丁投資"}]
            d = F.refresh(get_json, post, now=NOW + 3 * 3600)
        finally:
            _t.sleep = sleep
        cats = sorted(e["cat"] for e in d["events"])
        assert cats == ["auditor", "big10_in", "buyback", "egm", "lg_jump"], cats
        assert d["lg"]["1234"]["ym"] == "202611"
        r = F.write_seed(F.SEED, d)
        assert r["events"] == 5 and "fetched" in r
        assert "kept" in F.write_seed(F.SEED, d), "unchanged data is not rewritten"
        sd = F.seed()
        aq = F.ai_queue(sd, set(), date(2026, 12, 15))
        assert [e["cat"] for e in aq][:1] and all(e["pool"] for e in aq[:2]) and len(aq) == 2, aq    # auditor + lg_jump (both 等級 2, 追蹤池)
        q = Q.queue({}, {}, now=NOW, fs=sd)
        assert q["run"] and q["n_events"] == 2 and "重要申報" in q["why"], q
        Q.FEED.write_text(json.dumps({"updated": "2026-12-15 11:30 台北", "events": [
            {"key": aq[0]["key"], "code": "1234", "name": "乙公司", "verdict": "留意", "read": "董事會決議換會計師，理由是事務所內部調整。屬常見輪調。", "analyzed": "2026-12-15"}]},
            ensure_ascii=False), encoding="utf-8")
        q2 = Q.queue({}, Q.feed(), now=NOW, fs=sd)
        assert q2["n_events"] == 1, q2
        F.SEED.write_text(json.dumps(sd, ensure_ascii=False), encoding="utf-8")
        h = S.sec_tw_filings(today=date(2026, 12, 15))
        assert "台股申報雷達" in h and "乙公司" in h and "🟡" in h and "排隊等 AI 讀" in h and "股東臨時會" in h, h[:500]
        assert "年報／議事手冊" in h and "保證占淨值" in h and "50%" in h, "500,000 仟元 / 10 億"
        assert not any(w in h for w in BANNED)
    finally:
        F.FILE, F.SEED, F._pool, Q.FEED, Q.SEED, Q.pool, Q.FILE = real


def main():
    test_classify()
    test_parsers_and_diffs()
    test_refresh_seed_queue_card()
    print("test_tw_filings OK")


if __name__ == "__main__":
    main()
