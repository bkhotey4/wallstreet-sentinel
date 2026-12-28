"""Four-market search and public intelligence. No external services or Discord sends."""
import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ["WSB_DATA_DIR"] = tempfile.mkdtemp(prefix="wsb_company_test_")
import discord
import pandas as pd
from tools import site_company as H
from tools.site_company_events import Timeline, link
from wsb.analytics import lookup
from wsb.data import company as C
from wsb.data.stock_id import identify, resolve, MARKETS
from wsb.bot import app

NOW = datetime(2026, 12, 28, 10, 30, tzinfo=timezone.utc)
SAMPLES = {"tw": "2330.TW", "us": "NVDA", "hk": "0700.HK", "jp": "7203.T"}


def save(p, obj):
    p.parent.mkdir(exist_ok=True, parents=True)
    p.write_text(json.dumps(obj, ensure_ascii=False), "utf8")


def frames(mk):
    return (pd.DataFrame({SAMPLES[mk]: values}, index=["2026-12-23", "2026-12-24", "2026-12-28"])
            for values in ([10., 11., 12.], [10., 22., 81.]))


class HubTest(unittest.TestCase):
    def test_exchange_resolution_parity(self):
        examples = [
            ("2330", "", "2330.TW", "tw"), ("6488", "", "6488.TWO", "tw"),
            ("0050.TW", "", "0050.TW", "tw"), ("６４８８.tWo", "", "6488.TWO", "tw"),
            ("NVDA", "", "NVDA", "us"), ("brk.b", "", "BRK-B", "us"),
            ("700", "", "0700.HK", "hk"), ("00700.HK", "", "0700.HK", "hk"),
            ("0700", "hk", "0700.HK", "hk"), ("7203.T", "", "7203.T", "jp"),
            ("285A.JP", "", "285A.T", "jp"), ("285A", "jp", "285A.T", "jp"),
            ("7203", "jp", "7203.T", "jp"), ("2330", "tw", "2330.TW", "tw"),
        ]
        for text, venue, s, mk in examples:
            self.assertEqual(resolve(text, {s}, venue), (s, mk))
        for bad in ("../bad", "0000.HK", "12.T", "NVDA;DROP", "X/Y", "NVDA.HK"):
            with self.assertRaises(ValueError):
                identify(bad)
        self.assertRaises(ValueError, identify, "7203.T", "us")
        self.assertEqual(lookup.normalise("7203.T"), ("7203.T", "jp"))
        root = Path(__file__).resolve().parents[1]
        js = """import fs from 'node:fs';import {board,candidates,resolveInput} from './experiments/kronos/stocks/market.mjs';
        const cases=JSON.parse(fs.readFileSync(0,'utf8'));
        for (const [text,m,s,mk] of cases) {
            const options=candidates(resolveInput(text,m));
            if(!options.includes(s)||board(options[0])!==mk)throw Error(text);
        }"""
        subprocess.run(["node", "--input-type=module", "-e", js], input=json.dumps(examples).encode(), cwd=root, check=True)

    def test_quality_and_half_day(self):
        idx = pd.to_datetime(["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28"])
        prices = pd.DataFrame({"0700.HK": [10, None, 11, 12]}, index=idx)
        vol = pd.DataFrame({"0700.HK": [1, 23, 0, None]}, index=idx)
        r = {"0700.HK": {"date": "2026-12-24"}}
        days = ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29"]
        expected = H.expected_sessions(days, "hk", NOW)
        self.assertEqual(expected, days[:-1])
        self.assertNotIn("2026-12-25", expected)
        self.assertEqual(H.expected_sessions(days, "us", NOW), days[:-2])
        counts = H.audit(r, expected, (prices, vol))
        self.assertEqual(r["0700.HK"]["qc"], "OMZV")
        self.assertEqual(r["0700.HK"]["series"], [10, None, 11, 12])
        self.assertTrue(r["0700.HK"]["lag"])
        self.assertEqual(counts[2], {"Z": 1})
        H.audit(r, expected, (pd.DataFrame(), pd.DataFrame()))
        self.assertEqual(r["0700.HK"]["qc"], "UUUU")
        self.assertEqual(H.expected_sessions([], "us", NOW), [])

    def test_versions_duplicate_sources_and_scope(self):
        t = Timeline({"NVDA": {}, "AMD": {}}, "us", NOW, {})
        for i in range(4):
            t.add("NVDA", "2026-12-24", "新聞", "公司甲公布財測", f"報導{i}",
                  f"https://example.org/story?utm_source={i}")
        t.add("AAA", "2026-12-24", "新聞", "不要輸出", "媒體")
        self.assertEqual(len(t.finish()), 1)
        prev = t.finish()[0]
        self.assertEqual(len(prev["sources"]), 4)
        t2 = Timeline(t.stocks, "us", NOW+timedelta(days=1), {"events": t.finish()})
        t2.add("NVDA", "2026-12-24", "新聞", "公司甲更正財測", "報導0", "https://example.org/story", correction=True)
        t2.add("AMD", "2026-12-24", "新聞", "公司甲更正財測", "報導0", "https://example.org/story")
        a = next(e for e in t2.finish() if e["s"] == "NVDA")
        self.assertTrue(a["correction"])
        self.assertEqual(len(a["versions"]), 1)
        self.assertEqual(a["versions"][0]["title"], "公司甲公布財測")
        self.assertNotEqual(a["first"], a["changed"])
        self.assertEqual(len(t2.finish()), 2)
        self.assertFalse(link("javascript:alert(1)"))
        self.assertFalse(link("https://user:pass@example.com/"))

    def test_same_document_and_three_retellings(self):
        t = Timeline({"NVDA": {}}, "us", NOW, {})
        url = "https://www.sec.gov/Archives/edgar/data/3/012345678901234567/report.htm"
        t.add("NVDA", "2026-12-24", "申報", "公司公告全年資本預算上調至 20 億元", "SEC", url)
        for i, addr in enumerate([url+"?utm_source=1", "https://site.org/1", "https://site.org/2"]):
            t.add("NVDA", "2026-12-24", "新聞", "公司公告全年資本預算上調至 20 億元", str(i), addr)
        old = t.finish()
        self.assertEqual((len(old), len(old[0]["sources"]), t.merged), (1, 4, 3))
        old[0]["private"] = "ACCOUNT_PRIVATE"
        t = Timeline(t.stocks, "us", NOW+timedelta(hours=1), {"events":old})
        t.add("NVDA", "2026-12-24", "申報", "更正全年資本預算上調至 25 億元", "SEC", url)
        t.add("NVDA", "2026-12-24", "新聞", "公司公告全年資本預算上調至 20 億元", "2", "https://site.org/2")
        self.assertEqual(len(t.finish()), 1)
        self.assertNotIn("PRIVATE", json.dumps(t.finish()))
        self.assertIn("25", t.finish()[0]["title"])
        self.assertIn("20", t.finish()[0]["versions"][0]["title"])
        self.assertIn("20", old[0]["title"])

    def test_public_projection(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            out, feed, cache = base/"out", base/"research", base/"cache"
            cache.mkdir()
            save(out/"kronos/stocks/sessions.json", {m: ["2026-12-23","2026-12-24","2026-12-28","2026-12-29"] for m in MARKETS})
            for mk,s in SAMPLES.items():
                d = "2026-12-24" if mk=="us" else "2026-12-28"
                save(out/"market"/(mk+".json"), {"asof": d,
                     "cols": ["sym","name","history_asof","px","r1d","rank","private"],
                     "rows": [[s,"Public",d,12,4,1,"ACCOUNT_PRIVATE"],["../BAD","account"]]})
            save(feed/"tw_filings_seed.json", {"events":[{"code":"2330","date":"2026-12-24","key":"1","subject":"公告","desc":"FULL_TEXT_PRIVATE"}]})
            save(out/"filings_radar.json", {"events":[{"sym":"NVDA","date":"2026-12-23","form":"8-K","what":["公告"]}]})
            save(feed/"hkjp_seed.json", {"hk":{"2026-12-24":{"top":[["00700","HK",3200000,400000]]}},
                 "jp":{"2026-12-21":{"end":"2026-12-24","markets":{"All":{"for_inst":[0,0,100000],"for_ind":[0,0,200000]}}}}})
            scores = {"markets":{"tw":{"asof":"2026-12-28","rows":[{"sym":"2330.TW","score":75,"rank":1,"cost":"ACCOUNT_PRIVATE"}]}}}
            for _ in range(2):
                H.publish(out,scores,{},cache=cache,feed=feed,now=NOW,prices=frames)
            status = H.read_obj(out/"intel/index.json")
            for mk,s in SAMPLES.items():
                self.assertEqual(status[mk]["count"],1)
                data = H.read_obj(out/"intel"/(mk+".json"))
                self.assertEqual(list(data["stocks"]), [s])
                self.assertNotIn("PRIVATE", json.dumps(data))
                journal = H.read_obj(cache/f"fullmarket_intel_{mk}.json")
                self.assertNotIn("review", data)
                self.assertTrue(journal["review"])
                fresh = dict(data, built="2026-12-28T14:15:00+00:00")
                self.assertEqual(H.local_journal(fresh, journal)["review"], journal["review"])
                self.assertEqual(len({x["id"] for x in data["events"]}),len(data["events"]))
                self.assertTrue(any(x["kind"]=="行情" for x in data["events"]))
                if mk=="tw":
                    self.assertEqual(data["stocks"][s]["fixed"]["rank"],1)
                    self.assertTrue(any(x["kind"]=="公告" for x in data["events"]))
                if mk=="jp":
                    self.assertIn("+3.0",data["context"][0]["title"])
                    self.assertNotIn("fixed",data["stocks"][s])
                if mk=="hk":
                    self.assertTrue(any("+2.8" in x["title"] for x in data["events"]))

    def test_same_day_only_and_no_false_industry(self):
        rows={"a":dict(ind="港股",r1d=2,date="2026-12-24"),"b":dict(ind="港股",r1d=-2,date="2026-12-24"),
              "c":dict(ind="港股",r1d=91,date="2026-12-23")}
        H.enrich(rows,{},{},"hk")
        self.assertEqual(rows["a"]["marketMedian"], [0,2])
        self.assertNotIn("peer",rows["a"])
        self.assertNotIn("marketMedian",rows["c"])


class Commands(unittest.IsolatedAsyncioTestCase):
    async def test_public_mirror_and_independent_archive(self):
        from unittest.mock import MagicMock
        session = MagicMock()
        timeout = MagicMock()
        timeout.__aenter__.side_effect = C.asyncio.TimeoutError
        good = MagicMock()
        info = {"schema": 1, "market": "hk", "stocks": {}, "dates": [], "events": []}
        reply = MagicMock()
        reply.read = AsyncMock(return_value=json.dumps(info).encode())
        good.__aenter__.return_value = reply
        with patch.dict(C._cache, clear=True):
            session.get.side_effect = [timeout, good]
            self.assertEqual(await C._read(session, "hk", "hub"), info)
            self.assertEqual(await C._read(session, "hk", "hub"), info)
            self.assertEqual([x.args[0] for x in session.get.call_args_list],
                             [C.SITE+"intel/hk.json", "https://bkhotey4.github.io/wallstreet-sentinel/intel/hk.json"])
            session.get.side_effect = [timeout]
            self.assertIsNone(await C._read(session, "hk", "kronos"))
            self.assertEqual(session.get.call_count, 3)

    async def test_all_markets(self):
        client=discord.Client(intents=discord.Intents.none())
        self.addAsyncCleanup(client.close)
        tree=discord.app_commands.CommandTree(client)
        app.register_commands(NS(tree=tree,engine=NS(ready=True)))
        cmd=tree.get_command("stock")
        it=NS(command=cmd,user=NS(id=111),response=NS(send_message=AsyncMock(),defer=AsyncMock()),followup=NS(send=AsyncMock()))
        with patch.object(app,"_owner_id",return_value="111"):
            self.assertTrue(await tree.interaction_check(it))
            it.user.id=222
            self.assertFalse(await tree.interaction_check(it))
            it.user.id=111
        with patch.object(C,"feeds",new_callable=AsyncMock) as fetch, patch.object(lookup,"lookup",new_callable=AsyncMock,return_value={"ok":False}) as lk:
            for mk,s in SAMPLES.items():
                data={"stocks":{s:{"date":"2026-12-24","name":s,"rank":1,"qc":"OM","px":100}},
                      "ranked":5,"events":[],"dates":["2026-12-23","2026-12-24"]}
                fetch.return_value=data,{s:{"status":"GAP"}}
                await cmd.callback(it,s.split(".")[0],mk)
                card=it.followup.send.await_args.kwargs["embed"]
                self.assertIn(s,card.url)
                self.assertIn(MARKETS[mk][1],card.fields[0].value)
                self.assertIn("收盤缺價",card.fields[-1].value)
                self.assertIn("缺價或異常",card.fields[-1].value)
                self.assertLess(len(card),6000)
            self.assertEqual(lk.await_count,3)
            await cmd.callback(it,"7203.T","us")
            self.assertTrue(it.response.send_message.await_args.kwargs["ephemeral"])
            self.assertEqual(fetch.await_count,4)
            it.command=tree.get_command("company")
            it.user.id=222
            self.assertTrue(await tree.interaction_check(it))
            await it.command.callback(it,"7203.T")
            args=it.followup.send.await_args.kwargs
            self.assertTrue(args["ephemeral"])
            self.assertIn("7203.T",args["embed"].url)
            self.assertEqual(lk.await_count,3)


if __name__ == "__main__":
    unittest.main()
