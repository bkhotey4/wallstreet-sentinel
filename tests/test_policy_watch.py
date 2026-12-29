"""Results of expiring licences and pauses, read from headlines (12-29).  Real headlines from this site's own archive must stay
silent (none of them states a result); the result headlines are written in the usual newsroom wording.
Run: python -m tests.test_policy_watch"""
from wsb.data import policy_watch as W

NOW = 1798512000.0
FAB = {"key": "kr", "watch": "fab_license", "zh": "三星、SK 海力士中國廠的美國設備許可到期", "why": "一年一簽。", "url": "https://example.com/a"}
RE = {"key": "re", "watch": "cn_rare_earth_pause", "zh": "稀土暫停", "why": "x", "url": "https://example.com/b"}
GA = {"key": "ga", "watch": "cn_gallium_pause", "zh": "鎵鍺暫停", "why": "x", "url": "https://example.com/c"}

# real headlines, 2026-12-05 ~ 12-29 (econ_threads_news.json, Gemini and web search results)
SILENT = ["貿易休兵協議延長6個月 晶片、稀土角力 美中戰火未歇", "Rare-Earth Stocks Retreat After US-China Trade Truce Extension",
          "路透：中國考慮擴大稀土出口管制 報復美國晶片法案", "China reportedly considering rare earth export ban after US curbs on AI chips",
          "Rare-earth stocks surge as China weighs banning critical-mineral exports, threatening new U.S. trade war",
          "川普頭大！美升級AI晶片管制 中擬祭稀土新規含外國半導體設備", "美增出口管制清單 專家：恐加劇零組件與伺服器代工廠出貨遞延",
          "Trump: China Chip Bill “Is Not Necessary,” but He Won’t Veto It. SK hynix’s China Fabs Get No Reprieve",
          "Trump Won't Sign Chip Export Law; Samsung, SK hynix China Fab Licenses Expire Day Before It Starts",
          "Samsung and SK hynix Face Licenses and Doubts Over China Plants", "SK Hynix Needs A Trump 2027 Deal To Expand Its Dalian NAND Fab",
          "獨家專訪》台積電與美洽談配額認定與豁免清單 鄭麗君證實", "U.S. Firms Seek New Sources for Rare Earths Amid Trade Sparring With China",
          "U.S. government considers annual permits for Samsung and SK hynix to supply equipment to their Chinese fabs"]


def _n(titles, ts=NOW - 3600):
    return [{"t": t, "o": f"o{i}", "s": f"媒體{i}", "u": f"https://example.com/{i}", "ts": ts + i} for i, t in enumerate(titles)]


def main():
    for w in W.WATCH:
        for t in SILENT:
            assert W.outcome(w, t) == "", (w, t)
    ok = ["US approves annual licence for Samsung, SK Hynix chipmaking tools in China", "美批准三星、SK海力士中國廠設備許可 效期一年"]
    f = W.found(FAB, _n(ok), NOW)
    assert f["out"] == "ok" and f["n"] == 2 and f["src"] == "媒體0", f
    assert W.found(FAB, _n(ok[:1]), NOW) is None                                         # one outlet is not enough
    assert W.found(FAB, [{**x, "o": "same"} for x in _n(ok)], NOW) is None                # the same outlet twice
    assert W.found({**FAB, "done": "2026-12-30"}, _n(ok), NOW) is None                    # already written by hand
    assert W.found(FAB, _n(ok, NOW - 6 * 86400), NOW) is None                             # last year's / old news
    assert W.outcome("fab_license", "US denies SK Hynix licence for China fab upgrade") == "no"
    assert W.outcome("fab_license", "美國拒絕核准SK海力士大連廠許可") == "no"
    assert W.outcome("cn_rare_earth_pause", "中國延長暫停稀土等出口管制2個月") == "extend"
    assert W.outcome("cn_rare_earth_pause", "China extends pause on rare earth and battery export controls to July") == "extend"
    assert W.outcome("cn_rare_earth_pause", "China reinstates rare earth export controls as pause lapses") == "resume"
    assert W.outcome("cn_rare_earth_pause", "中國商務部：稀土出口管制恢復實施") == "resume"
    assert W.outcome("cn_rare_earth_pause", "China could reinstate rare earth export controls") == ""
    assert W.outcome("cn_gallium_pause", "China extends suspension of gallium, germanium export ban to US") == "extend"
    assert W.outcome("cn_gallium_pause", "中國延長暫停稀土等出口管制2個月") == ""                 # the two pauses are different announcements
    # flip: the newest result wins
    both = _n(["China extends pause on rare earth export controls", "中國延長暫停稀土出口管制"], NOW - 86400) + [
        {**x, "o": "z" + x["o"]} for x in _n(["China reinstates rare earth export controls", "中國恢復稀土出口管制"])]
    assert W.found(RE, both, NOW)["out"] == "resume"

    a = W.alerts([FAB, RE, GA], _n(ok), NOW)
    assert [x["key"] for x in a] == ["policydate:kr:ok"] and W.alerts([FAB], _n(ok, NOW - 3 * 86400), NOW) == []
    from tools import sec_push as P
    e = P.policydate_embed(a[0], ["・相關行情現在：費城半導體 +1.0%"])
    assert "2 家媒體" in e["description"] and "不是官方文件" in e["description"] and "費城半導體" in e["description"] and e["url"].startswith("https://"), e

    from wsb.data import policy_dates as PD
    names = {r["key"]: r.get("watch") for r in PD.load()}
    assert all(w in W.WATCH for w in names.values() if w) and any(names.values()), names     # a typo in the file would switch the watch off
    for w in ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點"):
        assert w not in str(e) and w not in str(W.WATCH), w
    print("ok")


if __name__ == "__main__":
    main()
