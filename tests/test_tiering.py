"""Discord 警報分級＋整點摘要（wsb/bot/tiering.py）：合併同一家公司、🚨 立即、⚠️／ℹ️ 進摘要、到時才送、送達才清。"""
from __future__ import annotations


def main() -> None:
    from wsb.bot.app import Alert
    from wsb.bot import tiering as T

    mops = [Alert(f"mops:3231:{1000 + i}:ab{i}", "ℹ️ INFO", "台股重大訊息：3231 緯創",
                  f"10:0{i}（台北）上市 · 第{i}款\n公告 {i}\nhttps://mops.twse.com.tw/mops/#/web/t05sr01_1", 1000.0 + i) for i in range(6)]
    other = Alert("mops:2382:2000:cd", "ℹ️ INFO", "台股重大訊息：2382 廣達", "公告\nhttps://mops.twse.com.tw/x", 2000.0)
    sec = [Alert("sec:https://sec.gov/a", "ℹ️ INFO", "SEC：NVDA 提交 8-K（重大事件）", "a\nhttps://sec.gov/a"),
           Alert("sec:https://sec.gov/b", "⚠️ WARNING", "SEC：NVDA 提交 NT 10-Q（延遲申報）", "b\nhttps://sec.gov/b")]
    crit = Alert("ssi_jump:2026-12-08", "🚨 CRITICAL", "壓力指數單日跳升", "d")
    halt = Alert("halt:XYZ:1", "⚠️ WARNING", "停牌：XYZ", "d")

    g = T.group(mops + [other] + sec)
    assert len(g) == 3, [a.title for a in g]
    w = g[0]
    assert w.title == "台股重大訊息：3231 緯創（6 則）" and len(T.members(w)) == 6 and len(w.detail) <= 1024
    assert w.detail.count("https://mops.twse.com.tw") == 1 and w.event_ts == 1000.0
    assert g[2].severity.startswith("⚠") and g[2].title.endswith("（2 則）")       # NVDA 8-K + NT 10-Q, worst severity kept
    assert [a.key for a in T.expand(g)] == [a.key for a in mops + [other] + sec]
    assert T.group([crit]) == [crit] and T.members(crit) == (crit,)

    now_, later = T.split([crit, halt] + mops, {"enabled": True})
    assert now_ == [crit, halt] and later == mops
    assert T.split(mops, {"enabled": False}) == (mops, [])
    # 12-09: SEC filings go now by default (in the digest the median delay was 66 minutes)
    assert T.split(sec, {"enabled": True}) == (sec, [])
    assert T.split(sec, {"enabled": True, "immediate_prefixes": ["halt:"]}) == ([], sec)
    # 12-20: 美股IPO速報 (public ℹ️／⚠️) waited for the digest too, median 61 minutes → immediate like SEC
    ipo = [Alert("ipo:2130357:STAGE_2_PRICED:2026-12-18", "⚠️ WARNING", "🔔 美股上市倒數 1 天：X (XX) 官方定價出爐！", "d"),
           Alert("ipo:42:STAGE_0_DISCOVERY:2026-12-19", "ℹ️ INFO", "📄 美股新股申請追蹤：Y (TBD) 遞交 S-1/F-1", "d")]
    assert T.split(ipo, {"enabled": True}) == (ipo, [])
    from wsb.config import SETTINGS
    tc = SETTINGS["alerts"]["tiering"]
    assert T.split(ipo + mops, tc) == (ipo, mops), "settings.yaml immediate_prefixes must include ipo:"

    box = T.queue({}, later, now=100.0)
    box = T.queue(box, later[:2], now=500.0)                    # already waiting: keeps its first time
    assert len(box) == 6 and box[mops[0].key]["ts"] == 100.0
    assert not T.due(box, now=100.0 + 59 * 60) and T.due(box, now=100.0 + 60 * 60) and not T.due({}, now=1e9)

    sent = {mops[1].key}
    b2, exp = T.prune(dict(box), lambda k: k in sent, now=200.0)
    assert mops[1].key not in b2 and not exp and len(b2) == 5
    b3, exp = T.prune(dict(box), lambda k: False, now=100.0 + 25 * 3600)
    assert not b3 and len(exp) == 6

    big = T.queue({}, [Alert(f"mops:{c}:1:x", "ℹ️ INFO", f"台股重大訊息：{c} 公司{c}", "x") for c in range(30)], now=1.0)
    fields, note = T.digest_fields(big, lambda k, v: Alert(k, v["s"], v["t"], v["d"], v.get("e")), max_fields=20)
    assert len(fields) == 20 and "10 組" in note
    # 12-08: an embed over Discord's 6,000-character total is rejected → drop fields from the end until it fits
    import discord
    e = discord.Embed(title="t")
    for i in range(10):
        e.add_field(name=f"f{i}", value="y" * 1000)
    assert T.fit_embed(e) == 5 and len(e) <= T.EMBED_MAX
    small = discord.Embed(title="t")
    small.add_field(name="a", value="b")
    assert T.fit_embed(small) == 1
    print("test_tiering ok")


if __name__ == "__main__":
    main()
