"""Company action evidence, local session boundaries and public Discord queries."""
import copy
import os
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ["WSB_DATA_DIR"] = tempfile.mkdtemp(prefix="wsb_event_test_")

import discord
import pandas as pd

from tools import company_study as study
from tools.site_company import local_journal
from tools.site_company_events import Timeline
from wsb.bot import app
from wsb.data import company as hub

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
D = "2026-12-18"
SYM = {"tw":"2330.TW", "us":"NVDA", "hk":"0700.HK", "jp":"7203.T"}


def entry(**fields):
    base = dict(id="abc", s="NVDA", date=D, at="08:00", title="公司公告年度資本支出 20 億元",
                first=NOW.isoformat(), changed=NOW.isoformat(), correction=False,
                kind="公告", sources=[{"source":"公司", "url":""}], versions=[])
    return dict(base, **fields)


class StudyTests(unittest.TestCase):
    def test_three_reports_and_correction(self):
        stock = {"NVDA": {}}
        t = Timeline(stock, "us", NOW, {})
        title = "公司公告本年度資本支出財測 20 億元"
        for i in range(3):
            t.add("NVDA", D, "新聞", title, f"報導{i}", f"https://news.example/report/{i}")
        t.add("NVDA", D, "申報", title, "SEC", "https://www.sec.gov/a")
        docs = t.finish()
        self.assertEqual(len(docs), 1)
        self.assertEqual(len(docs[0]["reports"]), 3)
        self.assertEqual(len(docs[0]["sources"]), 4)
        nxt = Timeline(stock, "us", NOW+timedelta(hours=1), {"events":docs})
        nxt.add("NVDA", D, "申報", title.replace("20", "25"), "SEC", "https://www.sec.gov/a")
        a = nxt.finish()
        study.evidence(a, "us")
        self.assertEqual(a[0]["numbers"], [["20億元"], ["25億元"]])
        self.assertEqual(a[0]["versions"][0]["title"], title)
        self.assertFalse(a[0].get("disputed"))
        self.assertEqual(a[0]["first"], docs[0]["first"])
        self.assertEqual(docs[0]["title"], title)
        again = Timeline(stock, "us", NOW+timedelta(hours=2), {"events":a})
        again.add("NVDA", D, "申報", title.replace("20", "25"), "SEC", "https://www.sec.gov/a")
        self.assertEqual(len(again.finish()[0]["versions"]), 1)

    def test_conflict_keeps_both_and_excludes_dates(self):
        t = Timeline({"NVDA":{}}, "us", NOW, {})
        url = "https://www.sec.gov/Archives/edgar/data/1/123456789123456789/e.htm"
        t.add("NVDA", D, "申報", "現金股利 3 元", "SEC", url)
        t.add("NVDA", D, "新聞", "現金股利 5 元", "轉述", url)
        events=t.finish()
        study.evidence(events, "us")
        self.assertEqual(events[0]["title"], "現金股利 3 元")
        self.assertTrue(events[0]["disputed"])
        self.assertEqual(study.figures("2026-12-18 8-K 配股 1,235 股"), ["1,235股"])
        self.assertEqual(len(events[0]["reports"]), 1)

    def test_joint_reference_requires_unique_issuer_and_title(self):
        a = entry(s="7203.T", title="2026年11月度月次主要KPIに関するお知らせ")
        b = entry(id="bbb", s="7203.T", title="（訂正）「"+a["title"]+"」の訂正", date="2026-12-21")
        study.evidence([a, b, dict(a, id="gg", s="285A.T")], "jp")
        self.assertEqual(b["priorId"], a["id"])
        self.assertEqual(a["updates"], ["bbb"])
        b.pop("priorId")
        study.evidence([a, dict(a,id="ccc"), b], "jp")
        self.assertNotIn("priorId", b)

    def test_facts_only_fixed_comparable_fields(self):
        x = {"desc":"7.更正前金額/內容/頁次:\n(1)最高限額：1,600仟元\n餘額：4元\n8.更正後金額/內容/頁次:\n"
                    "(1)最高限額：2,900仟元\n餘額：4仟元\n9.因應措施:略"}
        self.assertEqual(study.tw_changes(x), [["最高限額","1600","2900","仟元"]])
        self.assertEqual(study.tw_facts({"desc":"2.本次買回股份數量(股):1,544,000\n"}), [["本次買回股數",1544000,"股"]])
        self.assertFalse(study.tw_facts({"desc":"2.本次買回股份數量(股):1,544,000仟股\n"}))
        self.assertEqual(study.buyback_plan({"shares":10,"hi":None,"done":True,"cost":300}), [["買回計畫股數",10,"股"]])
        self.assertFalse(study.fact_list([["private",25,"股"],["計畫最低價",float("inf"),"元"]]))

    def test_numbers_new_version_no_duplicate_review(self):
        t = Timeline({"2330.TW":{}}, "tw", NOW, {})
        def submit(timeline, n):
            timeline.add("2330", D, "庫藏股", "買回計畫", "觀測站", key="buy",
                         facts=study.buyback_plan({"shares":n}))
        submit(t, 10)
        journal = local_journal(dict(stocks=t.stocks,dates=[D], events=t.finish(),built=t.now), {})
        t2 = Timeline(t.stocks, "tw", NOW+timedelta(hours=1), journal)
        submit(t2, 20)
        ev = t2.finish()
        self.assertEqual(ev[0]["versions"][0]["facts"][0][1],10)
        self.assertEqual(ev[0]["facts"][0][1],20)
        nxt = local_journal(dict(stocks=t.stocks,dates=[D], events=ev,built=t2.now), journal)
        self.assertEqual(len(nxt["review"]),1)
        self.assertEqual(local_journal(dict(stocks=t.stocks,dates=[D], events=ev,built="later"),nxt),nxt)

    def test_not_inference_of_execution(self):
        for m,title,topic,stage in [
                ("tw","本公司新增資金貸與金額","借貸與保證","額度或進度公告"),
                ("tw","董事會決議參與他公司現金增資案","投資與認購","投資相關"),
                ("hk","须予披露交易认购理财产品","投資與認購","投資相關"),
                ("tw","本公司擬辦理現金增資","籌資與轉售","提案"),
                ("tw","董事會決議買回庫藏股","股份回購","決議公告"),
                ("us","424B5 · 申報","籌資與轉售","說明書"),
                ("us","DEF 14A · 委託書","股東表決","委託書文件"),
                ("hk","建议配售新股","籌資與轉售","提案"),
                ("hk","正面盈利预告","財報與展望","業績提示"),
                ("jp","自己株式の取得状況","股份回購","執行進度"),
                ("jp","通期業績予想の修正","財報與展望","預測修訂")]:
            self.assertEqual(study.action(m,entry(title=title)),(topic,stage))

    def test_local_sessions_holiday_quality_overlap(self):
        calendar = pd.bdate_range("2026-12-14", periods=35).strftime("%Y-%m-%d").tolist()
        calendar.remove("2026-12-25")
        close = pd.DataFrame({s:[100.0]*len(calendar) for s in ("NVDA","A","B","C","D","E","F")}, index=calendar)
        volume=close.copy()
        close.loc["2026-12-21":,"NVDA"]=110
        stocks={s:{"ind":"科技"} for s in close}
        volume.loc["2026-12-22","NVDA"]=0
        stocks["A"]["basisCheck"]={"2026-12-21": ["2026-12-22",99]}
        for m in SYM:
            events=[entry(at="17:00"),entry(at="08:00",id="2"),entry(at="",id="3"),
                    entry(date="2026-12-25",at="",id="4")]
            study.annotate(events, stocks, calendar[:16], (close,volume), calendar, m)
            x = events[0]["impact"]
            self.assertEqual((x["base"],x["start"]),(D,"2026-12-21"))
            self.assertEqual(x["post"][0], ["2026-12-21",10,0,6,0,6,2])
            self.assertIsNone(x["post"][1][1])
            self.assertEqual(len(x["post"][2]),1)
            self.assertEqual(events[1]["impact"]["start"],D)
            self.assertEqual(events[2]["impact"]["start"],"2026-12-21")
            self.assertEqual(events[3]["impact"]["start"],"2026-12-28")
            self.assertEqual(x["before"][0],"2026-12-17")
        event = entry(at="09:15")
        study.reaction([event], stocks, calendar, (close, close), calendar, "us")
        self.assertEqual(event["impact"]["start"],D)
        self.assertEqual(event["impact"]["post"][2][1],10)
        study.reaction([event], stocks, calendar, (close, close), calendar, "jp")
        self.assertEqual(event["impact"]["start"],"2026-12-21")


class PublicQuery(unittest.IsolatedAsyncioTestCase):
    async def test_events_command(self):
        client = discord.Client(intents=discord.Intents.none())
        self.addAsyncCleanup(client.close)
        tree = discord.app_commands.CommandTree(client)
        app.register_commands(NS(tree=tree,engine=NS(ready=False)))
        cmd = tree.get_command("events")
        it=NS(command=cmd,user=NS(id=222),response=NS(send_message=AsyncMock(), defer=AsyncMock()),
              followup=NS(send=AsyncMock()))
        with patch.object(app,"_owner_id",return_value="111"):
            self.assertTrue(await tree.interaction_check(it))
        overview = {m: {"study": dict(symbol=s,documents=5,issuers=2,since=D,latest=D,classified=4,revised=2)}
                    for m,s in SYM.items()}
        with patch.object(hub, "public_summary", AsyncMock(return_value=overview)):
            await cmd.callback(it)
            card = it.followup.send.await_args.kwargs["embed"]
            self.assertEqual(len(card.fields), 4)
            self.assertTrue(all("scope=market" in f.value for f in card.fields))
            self.assertTrue(it.followup.send.await_args.kwargs["ephemeral"])
        for mk,s in SYM.items():
            data = dict(stocks={s:{}}, events=[entry(s=s, topic="股份回購", stage="決議公告")])
            before = copy.deepcopy(data)
            with patch.object(hub,"public_book",AsyncMock(return_value=data)) as get:
                for ticker in (s, None):
                    await cmd.callback(it,ticker,mk,"actions")
                    args=it.followup.send.await_args.kwargs
                    self.assertTrue(args["ephemeral"])
                    self.assertFalse(args["allowed_mentions"].everyone)
                    self.assertIn(s,args["embed"].fields[0].name)
                    self.assertIn("event=abc",args["embed"].fields[0].value)
                    self.assertEqual("scope=market"in args["embed"].url,not ticker)
                self.assertEqual(get.await_count,2)
                await cmd.callback(it,"bad/xyz",mk,"docs")
                self.assertEqual(get.await_count,2)
                self.assertTrue(it.response.send_message.await_args.kwargs["ephemeral"])
                self.assertEqual(data,before)


if __name__ == "__main__":
    unittest.main()
