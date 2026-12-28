"""The stock lookup is independent of all private data and replies only to its caller."""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

os.environ["WSB_DATA_DIR"] = tempfile.mkdtemp(prefix="wsb_stock_test_")
import discord
from tools import site_stock_calendar as assets
from wsb.bot import app
from wsb.data import kronos_stock as stock


def sample():
    history = [{"day": f"2026-03-{i:02}", "bar": [100, 103, 99, 101]} for i in range(1, 13)]
    points = [{"day": f"2026-03-{i:02}", "bar": [100, 105, 98, 104], "med": 104, "lo": 96, "hi": 110,
               "risk": .125} for i in range(13, 25)]
    points[3]["bar"] = None
    return dict(symbol="2330.TW", market="tw", asof="2026-03-12", ref=101, history=history, points=points)


class StockTest(unittest.IsolatedAsyncioTestCase):
    def test_assets_and_dates(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "stocks"
            assets.publish(dest)
            self.assertIn("Kronos", (dest / "index.html").read_text("utf8"))
            self.assertIn("K 線疊圖", (dest / "index.html").read_text("utf8"))
            for name in ("tracking.mjs", "overlay.mjs", "watch.json"):
                self.assertTrue((dest / name).is_file())
            self.assertFalse(any(p.suffix in {".safetensors", ".py"} for p in dest.iterdir()))
            for graph, digest in json.loads((dest / "manifest.json").read_text())["graphs"].items():
                self.assertEqual(hashlib.sha256((dest / (graph + ".onnx")).read_bytes()).hexdigest(), digest)
            dates = json.loads((dest / "sessions.json").read_text())
            for market in ("tw", "us", "hk", "jp"):
                self.assertEqual(dates[market], sorted(set(dates[market])))
                self.assertGreater(len(dates[market]), 200)
            self.assertNotIn("2026-12-25", dates["us"])
        sessions = assets.sessions({"tw": {"2026": [{"date": "2026-02-17", "open": False}]}}, {"2026-01-01"}, 2026)
        self.assertNotIn("2026-02-17", sessions["tw"])
        self.assertNotIn("2026-01-01", sessions["us"])

    def test_asia_cards(self):
        for sym, mk, ccy in [("0700.HK", "hk", "HKD"), ("7203.T", "jp", "JPY")]:
            card, image = stock.response({**sample(), "symbol": sym, "market": mk})
            try:
                self.assertIn(ccy, card.description)
                self.assertNotIn("USD", card.description)
                self.assertIn(sym, card.url)
                self.assertEqual(image.fp.read(8), b"\x89PNG\r\n\x1a\n")
            finally:
                image.close()

    def test_daily_chart_preserves_forecast_and_distinguishes_replay(self):
        from PIL import Image
        data = sample()
        s = dict(n=0, hits=0, covered=0, mape=None, pending=1, missing=0)
        data["tracking"] = {
            "f": data.copy(), "through": data["asof"], "replay": True, "count": 1,
            "scores": [dict(s, h=h) for h in (1, 5, 12)],
            "summary": dict(n=12, hits=6, covered=8, mape=.043, colors=4, colorN=11),
            "rows": [dict(actual=r["bar"]) for r in data["history"]],
        }
        card, file = stock.response(data)
        self.assertEqual(Image.open(file.fp).size, (1060, 940))
        self.assertIn("歷史回放", card.fields[-1].name)
        self.assertIn("6/12", card.fields[-1].value)
        self.assertIn("待到期 1", card.fields[-2].value)
        self.assertIn("—（0 筆）", card.fields[-2].value)
        self.assertIn("12 個交易日", card.fields[1].name)
        data["tracking"]["replay"] = False
        data["tracking"]["rows"] = [{}] * 12
        data["tracking"]["summary"] = s
        card, _ = stock.response(data)
        self.assertIn("尚無到期樣本", card.fields[-1].value)

    def test_node_isolated(self):
        with patch.object(stock.shutil, "which", return_value="node"), \
             patch.dict(os.environ, {"PRIVATE_DUMMY": "private"}), \
             patch.object(stock.subprocess, "run", return_value=NS(stdout=b'{"error":"missing"}')) as call:
            self.assertEqual(stock.run_model("BRK.B"), {"error": "missing"})
            args, kwargs = call.call_args
            self.assertEqual(len(args[0]), 2)
            self.assertNotIn("PRIVATE_DUMMY", kwargs["env"])
            self.assertEqual(json.loads(kwargs["input"])["input"], "BRK.B")

    async def test_command(self):
        client = discord.Client(intents=discord.Intents.none())
        self.addAsyncCleanup(client.close)
        tree = discord.app_commands.CommandTree(client)
        app.register_commands(NS(tree=tree, engine=None))
        cmd = tree.get_command("kronos")
        self.assertEqual([p.name for p in cmd.parameters], ["market", "symbol", "origin"])
        self.assertFalse(cmd.parameters[1].required)
        it = NS(command=cmd, response=NS(send_message=AsyncMock(), defer=AsyncMock()), followup=NS(send=AsyncMock()))
        self.assertTrue(await tree.interaction_check(it))
        with patch.object(stock, "run_model", return_value=sample()) as model:
            await cmd.callback(it, "TWII", "2330")
            model.assert_not_called()
            self.assertTrue(it.response.send_message.await_args.kwargs["ephemeral"])
            await cmd.callback(it, symbol="2330")
            model.assert_called_once_with("2330", None)
            it.response.defer.assert_awaited_once_with(thinking=True, ephemeral=True)
            reply = it.followup.send.await_args.kwargs
            self.assertTrue(reply["ephemeral"])
            self.assertIn("stocks/?symbol=2330.TW", reply["embed"].url)
            self.assertIn("0%", reply["embed"].footer.text)
            self.assertEqual(reply["file"].fp.read(8), b"\x89PNG\r\n\x1a\n")
            self.assertIn("P10", reply["embed"].fields[0].value)
            self.assertIn("12 個交易日", reply["embed"].fields[1].name)
            await cmd.callback(it, symbol="2330", origin="2026-13-50")
            self.assertIn("YYYY-MM-DD", it.response.send_message.await_args.args[0])
            await cmd.callback(it, symbol="2330", origin="2026-12-24")
            model.assert_called_with("2330", "2026-12-24")
            model.return_value = {"error": "缺少行情"}
            await cmd.callback(it, symbol="NVDA")
            it.followup.send.assert_awaited_with(content="缺少行情", ephemeral=True)
            model.side_effect = OSError("sensitive")
            await cmd.callback(it, symbol="NVDA")
            self.assertNotIn("sensitive", it.followup.send.await_args.kwargs["content"])


if __name__ == "__main__":
    unittest.main()
