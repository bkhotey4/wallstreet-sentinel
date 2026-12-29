"""Contract checks for public issuer indexes, JP financial statements and HK close supplements."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ["WSB_DATA_DIR"] = tempfile.mkdtemp(prefix="wsb_asia_test_")

import discord
import pandas as pd

from tools import asia_sources as A, asia_update as U
from tools.site_company_events import Timeline
from wsb.bot import app
from wsb.data import company as hub, fullmarket as fm, stocks

D = "2026-12-28"
NOW = datetime(2026, 12, 29, 3, tzinfo=timezone.utc)
SYM = "285A.T"
HK = "0804.HK"
DOC = "140120261228504272"


def report(values, symbol=SYM, ccy="JPY", period="3M"):
    return {"timeseries": {"result": [
        {"meta": {"type": [key], "symbol": [symbol]}, key: [{"currencyCode": ccy, "periodType": period,
         "asOfDate": d, "reportedValue": {"raw": amount}} for d, amount in rows]}
        for key, rows in values.items()]}}


def jp_notice():
    return {"items": [{"Tdnet": {"company_code": "285A0", "title": "会社発表資料", "pubdate": D+" 16:30:00",
                                 "document_url": "https://webapi.yanoshin.jp/rd.php?"+A.TDNET+DOC+".pdf"}}]}


def tencent(rows):
    return {"data": {"hk00804": {"qt": {"hk00804": ["100", "TEST", "00804"]}, "day": rows}}}


class Sources(unittest.TestCase):
    def test_jp_periods_units_and_revisions(self):
        data = {"quarterlyOperatingRevenue": [("2025-09-30", 1e8), ("2026-09-30", 1.5e8)],
                "quarterlyNetIncome": [("2025-09-30", -2e6), ("2026-09-30", 1e6)]}
        out = A.financials(report(data), SYM, D)
        self.assertEqual(out["q"][-1], ["2026-09-30", 150, None, 1, None, None])
        self.assertEqual(A.comparable(out["q"]), {"prior": "2025-09-30", "revenue": 50})
        for args in ({"ccy": "XXX"}, {"period": "6M"}, {"symbol": "7203.T"}):
            self.assertFalse(A.financials(report(data, **args), SYM, D)["q"])
        self.assertFalse(A.financials(report(data), SYM, "2025-01-01")["q"])
        out["fy"] = [["2026-03-31", 300, 3, 1, 2, None]]
        row = {}
        U.merge_financials(row, out, D)
        U.merge_financials(row, {"q": [["2026-09-30", 155, None, None, None, None]]}, D)
        self.assertEqual(row["q"][-1][1:4], [155, None, 1])
        self.assertEqual(row["fy"], out["fy"])
        self.assertFalse(A.comparable([out["fy"][0], out["q"][-1]]))

    def test_jp_reporting_currency(self):
        amounts = {"quarterlyTotalRevenue": [(D, 275e6)]}
        for ccy in ("USD", "MYR"):
            batch = A.financials(report(amounts, ccy=ccy), SYM, D)
            row, stocks = {}, {SYM: {}}
            U.merge_financials(row, batch, D)
            U.merge_financials(row, A.financials(report({"quarterlyNetIncome": [(D, 3e6)]}), SYM, D), D)
            A.add_financials(stocks, {SYM: row}, D)
            finance = stocks[SYM]["jpFinance"]
            self.assertEqual(finance["currency"], ccy)
            self.assertIsNone(finance["q"][0][3])
            summary = hub.jp_summary(stocks[SYM], SYM)
            self.assertIn("百萬 "+ccy, summary)
            self.assertIn("275.00", summary)
            self.assertNotIn("日圓", summary)
        mix = report(amounts)
        mix["timeseries"]["result"].extend(report(amounts, ccy="USD")["timeseries"]["result"])
        self.assertFalse(A.financials(mix, SYM, D)["q"])

    def test_issuer_scope_and_untrusted_links(self):
        record = jp_notice()
        result = list(A.jp_notices(record))
        self.assertEqual(result[0][:4], [SYM, D, "16:30", DOC])
        record["items"][0]["Tdnet"]["document_url"] = "https://malformed.invalid/"+DOC+".pdf"
        self.assertFalse(list(A.jp_notices(record)))
        timeline = Timeline({SYM: {}}, "jp", NOW, {})
        A.disclosures(timeline, result+result)
        self.assertEqual(len(timeline.finish()), 1)
        self.assertEqual(timeline.finish()[0]["sources"][0]["url"], A.TDNET+DOC+".pdf")
        newer = Timeline(timeline.stocks, "jp", NOW, {"events": timeline.finish()})
        result[0][-1] = "訂正 開示内容"
        A.disclosures(newer, result)
        self.assertTrue(newer.finish()[0]["correction"])
        self.assertEqual(len(newer.finish()[0]["versions"]), 1)
        self.assertEqual(U.merge_notices(result, result, NOW.date(), {SYM}), result)
        self.assertFalse(U.merge_notices(result, [], date(2027, 2, 1), {SYM}))

    def test_hk_issuer(self):
        payload = {"data": {"list": [{"art_code": "AN202612181832882763", "notice_date": D, "title": "公司更正",
                   "codes": [{"ann_type": "H", "market_code": "116", "stock_code": "00804"},
                             {"ann_type": "A", "market_code": "0", "stock_code": "00804"}]}]}}
        news = list(A.hk_notices(payload))
        self.assertEqual(len(news), 1)
        self.assertEqual(news[0][0], HK)
        t = Timeline({HK:{}}, "hk", NOW, {})
        A.disclosures(t, news)
        self.assertTrue(t.finish()[0]["correction"])
        with patch.object(U, "get", side_effect=TimeoutError):
            cache = {"news":news, "newsAt":D}
            U.refresh_notices("hk", cache, NOW, {HK}, float("inf"))
        self.assertTrue(cache["partial"])
        self.assertEqual(cache["news"], news)
        self.assertEqual(cache["newsAt"], D)

    def test_hk_candle_and_status(self):
        row = [D,10,12,12,9,25]
        valid = A.bars(tencent([row]), HK, [D])
        self.assertEqual(valid["bars"][D], [12,25,"T"])
        self.assertFalse(A.bars(tencent([row]), "0700.HK", [D]))
        self.assertFalse(A.bars(tencent([row, row]), HK, [D])["bars"])
        self.assertFalse(A.bars(tencent([row]), HK, ["2026-12-24"])["bars"])
        for bad in ([D,10,12,8,4,20], [D,10,12,12,10,-1], [D,0,0,0,0,0]):
            self.assertFalse(A.bars(tencent([bad]), HK, [D])["bars"])
        U.merge_bars(valid, {"bars":{D:[9.8,0,"Y"]}}, [D])
        self.assertEqual(valid["bars"][D], [12,25,"T"])
        rec = [""]*41
        rec[2],rec[30],rec[40] = "00804","2026/12/29 09:20:48","S"
        self.assertEqual(A.status_batch('v_hk00804="'+"~".join(rec)+'";'), {HK:("2026-12-29", True, None)})

    def test_no_cross_basis_splice(self):
        for primary, volume, flag in (("M",55,"R"),("M",0,"N"),("Z",40,"R"),("O",55,"O")):
            rows = {HK:{"qc":primary, "series":[None]}}
            A.supplement(rows,[D],{HK:{"bars":{D:[18.3,volume,"Y"]}}},D)
            self.assertEqual(rows[HK]["qc"], flag)
            self.assertEqual(rows[HK]["series"], [None])
        rows = {HK:{"qc":"M", "series":[None]}}
        A.supplement(rows,[D],{HK:{"haltSeen":D,"bars":{D:[5,0,"Y"]}}},D)
        self.assertEqual(rows[HK]["qc"],"M")
        self.assertNotIn("rawHK",rows[HK])

    def test_conflicting_reference_is_not_counted_as_repaired(self):
        item = {"bars": {D: [5, 45000, "Y"]}}
        U.observe_status(item, ("2026-12-29", False, .25), [D, "2026-12-29"])
        stocks = {HK: {"series":[None], "qc":"M"}}
        A.supplement(stocks, [D], {HK:item}, "2026-12-29")
        self.assertEqual(stocks[HK]["qc"], "B")
        self.assertEqual(stocks[HK]["basisCheck"][D], ["2026-12-29", .25])
        self.assertIsNone(stocks[HK]["series"][0])
        # Keep the mismatch visible if the primary later supplies a zero-volume bar.
        stocks = {HK: {"series":[5.], "qc":"Z"}}
        A.supplement(stocks, [D], {HK:item}, "2026-12-29")
        self.assertEqual(stocks[HK]["qc"], "B")
        self.assertEqual(stocks[HK]["primary"], "Z")

    def test_yahoo_exchange_time(self):
        payload = {"chart":{"result":[{"meta":{"symbol":HK,"currency":"HKD","exchangeTimezoneName":"Asia/Hong_Kong"},
                  "timestamp":[int(datetime.fromisoformat(D+"T01:15:00+00:00").timestamp())],
                  "indicators":{"quote":[{"close":[18.629999],"volume":[0]}]}}]}}
        self.assertEqual(A.yahoo_bars(payload,HK,[D])["bars"][D],[18.63,0,"Y"])
        self.assertFalse(A.yahoo_bars(payload,"0700.HK",[D]))
        self.assertFalse(A.yahoo_bars(payload,HK,[])["bars"])

    def test_early_no_bar_does_not_block_hk_settlement(self):
        close = pd.DataFrame({HK:[14.,15.,16.,17.]},index=pd.to_datetime(["2026-12-21","2026-12-22","2026-12-23","2026-12-24"]))
        day = pd.Timestamp(D)
        epoch = fm.close_epoch("hk",day)
        new = pd.concat([close,pd.DataFrame({HK:[18.]},index=[day])])
        with tempfile.TemporaryDirectory() as tmp, patch.object(fm,"DATA_DIR",Path(tmp)), \
             patch.object(fm,"cfg",return_value={"pause_s":0}), patch.object(fm.time,"time",return_value=epoch+3600), \
             patch.object(stocks,"_download",return_value=(new, new*100)) as download:
            fm.save_prices("hk",close,close*100)
            (Path(tmp)/"fullmarket_nobar_hk.json").write_text(json.dumps({HK:epoch-120}))
            fm.refresh_prices("hk",[HK],day,epoch+3800)
            self.assertEqual(download.call_count,1)
            self.assertEqual(fm.load_prices("hk")[0].iloc[-1][HK],18.)


class Bot(unittest.IsolatedAsyncioTestCase):
    async def test_public_filings(self):
        client=discord.Client(intents=discord.Intents.none())
        self.addAsyncCleanup(client.close)
        tree=discord.app_commands.CommandTree(client)
        app.register_commands(NS(tree=tree,engine=NS(ready=True)))
        cmd=tree.get_command("filings")
        it=NS(command=cmd,user=NS(id=222),response=NS(send_message=AsyncMock(),defer=AsyncMock()),followup=NS(send=AsyncMock()))
        t = Timeline({SYM:{}}, "jp", NOW, {})
        A.disclosures(t,list(A.jp_notices(jp_notice())))
        data={"stocks":{SYM:{"name":"公司","jpFinance":{"q":[[D,500,30,20,10,40]]}}}, "events":t.finish(),"dates":[D]}
        self.assertIn("單季",hub.jp_summary(data["stocks"][SYM], SYM))
        with patch.object(app,"_owner_id",return_value="111"),patch.object(hub,"public_book",AsyncMock(return_value=data)) as get:
            self.assertTrue(await tree.interaction_check(it))
            await cmd.callback(it, "285A", "jp")
            args=it.followup.send.await_args.kwargs
            self.assertTrue(args["ephemeral"])
            self.assertIn(DOC, args["embed"].fields[0].value)
            await cmd.callback(it, "285A.T", "hk")
            self.assertTrue(it.response.send_message.await_args.kwargs["ephemeral"])
            self.assertEqual(get.await_count,1)


if __name__ == "__main__":
    unittest.main()
