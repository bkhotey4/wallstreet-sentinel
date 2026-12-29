"""Offline Discord delivery tests. Run with python -m tests.test_discord_privacy."""
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

os.environ["WSB_DATA_DIR"] = tempfile.mkdtemp(prefix="wsb_discord_privacy_")

import discord
import pandas as pd

from wsb import morning, store, weekly
from wsb.bot import app, present, slides


def interaction(uid=111):
    it = Mock(spec=discord.Interaction)
    it.user = NS(id=uid, create_dm=AsyncMock())
    it.channel = NS(send=AsyncMock())
    it.guild = object()
    it.extras = {}
    it.response = NS(defer=AsyncMock(), send_message=AsyncMock())
    it.followup = NS(send=AsyncMock(return_value=object()))
    return it


class DiscordPrivacy(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        # Another test can import wsb.store before WSB_DATA_DIR is set. Use an empty
        # in-memory database with the same schema, regardless of import order.
        super().setUpClass()
        connection = sqlite3.connect(":memory:", check_same_thread=False)
        cls.addClassCleanup(connection.close)
        schema = store._C.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        for (statement,) in schema:
            connection.execute(statement)
        isolate = patch.object(store, "_C", connection)
        isolate.start()
        cls.addClassCleanup(isolate.stop)

    async def asyncSetUp(self):
        # Register the real slash commands without logging in or opening a gateway.
        self.client = discord.Client(intents=discord.Intents.none())
        self.tree = discord.app_commands.CommandTree(self.client)
        self.eng = NS(ready=True, stress=None, market=NS(series=lambda t: pd.Series(range(10, 22))))
        app.register_commands(NS(tree=self.tree, engine=self.eng))
        store.kv_set("owner_id", "111")

    async def asyncTearDown(self):
        await self.client.close()

    async def test_command_access_and_private_defer(self):
        for name in ("portfolio", "xray", "stresstest", "command", "brief", "ask", "weekly", "fomc",
                     "earnings", "hedge", "taiwan", "morning", "intel", "calendar", "scorecard", "earnings_week"):
            cmd = self.tree.get_command(name)
            owner, visitor = interaction(), interaction(222)
            owner.command = visitor.command = cmd
            self.assertTrue(await self.tree.interaction_check(owner), name)
            public = name in app.PUBLIC_COMMANDS
            self.assertEqual(await self.tree.interaction_check(visitor), public, name)
            if not public:
                self.assertTrue(visitor.response.send_message.await_args.kwargs["ephemeral"])
            # Stop before any data lookup or AI request.
            for target in ([owner, visitor] if public else [owner]):
                target.response.defer.side_effect = StopAsyncIteration()
                args = {"ask": ["question"], "earnings": ["TEST"]}.get(name, [])
                with self.assertRaises(StopAsyncIteration):
                    await cmd.callback(target, *args)
                target.response.defer.assert_awaited_once_with(thinking=True, ephemeral=target is owner)
                self.assertEqual(present.private_reply(target), target is owner)

    async def test_quote_scope_and_unclaimed_portfolio(self):
        for uid, ai, private in [(111, True, True), (111, False, False), (222, True, False)]:
            it = interaction(uid)
            it.response.defer.side_effect = StopAsyncIteration()
            with self.assertRaises(StopAsyncIteration):
                await self.tree.get_command("quote").callback(it, "TEST", ai)
            self.assertEqual(present.private_reply(it), private)
        admin = interaction(222)
        admin.user.guild_permissions = NS(manage_guild=True)
        with patch.object(app, "_owner_id", return_value=""), patch.dict(app.SETTINGS.raw, portfolio={"enabled": True}):
            self.assertFalse(app.is_owner(admin))

    async def test_photo_and_text_batches_stay_private(self):
        it = interaction()
        await present.defer_reply(it, private=True)
        with patch.object(present, "style", return_value="slides"):
            self.assertTrue(await present.deliver(it, slides=lambda: [b"image"] * 11))
        self.assertEqual([len(c.kwargs["files"]) for c in it.followup.send.await_args_list], [10, 1])
        with patch.object(present, "style", return_value="classic"):
            await present.deliver(it, embeds=lambda: [discord.Embed(title="private")] * 11, text="A" * 4500)
        self.assertGreaterEqual(it.followup.send.await_count, 7)
        self.assertTrue(all(c.kwargs.get("ephemeral") for c in it.followup.send.await_args_list))
        it.channel.send.assert_not_called()

    async def test_expired_private_interaction_never_posts_to_channel(self):
        for status, error in ((404, discord.NotFound), (403, discord.Forbidden), (500, discord.HTTPException)):
            it = interaction()
            await present.defer_reply(it, private=True)
            it.followup.send.side_effect = error(NS(status=status, reason="test"), "test")
            self.assertFalse(await present.deliver(it, content="private"))
            it.channel.send.assert_not_called()
            it.user.create_dm.assert_not_called()
        public = interaction()
        await present.defer_reply(public, private=False)
        public.followup.send.side_effect = discord.NotFound(NS(status=404, reason="test"), "test")
        self.assertTrue(await present.deliver(public, content="market"))
        public.channel.send.assert_awaited_once_with(content="market")

    async def test_slide_render_failure_keeps_embed_private(self):
        it = interaction()
        await present.defer_reply(it, private=True)
        with (patch.object(present, "style", return_value="slides"),
              self.assertLogs(present.log, level="ERROR")):
            self.assertTrue(await present.deliver(it, slides=Mock(side_effect=ValueError("test")),
                                                 embeds=lambda: discord.Embed(title="report")))
        it.followup.send.assert_awaited_once()
        self.assertTrue(it.followup.send.await_args.kwargs["ephemeral"])
        it.channel.send.assert_not_called()

    async def test_identify_recipient_even_without_guild(self):
        allowed = app.Sentinel._private_audience
        owner_dm = NS(recipient=NS(id=111))
        visitor_dm = NS(recipient=NS(id=222))
        group = NS(guild=None, recipients=[owner_dm.recipient, visitor_dm.recipient])
        self.assertTrue(allowed([owner_dm]))
        for targets in [[], [group], [visitor_dm], [owner_dm, group], [owner_dm, visitor_dm]]:
            self.assertFalse(allowed(targets))
        it = interaction()
        it.guild = None
        self.assertFalse(allowed([it]))
        await present.defer_reply(it, private=True)
        self.assertTrue(allowed([it]))
        it.user.id = 222
        self.assertFalse(allowed([it]))

    async def test_public_morning_omits_private_movers_and_earnings(self):
        self.eng.holding_tickers = lambda: ["HIDDEN", "PUBLIC"]
        self.eng.market.sigma_move = lambda t: 5 if t == "HIDDEN" else 2
        self.eng.market.q = lambda t: {"chg_pct": 2, "price": 10}
        self.eng.calendar = NS(events=[])
        reports = [{"symbol": "HIDDEN", "name": "HIDDEN", "mcap": 1, "when": "pre"}]
        with (patch.object(morning.SETTINGS, "names", return_value={"PUBLIC": "PUBLIC"}),
              patch.object(morning, "sectors", return_value=[]),
              patch.object(morning.street, "earnings_on", AsyncMock(return_value=reports)),
              patch.object(morning.context, "build", return_value="context"),
              patch.object(morning.llm, "complete", AsyncMock(return_value=("test", "test"))) as model):
            for private in (True, False):
                facts, _, _ = await morning.morning_call(self.eng, "title", "session", private=private)
                self.assertEqual("HIDDEN" in str(facts), private)
                self.assertEqual("HIDDEN" in model.await_args.args[1], private)
                self.assertEqual(bool(facts["earnings"]), private)
                self.assertEqual(any(m["holding"] for m in facts["movers"]), private)
                self.assertIn("PUBLIC", str(facts))

    async def test_public_week_and_scorecard_omit_holdings(self):
        self.eng.portfolio = {"positions": [{"sym": "HIDDEN", "value_usd": 100}], "beta": 1.3}
        self.eng.playbook = {}
        self.eng.calendar = NS(upcoming=lambda n: [
            {"date": "2026-01-01", "event": "CPI", "type": "macro"},
            {"date": "2026-01-02", "event": "HIDDEN", "type": "earnings"}])
        store.alert_mark("pf_dd:day", "🚨", "HIDDEN", kind="risk")
        store.alert_mark("sigma:HIDDEN:day:1", "🚨", "HIDDEN", kind="risk")
        store.alert_mark("ssi_level_3", "🚨", "SSI", kind="risk")
        self.assertTrue(store.is_private_alert("split:HIDDEN:day"))
        self.assertFalse(store.is_private_alert("sigma:^GSPC:day:1"))
        self.assertEqual([r[4] for r in store.tracked_alerts()], ["SSI"])
        self.assertEqual(len(store.tracked_alerts(include_private=True)), 3)
        for private in (True, False):
            facts = weekly.facts(self.eng, private=private)
            self.assertEqual("HIDDEN" in weekly.facts_text(facts), private)
            self.assertEqual("pf_beta" in facts, private)
            self.assertEqual(facts["alerts_total"], 3 if private else 1)
            self.assertIn("CPI", weekly.facts_text(facts))

    async def test_old_digest_preserves_private_alert_for_owner_retry(self):
        import time
        key = "sigma:PRIVATE_ONLY:day:1"
        entry = {"ts": time.time() - 8000, "s": "⚠️", "t": "private", "d": "data"}
        store.kv_set("alert_digest", {key: entry})
        store.kv_set("alert_pending", {})
        bot = NS(engine=self.eng, _targets=AsyncMock())
        await app.Sentinel._flush_digest(bot)
        bot._targets.assert_not_called()
        self.assertEqual(store.kv_get("alert_digest"), {})
        self.assertEqual(store.kv_get("alert_pending")[key], entry)
        self.assertFalse(store.alert_sent(key))

    async def test_demo_separates_owner_and_channel(self):
        dm, channel = NS(recipient=NS(id=111)), NS(guild=object())
        self.eng.portfolio = {"positions": []}
        bot = NS(engine=self.eng, _targets=AsyncMock(return_value=[dm, channel]),
                 _private_audience=app.Sentinel._private_audience)
        with (patch.object(app, "fetch_chain", AsyncMock(return_value={})),
              patch.object(app.HG, "analyze", return_value={}),
              patch.object(app.SC, "evaluate", return_value={}),
              patch.object(slides, "deck_risk", return_value=["risk"]),
              patch.object(slides, "deck_scorecard", return_value=["scorecard"]),
              patch.object(slides, "deck_portfolio", return_value=["portfolio"]),
              patch.object(slides, "deck_hedge", return_value=["hedge"]),
              patch.object(present, "deliver", AsyncMock()) as deliver):
            await app.Sentinel._demo(bot)
            owner, shared = deliver.await_args_list
            self.assertIs(owner.args[0], dm)
            self.assertIs(shared.args[0], channel)
            self.assertEqual(owner.kwargs["slides"](), ["risk", "portfolio", "hedge", "scorecard"])
            self.assertEqual(shared.kwargs["slides"](), ["risk", "scorecard"])


if __name__ == "__main__":
    unittest.main()
