"""Kronos is public, query-only and independent of the production engine."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ["WSB_DATA_DIR"] = tempfile.mkdtemp(prefix="wsb_shadow_test_")

import discord
from tools import site_kronos
from wsb.bot import app
from wsb.data import kronos_shadow as ks


class ShadowTest(unittest.IsolatedAsyncioTestCase):
    def test_contract_and_stale(self):
        data = ks.load()
        self.assertTrue(ks.valid(data))
        tw = data["markets"]["TWII"]
        mock_row = dict(tw, next="2026-12-28")
        for hour, stale in [(5, False), (6, True)]:
            now = datetime(2026, 12, 28, hour, tzinfo=timezone.utc)
            self.assertEqual(ks.pending("TWII", mock_row, now), stale)
            self.assertFalse(ks.pending("GSPC", mock_row, now))
            self.assertEqual("等待新資料" in ks.format_market("TWII", mock_row, now), stale)
        self.assertFalse(ks.valid(dict(data, weight=0.01)))
        self.assertFalse(ks.valid(dict(data, portfolio={})))
        tw["horizons"]["5"]["med"] = float("nan")
        self.assertFalse(ks.valid(data))
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            self.assertIsNone(ks.load(p))
            (p / "shadow.json").write_text("{", encoding="utf8")
            self.assertIsNone(ks.load(p))

    def test_publish_and_official_comparison(self):
        t = {"kind": "3", "sym": "^TWII", "h": 91, "ens": {"bear": .2, "base": .5, "bull": .3}}
        eng = NS(_fc_memo=("today", {"targets": [t]}))
        before = json.dumps(t)
        with patch("wsb.analytics.ensemble_fc.build", side_effect=AssertionError("must not re-run official predictions")):
            html = site_kronos.banner(eng)
        self.assertIn("悲觀 20%", html)
        self.assertIn("正式權重 0%", html)
        self.assertIn("P10–P90", html)
        self.assertEqual(html.count('class="ks-chart"'), 2)
        self.assertIn('action="./kronos/stocks/"', html)
        self.assertIn('href="./kronos/#TWII-candles"', html)
        self.assertIn('href="./kronos/#GSPC-candles"', html)
        self.assertEqual(before, json.dumps(t))
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)
            site_kronos.publish(p)
            d = p / "kronos"
            self.assertEqual({f.name for f in d.iterdir()}, {"index.html", "scores.csv", "shadow.json", "stocks"})
            self.assertEqual(ks.load(d), ks.load())
            report = (d / "index.html").read_text(encoding="utf-8")
            for m in ks.load()["markets"].values():
                self.assertIn("預測起點 " + m["asof"], report)
            self.assertIn('action="./stocks/"', report)
            self.assertIn("模擬日 K", report)
            self.assertIn("逐日預測和實際收盤報酬", report)
            self.assertNotIn("持倉總值", report)
            self.assertNotIn("data_cache", report)

    async def test_public_command_without_engine_or_network(self):
        client = discord.Client(intents=discord.Intents.none())
        self.addAsyncCleanup(client.close)
        tree = discord.app_commands.CommandTree(client)
        app.register_commands(NS(tree=tree, engine=None))
        cmd = tree.get_command("kronos")
        self.assertEqual([c.value for c in cmd.parameters[0].choices], ["TWII", "GSPC"])
        self.assertFalse(cmd.parameters[0].required)
        for market in (None, "TWII", "GSPC"):
            it = NS(command=cmd, response=NS(send_message=AsyncMock()))
            self.assertTrue(await tree.interaction_check(it))
            await cmd.callback(it, market)
            it.response.send_message.assert_awaited_once()
            embed = it.response.send_message.await_args.kwargs["embed"]
            self.assertEqual(len(embed.fields), 1 if market else 2)
            self.assertIn("0%", embed.footer.text)
            for field in embed.fields:
                self.assertLessEqual(len(field.value), 1024)
                self.assertIn("12 日", field.value)
                self.assertIn("P10", field.value)
                self.assertIn("-candles)", field.value)
                if market:
                    self.assertEqual(field.name, ks.MARKETS[market])
        with patch.object(ks, "load", return_value=None):
            it = NS(command=cmd, response=NS(send_message=AsyncMock()))
            await cmd.callback(it)
            self.assertTrue(it.response.send_message.await_args.kwargs["ephemeral"])


if __name__ == "__main__":
    unittest.main()
