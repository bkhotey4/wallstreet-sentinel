"""Discord layer: slash commands, 24/7 monitor loops, alert engine,
scheduled briefings."""
from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import logging
import math
import os
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

import discord
import numpy as np
import pandas as pd
from discord import app_commands
from discord.ext import commands

from ..ai import context, llm, prompts
from ..config import (ALERT_CHANNEL_ID, BRIEFING_CHANNEL_ID, DATA_DIR,
                      OWNER_USER_ID, SETTINGS)
from ..data import http
from ..health import HEALTH
from ..data.market import fetch_info, fetch_single
from ..engine import Engine
from .. import earnings as ER
from .. import morning as MO
from .. import weekly as WK
from . import tiering as TR
from .. import store
from ..site_trigger import TRIGGER as SITE
from ..analytics import hedge as HG
from ..analytics import personal as PERS
from ..analytics import playbook as PB
from ..analytics import portfolio as PF
from ..analytics import scorecard as SC
from ..analytics.sessions import before_us_open
from ..analytics import watch as WATCH
from ..data import fomc as FOMC
from ..data.options import fetch_chain
from . import command as CMD
from . import econ_push as EP
from . import embeds as E
from . import present as P

log = logging.getLogger("sentinel")
R = SETTINGS["refresh"]
A = SETTINGS["alerts"]


ONE_SHOT_S = 10 * 365 * 86400      # 'never again' cooldown for event-keyed alerts
JOB_RETRY_S = 300                  # a failed scheduled job is retried at most every 5 minutes …
JOB_MAX_TRIES = 4                  # … and the last try delivers even if the AI is still down
JOB_TIMEOUT_S = 900                # hard cap per attempt (LLM budget 480 s + rendering + Discord uploads)
JOB_FINAL = contextvars.ContextVar("job_final", default=True)   # False while a scheduled job may still be retried


class AIUnavailable(RuntimeError):
    pass


@dataclass
class Alert:
    key: str
    severity: str   # "🚨 CRITICAL" | "⚠️ WARNING" | "ℹ️ INFO"
    title: str
    detail: str
    event_ts: Optional[float] = None   # when it happened at the source (filing accepted, halt time, release time)


# event sources whose delivery is tracked in /inbox (key prefix → label)
EVENT_SRC = {"news:": "新聞", "sec:": "SEC 公告", "sec_pf:": "SEC 公告", "halt:": "停牌", "halt_pf:": "停牌", "fed:": "Fed 公告",
             "mops:": "台股重大訊息", "mops_pf:": "台股重大訊息", "push:auction:": "公債標售", "gap:": "盤前盤後跳空", "gap_pf:": "盤前盤後跳空", "iv_pf:": "持股盤中異常", "ipo:": "美股IPO速報", "ipo_pf:": "持股IPO外溢警報"}


def _cov_note(st) -> str:
    return f"\n⚠️ 資料涵蓋僅 {st.coverage * 100:.0f}%，部分指標缺資料，讀數僅供參考。" if st.coverage < 0.7 else ""


def _band_line(name: str, v: dict) -> str:
    """The back-test of the band the gauge sits in now: "this band → x% fell ≥10% within 3 months vs y% normally"."""
    row = next((r for r in v.get("rows") or [] if r.get("now")), None)
    if not row or row.get("p") is None or v.get("base") is None:
        return f"{name}這個區間的歷史回測暫時算不出來；"
    return (f"{name}在這個區間（{row['band']}）時，歷史上美股 3 個月內跌 ≥10% 的比例 {row['p']:.0f}%（{row['n']:,} 天），"
            f"平常 {v['base']:.0f}%；")


def _sec_ts(f: dict) -> Optional[float]:
    """When the filing became public on EDGAR (acceptance time; after-hours filings: the next business day's 06:00 ET)."""
    from ..data.sec import event_ts
    return event_ts(f)


def _sec_title(f: dict) -> str:
    """「SEC：APO 提交 8-K（重大事件：公平揭露資訊、其他事件）」— the 8-K items say what happened."""
    from ..data.sec import items_zh
    what = items_zh(f.get("items") or "") if f.get("form") in ("8-K", "8-K/A") else ""
    return f"SEC：{f['ticker']} 提交 {f['form']}（{f['label']}{'：' + what if what else ''}）"


def _event_src(key: str) -> Optional[str]:
    return next((v for k, v in EVENT_SRC.items() if key.startswith(k)), None)


class Sentinel(commands.Bot):
    def __init__(self) -> None:
        self._started = time.time()
        self._ask_hist: dict = {}
        intents = discord.Intents.default()
        super().__init__(
            command_prefix="!", intents=intents, help_command=None,
            # slash commands usable in servers AND in private messages with the bot
            allowed_contexts=app_commands.AppCommandContext(guild=True, dm_channel=True, private_channel=True),
            allowed_installs=app_commands.AppInstallationType(guild=True, user=True))
        self.engine = Engine()
        E.install_stamps(self.engine)              # every embed / slide shows system time, quote time and data date
        self._tasks: List[asyncio.Task] = []
        self._bg: set = set()                     # strong refs to fire-and-forget tasks (+ error logging)
        self._sending: set = set()                # scheduled jobs currently in progress
        saved = store.kv_get("delivery")
        if isinstance(saved, dict):
            SETTINGS.raw.setdefault("delivery", {}).update(saved)

    # ------------------------------------------------------------------ setup
    async def setup_hook(self) -> None:
        register_commands(self)
        await self.tree.sync()                 # global: works in the server AND in DMs, no duplicates
        self._tasks.append(asyncio.create_task(self._supervisor()))

    async def close(self) -> None:
        for t in self._tasks:
            t.cancel()
        await http.close()
        if getattr(self, "_web", None):
            try:
                await self._web.cleanup()
            except Exception:  # noqa: BLE001
                pass
        await super().close()

    async def on_guild_join(self, guild: discord.Guild) -> None:
        log.info("joined server: %s (%s)", guild.name, guild.id)

    def spawn(self, coro, name: str = "job") -> asyncio.Task:
        t = asyncio.create_task(coro, name=name)
        self._bg.add(t)

        def _done(task: asyncio.Task) -> None:
            self._bg.discard(task)
            if not task.cancelled() and task.exception():
                log.error("background job %s failed", name, exc_info=task.exception())
        t.add_done_callback(_done)
        return t

    async def on_ready(self) -> None:
        # remove guild-scoped command copies left by older versions (they showed every command twice)
        for g in self.guilds:
            if not store.kv_get(f"guild_cmds_cleaned:{g.id}"):
                try:
                    self.tree.clear_commands(guild=g)
                    await self.tree.sync(guild=g)
                    store.kv_set(f"guild_cmds_cleaned:{g.id}", True)
                    log.info("cleared duplicate guild commands in %s", g.name)
                except Exception as e:  # noqa: BLE001
                    log.warning("guild command cleanup failed: %s", e)
        log.info("Logged in as %s (%s) — in %d server(s): %s", self.user, self.user.id if self.user else "?",
                 len(self.guilds), ", ".join(g.name for g in self.guilds) or "NONE（請先邀請 bot 進伺服器，否則無法私訊）")
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching,
                                                             name="全球市場 24/7"))

    # ------------------------------------------------------------ channels
    async def _channel(self, kind: str) -> Optional[discord.abc.Messageable]:
        cid = store.kv_get(f"{kind}_channel") or (ALERT_CHANNEL_ID if kind == "alerts" else BRIEFING_CHANNEL_ID) \
            or store.kv_get("alerts_channel") or ALERT_CHANNEL_ID
        if not cid:
            return None
        ch = self.get_channel(int(cid))
        if ch is None:
            try:
                ch = await self.fetch_channel(int(cid))
            except Exception:  # noqa: BLE001
                return None
        return ch

    async def _owner_dm(self) -> Optional[discord.abc.Messageable]:
        uid = store.kv_get("owner_id") or OWNER_USER_ID
        if not uid:
            return None
        try:
            u = self.get_user(int(uid)) or await self.fetch_user(int(uid))
            return u.dm_channel or await u.create_dm()
        except Exception as e:  # noqa: BLE001
            log.warning("cannot open DM with owner: %s", e)
            return None

    @staticmethod
    def _all_dm(targets) -> bool:
        # Group conversations also have no guild. Only a one-to-one channel has a recipient.
        return bool(targets) and all(getattr(t, "recipient", None) is not None
                                     and getattr(t, "guild", None) is None for t in targets)

    @staticmethod
    def _private_audience(targets) -> bool:
        """Personalize only for the configured owner, including ephemeral slash replies."""
        owner = _owner_id()
        if not owner or not targets:
            return False
        for t in targets:
            if isinstance(t, discord.Interaction):
                if not P.private_reply(t) or str(t.user.id) != owner:
                    return False
            elif not Sentinel._all_dm([t]) or str(getattr(t.recipient, "id", None)) != owner:
                return False
        return True

    async def _targets(self, kind: str, critical: bool = False) -> List[discord.abc.Messageable]:
        """Where to deliver: the configured channel and/or the owner's private messages."""
        D = SETTINGS.get("delivery", {})
        out: List[discord.abc.Messageable] = []
        ch = await self._channel(kind)
        if ch:
            out.append(ch)
        mode = D.get("dm_alerts", "critical") if kind == "alerts" else ("all" if D.get("dm_briefings", True) else "none")
        want_dm = mode == "all" or (mode == "critical" and critical) or not out   # no channel → DM fallback
        if want_dm:
            dm = await self._owner_dm()
            if dm and all(getattr(t, "id", None) != getattr(dm, "id", -1) for t in out):
                out.append(dm)
        return out

    # ------------------------------------------------------------ loops
    async def _every(self, name: str, seconds: float, fn: Callable[[], Awaitable[None]],
                     first_delay: float = 0) -> None:
        await asyncio.sleep(first_delay)
        limit = min(max(2 * seconds, 300), 1800)      # a hung round must not freeze this loop (5–30 min cap)
        while not self.is_closed():
            t0 = time.time()
            try:
                await asyncio.wait_for(fn(), limit)
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError:
                log.warning("loop %s timed out after %.0fs (abandoned this round, continuing)", name, limit)
            except Exception:  # noqa: BLE001
                log.exception("loop %s crashed (continuing)", name)
            await asyncio.sleep(max(5.0, seconds - (time.time() - t0)))

    async def _supervisor(self) -> None:
        await self.wait_until_ready()
        self._tasks.append(asyncio.create_task(self._every("heartbeat", 60, self._heartbeat, 0)))
        # scheduler starts immediately (it waits for engine.ready itself) so a restart never skips a briefing
        self._tasks.append(asyncio.create_task(self._every("briefings", 30, self._briefing_tick, 10)))
        self._tasks.append(asyncio.create_task(self._every("rules_daily", 300, self._rules_daily, 120)))
        log.info("bootstrapping data engine…")
        try:
            await self.engine.bootstrap()
        except Exception:  # noqa: BLE001
            log.exception("bootstrap partially failed")
        log.info("engine ready: %s", self.engine.stress.score if self.engine.stress else "no stress yet")
        eng = self.engine
        extra = eng.holding_tickers

        async def quotes():
            await eng.market.refresh_quotes(list(dict.fromkeys(extra() + store.palert_tickers())))
            await eng.recompute()
            try:
                await self._run_alerts(self._market_alerts())
            except Exception:  # noqa: BLE001
                log.exception("market alerts failed")
            try:
                await self._check_price_alerts()
            except Exception:  # noqa: BLE001
                log.exception("price alerts failed")

        async def history():
            # rebuild when due, or keep retrying every 10 min if the history is missing/too short
            if eng.market.history_is_stale() or len(eng.market.history) < 300:
                await eng.market.refresh_history(extra())

        async def fred():
            await eng.fred.refresh()

        async def crypto():
            await eng.crypto.refresh()

        async def news_alerts(fresh=None):
            if not A.get("news_alerts", False):            # headlines can exaggerate: no push alerts from news by default
                return
            # every story of the last 6 h is a candidate (not only those first seen this round): the key is marked only
            # once delivered, so a failed send, a mute window or the per-round cap of 4 leaves it queued for next round
            recent = time.time() - 6 * 3600
            cand = sorted((n for n in eng.news.items if n.score >= A["news_score"] and n.ts >= recent),
                          key=lambda n: (n.score, n.ts), reverse=True)
            await self._run_alerts([
                Alert(f"news:{n.uid}", "⚠️ WARNING" if n.score < A["news_score"] + 4 else "🚨 CRITICAL",
                      f"情報：{n.title[:180]}", f"來源 {n.source}（{n.outlets} 個獨立媒體）· 風險分數 {n.score} · 關鍵字 {', '.join(n.hits)}\n{n.link}",
                      n.ts or None)
                for n in cand], limit=4)

        async def news():
            await eng.news.refresh()
            await news_alerts()                            # facts first: the alert never waits for the AI reading
            try:
                await eng.news_ai.classify(eng.news.items)     # AI reads only headlines it has not seen
            except Exception:  # noqa: BLE001
                log.exception("news AI classify failed")

        async def options():
            await eng.options.refresh()
            await self._run_alerts(self._gamma_alerts())

        async def sec_process(fresh=None):
            from datetime import date as _date
            cutoff = (_date.today() - timedelta(days=3)).isoformat()
            # every filing of the last 3 days is a candidate (not only those first seen this round): the alert key is
            # marked only once delivered, so a failed send, a mute window or the cap of 6 per round leaves it queued
            rec = [f for f in (eng.sec.recent or []) + list(fresh or []) if f.get("date", "") >= cutoff]
            rec = list({f["acc"]: f for f in rec}.values())
            important = {"8-K", "6-K", "SC 13D", "SCHEDULE 13D", "S-1", "S-3", "424B5", "NT 10-Q", "NT 10-K", "4"}
            rank = {"NT 10-K": 0, "NT 10-Q": 0, "8-K": 1, "6-K": 1, "SC 13D": 2, "SCHEDULE 13D": 2, "S-1": 3, "S-3": 3, "424B5": 3}
            held = set(eng.holding_tickers())
            # insider Form 4s and earnings notes stay for holdings; watchlist names alert on material events only
            cand = sorted((f for f in rec if f["form"] in important and not f.get("earnings")
                           and (f["form"] != "4" or f["ticker"] in held)),
                          key=lambda f: f.get("accepted") or f["date"], reverse=True)
            cand.sort(key=lambda f: rank.get(f["form"], 9))            # late-filing warnings and 8-Ks first, newest first
            await self._run_alerts([
                # a holding's filing names the holding → owner DM only (sec_pf:); one already sent as sec: is not resent
                Alert(f"{'sec_pf' if f['ticker'] in held else 'sec'}:{f['url']}", "ℹ️ INFO", _sec_title(f),
                      f"{(f.get('accepted') or f['date'])} {f.get('desc') or ''}\n{f['url']}", _sec_ts(f))
                for f in cand if not store.alert_sent(f"sec:{f['url']}")], limit=6)
            pend = store.kv_get("earn_pending", []) or []                 # not sent earlier → retried on later rounds
            cands = {x["acc"]: x for x in pend + [x for x in rec if x.get("earnings") and x["ticker"] in held]}
            week = (_date.today() - timedelta(days=7)).isoformat()
            live = [x for x in cands.values() if not store.kv_get(f"earn_done:{x['acc']}")
                    and (store.kv_get(f"earn_txt:{x['acc']}") or int(store.kv_get(f"earn_try:{x['acc']}", 0) or 0) < 3)]
            for f in live[:3]:                                   # given-up notes never hold one of the 3 slots
                key = f"earn_txt:{f['acc']}"
                try:
                    txt = store.kv_get(key)                        # analysed before but not delivered → reuse the text
                    if not txt:
                        tries = int(store.kv_get(f"earn_try:{f['acc']}", 0) or 0)
                        if tries >= 3:                             # the AI failed 3 times: give up (no endless retry)
                            continue
                        store.kv_set(f"earn_try:{f['acc']}", tries + 1)
                        txt = await ER.analyze_release(eng, f)
                        store.kv_set(key, txt)
                    dm = await self._owner_dm()
                    if not dm or not await P.deliver(dm, text=txt, title=f"{f['ticker']} 財報快評"):
                        raise RuntimeError("no owner DM reachable" if not dm else "DM not delivered")
                    store.kv_set(f"earn_done:{f['acc']}", True)   # done only after it was analysed AND delivered
                    store.kv_set(key, None)
                    pend = [x for x in pend if x.get("acc") != f["acc"]]
                except Exception as e:  # noqa: BLE001
                    log.warning("earnings note for %s not delivered yet (%s); kept for retry", f.get("ticker"), e)
                    if all(x.get("acc") != f["acc"] for x in pend):
                        pend.append({k: v for k, v in f.items() if isinstance(v, (str, int, float, bool, type(None)))})
            # keep a pending note while it is under a week old and either analysed (send retries) or still analysable
            pend = [x for x in pend if x.get("date", "") >= week and not store.kv_get(f"earn_done:{x.get('acc')}")
                    and (store.kv_get(f"earn_txt:{x.get('acc')}") or int(store.kv_get(f"earn_try:{x.get('acc')}", 0) or 0) < 3)]
            store.kv_set("earn_pending", pend[-10:])

        async def sec():
            # holdings + an independent watchlist (names we follow without owning them)
            watch = list(dict.fromkeys(extra() + [str(t).upper() for t in (SETTINGS.get("sec_watch") or [])]))
            await sec_process(await eng.sec.refresh([t for t in watch if "." not in t]))

        async def official():
            await eng.events.refresh()
            await self._run_alerts(self._official_alerts(), limit=10)
            await self._auction_fast_lane()

        async def taiwan():
            await eng.taiwan.refresh()

        async def ext_gap():
            from ..data import extended as XT
            if not A.get("ext_gap", True) or not XT.us_ext_session():
                return
            syms = self._ext_symbols()
            await self._run_alerts(self._ext_gap_alerts(await XT.fetch(syms)))

        async def holdings_iv():
            from ..data import intraday as IV
            syms = [s for s in eng.holding_tickers() if not s.startswith("^")][:40]
            if not A.get("holdings_iv", True) or not syms:
                return
            await self._run_alerts(self._holdings_iv_alerts(await IV.fetch(syms)))

        async def tw_etf():
            from ..data import tw_etf as TE
            await TE.refresh()
            if A.get("tw_etf", True):
                await self._run_alerts(self._tw_etf_alerts())

        async def cal():
            await eng.calendar.refresh(extra())
            await self._run_alerts(self._liquidity_alerts())
            for rec in await ER.upcoming_previews(eng, days=2):
                txt = await ER.preview_text(eng, rec)
                for t in [d for d in [await self._owner_dm()] if d]:
                    await P.deliver(t, slides=lambda r=rec: P.v_earnings_preview(eng, r),
                                    embeds=lambda r=rec: E.earnings_preview(eng, r),
                                    text=txt, title=f"{rec['ticker']} 財報前預告")

        async def fomc():
            await self.fomc_tick()

        async def extras():
            await eng.refresh_extras()
            try:
                await self._run_alerts(self._extras_alerts())
            except Exception:  # noqa: BLE001
                log.exception("extras alerts failed")
            try:
                await self._run_alerts(self._stability_alerts())
            except Exception:  # noqa: BLE001
                log.exception("stability alerts failed")

        async def econ():
            await EP.tick(self)

        async def backup():
            path = await asyncio.to_thread(store.backup, int(SETTINGS.get("backup", {}).get("keep", 7)))
            if path:
                log.info("daily db backup → %s", path)
            HEALTH.ok("db_backup", 1, every=86400)

        async def ipo_radar_tick():
            try:                                    # 12-20: read SEC's latest S-1／F-1／424B4 first (the site build alone was once a day)
                from ..data import ipo_data as IPD
                got = await asyncio.wait_for(IPD.refresh_fast(), 120)
                if got.get("read"):
                    log.info("ipo fast: %d filings, %d companies updated", got["seen"], got["read"])
            except Exception as e:  # noqa: BLE001
                log.info("ipo fast refresh: %s", e if str(e) else type(e).__name__)
            try:
                from ..analytics import ipo_radar as IR
                ipo_alerts = await asyncio.to_thread(IR.check_new_alerts)     # every 5 minutes now: keep the loop free
                if ipo_alerts:
                    await self._run_alerts(ipo_alerts)
            except Exception:  # noqa: BLE001
                log.exception("ipo radar check failed")

        try:
            from .. import web as _web
            self._web = await _web.start(eng)
        except Exception:  # noqa: BLE001
            log.exception("web dashboard failed to start")

        async def site_hourly():
            """Backup for GitHub's own half-hourly schedule (which also runs while this PC is off): dispatch only
            when no build has started recently, so the two never cancel each other."""
            if SITE.enabled:
                skip = float(SETTINGS.get("site_trigger", {}).get("scheduled_skip_if_started_minutes", 25))
                if await SITE.started_recently(skip):
                    log.info("site scheduled: a build started within %.0f min, skipped", skip)
                    return
                ok, m = await SITE.dispatch("scheduled", fast=False)
                log.info("site scheduled: %s", m)

        async def site_token_check():
            """DM the owner before the GitHub token expires (30/14/7/1 days, once each) and when it has failed."""
            if not SITE.token:
                return
            exp, err = await SITE.token_expiry()
            if err:
                key = f"site_token:fail:{datetime.now(timezone.utc):%Y%m%d}"
                if "401" in err and not store.kv_get(key):
                    store.kv_set(key, True)
                    dm = await self._owner_dm()
                    if dm:
                        await self._safe_send(dm, content="⚠️ 網站重建用的 GitHub token 已失效（HTTP 401）。網站退回 GitHub 自己的排程（每天僅 3–5 次）。"
                                              "請到 GitHub → Settings → Developer settings → Fine-grained tokens 重新產生，貼到 wallstreet_bot\\.env 的 GITHUB_SITE_TOKEN，再 /restart。")
                return
            if exp is None:
                HEALTH.ok("site_token", 1, every=86400)         # no expiration
                return
            days = (exp - datetime.now(timezone.utc)).total_seconds() / 86400
            HEALTH.ok("site_token", int(max(days, 0)), every=86400)
            stage = SITE.expiry_stage(days)
            if not stage:
                return
            key = f"site_token:{exp:%Y%m%d}:{stage}"
            if store.kv_get(key):
                return
            store.kv_set(key, True)
            dm = await self._owner_dm()
            if dm:
                when = "已於" if stage == "expired" else f"將於 {days:.0f} 天後（"
                await self._safe_send(dm, content=f"🔑 網站重建用的 GitHub token {when}{exp.astimezone(E.TZ):%Y-%m-%d %H:%M}{'' if stage == 'expired' else '）'}到期。"
                                      "到期後網站只剩 GitHub 自己的排程（每天 3–5 次）。\n"
                                      "續期 3 分鐘：GitHub → Settings → Developer settings → Fine-grained tokens → 該 token → Regenerate token，"
                                      "把新值貼到 wallstreet_bot\\.env 的 GITHUB_SITE_TOKEN，再 /restart。")

        async def site_watch():
            """The site stopped updating (e.g. a GitHub Actions/Pages outage): DM the owner once, rebuild as soon as
            GitHub reports all clear, and DM again when the site is fresh."""
            if not SITE.enabled:
                return
            cfg = SETTINGS.get("site_trigger", {})
            age, alive = await SITE.last_success_age()
            incident, reachable = await SITE.github_incident()
            if not reachable:
                incident = "GitHub 狀態頁無法連線"                  # unknown → don't treat as "all clear"
            dec = SITE.watch_decision(age, incident, alive, store.kv_get("site_watch"),
                                      float(cfg.get("stale_alert_minutes", 60)), float(cfg.get("retry_minutes", 30)))
            store.kv_set("site_watch", dec["state"])
            if dec["dispatch"]:
                ok, m = await SITE.dispatch("outage recovery", fast=False, force=True)
                log.info("site watch: GitHub clear, rebuild: %s", m)
            if not (dec["alert"] or dec["recovered"]):
                return
            dm = await self._owner_dm()
            if not dm:
                return
            if dec["alert"]:
                why = f"GitHub 目前異常：{incident}" if incident else "GitHub 狀態正常，可能是建置失敗或排隊"
                await self._safe_send(dm, content=f"⚠️ 網站已 {age:.0f} 分鐘沒有更新成功。{why}。\n"
                                      "不用手動處理：GitHub 一恢復我會自動重新建置，網站更新後會再通知你。")
            else:
                await self._safe_send(dm, content=f"✅ 網站已恢復更新（{datetime.now(E.TZ):%m-%d %H:%M}）。"
                                      "開著的網頁會自動載入新版，不用手動重新整理。")

        loops = [
            ("site_token", 24 * 3600, site_token_check, 240),
            ("site_watch", int(SETTINGS.get("site_trigger", {}).get("watch_minutes", 10)) * 60, site_watch, 300),
            ("site_build", int(SETTINGS.get("site_trigger", {}).get("hourly_minutes", 60)) * 60, site_hourly, 180),
            ("backup", 6 * 3600, backup, 120),
            ("econ", 60, econ, 180),                  # 財經數據公布前提醒／公布後解讀／科技財報結果
            ("extras", 3600, extras, 900),            # 個股評分／美債標售／13F／內部人／暗池（各自依設定間隔才真的重抓）
            ("fomc", 1200, fomc, 300),
            ("quotes", R["quotes"], quotes, R["quotes"]),
            ("history", 600, history, 600),
            ("fred", R["fred"], fred, R["fred"]),
            ("crypto", R["crypto"], crypto, R["crypto"]),
            ("news", R["news"], news, 5),
            ("options", R["options_gamma"], options, R["options_gamma"]),
            ("sec", R["sec"], sec, 30),
            ("official", R.get("official_events", 120), official, 45),
            ("calendar", R["calendar"], cal, R["calendar"]),
            ("tw_etf", R.get("tw_etf", 1800), tw_etf, 600),
            ("ext_gap", R.get("ext_gap", 300), ext_gap, 60),
            ("holdings_iv", R.get("holdings_iv", 300), holdings_iv, 90),
            ("taiwan", SETTINGS.get("taiwan", {}).get("refresh_seconds", 7200), taiwan,
             SETTINGS.get("taiwan", {}).get("refresh_seconds", 7200)),
            ("ipo_radar", R.get("ipo_radar", 300), ipo_radar_tick, 180),
        ]
        # items that arrived while the bot was down / bootstrapping are handled once (freshness-filtered)
        try:
            await news_alerts(getattr(eng.news, "last_fresh", []))
            await sec_process(getattr(eng.sec, "last_fresh", []))
        except Exception:  # noqa: BLE001
            log.exception("bootstrap news/SEC processing failed")
        for name, sec_, fn, delay in loops:
            self._tasks.append(asyncio.create_task(self._every(name, sec_, fn, delay)))

    async def _dump(self) -> None:
        """Local trigger (dump.flag): write the live analysis state to data_cache/dump_*.{txt,json} for offline review."""
        eng = self.engine
        try:
            (DATA_DIR / "dump_datapack.txt").write_text(context.build(eng, "full"), encoding="utf-8")
            st = eng.stress
            state = {"asof": datetime.now().isoformat(timespec="seconds"),
                     "portfolio": eng.portfolio, "odds": eng.odds, "regime": eng.regime,
                     "stress": ({"score": st.score, "label": st.label, "blocks": st.blocks, "chg_1d": st.chg_1d,
                                 "chg_5d": st.chg_5d, "chg_20d": st.chg_20d, "pctile": st.pctile_all,
                                 "coverage": st.coverage,
                                 "components": {c.id: {"score": c.score, "z": c.z, "raw": c.raw, "asof": c.asof, "status": c.status}
                                                for c in st.components}} if st else None),
                     "fred": {sid: {"n": int(len(x)), "first": str(x.index.min().date()) if len(x) else None,
                                    "last": str(x.index.max().date()) if len(x) else None}
                             for sid, x in eng.fred.series.items()},
                     "quotes": {k: v for k, v in eng.market.quotes.items()},
                     "returns": eng.market.returns_table(list(eng.market.quotes.keys()))}
            (DATA_DIR / "dump_state.json").write_text(json.dumps(state, ensure_ascii=False, default=str, indent=1), encoding="utf-8")
            log.info("dump.flag → wrote dump_datapack.txt / dump_state.json")
        except Exception:  # noqa: BLE001
            log.exception("dump failed")

    async def _probe(self) -> None:
        """Diagnostics: fetch URLs listed in data_cache/probe_urls.txt ('name|url') → data_cache/probe/<name>.txt"""
        src = DATA_DIR / "probe_urls.txt"
        outdir = DATA_DIR / "probe"
        outdir.mkdir(exist_ok=True)
        if not src.exists():
            return
        for line in src.read_text(encoding="utf-8").splitlines():
            if "|" not in line:
                continue
            name, url, *ua = [x.strip() for x in line.split("|", 2)]
            try:
                hdr = {"Accept": "application/json, text/html, */*"}
                if ua and ua[0]:
                    hdr["User-Agent"] = ua[0]
                elif "sec.gov" in url:                     # SEC fair-access policy: declared User-Agent required
                    from ..config import SEC_USER_AGENT
                    hdr["User-Agent"] = SEC_USER_AGENT
                txt = await http.get(url, kind="text", timeout=30, retries=1, headers=hdr)
                (outdir / f"{name}.txt").write_text(txt[:400000], encoding="utf-8")
            except Exception as e:  # noqa: BLE001
                (outdir / f"{name}.txt").write_text(f"ERROR {type(e).__name__}: {e}", encoding="utf-8")
        log.info("probe done")

    async def _check_price_alerts(self) -> None:
        OPS = {"above": ("價格高於", lambda p, c, v: p >= v), "below": ("價格低於", lambda p, c, v: p <= v),
               "up_pct": ("單日漲幅達", lambda p, c, v: c is not None and c >= v),
               "down_pct": ("單日跌幅達", lambda p, c, v: c is not None and c <= -abs(v))}
        for aid, uid, t, op, val, note, *_ in store.palert_list():
            q = self.engine.market.q(t)
            if not q or op not in OPS:
                continue
            label, fn = OPS[op]
            if not fn(q["price"], q.get("chg_pct"), val):
                continue
            unit = "%" if op.endswith("pct") else ""
            title = f"價格警示觸發：{t} {label} {val:g}{unit}"
            detail = f"現價 {q['price']:.4g}（今日 {(q.get('chg_pct') or 0):+.2f}%）" + (f"｜備註：{note}" if note else "")
            try:
                u = self.get_user(int(uid)) or await self.fetch_user(int(uid))
                dm = u.dm_channel or await u.create_dm()
                await P.deliver(dm, slides=lambda: _S().deck_alert("價格警示", [("⚠️ WARNING", title, detail)],
                                                                   self.engine.stress.score if self.engine.stress else None),
                                embeds=lambda: discord.Embed(title=title, description=detail, color=0xF39C12))
                store.palert_fire(aid)                 # only after the DM went out
                log.info("price alert #%s fired for %s", aid, uid)
            except Exception as e:  # noqa: BLE001
                n = int(store.kv_get(f"palert_fail:{aid}", 0) or 0) + 1
                store.kv_set(f"palert_fail:{aid}", n)
                if n >= 10:                                   # DMs closed / user gone → stop retrying every 2 minutes
                    store.palert_fire(aid)
                    log.warning("price alert #%s disabled after %d failed DMs: %s", aid, n, e)
                else:
                    log.warning("price alert DM failed (%d/10): %s", n, e)

    async def _demo(self) -> None:
        eng = self.engine
        targets = await self._targets("briefings")
        from . import slides as S
        log.info("demo → style=%s", P.style())
        for t in targets:
            private = self._private_audience([t])
            hres = None
            if private:
                chains = {}
                for u in ("SPY", "QQQ"):
                    try:
                        chains[u] = await fetch_chain(u)
                    except Exception as ex:  # noqa: BLE001
                        log.warning("demo chain %s failed: %s", u, ex)
                hres = HG.analyze(eng.portfolio, chains, eng.stress.score if eng.stress else None) if chains else {"error": "CBOE 無資料"}
            sres = SC.evaluate(store.tracked_alerts(365, include_private=private), eng.market.series("^GSPC"))

            def deck(private=private, sres=sres, hres=hres):
                pages = S.deck_risk(eng, ("overview", "blocks", "markets", "trend", "crash"))
                if private:
                    pages = pages + S.deck_portfolio(eng) + S.deck_hedge(eng, hres)
                return pages + S.deck_scorecard(eng, sres)

            await P.deliver(t, content="## 新版投影片呈現示範", slides=deck)

    async def _heartbeat(self) -> None:
        flag = DATA_DIR / "restart.flag"
        if flag.exists():                      # graceful restart request (watchdog relaunches us)
            log.info("restart.flag found → exiting for restart")
            flag.unlink(missing_ok=True)
            logging.shutdown()                 # flush logs; don't await close() (it would cancel this task)
            os._exit(0)
        ff_ = DATA_DIR / "fomc.flag"
        if ff_.exists() and self.engine.ready:
            ff_.unlink(missing_ok=True)
            self.spawn(self.fomc_tick(force=True), "fomc_flag")
        wf_ = DATA_DIR / "weekly.flag"
        if wf_.exists() and self.engine.ready:
            wf_.unlink(missing_ok=True)
            self.spawn(self.send_weekly(await self._targets("briefings")), "weekly_flag")
        tb = DATA_DIR / "testbrief.flag"
        if tb.exists() and self.engine.ready:  # local trigger: send a test briefing to all targets
            tb.unlink(missing_ok=True)
            targets = await self._targets("briefings")
            log.info("testbrief.flag → sending to %d target(s)", len(targets))
            self.spawn(self.send_briefing(targets, "連線測試簡報", "us_pre"), "testbrief")
        for fname, coro in (("morning.flag", lambda tg: self.send_morning(tg, "華爾街晨會簡報", "即時")),
                            ("taiwan.flag", lambda tg: self.send_taiwan(tg)),
                            ("earnboard.flag", lambda tg: self.send_earnings_board(tg))):
            fl = DATA_DIR / fname
            if fl.exists() and self.engine.ready:
                fl.unlink(missing_ok=True)
                tg = await self._targets("briefings")
                log.info("%s → %d target(s)", fname, len(tg))
                self.spawn(coro(tg), fname)
        dp = DATA_DIR / "dump.flag"
        if dp.exists() and self.engine.ready:
            dp.unlink(missing_ok=True)
            self.spawn(self._dump(), "dump")
        pr = DATA_DIR / "probe.flag"
        if pr.exists():
            pr.unlink(missing_ok=True)
            self.spawn(self._probe(), "probe")
        demo = DATA_DIR / "demo.flag"
        if demo.exists() and self.engine.ready:  # local trigger: live demo of hedge + scorecard
            demo.unlink(missing_ok=True)
            self.spawn(self._demo(), "demo")
        st = self.engine.stress
        payload = json.dumps({"ts": time.time(), "iso": datetime.now().isoformat(timespec="seconds"),
                              "ssi": st.score if st else None, "ready": self.engine.ready,
                              "quotes_ts": getattr(self.engine.market, "quotes_ts", 0) or None,
                              "recompute_ts": getattr(self.engine, "recompute_ts", 0) or None})
        for attempt in range(4):                    # Windows: the watchdog/antivirus may hold the file for a moment
            try:
                (DATA_DIR / "heartbeat.json").write_text(payload, encoding="utf-8")
                break
            except PermissionError:
                if attempt == 3:
                    log.warning("heartbeat.json locked, skipped this beat")
                else:
                    await asyncio.sleep(0.5)

    # ------------------------------------------------------------ alert rules
    def _canary_alerts(self) -> List[Alert]:
        """One alert when a light ENTERS red.  It re-arms only after the light is back to green (not just yellow),
        so a light hovering around the red line, or staying red for weeks, does not repeat every day."""
        out = []
        if not A.get("canary_alerts", True):
            return out
        for r in (getattr(self.engine, "canary", None) or {}).get("rows", []):
            st, k = r.get("state"), f"canary_armed:{r['id']}"
            if st not in ("ok", "watch", "alert"):
                continue                                   # no data / warming up → leave the arming as it is
            armed = store.kv_get(k)
            armed = True if armed is None else bool(armed)
            key = f"canary:{r['id']}:{r.get('asof') or 'na'}"
            if st == "alert" and armed and store.alert_sent(key):
                store.kv_set(k, False)                     # delivered → disarm until the light is green again
            elif st == "alert" and armed:
                out.append(Alert(key, "⚠️ WARNING", f"🐤 金絲雀紅燈：{r['zh']}",
                                 (r.get("value_txt") or (f"分數 {r['score']:.0f}／100" if r.get("score") is not None else ""))
                                 + "｜" + (r.get("rule") or r.get("why") or "")[:300]))
            elif st == "ok" and not armed:
                store.kv_set(k, True)
        return out

    def _bottom_alerts(self) -> List[Alert]:
        """抄底四訊號: one message per ISO week per level once 3 or 4 of the four conditions hold."""
        from ..analytics import bottom as BT
        try:
            r = BT.build(self.engine)
        except Exception:  # noqa: BLE001
            log.exception("bottom checklist failed")
            return []
        if not r.get("available") or r["n_hit"] < 3:
            return []
        y, w, _ = datetime.now().isocalendar()
        hit = "、".join(f"{s['zh']} {s['fmt'].format(s['v'])}（{s['rule']}）" for s in r["signals"] if s["hit"])
        b = r["bt"]["both"]
        return [Alert(f"bottom:{r['n_hit']}:{y}W{w:02d}", "⚠️ WARNING", f"抄底四訊號 {r['n_hit']}/4 成立",
                      f"{hit}｜歷史上 VIX>40 且 RSI<30 共 {b['n']} 波，之後 3 個月標普中位數 {b['3m']['med']:+.1f}%，"
                      f"但訊號後通常還會再跌（中位數 {b['further']:.1f}%）。歷史統計，不是投資建議。")]

    def _distress_alerts(self) -> List[Alert]:
        """Corporate distress radar: one alert when a company ENTERS red (re-armed only once it is back to no light),
        plus every new hard SEC red-flag filing.  The first run only records a baseline (no burst on deploy)."""
        out = []
        dz = getattr(self.engine, "distress", None) or {}
        if not A.get("distress_alerts", True) or not dz.get("available"):
            return out
        first = store.kv_get("distress_baseline_v2") is None      # v2: + first-sighting tracking
        fresh_cut = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
        new_red = []
        for r in dz["rows"]:
            k = f"distress_armed:{r['sym']}"
            armed = store.kv_get(k)
            armed = True if armed is None else bool(armed)
            new = store.kv_get(f"distress_seen:{r['sym']}") is None     # first time this company is on the radar
            if new:
                store.kv_set(f"distress_seen:{r['sym']}", dz.get("asof") or True)
            bad = [s for s in r["signals"] if s["state"] != "ok"]
            for s in bad:
                if s.get("hard"):
                    fk = f"distress_filing:{r['sym']}:{s['id']}:{s['txt'][:10]}"
                    if first or s["txt"][:10] < fresh_cut:              # only filings from the last week are news
                        store.kv_set(fk, True)
                    elif not store.kv_get(fk) and not store.alert_sent(fk):
                        out.append(Alert(fk, "🚨 CRITICAL", f"🏚️ SEC 警訊申報：{r['zh']}（{r['sym']}）", s["txt"] + (f"｜{s['url']}" if s.get("url") else "")))
            key = f"distress:{r['sym']}:{r.get('bs_end') or 'na'}"
            if r["state"] == "alert" and armed and new and not first:
                store.kv_set(k, False)                     # newly discovered and already red → one digest, not one alert each
                new_red.append(r)
            elif r["state"] == "alert" and armed and (first or store.alert_sent(key)):
                store.kv_set(k, False)                     # delivered (or baseline) → disarm until the light is off again
            elif r["state"] == "alert" and armed:
                out.append(Alert(key, "⚠️ WARNING", f"🏚️ 企業危機雷達紅燈：{r['zh']}（{r['sym']}）",
                                 "；".join(f"{s['zh']} {s['txt']}" for s in bad[:5])[:900]))
            elif r["state"] == "ok" and not armed:
                store.kv_set(k, True)
        # bankruptcy model: once per company and balance sheet when it enters the top ~1 % (silent baseline on first run)
        bk_first = store.kv_get("distress_bk_baseline") is None
        for r in dz["rows"]:
            p = r.get("bk_prob")
            if p is None or p < 0.10:
                continue
            bk = f"distress_bk:{r['sym']}:{r.get('bs_end') or 'na'}"
            if bk_first or new_red and r in new_red:
                store.kv_set(bk, True)
            elif not store.kv_get(bk) and not store.alert_sent(bk):
                out.append(Alert(bk, "⚠️ WARNING", f"🏚️ 破產機率模型：{r['zh']}（{r['sym']}）{p * 100:.1f}%",
                                 f"12 個月內申報破產的模型機率達到紅燈門檻 ≥ 10%（財報 {r.get('bs_end') or '—'}）。"
                                 "多數高機率公司最後並未破產；這是統計估計，不是預測。"))
        if bk_first:
            store.kv_set("distress_bk_baseline", dz.get("asof") or True)
        if new_red:
            out.append(Alert(f"distress_new:{dz.get('asof')}:{len(new_red)}", "⚠️ WARNING",
                             f"🏚️ 企業危機雷達新加入 {len(new_red)} 家紅燈公司",
                             "；".join(f"{r['zh']}（{r['sym']}）{('：' + r['why']) if r.get('why') else ''}" for r in new_red[:12])[:900]))
        if first:
            store.kv_set("distress_baseline_v2", dz.get("asof") or True)
        return out

    def _market_alerts(self) -> List[Alert]:
        eng, out = self.engine, []
        st = eng.stress
        if st:
            levels = SETTINGS.get("stress_levels", [])
            idx = next((i for i, lv in enumerate(levels) if st.score < lv["max"]), len(levels) - 1)
            ver = hashlib.md5(json.dumps(SETTINGS.get("stress_components", []), sort_keys=True).encode()).hexdigest()[:10]
            if store.kv_get("ssi_model") != ver:        # model changed → re-baseline silently (no fake escalation)
                store.kv_set("ssi_model", ver)
                store.kv_set("ssi_level_idx", idx)
            prev = store.kv_get("ssi_level_idx")
            if A.get("stress_level_cross") and prev is not None and idx > prev and idx >= 2:
                sev = "🚨 CRITICAL" if idx >= 3 else "⚠️ WARNING"
                drv = ", ".join(f"{c.id}({c.score:.0f})" for c in st.drivers(4))
                out.append(Alert(f"ssi_level_{idx}:{datetime.now(E.TZ):%Y%m%d%H%M}", sev, f"系統性壓力升級 → {st.emoji} {st.label}（SSI {st.score:.1f}）",
                                 f"主要推升：{drv}" + _cov_note(st)))
            # hysteresis: only step down after 3 pts below the boundary
            if prev is None or idx >= prev or st.score < levels[idx]["max"] - 3:
                store.kv_set("ssi_level_idx", idx)
            bar = st.history.index[-1].strftime("%Y%m%d") if len(st.history) else "na"
            if st.chg_1d is not None and st.chg_1d >= A.get("stress_jump_points", 8):
                out.append(Alert(f"ssi_jump:{bar}", "⚠️ WARNING", f"SSI 單日跳升 {st.chg_1d:+.1f} 點 → {st.score:.1f}",
                                 "區塊：" + ", ".join(f"{k} {v:.0f}" for k, v in sorted(st.blocks.items(), key=lambda x: -x[1])[:4]) + _cov_note(st)))
        names = SETTINGS.names()
        tickers = A.get("key_assets", []) if A.get("sigma_move_key_only") else list(set(SETTINGS.names()) | set(eng.holding_tickers()))
        thr = float(A.get("sigma_move", 3.0))
        fresh_cut = (datetime.now(timezone.utc) - timedelta(days=4)).strftime("%Y-%m-%d")
        for t in tickers:
            sg = eng.market.sigma_move(t)
            q = eng.market.q(t)
            if sg is None or q is None or abs(sg) < thr or q.get("asof", "") < fresh_cut or q.get("stale"):
                continue                                   # a bar older than the market's last session is not a new move
            if not (q.get("chg_pct") == q.get("chg_pct")) or np.sign(sg) != np.sign(q["chg_pct"]):
                continue                                   # quote and history disagree on direction → data glitch, don't alert
            hs = eng.market.series(t).dropna()
            if len(hs) and str(q.get("asof", ""))[:10] < hs.index[-1].strftime("%Y-%m-%d"):
                continue                                   # stale quote: σ would be the newer history bar's move, the % the quote's
            sev = "🚨 CRITICAL" if abs(sg) >= thr + 1.5 or t in A.get("key_assets", []) else "⚠️ WARNING"
            # keyed on the BAR date → a Friday move alerts once, not again on Sat/Sun/Mon morning.
            # 2026-11-15 (user chose B-3): the same day getting worse by every further 2σ (3σ → 5σ → 7σ) alerts again;
            # the step rides inside the date part ("2026-11-16+5") so the key keeps its four parts for the scorecard.
            step = int((abs(sg) - thr) // 2)
            band = thr + 2 * step
            out.append(Alert(f"sigma:{t}:{q['asof']}{'+%g' % band if step else ''}:{int(np.sign(sg))}", sev,
                             f"異常波動{'再擴大' if step else ''}：{names.get(t, t)} ({t}) {q['chg_pct']:+.2f}%（{sg:+.1f}σ）",
                             f"現價 {q['price']:.4g} · 自身60日波動的 {abs(sg):.1f} 倍"
                             + (f"\n同一天已經超過 {band:g} 倍（前一次通知時還沒到），所以再通知一次。" if step else "")))
        for t, (n, day) in getattr(eng.market, "splits", {}).items():
            ratio = f"1 拆 {n}" if n > 0 else f"{-n} 併 1"
            out.append(Alert(f"split:{t}:{day}", "ℹ️ INFO", f"疑似股票分割：{names.get(t, t)} ({t}) 約 {ratio}（{day}）",
                             "報價資料還沒調整舊股價，已自動換算，所以不算異常波動。若其實不是分割，請到券商或公司公告核對。"))
        out += self._canary_alerts()
        out += self._distress_alerts()
        vix, v3 = eng.market.q("^VIX"), eng.market.q("^VIX3M")
        same = bool(vix and v3 and vix.get("asof") == v3.get("asof"))     # a stale VIX3M must not fake (or hide) a flip
        inverted = bool(same and vix["price"] > v3["price"])
        was = store.kv_get("vix_inverted")
        if same:
            store.kv_set("vix_inverted", inverted)
        if A.get("vix_backwardation") and inverted and was is False:        # edge-triggered: only when it flips
            out.append(Alert(f"vix_backwardation:{vix['asof']}", "🚨 CRITICAL", f"VIX 期限結構倒掛：VIX {vix['price']:.2f} > VIX3M {v3['price']:.2f}",
                             "近月恐慌高於遠月 → 市場在為『立即』的尾部風險付費，歷史上多見於急跌階段"))
        for key, sev, title, detail in (WATCH.health_alerts(st, time.time() - self._started) +
                                        WATCH.concentration_alerts(eng.portfolio)):
            out.append(Alert(key, sev, title, detail))
        out += self._intel_alerts()
        out += self._bottom_alerts()
        out += self._danger_alerts()
        out += self._stop_alerts()
        out += self._rule_alerts()
        out += self._pf_dd_alerts()
        return out

    def _pf_dd_alerts(self) -> List[Alert]:
        """持倉單日回撤, one figure per market session (never a Taiwan + US blend).  pf_dd:* keys are owner-DM only."""
        pf = self.engine.portfolio
        if not pf or pf.get("error") or not pf.get("total_value_usd"):
            return []
        rows = PF.day_by_market(pf.get("positions"), self.engine.market.q)
        name = lambda r: PF_MARKET_ZH.get(r["market"], r["market"])              # noqa: E731
        out = []
        for r in rows:
            if r["pct"] <= -abs(A.get("portfolio_drawdown_pct", 3)):
                worst = [p for p in r["worst"] if p.get("d1_pct") is not None]
                detail = "拖累：" + ", ".join(f"{p['sym']} {p['d1_pct']:+.1f}%" for p in worst)
                other = [f"{name(x)} {x['pct']:+.2f}%（{x['day'][5:]}）" for x in rows if x is not r]
                if other:
                    detail += "\n其他市場（分開計算）：" + "、".join(other)
                if r["skipped"]:
                    detail += "\n報價停在較早交易日、未計入：" + ", ".join(r["skipped"])
                out.append(Alert(f"pf_dd:{r['market']}:{r['day'] or 'na'}", "🚨 CRITICAL",
                                 f"持倉單日回撤｜{name(r)} {r['pct']:.2f}%（${r['pnl_usd']:,.0f}，{r['day'][5:]}）", detail))
        return out

    def _danger_alerts(self) -> List[Alert]:
        """盤中大盤危險訊號 (US / Taiwan regular sessions): multi-group confirmation, 注意 / 警戒 / 危險, alerting only when the
        level RISES within a session, with the macro backdrop attached."""
        from ..analytics import danger as DG
        if not SETTINGS.get("danger", {}).get("enabled", True):
            return []
        eng, out = self.engine, []
        vix, v3 = eng.market.q("^VIX"), eng.market.q("^VIX3M")
        back = bool(vix and v3 and vix["price"] > v3["price"] and vix.get("asof") == v3.get("asof"))
        for mkt in ("us", "tw"):
            day = DG.in_session(mkt, eng.market.q)
            if not day:
                continue
            r = DG.score(mkt, eng.market.q, vix_backwardation=back, day=day)
            k = f"danger_max:{mkt}:{day}"
            prev = int(store.kv_get(k) or 0)
            if r["level"] <= prev:
                continue
            store.kv_set(k, r["level"])
            trig = "、".join(f"{h['label']} {h['chg']:+.2f}%" if h["chg"] is not None else h["label"] for h in r["hits"][:6])
            ctx = DG.macro_context(eng)
            sev = "🚨 CRITICAL" if r["level"] >= 3 else "⚠️ WARNING"
            out.append(Alert(f"danger:{mkt}:{day}:{r['level']}", sev,
                             f"{r['zh']}盤中危險訊號［{r['name']}］{r['hits'][0]['label'] if r['hits'] else ''} "
                             f"{r['bench_chg']:+.2f}%（{r['points']} 分）",
                             f"觸發：{trig}\n判斷：{r['nature']}\n"
                             + ("\n".join("總經背景：" + c if i == 0 else "　　　　　" + c for i, c in enumerate(ctx)) + "\n" if ctx else "")
                             + "（免費報價約延遲 15 分鐘；這是風險提示，不是買賣指令。/outlook 看全方位風險）"))
        return out

    def _intel_alerts(self) -> List[Alert]:
        """Forward-looking alerts: playbook stage rises, credit-vs-equity divergence, shock-path ignition,
        hedge-failure / regime-break flags.  All edge-triggered (alert on the change, not on the level)."""
        eng, out = self.engine, []
        now = datetime.now(timezone.utc)
        day, week = now.strftime("%Y%m%d"), f"{now.isocalendar()[0]}W{now.isocalendar()[1]:02d}"
        pbk = eng.playbook
        if pbk and eng.stress:
            prev = store.kv_get("playbook_stage")
            new = PB.hysteresis(prev, pbk)
            store.kv_set("playbook_stage", new)
            if prev is not None and new > prev and new >= int(SETTINGS.get("playbook", {}).get("alert_min_stage", 2)):
                why = "；".join(w for _, w in pbk["why"])
                acts = "\n".join(f"{i}. {a}" for i, a in enumerate(pbk.get("actions", []), 1))
                out.append(Alert(f"playbook:{new}:{day}", "🚨 CRITICAL" if new >= 3 else "⚠️ WARNING",
                                 f"風險劇本升級 → {PB.STAGES[new]['emoji']} {PB.STAGES[new]['name']}（風險分 {pbk['points']}）",
                                 f"觸發：{why}\n{acts}\n（/command 看完整戰情）"))
        sk = eng.shock or {}
        dv = sk.get("divergence") or {}
        if dv.get("available"):
            was = store.kv_get("shock_div")
            store.kv_set("shock_div", bool(dv["flag"]))
            if dv["flag"] and was is False:
                hs = dv.get("hist") or {}
                pw, base = hs.get("prob_when_flagged"), hs.get("base_rate")
                backed = pw is not None and base and pw >= 1.2 * base
                extra = (f"歷史上背離時 63 日內跌≥10% 機率 {pw:.1f}%（基準 {base:.1f}%）"
                         + ("。" if backed else "——歷史未證實它有預測力，僅供參考。") if pw is not None else "")
                out.append(Alert(f"shock:div:{day}", "⚠️ WARNING" if backed else "ℹ️ INFO", f"股債背離：信用壓力 {dv['credit']:.0f} 領先股市恐慌 {dv['equity']:.0f}（差 {dv['gap']:+.0f}）",
                                 "債市／信用已在定價風險、股市尚未反應；" + extra))
        if sk.get("paths"):
            prev_states = store.kv_get("shock_paths") or {}
            cur = {p["name"]: p["state"] for p in sk["paths"]}
            store.kv_set("shock_paths", cur)
            for p in sk["paths"]:
                if p["state"] == "高度警戒" and prev_states and prev_states.get(p["name"]) not in (None, "高度警戒"):
                    out.append(Alert(f"shock:{p['name']}:{day}", "⚠️ WARNING", f"衝擊路徑點火：{p['name']}（點火分數 {p['ignition']:.0f}）",
                                     f"{p['story']}\n涉及區塊：{'、'.join(p['blocks'])}（/shock 看雷達）"))
        out += self._fusion_alerts(day, week)
        br = eng.breaks or {}
        if br.get("available"):
            prev_flags = store.kv_get("regime_flags")
            cur_flags = [f["key"] for f in br["flags"]]
            store.kv_set("regime_flags", cur_flags)
            if prev_flags is not None:
                for f in br["flags"]:
                    if f["key"] not in prev_flags:
                        out.append(Alert(f"regime:{f['key']}:{week}", "⚠️ WARNING", "避險機制警示：" + f["title"], f["detail"]))
        return out

    def _fusion_alerts(self, day: str, week: str) -> List[Alert]:
        """Intelligence fusion (edge-triggered): a transmission path becomes 『確認』 (news AND prices), the composite
        verdict rises to 高, or the macro quadrant changes."""
        itl, out = self.engine.intel or {}, []
        v = itl.get("verdict") or {}
        if not v.get("available"):
            return out
        cfg = SETTINGS.get("intel", {})
        prev = store.kv_get("intel_states")
        cur = {r["channel"]: r["state"] for r in itl.get("channels", [])}
        store.kv_set("intel_states", cur)
        if prev is not None:
            for r in itl.get("channels", []):
                if cfg.get("alert_confirm", False) and r["state"] == "確認" and prev.get(r["channel"]) != "確認":
                    head = f"\n頭條（{r['top'][0]['source']}）：{r['top'][0]['title'][:160]}" if r["top"] else ""
                    out.append(Alert(f"intel:confirm:{r['channel']}:{day}", "⚠️ WARNING",
                                     f"情報確認：{r['channel']}——新聞與價格同時示警（融合 {r['fused']:.0f}）",
                                     f"市場點火 {r['ignition']:.0f}、新聞熱度 {r['news_level']:.0f}（{r['news_n']} 則）{head}\n{r['watch']}（/intel 看完整研判）"))
        was = store.kv_get("intel_label")
        store.kv_set("intel_label", v["label"])
        rank = {"低": 0, "中性": 1, "偏高": 2, "高": 3}
        min_lbl = cfg.get("alert_min_label", "高")
        if was is not None and rank.get(v["label"], 0) > rank.get(was, 0) and rank.get(v["label"], 0) >= rank.get(min_lbl, 3):
            out.append(Alert(f"intel:level:{v['label']}:{day}", "⚠️ WARNING", f"情報融合指數升至「{v['label']}」（{v['score']:.0f}）",
                             f"{v['headline']}\n信心 {v['confidence']}，{v['consensus']}（/intel 看證據帳本）"))
        rg = itl.get("regime") or {}
        q_prev = store.kv_get("intel_quadrant")
        if rg.get("quadrant"):
            store.kv_set("intel_quadrant", rg["quadrant"])
            if q_prev and q_prev != rg["quadrant"] and cfg.get("alert_quadrant_change", True):
                out.append(Alert(f"intel:quad:{rg['quadrant']}:{week}", "ℹ️ INFO", f"總經象限轉換：{q_prev} → {rg['quadrant']}",
                                 f"{rg.get('drift') or ''}；{(self.engine.regime or {}).get('playbook', '')}"))
        return out

    EXT_KEY = ["SPY", "QQQ", "SMH", "NVDA", "TSM", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "AVGO", "AMD", "TSLA"]

    def _ext_symbols(self) -> List[str]:
        held = [t for t in self.engine.holding_tickers() if t and "." not in t and not t.startswith("^") and "=" not in t]
        return list(dict.fromkeys(self.EXT_KEY + held))

    def _ext_gap_alerts(self, ext: Dict[str, Dict], now: Optional[datetime] = None) -> List[Alert]:
        """盤前／盤後跳空: the extended-hours move vs the stock's own normal daily move (one-year std of daily % changes).
        ≥ 2× normal → alert (holdings: owner DM only).  One alert per symbol, session and day; a later, bigger step
        (≥ 3×) in the same session alerts once more.  Low-volume prices: the text says so."""
        eng, out = self.engine, []
        held = set(eng.holding_tickers())
        for s, e in ext.items():
            h = eng.market.series(s)
            r = h.pct_change().dropna().iloc[-252:] * 100 if len(h) > 60 else None
            sd = float(r.std()) if r is not None and len(r) >= 60 else None
            if not sd:
                continue
            k = abs(e["chg"]) / sd
            if k < 2:
                continue
            day = datetime.fromtimestamp(e["t"], timezone.utc).astimezone(E.TZ).strftime("%Y%m%d")
            step = 3 if k >= 3 else 2
            pre = "gap_pf" if s in held else "gap"
            sess = "盤前" if e["sess"] == "pre" else "盤後"
            out.append(Alert(f"{pre}:{s}:{day}:{e['sess']}:{step}", "⚠️ WARNING" if step == 3 else "ℹ️ INFO",
                             f"{sess}跳空：{s} {e['chg']:+.1f}%（平常單日波動的 {k:.1f} 倍）" + ("［持股］" if s in held else ""),
                             f"{sess}價 {e['px']:.2f}，前一交易日收盤 {e['base']:.2f}；{s} 過去一年平常單日波動 ±{sd:.1f}%。"
                             f"{sess}成交量小，價格容易誇大，開盤後常常修正。即時表：網站「開盤前 30 秒與即時情勢」→ 盤前／盤後跳空。",
                             float(e["t"])))
        return out

    IV_RVOL, IV_RVOL_OK = 2.0, 1.5

    def _holdings_iv_alerts(self, iv: Dict[str, Dict]) -> List[Alert]:
        """持股盤中異常 (owner DM only, iv_pf:): a holding with same-time volume ≥ 2× its earlier days' median whose last
        three completed 5-minute bars all closed under today's VWAP while it is down on the day → 觀察.  Once that went
        out today, three bars back over VWAP on ≥ 1.5× volume → 修復候選 (not a buy signal).  Only markets trading now."""
        out = []
        for s, v in iv.items():
            if v.get("rvol") is None or v.get("chg") is None or not v.get("vwap"):
                continue
            day = datetime.fromtimestamp(v["t"], timezone.utc).astimezone(E.TZ).strftime("%Y%m%d")
            bar = datetime.fromtimestamp(v["t"], timezone.utc).astimezone(E.TZ).strftime("%H:%M")
            now = datetime.now(E.TZ).strftime("%H:%M")
            weak = f"iv_pf:{s}:{day}:weak"
            if v.get("below3") and v["rvol"] >= self.IV_RVOL and v["chg"] < 0:
                out.append(Alert(weak, "ℹ️ INFO", f"【觀察／持股 {s}】放量且連 3 根 5 分鐘 K 線在今日均價之下",
                                 f"今日 {v['chg']:+.2f}%，成交量是過去 {v['n_days']} 天同時段中位數的 {v['rvol']:.1f} 倍；"
                                 f"現價 {v['price']:.2f}，今日成交量加權均價（VWAP）{v['vwap']:.2f}（{v['vgap']:+.2f}%）。\n"
                                 f"行情時間 {bar}（台北），偵測 {now}；Yahoo 5 分鐘資料，約有數分鐘延遲。\n"
                                 "解除條件：連續 3 根 5 分鐘 K 線站回 VWAP。這是盤中觀察，不是賣出指令。", float(v["t"])))
            elif v.get("above3") and v["rvol"] >= self.IV_RVOL_OK and store.alert_sent(weak):
                out.append(Alert(f"iv_pf:{s}:{day}:recover", "ℹ️ INFO", f"【修復候選／持股 {s}】連 3 根 5 分鐘 K 線站回今日均價",
                                 f"今日 {v['chg']:+.2f}%，成交量是過去同時段的 {v['rvol']:.1f} 倍；現價 {v['price']:.2f} vs VWAP {v['vwap']:.2f}。\n"
                                 f"行情時間 {bar}（台北）。站回均價不代表風險已解除；要再看大盤廣度與信用是否同步改善。", float(v["t"])))
        return out

    def _tw_etf_alerts(self, r: Optional[dict] = None, now: Optional[datetime] = None) -> List[Alert]:
        """台灣 ETF rules (self-designed, all data-driven):
        * premium: a tracked ETF trades ≥ 2 % away from NAV, or ≥ 1 % and ≥ 3σ beyond its own premium history;
        * flows: a kind's creations − redemptions today ≥ 3σ from its own daily history (only after 17:30 Taipei,
          when the day's units are final, and only once 40 days of history exist);
        * holders: a tracked ETF's weekly holder change ≥ 3σ from its own weekly history (12 weeks minimum)."""
        from ..analytics import tw_etf as TA
        r = r if r is not None else TA.build(self.engine)
        if not r.get("available"):
            return []
        now = now or datetime.now(E.TZ)
        out, day = [], r.get("asof") or now.strftime("%Y-%m-%d")
        for x in r.get("rows") or []:
            p, z = x.get("prem"), x.get("prem_z")
            if p is None or (x.get("aum") or 0) < TA.MIN_AUM:
                continue
            if abs(p) >= 2 or (abs(p) >= 1 and z is not None and abs(z) >= 3):
                out.append(Alert(f"etf_prem:{x['code']}:{day}", "ℹ️ INFO",
                                 f"台灣 ETF 折溢價：{x['code']} {x['name']} 市價比淨值{'貴' if p > 0 else '便宜'} {abs(p):.2f}%",
                                 (f"自身歷史 {z:+.1f}σ。" if z is not None else "")
                                 + ("溢價＝付的價格比 ETF 裡的資產貴，溢價收斂時就算資產沒跌，市價也會跌。" if p > 0 else
                                    "折價＝市價比資產便宜，常見於賣壓集中或海外市場休市。") + "看網站「台灣 ETF」頁。"))
        if now.hour * 60 + now.minute >= 17 * 60 + 30:
            for kind, g in (r.get("kinds") or {}).items():
                z = g.get("z")
                if z is not None and abs(z) >= 3 and abs(g["flow"]) >= 5:
                    out.append(Alert(f"etf_flow:{kind}:{day}", "ℹ️ INFO",
                                     f"台灣{kind} ETF 單日淨{'申購' if g['flow'] > 0 else '贖回'} {abs(g['flow']):,.0f} 億元（自身歷史 {z:+.1f}σ）",
                                     f"這類 {g['n']} 檔 ETF 合計規模 {g['aum']:,.0f} 億元" + (f"，近 20 日 {g['flow20']:+,.0f} 億元" if g.get("flow20") is not None else "")
                                     + "。資料：證交所 ETF 流通單位數變化 × 淨值。"))
        for x in r.get("rows") or []:
            hz = x.get("holders_z")
            if hz is not None and abs(hz) >= 3 and x.get("holders_1w"):
                out.append(Alert(f"etf_hold:{x['code']}:{x.get('holders_date')}", "ℹ️ INFO",
                                 f"{x['code']} {x['name']} 受益人一週{'增加' if x['holders_1w'] > 0 else '減少'} {abs(x['holders_1w']):,.0f} 人（自身歷史 {hz:+.1f}σ）",
                                 f"目前 {x['holders']:,.0f} 人（集保結算所 {x.get('holders_date')}）。人數急增常代表散戶湧入。"))
        return out

    def _extras_alerts(self) -> List[Alert]:
        """Push rules for the intel-station panels (settings.push). All edge-triggered; the first run only records state."""
        eng, out, cfg = self.engine, [], SETTINGS.get("push", {}) or {}
        now = datetime.now(timezone.utc)
        day, week = now.strftime("%Y%m%d"), f"{now.isocalendar()[0]}W{now.isocalendar()[1]:02d}"
        dp = (eng.darkpool.result or {}) if getattr(eng, "darkpool", None) else {}
        if cfg.get("darkpool_extreme", True) and dp.get("pctile") is not None:
            was = store.kv_get("push_dp_state")
            pc = dp["pctile"]
            # enter the extreme zone at 90/10, leave it only below 85 / above 15 → no re-alerts while hovering at the edge
            st = ("high" if pc >= 90 or (was == "high" and pc >= 85) else
                  "low" if pc <= 10 or (was == "low" and pc <= 15) else "mid")
            store.kv_set("push_dp_state", st)
            if was is not None and st != "mid" and st != was:
                out.append(Alert(f"push:dp:{st}:{dp['asof']}", "⚠️ WARNING",
                                 f"暗池指數進入極端區：5 日均 {dp['dpi_5d']:.1f}%（自身歷史第 {dp['pctile']:.0f} 百分位）",
                                 ("場外放空比例異常高：通常代表造市商在場外大量供貨給買方（買盤偏強）。" if st == "high" else
                                  "場外放空比例異常低：場外買盤退潮、賣壓偏重。") + f" 資料日 {dp['asof']}（FINRA，T+1）"))
        val = eng.valuation or {}
        if cfg.get("valuation_change", True) and val.get("available"):
            cur = {i["key"]: i["grade"] for g in val["groups"] for i in g["items"]}
            prev = store.kv_get("push_val_grades")
            store.kv_set("push_val_grades", cur)
            if prev is not None:
                for g in val["groups"]:
                    for i in g["items"]:
                        if i["grade"] in ("極端", "恐慌", "極度自滿") and prev.get(i["key"]) != i["grade"]:
                            out.append(Alert(f"push:val:{i['key']}:{i['grade']}:{week}", "⚠️ WARNING",
                                             f"估值／信用警示：{i['label']} 進入「{i['grade']}」",
                                             f"目前 {i['value']:.2f}{i['unit']}，自 {i['hist_start']} 年以來第 {i['pctile']:.0f} 百分位。{i['what']}"))
        out += self._auction_alerts()
        thr = cfg.get("breadth_drop")
        br = ((getattr(eng, "rotation", None) or {}).get("breadth") or {}).get("us")
        if thr and br:
            below = br["now"] < float(thr)
            was = store.kv_get("push_breadth_below")
            store.kv_set("push_breadth_below", below)
            if below and was is False:
                out.append(Alert(f"push:breadth:{day}", "⚠️ WARNING", f"美股寬度轉弱：評分池只剩 {br['now']:.0f}% 站上 200 日線（< {thr}%）",
                                 "多數權值股已跌破長期均線，指數若仍撐著代表漲勢高度集中；歷史上寬度崩壞常領先指數修正"))
        gu = (getattr(eng, "gurus", None) and eng.gurus.result) or {}
        if cfg.get("guru_new_filing", True) and gu.get("available"):
            seen = store.kv_get("push_13f_seen")
            cur = {str(m["cik"]): m["filed"] for m in gu["managers"]}
            store.kv_set("push_13f_seen", cur)
            if seen is not None:
                for m in gu["managers"]:
                    if seen.get(str(m["cik"])) not in (None, m["filed"]):
                        ch = m["chg"]
                        out.append(Alert(f"push:13f:{m['cik']}:{m['filed']}", "ℹ️ INFO", f"大師持倉更新：{m['name']}（{m['period']} 季末）",
                                         f"新建倉：{'、'.join(x['name'].title() for x in ch['new'][:4]) or '無'}\n"
                                         f"出清：{'、'.join(x['name'].title() for x in ch['exit'][:4]) or '無'}\n"
                                         f"加碼：{'、'.join(x['name'].title() for x in ch['add'][:4]) or '無'}\n{m.get('url') or ''}"))
        ins = getattr(eng, "insiders", None)
        if cfg.get("insider_big_sale", True) and ins is not None:
            b = ins.board(20)
            big = set(b.get("big", []))
            seen = store.kv_get("push_insider_big")
            store.kv_set("push_insider_big", sorted(big))
            if seen is not None:
                for r in b["sells"]:
                    if r["sym"] in big and r["sym"] not in seen:
                        x = r["big"][0] if r.get("big") else {}
                        out.append(Alert(f"push:insider:{r['sym']}:{week}", "ℹ️ INFO",
                                         f"內部人大額賣股：{r['sym']} 90 天非計畫性賣出 ${r['sell_disc_usd'] / 1e6:,.0f}M",
                                         f"{r['n_sellers']} 位內部人；最大一筆 {x.get('owner', '').title()}（{x.get('title') or '—'}）\n{x.get('url') or ''}"))
        sg_cfg = SETTINGS.get("signals", {}) or {}
        sg = getattr(eng, "signals", None) or {}
        if sg.get("available") and cfg.get("new_signals", True):
            thr, mx = float(sg_cfg.get("push_min_strength", 70)), int(sg_cfg.get("push_max", 6))
            fresh = [(m, r) for m in sg["markets"].values() for r in m["rows"] if r.get("new") and r["strength"] >= thr]
            fresh.sort(key=lambda x: -x[1]["strength"])
            for m, r in fresh[:mx]:
                h = r["patterns"][0]
                out.append(Alert(f"push:signal:{r['sym']}:{h['pattern']}:{m['asof']}", "ℹ️ INFO",
                                 f"技術面訊號{'（★條件最齊全）' if r.get('pick') else ''}：{m['label']} {r['name']}（{r['code']}）{h['label']}，強度 {r['strength']:.0f}",
                                 f"族群 {r.get('theme', '—')}｜現價 {r['price']:.2f}"
                                 + (f"｜型態支撐參考區 {h['plan']['zone_lo']:.2f}–{h['plan']['zone_hi']:.2f}" if h.get("plan") else "")
                                 + f"｜失效線 {r['inv']:.2f}（距離 -{r['risk_pct']:.1f}%）"
                                 f"｜綜合分數 {r['score'] if r.get('score') is None else format(r['score'], '.0f')}\n"
                                 "規則篩選，不是買賣建議；收盤跌破失效線代表型態失敗（/signals 看全部）"))
        return out

    def _rule_alerts(self) -> List[Alert]:
        """Holdings rulebook, edge-triggered (owner DM only via the 'rules:' prefix): a holding whose exit checks reach two,
        a new trim trigger, or all add conditions becoming true.  The first sighting of a holding only records its state."""
        out = []
        rbk = getattr(self.engine, "rulebook", None) or {}
        if not rbk.get("available"):
            return out
        for r in rbk["rows"]:
            k = f"rules_state:{r['sym']}"
            prev = store.kv_get(k)
            store.kv_set(k, r["state"])
            if prev is None or prev == r["state"] or r["state"] in ("hold", "pend"):
                continue                                   # "pend" (required data missing) is not an add signal
            hit = [c for c in r["checks"] if c["met"] is True and c["group"] == {"exit2": "exit", "exit1": "exit", "trim": "trim", "add": "add"}[r["state"]]]
            if r["state"] == "exit1" and prev == "exit2":
                continue                                   # easing from two exit hits to one is not news
            sev = "⚠️ WARNING" if r["state"] in ("exit2", "trim") else "ℹ️ INFO"
            out.append(Alert(f"rules:{r['sym']}:{r['state']}:{r['asof']}", sev, f"📋 你的規則：{r['sym']} {r['zh']}",
                             "；".join(f"{c['zh']}（{c['txt']}）" for c in hit)[:900]
                             + "｜這是你設定的規則檢查結果，不是買賣指令（/holdings rules 看全部）"))
        return out

    async def _rules_daily(self) -> None:
        """Once a day after the US close (rulebook.daily_dm, Taipei time, Tue–Sat): the full check of every holding, DM only."""
        rbk = getattr(self.engine, "rulebook", None) or {}
        hhmm = str(SETTINGS.get("rulebook", {}).get("daily_dm", "07:40"))
        now = datetime.now(ZoneInfo("Asia/Taipei"))
        if not rbk.get("available") or not hhmm or now.weekday() not in (1, 2, 3, 4, 5) or now.strftime("%H:%M") < hhmm:
            return
        day = now.strftime("%Y-%m-%d")
        if store.kv_get("rules_daily") == day:
            return
        dm = await self._owner_dm()
        if dm and await self._safe_send(dm, embed=rules_embed(rbk)):
            store.kv_set("rules_daily", day)
            try:                                                    # events + data checks ride along with the daily check
                pd_ = await asyncio.to_thread(PERS.build, self.engine)
                if pd_.get("available"):
                    await self._safe_send(dm, embed=personal_embed(pd_))
            except Exception:  # noqa: BLE001
                log.exception("personal radar failed")

    def _stop_alerts(self) -> List[Alert]:
        """Edge-triggered: a meaningful position closes below its volatility stop (alert once per breach)."""
        out = []
        min_w = float(SETTINGS.get("xray", {}).get("stop_alert_min_weight", 3))
        for r in (self.engine.xray or {}).get("stops", []):
            k = f"stop_state:{r['sym']}"
            was = store.kv_get(k)
            store.kv_set(k, bool(r["breached"]))
            if r["breached"] and was is False and r["weight"] >= min_w:
                out.append(Alert(f"stop:{r['sym']}:{r['asof']}", "⚠️ WARNING", f"{r['sym']} 收盤跌破波動停損線（{r['asof']} 收 {r.get('close', r['price']):.2f} < {r['stop']:.2f}）",
                                 f"權重 {r['weight']:.0f}%；22 日最高收盤 {r['high']:.2f}，停損 = 高點 − 3×近 14 日平均每日收盤變動。這是紀律提醒，不是賣出指令（/xray 看全部）"))
        return out

    def _stability_alerts(self) -> List[Alert]:
        """金融穩定監測：財政部標售規模改口、再融資公布日前一天、資金市場偏緊、基差交易新高、每月盤點的新缺口。"""
        from ..data import stability as stb
        from ..data.econcal import us_today
        v = stb.view(self.engine)
        out = [Alert(k, sev, t, d) for k, sev, t, d in stb.alerts(v, us_today().isoformat())]
        try:                                     # 長天期公債 3 天急升（退休金被迫賣債的風險）
            from ..data import pension_ldi as pld
            out += [Alert(k, sev, t, d) for k, sev, t, d in pld.alerts(pld.view(self.engine))]
        except Exception:  # noqa: BLE001
            log.exception("pension/LDI alert failed")
        try:                                     # 台灣中小企業逾放比、非正常放款落在自己歷史最高 10%
            from ..data import tw_bank as twb
            out += [Alert(k, sev, t, d) for k, sev, t, d in twb.alerts(twb.view(self.engine))]
        except Exception:  # noqa: BLE001
            log.exception("TW bank alert failed")
        try:                                     # 金融穩定報告點名的壓力點亮黃燈（季資料，每個資料日一次）
            from ..data import fsr_watch as fsw
            out += [Alert(k, sev, t, d) for k, sev, t, d in fsw.alerts(fsw.view(self.engine, (v.get("basis") or {}).get("pct")))]
        except Exception:  # noqa: BLE001
            log.exception("FSR watch alert failed")
        try:                                     # 大象撤退：資產管理機構股指期貨淨多單 13 週變化落在歷史最低 10%
            from ..analytics import bubble as bub
            for e in bub.elephants(self.engine, bub.load().get("cftc") or {}):
                if e["state"] == "撤退":
                    out.append(Alert(f"elephant:{e['name']}:{e['date']}", "⚠️ WARNING",
                                     f"大象撤退：資產管理機構在{e['name']}期貨 13 週大幅減碼（歷史第 {e['pct']:.0f} 百分位）",
                                     f"淨多單 {e['am']:+.1f}%（13 週 {e['chg13']:+.1f}）。"
                                     + (f"回測 2010 年起，這種時候之後 3 個月內跌 ≥10% 的頻率約 {e['exit_rate']:.0f}%，平常 {e['base']:.0f}%"
                                        + (f"；預測力有限（AUC {e['auc']:.2f}）。" if e.get("auc") is not None else "。")
                                        if e.get("exit_rate") is not None and e.get("base") is not None else "回測數字暫時算不出來。")))
            cs = bub.credit_state(bub.load().get("credit") or {})          # 信用利差開始擴大（每月一次的資料）
            if cs is not None and len(cs.dropna()):
                last = cs.dropna().iloc[-1]
                mon = cs.dropna().index[-1].strftime("%Y-%m")
                if last["ch6"] > 0:
                    out.append(Alert(f"credit_widen:{mon}", "⚠️ WARNING", f"信用利差開始擴大：穆迪 Baa−Aaa 6 個月 {last['ch6']:+.2f} 個百分點",
                                     f"現在 {last['sp']:.2f}（歷史第 {last['pct']:.0f} 百分位）。價格泡沫遇到信用變緊時先破裂的歷史比例，"
                                     "看網站「AI 視角看風險」→ AI 泡沫計時器的信用條件（每次建置重算）。"))
        except Exception:  # noqa: BLE001
            log.exception("elephant alert failed")
        try:                                     # OFR 官方壓力指數升破 2（壓力高）、外國央行託管美債 13 週減少落在歷史最低 5%
            from ..data import transmission as trm
            tv = trm.view(self.engine)
            f, c = tv.get("fsi") or {}, tv.get("custody") or {}
            if f.get("now") is not None and f["now"] > 2:
                out.append(Alert(f"ofr_fsi:{f['date'][:7]}", "⚠️ WARNING", f"官方金融壓力指數升到 {f['now']:+.2f}（{f['band']}）",
                                 _band_line("OFR 金融壓力指數", f) + "看網站「金融穩定監測」頁。"))
            from ..data import euro_asia as ead
            eu = ead.view(self.engine).get("europe") or {}
            ci = eu.get("ciss") or {}
            if ci.get("now") is not None and ci["now"] >= 0.1:
                out.append(Alert(f"ciss:{ci['date'][:7]}", "⚠️ WARNING", f"歐元區系統性壓力升溫：CISS {ci['now']:.2f}（{ci['band']}）",
                                 _band_line("CISS", ci) + "看網站「全球行情」頁。"))
            for x in eu.get("spreads") or []:
                if x["pct"] >= 99:
                    out.append(Alert(f"eu_spread:{x['code']}:{x['month']}", "⚠️ WARNING", f"{x['zh']}公債利差創 1999 年以來新高區：比德國多 {x['spread']:.2f} 個百分點",
                                     f"歷史第 {x['pct']:.0f} 百分位，半年 {x['chg6']:+.2f}；2011 年歐債危機最高 {x['max']:.2f}。"))
            sw = (tv.get("dollar") or {}).get("swaps") or {}
            if sw.get("bn") is not None and sw["bn"] >= 10:
                out.append(Alert(f"swaps:{sw['date']}", "⚠️ WARNING", f"美元荒訊號：聯準會換匯額度用量 {sw['bn'] * 10:,.0f} 億美元",
                                 "外國央行大量向聯準會換美元，歷史上出現在 2008、2011、2020 等全球搶美元的時期；看網站「金融穩定監測」頁。"))
            if c.get("pct13") is not None and c["pct13"] <= 5:
                out.append(Alert(f"custody:{c['date']}", "ℹ️ INFO", f"外國央行託管美債 13 週減少 {c['chg13']:.1f}%（歷史最低 5%）",
                                 f"目前 {c['tn']:.2f} 兆美元、一年 {c['chg52']:+.1f}%。這是美元信任的慢變數，本身不預測股市。"))
        except Exception:  # noqa: BLE001
            log.exception("transmission alerts failed")
        try:                                     # 獨立 AI 觀察員的整體判讀改變（雲端排程每個交易日一次，從公開 repo 讀）
            av = stb.load().get("ai_view") or {}
            prev_v = store.kv_get("ai_observer_verdict")
            if av.get("verdict"):
                store.kv_set("ai_observer_verdict", av["verdict"])
                if prev_v and prev_v != av["verdict"]:
                    lines = "\n".join(f"・{n.get('claim', '')}：{n.get('judgement', '')}" for n in (av.get("narratives") or [])[:5])
                    out.append(Alert(f"aiobserver:{av.get('updated', '')}", "ℹ️ INFO", f"獨立 AI 觀察員判讀改變：{prev_v} → {av['verdict']}",
                                     f"{av.get('summary', '')}\n{lines}"[:1000]))
        except Exception:  # noqa: BLE001
            log.exception("AI observer alert failed")
        try:                                     # AI 的結論改變（人類比數據緊張／數據比人類緊張／差不多）；第一次只記錄
            from ..analytics import ai_verdict as AV
            from ..analytics import physics as PH
            v = AV.today(self.engine, PH.build(self.engine))
            prev = store.kv_get("ai_verdict_label")
            if v["label"]:
                store.kv_set("ai_verdict_label", v["label"])
            if v["label"] and prev and v["label"] != prev:
                sev = "⚠️ WARNING" if v["label"] == AV.MACHINE else "ℹ️ INFO"
                out.append(Alert(f"aiverdict:{v['label']}:{us_today().isoformat()}", sev, f"AI 的結論改變：{prev} → {v['label']}",
                                 f"人類的恐懼 {v['fear']:.0f}、AI 測到的結構風險 {v['ai']:.0f}（{'・'.join(v['fparts'])}）。"
                                 + ("價格結構在變差、但大家還沒反應，是比較需要小心的組合。" if v["label"] == AV.MACHINE else
                                    "情緒的恐慌沒有反映在價格結構上。" if v["label"] == AV.HUMAN else "人類的感受和價格結構大致一致。")
                                 + "\n看網站「AI 視角看風險」頁。"))
        except Exception:  # noqa: BLE001
            log.exception("AI verdict alert failed")
        return out

    def _liquidity_alerts(self) -> List[Alert]:
        """Heads-up the day before (or the day of) high-importance liquidity events."""
        from ..data.econcal import us_today
        out, today = [], us_today()
        for ev in self.engine.calendar.events:
            if ev.get("type") != "liquidity" or ev.get("importance", 0) < 3:
                continue
            d = datetime.fromisoformat(ev["date"]).date()
            if 0 <= (d - today).days <= 1:
                when = "明天" if (d - today).days == 1 else "今天"
                out.append(Alert(f"evt:{ev['id']}:{ev['date']}", "ℹ️ INFO", f"{when}：{ev['event']}（{ev['date']}）", ev.get("note", "")))
        return out

    def _gamma_alerts(self) -> List[Alert]:
        op = self.engine.options.spx
        if not A.get("gamma_flip") or not op or not op.get("zero_gamma"):
            return []
        below = op["spot"] < op["zero_gamma"]
        prev = store.kv_get("gamma_below")
        store.kv_set("gamma_below", below)
        if below and prev is False:
            return [Alert(f"gamma_flip:{datetime.now(E.TZ):%Y%m%d%H%M}", "⚠️ WARNING", f"SPX 跌破零 Gamma 翻轉點 {op['zero_gamma']:.0f}（現 {op['spot']:.0f}）",
                          "造市商進入負 Gamma：避險行為轉為順勢，日內波動放大機率上升")]
        return []

    def _auction_alerts(self) -> List[Alert]:
        if not (SETTINGS.get("push", {}) or {}).get("weak_auction", True):
            return []
        out = []
        cut = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%d")
        for a in (getattr(self.engine, "bonds", None) or {}).get("weak", []):
            if a["date"] >= cut:
                out.append(Alert(f"push:auction:{a['cusip']}:{a['date']}", "⚠️ WARNING",
                                 f"美債標售需求偏弱：{a['date']} {a['label']}",
                                 f"得標殖利率 {a['high_yield']:.3f}%，投標倍數 {a['btc']:.2f}（同天期近 6 次均 {a['btc_avg']:.2f}），"
                                 f"初級交易商承接 {a['dealer']:.0f}%（均 {a['dealer_avg']:.0f}%）→ 終端買家縮手，長端利率可能承壓"))
        return out

    async def _auction_fast_lane(self) -> None:
        """On a day with an announced coupon auction, re-read TreasuryDirect every 5 min from the 13:00 ET close until the
        result is in (normally ~13:02), instead of waiting for the 6-hour cache.  Other days and hours: nothing."""
        from zoneinfo import ZoneInfo
        from ..data import treasury as tsy
        eng = self.engine
        et = datetime.now(ZoneInfo("America/New_York"))
        today = et.strftime("%Y-%m-%d")
        if today not in (getattr(eng.treasury, "upcoming", None) or []) or not (13 <= et.hour < 15):
            return
        if time.time() - float(store.kv_get("auction_fast_ts", 0) or 0) < 300:
            return
        store.kv_set("auction_fast_ts", time.time())
        await eng.treasury.refresh(force=True)
        if any(a.get("date") == today for a in eng.treasury.auctions):
            eng.bonds = await asyncio.to_thread(tsy.build, eng)
            await self._run_alerts(self._auction_alerts())

    def _official_alerts(self) -> List[Alert]:
        """Facts first, from official feeds: a halt of a stock we follow (or any market-wide circuit breaker), a Fed
        monetary-policy release, a Taiwan material announcement of a company we follow.  No AI step in front."""
        if not A.get("official_events", True):
            return []
        eng, out, now = self.engine, [], time.time()
        ev = getattr(eng, "events", None)
        if ev is None:
            return out
        held = {t.upper() for t in eng.holding_tickers()}
        watch = {str(t).upper() for t in (SETTINGS.get("sec_watch") or [])} | {str(t).upper() for t in (SETTINGS.get("street", {}) or {}).get("watchlist", [])}
        mwc = set()
        for h in ev.halts:
            age = now - h["ts"]
            if age > 48 * 3600 or (age > 6 * 3600 and not h.get("resume")):
                continue                                   # an older halt stays only to announce its resumption
            mw = h["code"].startswith("MWC")
            if mw:
                k = f"halt:{h['code']}:{int(h['ts']) // 60}"
                if k not in mwc:
                    mwc.add(k)
                    out.append(Alert(k, "🚨 CRITICAL", f"全市場熔斷：{h['reason']}", f"停止交易時間 {h['when']}（Nasdaq 公告）"
                                     "\nhttps://www.nasdaqtrader.com/trader.aspx?id=TradeHalts", h["ts"]))
                continue
            if not (mw or h["sym"] in held or h["sym"] in watch):
                continue
            pre = "halt_pf:" if h["sym"] in held and not mw else "halt:"
            if h.get("resume"):                            # an update of the same halt: its own key, sent once
                out.append(Alert(f"{pre}{h['sym']}:{int(h['ts'])}:resume", "ℹ️ INFO", f"恢復交易時間公布：{h['sym']} {h['name'][:60]}",
                                 f"停牌時間 {h['when']}（{h['reason']}）→ 恢復交易 {h['resume']}（Nasdaq 公告）"
                                 "\nhttps://www.nasdaqtrader.com/trader.aspx?id=TradeHalts", h["ts"]))
            if age > 6 * 3600:
                continue
            out.append(Alert(f"{pre}{h['sym']}:{int(h['ts'])}", "🚨 CRITICAL" if mw or h["code"] in ("H10", "T1", "T12") else "⚠️ WARNING",
                             f"停牌：{h['sym']} {h['name'][:60]}（{h['reason']}）",
                             f"停牌時間 {h['when']} · 代碼 {h['code']} · 市場 {h['market']}"
                             + (f" · 恢復交易 {h['resume']}" if h["resume"] else " · 尚未公布恢復時間")
                             + "\nhttps://www.nasdaqtrader.com/trader.aspx?id=TradeHalts", h["ts"]))
        for f in ev.fed:
            if now - f["ts"] <= 6 * 3600:
                out.append(Alert(f"fed:{f['link']}", "⚠️ WARNING", f"Fed 貨幣政策公告：{f['title'][:180]}",
                                 "原文（先發事實，分析稍後）：\n" + f["link"], f["ts"]))
        tw_held = {t.split(".")[0] for t in held if t.endswith((".TW", ".TWO"))}
        tw_watch = {str(c) for c in (SETTINGS.get("taiwan", {}) or {}).get("watch_stocks", [])}
        for m in ev.mops:
            if now - m["ts"] > 24 * 3600 or not (m["code"] in tw_held or m["code"] in tw_watch):
                continue
            pre = "mops_pf:" if m["code"] in tw_held else "mops:"
            old = f"{pre}{m['code']}:{int(m['ts'])}"           # two announcements in the same second must not share a key
            if store.alert_sent(old):                          # (sent under the old key format before this change)
                continue
            fp = hashlib.sha1((m["subject"] + "|" + m["clause"]).encode("utf-8")).hexdigest()[:8]
            out.append(Alert(f"{old}:{fp}", "ℹ️ INFO", f"台股重大訊息：{m['code']} {m['name']}",
                             f"{m['when']}（台北）{m['market']} · {m['clause']}\n{m['subject'][:400]}\nhttps://mops.twse.com.tw/mops/#/web/t05sr01_1",
                             m["ts"]))
        return out

    PENDING_S = 24 * 3600

    @staticmethod
    def _still_holds(key: str) -> bool:
        """A queued *state* signal (holdings rule, volatility stop, Gamma, SSI level) is only re-offered while that state
        still holds: yesterday's "add" must not arrive after the holding turned to "trim".  Facts (filings, halts, news)
        always hold."""
        p = key.split(":")
        if p[0] == "rules" and len(p) >= 3:
            return store.kv_get(f"rules_state:{p[1]}") == p[2]
        if p[0] == "stop" and len(p) >= 2:
            return store.kv_get(f"stop_state:{p[1]}") is True
        if p[0] == "gamma_flip":
            return store.kv_get("gamma_below") is True
        if p[0].startswith("ssi_level_"):
            try:
                return (store.kv_get("ssi_level_idx") or 0) >= int(p[0][len("ssi_level_"):])
            except ValueError:
                return True
        return True

    async def _run_alerts(self, alerts: List[Alert], limit: Optional[int] = None) -> None:
        """Durable outbox for one-shot alerts.  Edge-triggered rules (Gamma, VIX, SSI, playbook, holdings rules…) record
        their new state when they build the alert, so an alert that is muted, capped or fails to send would never be
        built again; it is kept here until it is marked delivered (or 24 h pass) and goes out on a later round."""
        now = time.time()
        pend = store.kv_get("alert_pending") or {}
        for a in alerts:
            if ":" in a.key and a.key not in pend and not store.alert_sent(a.key):    # edge events (incl. gamma_flip / ssi_level) carry a stamp
                pend[a.key] = {"s": a.severity, "t": a.title, "d": a.detail, "e": a.event_ts, "ts": now}
        have0 = {a.key for a in alerts}
        stale = [k for k, v in pend.items() if store.alert_sent(k) or now - v["ts"] > self.PENDING_S
                 or (k not in have0 and not self._still_holds(k))]
        for k in stale:
            if not store.alert_sent(k):
                log.warning("alert %s not delivered (expired after 24 h or its state no longer holds) — dropped from the outbox", k)
            pend.pop(k, None)
        store.kv_set("alert_pending", pend)
        have = {a.key for a in alerts}
        late = lambda v: (f"⏱ 延遲送達（原始 {datetime.fromtimestamp(v['ts'], E.TZ):%m-%d %H:%M}）" if now - v["ts"] > 600 else "")   # noqa: E731
        alerts = list(alerts) + [Alert(k, v["s"], late(v) + v["t"], v["d"], v.get("e")) for k, v in pend.items() if k not in have]
        inflight = getattr(self, "_inflight", None)
        if inflight is None:
            inflight = self._inflight = set()
        alerts = [a for a in alerts if a.key not in inflight]      # another loop is sending it right now
        keys = {a.key for a in alerts}
        inflight |= keys
        try:
            await self._run_alerts_once(alerts, limit)
        finally:
            inflight -= keys

    async def _run_alerts_once(self, alerts: List[Alert], limit: Optional[int] = None) -> None:
        cooldown = float(A.get("cooldown_minutes", 240)) * 60
        # a key that carries a bar-date / news-id / day / week ("sigma:^AXJO:2026-10-01:-1") already says "this event";
        # re-sending it every cooldown period just repeats the same alert → those are one-shot
        for a in alerts:                                      # log every undelivered candidate, muted ones too, so /inbox
            if _event_src(a.key) and not store.alert_sent(a.key):     # can show what a mute or failure let expire
                store.event_seen(a.key, _event_src(a.key), a.title, a.event_ts)
        fire = [a for a in alerts if store.alert_allowed(a.key, ONE_SHOT_S if ":" in a.key else cooldown)]
        # 2026-12-08 分級（使用者選的第 2 項，wsb/bot/tiering.py）：公開頻道的 ⚠️／ℹ️ 進整點摘要、🚨 立即送；同一輪同一家公司合併成一則
        TC = A.get("tiering") or {}
        if TC.get("enabled", True):
            pub = [a for a in fire if not store.is_private_alert(a.key)]
            now_, later = TR.split(pub, TC)
            if later:
                store.kv_set("alert_digest", TR.queue(store.kv_get("alert_digest") or {}, later))
            later_k = {a.key for a in later}
            fire = TR.group([a for a in fire if a.key not in later_k])
        await self._flush_digest()
        limit = min(limit or 10, 10)                          # one embed shows 10 fields: what isn't shown isn't marked
        if len(fire) > limit:                                 # the rest stay unmarked → they go out on the next rounds
            log.info("alert cap %d: %d queued for next round", limit, len(fire) - limit)
            fire = fire[:limit]
        if not fire:
            return
        priv = [a for a in fire if store.is_private_alert(a.key)]       # holdings-derived: owner DM only
        if priv:
            dm = await self._owner_dm()
            fire = [a for a in fire if not store.is_private_alert(a.key)]
            if dm:
                e_ = discord.Embed(title="🔒 持倉警報（僅你可見）", color=0xE67E22, timestamp=datetime.now(timezone.utc))
                for a in priv[:10]:
                    e_.add_field(name=f"{a.severity} {a.title}"[:256], value=a.detail[:1024] or "—", inline=False)
                priv = priv[:TR.fit_embed(e_)]                  # over 6,000 characters → the rest wait for the next round
                ok_ = await self._safe_send(dm, embed=e_, **P.night_kw(dm, "🚨" if any(a.severity.startswith("🚨") for a in priv[:10]) else "⚠️"))   # 夜間分級
                store.event_result([a.key for a in TR.expand(priv) if _event_src(a.key)], ok_, "owner DM failed")
                if ok_:                                         # not delivered → not marked → retried next round
                    for a in TR.expand(priv):
                        store.alert_mark(a.key, a.severity, a.title, kind=_alert_kind(a.key),
                                         spx=(self.engine.market.q("^GSPC") or {}).get("price"),
                                         ssi=self.engine.stress.score if self.engine.stress else None)
            if not fire:
                return
        crit = any(a.severity.startswith("🚨") for a in fire)
        targets = await self._targets("alerts", crit)
        e = discord.Embed(title=("🚨 緊急風險警報" if crit else "⚠️ 市場警報"),
                          color=0xE74C3C if crit else 0xE67E22, timestamp=datetime.now(timezone.utc))
        spx = self.engine.market.q("^GSPC")
        for i, a in enumerate(fire[:10]):
            e.add_field(name=f"{a.severity} {a.title}"[:256], value=a.detail[:1024] or "—", inline=False)
        if self.engine.stress:
            st = self.engine.stress
            e.set_footer(text=f"SSI {st.score:.1f} {st.label} · /risk 看完整儀表")
        fire = fire[:TR.fit_embed(e)]                       # over 6,000 characters → the rest stay unmarked for next round
        from . import slides as S
        ssi = self.engine.stress.score if self.engine.stress else None
        rows = [(a.severity, a.title, a.detail) for a in fire]
        links = [ln for a in fire for ln in a.detail.split("\n") if ln.startswith("http")]
        link_txt = ("🔗 " + "\n🔗 ".join(dict.fromkeys(links)))[:1900] if links else None
        delivered = False
        for t in targets:
            delivered = bool(await P.deliver(t, slides=lambda: S.deck_alert("緊急風險警報" if crit else "市場警報", rows, ssi),
                                             embeds=lambda: e, content=link_txt if P.style() == "slides" else None)) or delivered
        store.event_result([a.key for a in TR.expand(fire) if _event_src(a.key)], delivered, "no reachable target")
        if not delivered:                                   # nothing went out → keys stay unmarked and fire again next round
            log.warning("alerts not delivered (no reachable target); will retry: %s", ", ".join(a.key for a in fire)[:300])
            return
        for a in TR.expand(fire):                           # a merged alert marks every original key
            store.alert_mark(a.key, a.severity, a.title, kind=_alert_kind(a.key),
                             spx=spx["price"] if spx else None,
                             ssi=self.engine.stress.score if self.engine.stress else None)
        risk_fired = [a for a in fire if _alert_kind(a.key) == "risk" and not a.severity.startswith("ℹ️")]
        if risk_fired and SITE.enabled and SETTINGS.get("site_trigger", {}).get("on_risk_alert", True):
            self.spawn(SITE.dispatch("alert:" + risk_fired[0].key, fast=True), "site_build")   # page must not lag a selloff
        market_crit = [a for a in fire if a.severity.startswith("🚨") and not a.key.startswith("news:")]
        if market_crit and targets and not llm.AI_OFF:
            self.spawn(self._alert_ai(fire, targets), "alert_ai")          # never block the quotes loop

    async def _flush_digest(self) -> None:
        """整點摘要：最舊一則等滿 tiering.digest_minutes 就把摘要盒合成一則送出；送達才標記（tiering.py）。"""
        TC = A.get("tiering") or {}
        box = store.kv_get("alert_digest") or {}
        if not box:
            return
        box, expired = TR.prune(box, store.alert_sent)
        # An older session may have queued a personal symbol in the channel digest.
        # Preserve the original timestamp and retry through the private outbox.
        private_keys = [k for k in box if store.is_private_alert(k)]
        if private_keys:
            pending = store.kv_get("alert_pending") or {}
            for key in private_keys:
                pending.setdefault(key, box.pop(key))
            store.kv_set("alert_pending", pending)
        for k in expired:
            log.warning("digest alert %s not delivered within 24 h — dropped", k)
        if not TR.due(box, minutes=float(TC.get("digest_minutes", 60))):
            store.kv_set("alert_digest", box)
            return
        groups, note = TR.digest_fields(box, lambda k, v: Alert(k, v["s"], v["t"], v["d"], v.get("e")),
                                        int(TC.get("digest_max_fields", 20)))
        n = sum(len(TR.members(a)) for a in groups)
        first = min(float(box[m.key]["ts"]) for a in groups for m in TR.members(a))
        e = discord.Embed(title=f"🟡 整點摘要：{n} 則市場警報（{datetime.fromtimestamp(first, E.TZ):%H:%M} 起）",
                          description=("沒有 🚨 緊急的；🚨 會立即另外送。" + (f"\n{note}" if note else ""))[:4000],
                          color=0xF1C40F, timestamp=datetime.now(timezone.utc))
        for a in groups:
            e.add_field(name=f"{a.severity} {a.title}"[:256], value=a.detail[:1024] or "—", inline=False)
        if self.engine.stress:
            e.set_footer(text=f"SSI {self.engine.stress.score:.1f} {self.engine.stress.label} · /risk 看完整儀表")
        kept = TR.fit_embed(e)                              # over 6,000 characters → the rest stay in the box for next time
        if kept < len(groups):
            groups = groups[:kept]
            n = sum(len(TR.members(a)) for a in groups)
            e.title = f"🟡 整點摘要：{n} 則市場警報（{datetime.fromtimestamp(first, E.TZ):%H:%M} 起）"
            e.description = ("沒有 🚨 緊急的；🚨 會立即另外送。\n其餘的太長放不下，下一份摘要接著列。")[:4000]
        delivered = False
        for t in await self._targets("alerts", False):
            delivered = bool(await self._safe_send(t, embed=e)) or delivered
        shown = TR.expand(groups)
        store.event_result([a.key for a in shown if _event_src(a.key)], delivered, "digest: no reachable target")
        if delivered:
            spx = self.engine.market.q("^GSPC")
            for a in shown:
                store.alert_mark(a.key, a.severity, a.title, kind=_alert_kind(a.key), spx=spx["price"] if spx else None,
                                 ssi=self.engine.stress.score if self.engine.stress else None)
                box.pop(a.key, None)
        else:
            log.warning("alert digest not delivered (no reachable target); will retry")
        store.kv_set("alert_digest", box)

    async def _alert_ai(self, fire: List[Alert], targets) -> None:
        pack = context.build(self.engine, "full", private=self._private_audience(targets))
        txt, eng_name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.ALERT.format(
            alerts="\n".join(f"- {a.title}: {a.detail}" for a in fire)), 1500)
        for t in targets:
            await P.deliver(t, text=txt, title="AI 緊急研判", engine_name=eng_name)

    async def _safe_send(self, target, **kw) -> bool:
        try:
            await target.send(**kw)
            log.info("sent to %s", getattr(target, "recipient", None) or getattr(target, "name", target))
            return True
        except discord.Forbidden:
            log.warning("no permission to send to %s (DM closed or missing channel perms)", target)
        except Exception as e:  # noqa: BLE001
            log.warning("send failed to %s: %s", target, e)
        return False

    # ------------------------------------------------------------ briefings
    def _due(self, now: datetime, hhmm: str, weekdays, key: str, window_min: int = 60) -> bool:
        if weekdays is not None and now.weekday() not in weekdays:
            return False
        hh, mm = map(int, hhmm.split(":"))
        target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        return 0 <= (now - target).total_seconds() < window_min * 60 and not store.kv_get(key) and key not in self._sending

    @staticmethod
    async def _delivered(coro) -> None:
        """12-08: a briefing whose every send failed (DM closed, channel gone) used to be marked done for the day.
        Now it raises, so _run_job keeps the key open and retries inside the window."""
        if await coro is False:
            raise RuntimeError("briefing reached no destination")

    async def _run_job(self, key: str, coro) -> None:
        """Mark a scheduled job as done only after it succeeded.  A failure (including 'AI unavailable') is retried every
        JOB_RETRY_S inside the window; the JOB_MAX_TRIES-th try delivers whatever it has so the day is never empty."""
        attempts = self.__dict__.setdefault("_job_attempts", {})
        n, last = attempts.get(key, (0, 0.0))
        if n and time.time() - last < JOB_RETRY_S:
            coro.close()                                  # not yet time to retry; never leave the coroutine un-awaited
            return
        attempts[key] = (n + 1, time.time())
        for k in [k for k, (_, t) in attempts.items() if time.time() - t > 6 * 3600]:
            attempts.pop(k, None)                         # yesterday's keys
        tok = JOB_FINAL.set(n + 1 >= JOB_MAX_TRIES)
        self._sending.add(key)
        try:
            await asyncio.wait_for(coro, JOB_TIMEOUT_S)     # a hung send must not block the key for the whole window
            store.kv_set(key, True)
            attempts.pop(key, None)
        except asyncio.TimeoutError:
            log.warning("scheduled job %s timed out after %ds (will retry)", key, JOB_TIMEOUT_S)
        except AIUnavailable:
            log.warning("scheduled job %s: AI unavailable (try %d/%d) -> retry in %ds", key, n + 1, JOB_MAX_TRIES, JOB_RETRY_S)
        except Exception:  # noqa: BLE001
            log.exception("scheduled job %s failed (will retry)", key)
        finally:
            JOB_FINAL.reset(tok)
            self._sending.discard(key)

    @staticmethod
    def _ai_gate(engine_name: str) -> None:
        """Inside a retryable scheduled job, an AI outage must not be delivered (and marked done) as the day's report."""
        if engine_name == "none" and not JOB_FINAL.get():
            raise AIUnavailable()

    async def _briefing_tick(self) -> None:
        if not self.engine.ready:
            return
        if not getattr(self.engine, "full_ready", True) and time.time() - self._started < 900:
            return                                        # phase 2 (macro/news/options) still loading after a restart
        now = datetime.now(E.TZ)
        for b in SETTINGS.get("briefings", []):
            key = f"brief:{b['kind']}:{now:%Y%m%d}"
            hhmm = (f"{before_us_open(now, b['before_us_open_min']):%H:%M}" if "before_us_open_min" in b else b["time"])
            if self._due(now, hhmm, b.get("weekdays"), key):
                targets = await self._targets("briefings")
                if targets:
                    self.spawn(self._run_job(key, self._delivered(self.send_briefing(targets, b["title"], b["kind"]))), key)

        ew = SETTINGS.get("street", {}).get("weekly_board", {})
        key = f"earnboard:{now:%Y%m%d}"
        if ew and self._due(now, ew.get("time", "08:00"), [ew.get("weekday", 0)], key):
            tg = await self._targets("briefings")
            if tg:                                        # no destination -> don't mark it done
                self.spawn(self._run_job(key, self.send_earnings_board(tg)), key)

        wr = SETTINGS.get("weekly_report", {})
        key = f"weekly:{now:%G%V}"
        if wr and self._due(now, wr.get("time", "20:00"), [wr.get("weekday", 6)], key):
            async def _wk():
                await self.send_weekly(await self._targets("briefings"))
            self.spawn(self._run_job(key, _wk()), key)

        hr = SETTINGS.get("holdings_risk", {})
        key = f"holdrisk:{now:%G%V}"
        if hr and SETTINGS.get("portfolio", {}).get("enabled") and self._due(now, hr.get("time", "10:00"), [hr.get("weekday", 5)], key, 720):
            self.spawn(self._run_job(key, self.send_holdings_risk()), key)

        wk = SETTINGS.get("scorecard", {}).get("weekly", {})
        key = f"scorecard:{now:%Y%m%d}"
        if wk and self._due(now, wk.get("time", "20:00"), [wk.get("weekday", 6)], key):
            async def _sc():
                for t in await self._targets("briefings"):
                    rows = store.tracked_alerts(365, include_private=self._private_audience([t]))
                    res = SC.evaluate(rows, self.engine.market.series("^GSPC"))
                    await P.deliver(t, slides=lambda: _S().deck_scorecard(self.engine, res),
                                    embeds=lambda: E.scorecard(self.engine, res))
            self.spawn(self._run_job(key, _sc()), key)

    async def fomc_tick(self, force: bool = False, targets=None) -> Optional[str]:
        """After each FOMC decision: diff the statement against the previous one and send an AI tone read (once)."""
        pair = await FOMC.latest_pair()
        if not pair:
            return None
        d, new, pd_, prev = pair
        key = f"fomc_tone:{d.isoformat()}"
        if not force and store.kv_get(key):
            return None
        if not prev:
            return None
        df = FOMC.diff(prev, new)
        eng = self.engine
        pack = context.build(eng, "full", private=self._private_audience(targets or []))
        fmt_ = lambda xs: "\n".join(f"- {x}" for x in xs) or "（無）"          # noqa: E731
        txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.FOMC_TONE.format(
            date=d.isoformat(), prev_date=pd_.isoformat(), removed=fmt_(df["removed"][:12]), added=fmt_(df["added"][:12])), 2200)
        if name == "none" and not force:
            log.warning("FOMC tone: AI unavailable -> retry on the next fomc tick")
            return None
        for t in (targets or await self._targets("briefings")):
            await P.deliver(t, content=f"🏦 FOMC {d.isoformat()} 聲明與上次相似度 {df['similarity'] * 100:.0f}%（刪 {len(df['removed'])}／增 {len(df['added'])} 句）",
                            text=txt, title="FOMC 聲明語氣解讀", engine_name=name)
        store.kv_set(key, True)
        return txt

    async def send_holdings_risk(self) -> None:
        """Weekly private holdings risk report: the owner's DM is the only destination, and only the done flag is stored."""
        from ..analytics import holdings_risk as HR       # stays out of the site build and the public repo
        r = await asyncio.to_thread(HR.build, self.engine.market, self.engine.portfolio)
        if r.get("empty"):
            return
        if r.get("error"):
            raise RuntimeError("holdings risk report has no portfolio yet")
        dm = await self._owner_dm()
        if not dm or not self._all_dm([dm]):
            raise RuntimeError("no owner DM reachable")
        if not await P.deliver(dm, text=HR.report_text(r), title="每週持股風險報告"):
            raise RuntimeError("DM not delivered")

    async def send_weekly(self, targets) -> None:
        eng = self.engine
        priv = self._private_audience(targets)
        sc = SC.evaluate(store.tracked_alerts(365, include_private=priv), eng.market.series("^GSPC"))
        f = WK.facts(eng, None if sc.get("error") else sc, private=priv)
        pack = context.build(eng, "full", private=priv)
        txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.WEEKLY.format(facts=WK.facts_text(f)), 3000)
        self._ai_gate(name)
        for t in targets:
            await P.deliver(t, slides=lambda: CMD.deck_weekly(f),
                            embeds=lambda: CMD.embed_weekly(f), text=txt, title="每週復盤與下週展望", engine_name=name)
        store.kv_set("weekly_last", {"ts": time.time(), "stage": f.get("stage_idx"), "ssi": f.get("ssi")})

    async def send_morning(self, targets, title: str, session: str) -> None:
        eng = self.engine
        facts, txt, name = await MO.morning_call(eng, title, session, private=self._private_audience(targets))
        self._ai_gate(name)
        theme = MO.first_section(txt)
        sent = False
        for t in targets:
            sent = bool(await P.deliver(t, slides=lambda: _S().deck_morning(eng, facts, theme, title, session),
                                        embeds=lambda: E.dashboard(eng), text=txt, title=f"{title}｜交易台觀點",
                                        engine_name=name)) or sent
        return sent

    async def send_earnings_board(self, targets, private: bool = True) -> None:
        eng = self.engine
        board, txt, name = await MO.earnings_board(eng, private=private and self._private_audience(targets))
        self._ai_gate(name)
        for t in targets:
            await P.deliver(t, slides=lambda: _S().deck_earnings_board(board), text=txt,
                            title="華爾街財報季重點", engine_name=name)

    async def send_taiwan(self, targets, title: str = "台股籌碼情報") -> None:
        eng = self.engine
        if not eng.taiwan.flows and not eng.taiwan.futures:
            await eng.taiwan.refresh()
        pack = context.build(eng, "asia", private=self._private_audience(targets))
        txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.TAIWAN.format(
            title=title, extra="\n".join(eng.taiwan.summary_lines())), 2500)
        self._ai_gate(name)
        sent = False
        for t in targets:
            sent = bool(await P.deliver(t, slides=lambda: _S().deck_taiwan(eng, title), text=txt,
                                        title=f"{title}｜AI 台股觀點", engine_name=name)) or sent
        return sent

    async def send_briefing(self, targets, title: str, kind: str) -> None:
        if not isinstance(targets, (list, tuple)):
            targets = [targets]
        if kind == "taiwan":
            return await self.send_taiwan(targets, title)
        if kind in ("morning_call", "morning_recap"):
            session = "美股開盤前" if kind == "morning_call" else "美股收盤後・亞洲開盤前"
            return await self.send_morning(targets, title, session)
        focus = {"us_close": "us", "us_pre": "us", "asia_open": "asia", "europe": "europe",
                 "weekend": "full"}.get(kind, "full")
        pack = context.build(self.engine, focus, private=self._private_audience(targets))
        txt, eng_name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.FULL_BRIEF.format(title=title), 6000)
        self._ai_gate(eng_name)
        from . import slides as S
        sent = False
        for t in targets:
            sent = bool(await P.deliver(t, content=f"## 📡 {title}",
                                        slides=lambda: S.deck_risk(self.engine, ("overview", "markets")),
                                        embeds=lambda: [E.risk(self.engine), E.dashboard(self.engine)],
                                        text=txt, title=f"{title}｜首席策略師研判", engine_name=eng_name)) or sent
        return sent


def _S():
    from . import slides
    return slides


PF_MARKET_ZH = {"us": "美股", "tw": "台股", "hk": "港股", "jp": "日股", "kr": "韓股", "cn": "陸股", "au": "澳股", "in": "印股",
                "eu": "歐股", "uk": "英股", "crypto": "加密貨幣"}
VOL_LIKE = {"^VIX", "^VIX9D", "^VIX3M", "^VVIX", "^MOVE", "^SKEW", "DX-Y.NYB", "GC=F", "TLT", "IEF", "SHY"}
SAFE_HAVEN_FX = {"JPY=X", "CHF=X"}   # USD/JPY falling = yen strength = risk-off


def _alert_kind(key: str) -> Optional[str]:
    """Classify an alert for the scorecard: 'risk' (should precede weakness), 'news', or None (info)."""
    if key.startswith(("ssi_level", "ssi_jump", "vix_backwardation", "gamma_flip", "pf_dd", "playbook:", "shock:", "regime:",
                       "intel:confirm:", "intel:level:", "danger:", "canary:")):
        return "risk"
    if key.startswith("news:"):
        return "news"
    if key.startswith("sigma:"):
        _, t, _, sign = key.split(":", 3) if key.count(":") >= 3 else (None, None, None, "0")
        sign = int(sign)
        if (t in VOL_LIKE and sign > 0) or (t in SAFE_HAVEN_FX and sign < 0) or \
                (t not in VOL_LIKE and t not in SAFE_HAVEN_FX and sign < 0):
            return "risk"
    return None


# ======================================================================
#   Slash commands
# ======================================================================
FOCUS = [app_commands.Choice(name=n, value=v) for n, v in
         [("全球總覽", "full"), ("美國", "us"), ("亞洲", "asia"), ("歐洲", "europe"),
          ("總經/利率", "macro"), ("加密", "crypto"), ("我的持倉", "portfolio")]]
GROUPS = [app_commands.Choice(name=E.GROUP_TITLES[g], value=g) for g in E.GROUP_TITLES]


def _ticker_stats(s: pd.Series, spy: pd.Series) -> dict:
    s = s.dropna()
    r = np.log(s).diff().dropna()
    out = {"price": float(s.iloc[-1]), "d1": float(s.iloc[-1] / s.iloc[-2] - 1) * 100}
    for lbl, n in (("1M", 21), ("3M", 63), ("1Y", 252)):
        if len(s) > n:
            out[lbl] = float(s.iloc[-1] / s.iloc[-n - 1] - 1) * 100
    out["vol20_ann"] = float(r.iloc[-20:].std() * math.sqrt(252) * 100)
    out["sigma"] = float(r.iloc[-1] / r.iloc[-61:-1].std()) if len(r) > 61 else None
    hi = s.iloc[-252:].max()
    out["from_52w_high"] = float(s.iloc[-1] / hi - 1) * 100
    for n in (50, 200):
        if len(s) >= n:
            out[f"vs_ma{n}"] = float(s.iloc[-1] / s.iloc[-n:].mean() - 1) * 100
    d = s.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / 14).mean(), (-d.clip(upper=0)).ewm(alpha=1 / 14).mean()
    out["rsi14"] = float(100 - 100 / (1 + up.iloc[-1] / dn.iloc[-1])) if dn.iloc[-1] else 100.0
    if len(spy) > 60:
        j = pd.concat([r, np.log(spy).diff()], axis=1).dropna().iloc[-252:]
        if len(j) > 60:
            out["beta_1y"] = float(j.cov().iloc[0, 1] / j.iloc[:, 1].var())
            out["corr_1y"] = float(j.corr().iloc[0, 1])
    return out


# commands anyone in the server may use; everything else (holdings, AI briefs, control) is owner-only
PUBLIC_COMMANDS = {"events", "filings", "company", "kronos", "dashboard", "risk", "crash", "market", "macro", "gamma", "news", "calendar", "quote",
                   "scorecard", "earnings_week", "shock", "intel", "outlook", "alert", "alerts", "alert_remove", "status"}


_RB_ICON = {"exit2": "🔴", "exit1": "🟠", "trim": "🟡", "add": "🟢", "pend": "⏳", "hold": "⚪"}


def personal_embed(d: Dict) -> "discord.Embed":
    """Private: the next two weeks' events for the holdings, data checks, and today's P&L split (prices vs USD/TWD)."""
    ev = d.get("events") or {}
    e = discord.Embed(title=f"📅 持股事件雷達＋資料檢查（未來 {ev.get('horizon', 14)} 天，僅你可見）", color=0x2B8A3E,
                      timestamp=datetime.now(timezone.utc),
                      description=(f"{ev.get('n_earn', 0)} 檔持股公布財報（合計佔持股 {ev.get('earn_weight', 0):.0f}%）、"
                                   f"{ev.get('n_macro', 0)} 個最高重要度總經事件。日期為美東；總經事件影響全部持股。"))
    lines = []
    for dd in (ev.get("days") or [])[:12]:
        parts = []
        for x in dd["items"]:
            if x["kind"] == "macro":
                parts.append(f"🏛️ {x['zh']}" + (f"・台北 {x['tpe']}" if x.get("tpe") else ""))
            else:
                t = {"pre": "盤前", "after": "盤後"}.get(x.get("time"), "")
                parts.append(f"📊 {x['sym']} 財報{t}（{x['weight']:.0f}%）")
        lines.append(("⚠️ " if dd["stacked"] else "") + f"**{dd['date'][5:]}**　" + "；".join(parts))
    e.add_field(name="事件（⚠️＝同一天疊加）", value="\n".join(lines)[:1020] or "未來兩週沒有持股財報或最高重要度總經事件", inline=False)
    b = ev.get("busiest")
    if b:
        e.add_field(name="最密集的一天", value=f"{b['date']}：{len(b['items'])} 個事件同日，波動可能疊加", inline=False)
    sp = d.get("split")
    if sp:
        fxc = f"{sp['fx_chg_pct']:+.2f}%" if sp.get("fx_chg_pct") is not None else "匯率漲跌缺"     # Python < 3.12: no nested same-quote f-strings
        e.add_field(name="今日損益拆解（新台幣）",
                    value=f"股價 {sp['price']:+,.0f}｜美元匯率 {sp['fx']:+,.0f}（{fxc}）｜合計 {sp['total']:+,.0f}"
                          + (f"\n{sp['missing']} 檔缺今日漲跌，未計入" if sp.get("missing") else ""), inline=False)
    fx_ = d.get("factors")
    if fx_:
        e.add_field(name=f"🧭 風格曝險（因子模型，涵蓋 {fx_['covered'] * 100:.0f}% 市值）",
                    value="\n".join(fx_["lines"])[:1020], inline=False)
    ex_ = d.get("exposure")
    if ex_:
        pc = lambda v: f"{v * 100:.0f}%" if v is not None else "—"  # noqa: E731
        lines = [f"加權後：中國 {pc(ex_['agg']['china'])}・台灣 {pc(ex_['agg']['taiwan'])}・美國 {pc(ex_['agg']['us'])}"]
        lines += [f"{s_}：中國 {pc(c)}・台灣 {pc(t)}" + (f"・最大客戶 {pc(k)}" if k else "") for s_, c, t, k in ex_["per"][:8]]
        e.add_field(name="🌏 營收曝險（SEC 年報；— ＝未單獨揭露）", value="\n".join(lines)[:1020], inline=False)
    iss = d.get("sanity") or []
    e.add_field(name="資料檢查", value="\n".join(f"⚠️ {i['sym']}：{i['zh']}" for i in iss)[:1020] if iss else "✅ 全部正常：成本、報價日期、單日漲跌都在合理範圍",
                inline=False)
    e.set_footer(text="事件來自 Nasdaq 財報／經濟日曆；檢查只看資料是否合理，不是買賣建議")
    return e


def rules_embed(rbk: Dict) -> "discord.Embed":
    """The holdings rulebook as one private embed: per holding, which of the user's rules are met."""
    e = discord.Embed(title="📋 我的持股規則檢查（僅你可見）", color=0x5865F2, timestamp=datetime.now(timezone.utc),
                      description=f"檢查時間 {datetime.now(ZoneInfo('Asia/Taipei')).strftime('%Y-%m-%d %H:%M')} 台北｜使用的收盤價 {rbk.get('asof') or '—'}"
                                  + (f"｜壓力指數 {rbk['ssi']:.0f}" if rbk.get("ssi") is not None else ""))
    for r in rbk.get("rows", [])[:24]:
        lines = []
        for grp, lab in (("exit", "出場檢查"), ("trim", "減碼檢查")):
            hit = [c for c in r["checks"] if c["group"] == grp and c["met"] is True]
            n = sum(c["group"] == grp for c in r["checks"])
            lines.append(f"{lab} {len(hit)}/{n}" + ("：" + "、".join(f"{c['zh']}（{c['txt']}）" for c in hit) if hit else ""))
        miss = [c["zh"] for c in r["checks"] if c["group"] == "add" and c["met"] is False]
        lines.append(f"加碼條件 {r['add_met']}/{r['add_n']}" + ("（未成立：" + "、".join(miss) + "）" if miss else ""))
        pnl = f"｜損益 {r['pnl_pct']:+.0f}%" if r.get("pnl_pct") is not None else ""
        e.add_field(name=f"{_RB_ICON[r['state']]} {r['sym']} {r['name']}｜佔比 {r['weight']:.1f}%{pnl}｜{r['zh']}"[:256],
                    value="\n".join(lines)[:1024], inline=False)
    e.set_footer(text="依 settings.yaml 的 rulebook 規則逐項檢查（華爾街常用的論點停損、趨勢、部位上限紀律），不是買賣指令。"
                      "自問：如果今天手上是現金，會用現在的價格買這麼多嗎？")
    return e


def _owner_id() -> str:
    return str(store.kv_get("owner_id") or OWNER_USER_ID or "")


def is_owner(it: discord.Interaction) -> bool:
    oid = _owner_id()
    if oid:
        return str(it.user.id) == oid
    # Do not grant a server administrator access to an unclaimed personal portfolio.
    if SETTINGS.get("portfolio", {}).get("enabled"):
        return False
    # Admin setup remains available on installations without a personal portfolio.
    return bool(it.guild and getattr(it.user, "guild_permissions", None) and it.user.guild_permissions.manage_guild)


def register_commands(bot: Sentinel) -> None:
    tree, eng = bot.tree, bot.engine

    async def _check(it: discord.Interaction) -> bool:
        name = it.command.name if it.command else str((it.data or {}).get("name", ""))
        if name in PUBLIC_COMMANDS or is_owner(it):
            return True
        msg = ("🔒 這個指令只限 bot 擁有者使用（涉及持倉或 bot 控制）。" if _owner_id() else
               "🔒 尚未指定 Bot 擁有者。請由部署者在本機設定 OWNER_USER_ID。")
        await it.response.send_message(msg, ephemeral=True)
        return False
    tree.interaction_check = _check  # type: ignore[assignment]

    @tree.error
    async def _on_error(it: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CheckFailure):
            return
        log.error("command %s failed", it.command.name if it.command else "?", exc_info=error)
        msg = "❌ 指令執行失敗，已記錄錯誤。可用 /status 查看資料源狀態。"
        try:
            if it.response.is_done():
                await it.followup.send(msg, ephemeral=True)
            else:
                await it.response.send_message(msg, ephemeral=True)
        except Exception:  # noqa: BLE001
            pass

    async def ready_or_wait(it: discord.Interaction) -> bool:
        if not eng.ready and eng.stress is None:
            await it.followup.send("⏳ 資料引擎首次啟動中（下載全球 20 年歷史約 1–3 分鐘），請稍後再試。", ephemeral=P.private_reply(it))
            return False
        return True

    @tree.command(name="dashboard", description="全球金融戰情室：壓力指數 + 全資產即時總覽")
    async def dashboard(it: discord.Interaction):
        await it.response.defer(thinking=True)
        if await ready_or_wait(it):
            await P.deliver(it, slides=lambda: _S().deck_risk(eng, ("overview", "markets")), embeds=lambda: E.dashboard(eng))

    @tree.command(name="risk", description="系統性壓力指數 SSI：區塊、推升因子、崩跌機率")
    async def risk(it: discord.Interaction):
        await it.response.defer(thinking=True)
        if await ready_or_wait(it):
            await P.deliver(it, slides=lambda: _S().deck_risk(eng, ("overview", "blocks", "trend", "crash")), embeds=lambda: E.risk(eng))

    @tree.command(name="crash", description="崩跌機率實證回測（依目前壓力區間）")
    async def crash(it: discord.Interaction):
        await it.response.defer(thinking=True)
        if await ready_or_wait(it):
            await P.deliver(it, slides=lambda: _S().deck_risk(eng, ("crash",)), embeds=lambda: E.crash(eng))

    @tree.command(name="command", description="戰情總控台：風險階段、衝擊雷達、風險劇本行動清單、事件日曆")
    async def command(it: discord.Interaction):
        await P.defer_reply(it, private=True)
        if await ready_or_wait(it):
            await P.deliver(it, slides=lambda: CMD.deck_command(eng), embeds=lambda: CMD.embed_command(eng))

    @tree.command(name="shock", description="衝擊雷達：下一次金融衝擊可能從哪裡點火 + 模型歷史準確度")
    async def shock(it: discord.Interaction):
        await it.response.defer(thinking=True)
        if await ready_or_wait(it):
            await P.deliver(it, slides=lambda: CMD.deck_shock(eng), embeds=lambda: CMD.embed_shock(eng))

    @tree.command(name="outlook", description="全方位風險展望：總經衰退、金融海嘯、信用、銀行、估值、財報、產業、新聞，含 1–12 個月預測")
    @app_commands.describe(ai="加上 AI 綜合研判（僅擁有者）")
    async def outlook(it: discord.Interaction, ai: bool = False):
        await it.response.defer(thinking=True)
        if not await ready_or_wait(it):
            return
        txt, name = None, ""
        if ai and is_owner(it):
            pack = context.build(eng, "full", private=False)
            txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.OUTLOOK, 4000)
        elif ai:
            await it.followup.send("🔒 AI 研判僅限擁有者；以下為數據版。", ephemeral=True)
        await P.deliver(it, embeds=lambda: CMD.embed_outlook(eng), text=txt, title="全方位風險研判", engine_name=name)

    @tree.command(name="intel", description="情報融合：新聞情報 × 市場價格 × 總經象限 → 新聞是否被價格確認＋證據帳本")
    @app_commands.describe(ai="加上 AI 情報融合研判（僅擁有者）")
    async def intel(it: discord.Interaction, ai: bool = False):
        own = is_owner(it)
        await P.defer_reply(it, private=own)
        if not await ready_or_wait(it):
            return
        txt, name = None, ""
        if ai and own:
            pack = context.build(eng, "full")
            txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.INTEL, 4000)
        elif ai:
            await it.followup.send("🔒 AI 研判僅限擁有者；以下為數據版。", ephemeral=True)
        await P.deliver(it, slides=lambda: CMD.deck_intel(eng, private=own), embeds=lambda: CMD.embed_intel(eng, private=own),
                        text=txt, title="情報融合研判", engine_name=name)

    @tree.command(name="market", description="查看某一資產類別的即時全表")
    @app_commands.choices(group=GROUPS)
    async def market(it: discord.Interaction, group: app_commands.Choice[str]):
        await it.response.defer(thinking=True)
        if await ready_or_wait(it):
            await P.deliver(it, slides=lambda: P.v_market_group(eng, group.value), embeds=lambda: E.market_group(eng, group.value))

    @tree.command(name="macro", description="總經象限 + FRED 信用/流動性/利率/就業/通膨")
    async def macro(it: discord.Interaction):
        await it.response.defer(thinking=True)
        await P.deliver(it, slides=lambda: P.v_macro(eng), embeds=lambda: E.macro(eng))

    @tree.command(name="stability", description="金融穩定監測：財政部發債、短期資金市場、美債基差交易、AI 資本支出")
    async def stability(it: discord.Interaction):
        await it.response.defer(thinking=True)
        await P.deliver(it, embeds=lambda: E.stability(eng))

    @tree.command(name="scores", description="個股評分表：美股／台股／港股 技術面＋情報面，由高到低（量化篩選，非推薦）")
    @app_commands.choices(market=[app_commands.Choice(name="美股", value="us"), app_commands.Choice(name="台股", value="tw"),
                                  app_commands.Choice(name="港股", value="hk")])
    async def scores(it: discord.Interaction, market: app_commands.Choice[str]):
        await it.response.defer(thinking=True)
        if not await ready_or_wait(it):
            return
        m = ((eng.scores or {}).get("markets") or {}).get(market.value)
        if not m:
            await it.followup.send("個股資料還在載入（第一次約需 1–2 分鐘），請稍後再試。")
            return
        e = discord.Embed(title=f"📊 {m['label']}個股評分（由高到低）", color=0x3987E5,
                          description=f"資料日 {m['asof']}｜技術面 60% ＋ 情報面 40%｜量化篩選，不是買賣建議")
        for chunk in range(0, min(len(m["rows"]), 20), 10):
            lines = []
            for r in m["rows"][chunk:chunk + 10]:
                why = "；".join(x["zh"] for x in (r["reasons"][:2] + [{"zh": i["zh"]} for i in r["intel_inputs"][:1]]))
                lines.append(f"**{r['rank']}. {r['name']}** `{r['code']}` {r.get('theme', '')} **{r['score']:.0f}**（技術 {r['tech']:.0f}"
                             + (f"／情報 {r['intel']:.0f}" if r.get("intel") is not None else "") + f"）\n└ {why[:120]}")
            e.add_field(name=f"第 {chunk + 1}–{chunk + len(lines)} 名", value="\n".join(lines)[:1024], inline=False)
        br = m.get("breadth") or {}
        a200 = br.get("above200")
        e.set_footer(text=f"評分池 {br.get('n')} 檔｜站上 200 日線 " + (f"{a200:.0f}%" if a200 is not None else "—") + "｜完整表與理由：情報站網頁「個股評分」分頁")
        await it.followup.send(embed=e)

    @tree.command(name="signals", description="技術型態觀察：多頭回檔／帶量突破／黃金交叉／超賣反彈，由強到弱（規則篩選，非建議）")
    @app_commands.choices(market=[app_commands.Choice(name="美股", value="us"), app_commands.Choice(name="台股", value="tw"),
                                  app_commands.Choice(name="港股", value="hk")])
    async def signals_cmd(it: discord.Interaction, market: app_commands.Choice[str]):
        await it.response.defer(thinking=True)
        if not await ready_or_wait(it):
            return
        m = ((eng.signals or {}).get("markets") or {}).get(market.value)
        if not m:
            await it.followup.send("個股資料還在載入，請稍後再試。")
            return
        e = discord.Embed(title=f"🎯 {m['label']}技術型態觀察（由強到弱）", color=0x2FBF71,
                          description=f"資料日 {m['asof']}｜掃描 {m['n_universe']} 檔、{len(m['rows'])} 檔有訊號｜"
                                      "規則篩選，不是買賣建議；收盤跌破失效線＝型態失敗")
        tc = m.get("tiers") or {}
        e.description += f"\n在參考區間內 {tc.get('A', 0) + tc.get('B', 0)}｜等拉回 {tc.get('C', 0)}｜快成立 {tc.get('D', 0)}"
        lines = []
        for r in [x for x in m["rows"] if x.get("tier") in ("A", "B")][:10]:
            h = r["patterns"][0]
            tag = "🆕" if r.get("new") else ""
            lines.append(f"**{r['rank']}. {r['name']}** `{r['code']}` {tag}{h['label']} **{r['strength']:.0f}**｜{r.get('theme', '')}\n"
                         f"└ 現價 {r['price']:.2f}｜型態支撐參考區 {h['plan']['zone_lo']:.2f}–{h['plan']['zone_hi']:.2f}"
                         f"（{'在區內' if h['plan']['in_zone'] else '區外'}）｜失效線 {r['inv']:.2f}（-{r['risk_pct']:.1f}%）")
        for i in range(0, len(lines), 5):
            e.add_field(name=f"在參考區間內（{i + 1}–{min(i + 5, len(lines))}）", value="\n".join(lines[i:i + 5])[:1024], inline=False)
        cs = [r for r in m["rows"] if r.get("tier") == "C"][:8]
        if cs:
            e.add_field(name="等拉回（區間可當掛單參考）", inline=False, value="\n".join(
                f"{r['name']} `{r['code']}` {r['patterns'][0]['label']}｜現價 {r['price']:.2f} → 區間 "
                f"{r['patterns'][0]['plan']['zone_lo']:.2f}–{r['patterns'][0]['plan']['zone_hi']:.2f}｜失效 {r['inv']:.2f}" for r in cs)[:1024])
        near = [r for r in m.get("all", []) if r.get("tier") == "D"][:6]
        if near:
            e.add_field(name="快成立（尚未成立）— 型態成立條件", value="\n".join(
                f"{r['name']} `{r['code']}`：{r['status'].get('when') or r['status']['why']}" for r in near)[:1024], inline=False)
        bt = m.get("backtest") or {}
        from ..analytics.signals import PATTERNS as _PT
        e.set_footer(text="過去約兩年 20 日後上漲比例：" + "、".join(
            f"{_PT.get(k, (k,))[0]} {v['win']:.0f}%（n={v['n']}）" for k, v in bt.items() if v.get("win") is not None) + f"｜基準 {next(iter(bt.values())).get('base_win') or 0:.0f}%")
        await it.followup.send(embed=e)

    @tree.command(name="econ", description="未來 7 天重要經濟數據（FOMC、CPI、PPI、非農…）：預期、前值與最近公布結果")
    async def econ_cmd(it: discord.Interaction):
        await it.response.defer(thinking=True)
        if not await ready_or_wait(it):
            return
        ev = getattr(eng, "econ_view", None) or {}
        if not ev.get("available"):
            await it.followup.send("經濟日曆資料還在載入，請稍後再試。")
            return
        await it.followup.send(embed=EP.econ_week_embed(ev))

    @tree.command(name="techearn", description="科技／半導體財報分析：營收年增、毛利率、EPS 驚喜、下次財報（追蹤池，例如 NVDA、AMD）")
    @app_commands.describe(ticker="美股代號，例如 NVDA、AVGO、MSFT")
    async def techearn_cmd(it: discord.Interaction, ticker: str):
        await it.response.defer(thinking=True)
        if not await ready_or_wait(it):
            return
        te = getattr(eng, "techearn", None) or {}
        sym = ticker.strip().upper().replace(".", "-")
        r = next((x for x in te.get("rows", []) if x["sym"] == sym), None)
        if not r:
            names = "、".join(x["sym"] for x in te.get("rows", [])[:40])
            await it.followup.send(f"⚠️ {sym} 不在追蹤池的科技／半導體名單。可查：{names}")
            return
        await it.followup.send(embed=EP.tech_embed(r))

    @tree.command(name="events", description="追蹤四市場公司行動、修訂及公告後 1、5、20 日表現，僅本人可見")
    @app_commands.describe(ticker="例如 2330、NVDA、0700.HK、7203.T，留空查看全市場",
                           market="可只選市場，代號和市場都留空看四市場總覽", view="預設顯示公告與申報")
    @app_commands.choices(market=[app_commands.Choice(name=n, value=k) for k, n in
                                  (("tw", "台股"), ("us", "美股"), ("hk", "港股"), ("jp", "日股"))],
                          view=[app_commands.Choice(name=n, value=k) for k, n in
                                (("docs", "公告與申報"), ("actions", "公司行動"), ("links", "版本與轉述"),
                                 ("impact", "公告後表現"))])
    async def events_cmd(it: discord.Interaction, ticker: Optional[str] = None, market: Optional[str] = None,
                         view: str = "docs"):
        from ..data import company as hub
        from ..data.stock_id import MARKETS, identify, resolve
        try:
            mk = identify(ticker, market or "")[1] if ticker else (market or "tw")
            if mk not in MARKETS or view not in hub.EVENT_VIEWS:
                raise ValueError
        except ValueError:
            return await it.response.send_message("請確認股票代號、市場與查詢類別。", ephemeral=True)
        await it.response.defer(thinking=True, ephemeral=True)
        if not ticker and not market:
            card = hub.market_card(await hub.public_summary(), view)
            return await it.followup.send(embed=card, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
        data = await hub.public_book(mk)
        sym = resolve(ticker, (data or {}).get("stocks", {}), market or "")[0] if ticker else None
        return await it.followup.send(embed=hub.event_card(sym, mk, data, view), ephemeral=True,
                                      allowed_mentions=discord.AllowedMentions.none())

    @tree.command(name="filings", description="查台美港日最新公司公告與申報來源，僅本人可見")
    @app_commands.describe(ticker="例如 2330、NVDA、0700.HK、7203.T", market="純數字可指定市場")
    @app_commands.choices(market=[app_commands.Choice(name=n, value=k) for k, n in
                                  (("tw", "台股"), ("us", "美股"), ("hk", "港股"), ("jp", "日股"))])
    async def filings_cmd(it: discord.Interaction, ticker: str, market: Optional[str] = None):
        from ..data import company as hub
        from ..data.stock_id import identify, resolve
        try:
            _, mk = identify(ticker, market or "")
        except ValueError:
            return await it.response.send_message("請確認股票代號與市場。", ephemeral=True)
        await it.response.defer(thinking=True, ephemeral=True)
        data = await hub.public_book(mk)
        sym, _ = resolve(ticker, (data or {}).get("stocks", {}), market or "")
        return await it.followup.send(embed=hub.filings(sym, mk, data), ephemeral=True,
                                      allowed_mentions=discord.AllowedMentions.none())

    @tree.command(name="company", description="查台美港日的公開個股情報、事件與資料缺漏（僅本人可見）")
    @app_commands.describe(ticker="代號如 2330、NVDA、0700.HK、7203.T、285A.T、BRK.B", market="純數字可指定市場")
    @app_commands.choices(market=[app_commands.Choice(name=n, value=k) for k, n in
                                  (("tw", "台股"), ("us", "美股"), ("hk", "港股"), ("jp", "日股"))])
    async def company_cmd(it: discord.Interaction, ticker: str, market: Optional[str] = None):
        from ..data import company as hub
        from ..data.stock_id import identify, resolve
        try:
            _, mk = identify(ticker, market or "")
        except ValueError:
            return await it.response.send_message("代號或市場不符。請輸入 2330、NVDA、0700.HK 或 7203.T。", ephemeral=True)
        await it.response.defer(thinking=True, ephemeral=True)
        data, screen = await hub.feeds(mk)
        sym, _ = resolve(ticker, (data or {}).get("stocks", {}), market or "")
        return await it.followup.send(embed=hub.standalone(sym, mk, data, screen), ephemeral=True,
                                      allowed_mentions=discord.AllowedMentions.none())

    @tree.command(name="stock", description="台美港日個股情報、技術排名、財報、重大事件與資料缺漏")
    @app_commands.describe(ticker="例如 2330、NVDA、0700.HK、7203.T、285A.T、BRK.B", market="選填市場，輸入純數字時可指定港股或日股")
    @app_commands.choices(market=[app_commands.Choice(name=n, value=k) for k, n in
                                  (("tw", "台股"), ("us", "美股"), ("hk", "港股"), ("jp", "日股"))])
    async def stock_cmd(it: discord.Interaction, ticker: str, market: Optional[str] = None):
        from ..analytics import lookup as LK
        from ..data import company as hub
        from ..data.stock_id import identify, resolve
        try:
            _, mk = identify(ticker, market or "")
        except ValueError:
            return await it.response.send_message("代號或市場不符。請輸入 2330、NVDA、0700.HK 或 7203.T。", ephemeral=True)
        await it.response.defer(thinking=True, ephemeral=True)
        data, screen = await hub.feeds(mk)
        sym, _ = resolve(ticker, (data or {}).get("stocks", {}), market or "")
        baseline = (data or {}).get("stocks", {}).get(sym)
        res = {}
        if mk != "jp":
            if not baseline and not await ready_or_wait(it):
                return
            try:
                res = await LK.lookup(eng, sym)
            except Exception:
                logging.getLogger(__name__).exception("Individual score unavailable, retaining public screen")
        mentions = discord.AllowedMentions.none()
        if not res.get("ok"):
            if baseline or (screen or {}).get(sym):
                return await it.followup.send(embed=hub.standalone(sym, mk, data, screen), ephemeral=True, allowed_mentions=mentions)
            message = res.get("error") or ("本期名單未收錄此代號" if data else "個股資料暫時無法連線")
            return await it.followup.send(f"⚠️ {message} ｜ {hub.url(sym)}", ephemeral=True, allowed_mentions=mentions)
        r, sg, st = res["row"], res.get("signal"), res.get("status") or {}
        e = discord.Embed(title=f"🔎 {r['name']}（{res['sym']}）", color=0x3987E5,
                          description=f"{res['label']}評分池 {res['n']} 檔中排第 **{r['rank']}** 名｜綜合 **{r['score']:.0f}**"
                                      f"（技術 {r['tech']:.0f}" + (f"／情報 {r['intel']:.0f}" if r.get("intel") is not None else "／情報面無資料")
                                      + f"）｜資料日 {res['asof']}" + ("" if res["in_universe"] else "\n（不在固定評分池，這次是臨時加入同市場一起比較）"))
        e.add_field(name="技術面理由", value="；".join(x["zh"] for x in r["reasons"][:5]) or "—", inline=False)
        if r.get("intel_inputs"):
            e.add_field(name="情報面", value="；".join(i["zh"] for i in r["intel_inputs"])[:1024], inline=False)
        if sg:
            h = sg["patterns"][0]
            pl = h.get("plan") or {}
            e.add_field(name="技術型態（規則參考）", value=(f"{h['label']}，強度 {sg['strength']:.0f}\n▶ 歷史型態支撐參考區：{pl.get('zone', '—')}；{pl.get('where', '')}\n"
                                                    f"▶ 型態失效觀察線：收盤跌破 {sg['inv']:.2f}（-{sg['risk_pct']:.1f}%）"
                                                    + (f"\n▶ 上方壓力：52 週高 {pl['target']:.2f}（+{pl['target_pct']:.0f}%）" if pl.get("target") else ""))[:1024],
                        inline=False)
        elif st:
            wp = st.get("plan") or {}
            ref = (f"\n▶ 次級支撐觀察區（尚無型態成立）：{wp['zone']}；{wp['where']}\n▶ 參考失效線：{wp['inv']:.2f}" if wp else "")
            e.add_field(name="目前狀態", value=f"{st.get('label')}：{st.get('why', '')}\n▶ 型態成立條件：{st.get('when') or '—'}{ref}"[:1024], inline=False)
        g = lambda v, f: "—" if v is None else format(v, f)  # noqa: E731
        e.add_field(name="報酬", value=f"今日 {g(r['r1d'], '+.1f')}%｜1 月 {g(r['r1m'], '+.1f')}%｜6 月 {g(r['r6'], '+.0f')}%｜RSI {g(r['rsi'], '.0f')}", inline=False)
        e.set_footer(text="規則化量化篩選 · Kronos 正式權重 0%")
        hub.add_public(e, sym, mk, data, screen)
        await it.followup.send(embed=e, ephemeral=True, allowed_mentions=mentions)

    @tree.command(name="themes", description="族群強弱：半導體、AI 伺服器、國防軍工…（美股／台股／港股）")
    async def themes_cmd(it: discord.Interaction):
        await it.response.defer(thinking=True)
        if not await ready_or_wait(it):
            return
        th = (eng.scores or {}).get("themes") or []
        if not th:
            await it.followup.send("個股資料還在載入，請稍後再試。")
            return
        mk = list((eng.scores or {}).get("markets") or {})
        lab = {k: eng.scores["markets"][k]["label"] for k in mk}
        lines = []
        for t in th:
            per = "／".join(f"{lab[k]} {t['per'][k]['score']:.0f}" for k in mk if t["per"].get(k) and t["per"][k].get("score") is not None)
            lead = "、".join(n for k in mk if t["per"].get(k) for n, _, _ in t["per"][k]["leaders"][:1])
            lines.append(f"**{t['theme']}** {t['score']:.0f}（{per}）｜領頭：{lead}")
        e = discord.Embed(title="🧭 族群強弱（平均綜合分數，50＝中性）", color=0x3987E5, description="\n".join(lines)[:4000])
        await it.followup.send(embed=e)

    @tree.command(name="gamma", description="SPX 選擇權造市商 Gamma、零Gamma翻轉點、Put/Call 牆")
    async def gamma(it: discord.Interaction):
        await it.response.defer(thinking=True)
        await P.deliver(it, slides=lambda: P.v_gamma(eng), embeds=lambda: E.options(eng))

    @tree.command(name="portfolio", description="持倉風險駕駛艙：VaR、β、風險貢獻、集中度")
    async def portfolio(it: discord.Interaction):
        await P.defer_reply(it, private=True)
        if await ready_or_wait(it):
            await P.deliver(it, slides=lambda: _S().deck_portfolio(eng)[:-1], embeds=lambda: E.portfolio(eng))

    @tree.command(name="xray", description="持倉 X 光：獨立押注數、相關群聚、自訂情境、波動停損線、事件暴露")
    async def xray(it: discord.Interaction):
        await P.defer_reply(it, private=True)
        if await ready_or_wait(it):
            await P.deliver(it, slides=lambda: CMD.deck_xray(eng), embeds=lambda: CMD.embed_xray(eng))

    @tree.command(name="stresstest", description="用真實歷史危機價格重播你的持倉")
    async def stresstest(it: discord.Interaction):
        await P.defer_reply(it, private=True)
        if await ready_or_wait(it):
            await P.deliver(it, slides=lambda: _S().deck_portfolio(eng)[-1:], embeds=lambda: E.stress_test(eng))

    @tree.command(name="news", description="全球金融情報流（依風險分數排序，可搜尋）")
    @app_commands.describe(query="關鍵字（選填），例如 Fed、yen、Nvidia", latest="改用最新時間排序")
    async def news(it: discord.Interaction, query: Optional[str] = None, latest: bool = False):
        await it.response.defer(thinking=True)
        await P.deliver(it, slides=lambda: P.v_news(eng, query, latest), embeds=lambda: E.news(eng, query, latest))

    @tree.command(name="calendar", description="未來 14 天：FOMC、CPI/非農等總經數據、持股財報")
    async def calendar(it: discord.Interaction):
        own = is_owner(it)
        await P.defer_reply(it, private=own)
        await P.deliver(it, slides=lambda: P.v_calendar(eng, own), embeds=lambda: E.calendar(eng, own))

    @tree.command(name="quote", description="任一標的機構級快速診斷（全球代號，如 NVDA、2330.TW、^N225、BTC-USD）")
    @app_commands.describe(ticker="Yahoo Finance 代號", ai="是否加上 AI 研判")
    async def quote(it: discord.Interaction, ticker: str, ai: bool = False):
        use_ai = ai and is_owner(it)
        await P.defer_reply(it, private=use_ai)
        t = ticker.strip().upper()
        try:
            s = eng.market.series(t)
            if len(s) < 60:
                s = await fetch_single(t, "2y")
            info = await fetch_info(t)
            st = _ticker_stats(s, eng.market.series("SPY"))
        except Exception as ex:  # noqa: BLE001
            await it.followup.send(f"❌ 無法取得 {t}：{ex}", ephemeral=P.private_reply(it))
            return
        e = discord.Embed(title=f"🔎 {info.get('shortName', t)} ({t})", color=0x2980B9)
        f = context.f
        e.description = (f"`{f(st['price'])}` **{f(st['d1'],2,pct=True,sign=True)}** σ{f(st.get('sigma'),1,sign=True)}\n"
                         f"1M {f(st.get('1M'),1,pct=True,sign=True)} · 3M {f(st.get('3M'),1,pct=True,sign=True)} · 1Y {f(st.get('1Y'),1,pct=True,sign=True)}\n"
                         f"距52週高 {f(st['from_52w_high'],1,pct=True)} · vs MA50 {f(st.get('vs_ma50'),1,pct=True,sign=True)} · vs MA200 {f(st.get('vs_ma200'),1,pct=True,sign=True)}\n"
                         f"RSI14 {f(st['rsi14'],0)} · 20日年化波動 {f(st['vol20_ann'],0)}% · β {f(st.get('beta_1y'))} · 相關 {f(st.get('corr_1y'))}")
        if info:
            e.add_field(name="基本面", value="\n".join(f"{k}: {v}" for k, v in info.items() if k != "shortName")[:1024])
        txt, name = None, ""
        if ai and not use_ai:                            # AI runs on the owner's credits and sees holdings
            await it.followup.send("🔒 AI 研判僅限擁有者；以下為數據版。", ephemeral=True)
        if use_ai:
            pack = context.build(eng, "us")
            txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.TICKER.format(
                t=t, extra=json.dumps({**st, **info}, ensure_ascii=False, default=str)), 2000)
        await P.deliver(it, slides=lambda: P.v_quote(t, info.get("shortName", t), st, info),
                        embeds=lambda: E.footer(e, eng), text=txt, title=f"{t} AI 研判", engine_name=name)

    @tree.command(name="brief", description="首席策略師完整研判（AI + 全部即時數據）")
    @app_commands.choices(focus=FOCUS)
    async def brief(it: discord.Interaction, focus: Optional[app_commands.Choice[str]] = None):
        await P.defer_reply(it, private=True)
        if not await ready_or_wait(it):
            return
        fv = focus.value if focus else "full"
        pack = context.build(eng, fv)
        txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.FULL_BRIEF.format(
            title=f"{focus.name if focus else '全球總覽'} 戰略簡報"), 6000)
        await P.deliver(it, slides=lambda: _S().deck_risk(eng, ("overview",)), embeds=lambda: E.risk(eng),
                        text=txt, title=f"{focus.name if focus else '全球總覽'}｜首席策略師研判", engine_name=name)

    @tree.command(name="fomc", description="最近一次 FOMC 聲明 vs 上次：逐句差異與 AI 鷹鴿語氣解讀")
    async def fomc(it: discord.Interaction):
        await P.defer_reply(it, private=True)
        try:
            pair = await FOMC.latest_pair(max_age_days=200)
        except Exception as e:  # noqa: BLE001
            await it.followup.send(f"❌ 無法取得聯準會行事曆：{str(e)[:80]}", ephemeral=True)
            return
        if not pair or not pair[3]:
            await it.followup.send("目前抓不到最近兩次 FOMC 聲明（聯準會網站格式或網路問題），稍後再試。", ephemeral=True)
            return
        d, new, pd_, prev = pair
        df = FOMC.diff(prev, new)
        fmt_ = lambda xs: "\n".join(f"- {x}" for x in xs) or "（無）"          # noqa: E731
        txt, name = await llm.complete(prompts.SYSTEM, context.build(eng, "full") + "\n\n" + prompts.FOMC_TONE.format(
            date=d.isoformat(), prev_date=pd_.isoformat(), removed=fmt_(df["removed"][:12]), added=fmt_(df["added"][:12])), 2200)
        await P.deliver(it, content=f"🏦 FOMC {d.isoformat()} vs {pd_.isoformat()}：相似度 {df['similarity'] * 100:.0f}%",
                        text=txt, title="FOMC 聲明語氣解讀", engine_name=name)

    @tree.command(name="ask", description="用全部即時數據回答你的任何金融問題（可連續追問，reset=True 開新話題）")
    async def ask(it: discord.Interaction, question: str, reset: bool = False):
        await P.defer_reply(it, private=True)
        if not await ready_or_wait(it):
            return
        uid = it.user.id
        hist = [] if reset else [h for h in bot._ask_hist.get(uid, []) if time.time() - h[0] < 2700]
        ctx = ""
        if hist:
            ctx = "【先前對話（供追問參考，數據一律以 DATA PACK 為準）】\n" + "\n".join(
                f"Q: {q}\nA: {a[:700]}" for _, q, a in hist[-3:]) + "\n\n"
        pack = context.build(eng, "full")
        txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + ctx + prompts.QA.format(q=question), 2500)
        bot._ask_hist[uid] = (hist + [(time.time(), question, txt)])[-3:]
        await P.deliver(it, content=f"> {question}" + ("（接續上文）" if hist else ""), text=txt, title="你的提問｜AI 解答", engine_name=name)

    @tree.command(name="weekly", description="每週復盤：本週回顧、持倉歸因、警報成績、下週事件（AI 評論）")
    async def weekly(it: discord.Interaction):
        await P.defer_reply(it, private=True)
        if not await ready_or_wait(it):
            return
        sc = SC.evaluate(store.tracked_alerts(365, include_private=True), eng.market.series("^GSPC"))
        f = WK.facts(eng, None if sc.get("error") else sc, private=True)
        txt, name = await llm.complete(prompts.SYSTEM, context.build(eng, "full") + "\n\n" + prompts.WEEKLY.format(facts=WK.facts_text(f)), 3000)
        await P.deliver(it, slides=lambda: CMD.deck_weekly(f), embeds=lambda: CMD.embed_weekly(f), text=txt,
                        title="每週復盤與下週展望", engine_name=name)

    @tree.command(name="status", description="資料源健康狀態 + 近 24 小時警報")
    async def status(it: discord.Interaction):
        embeds = [E.status(eng)]
        if (getattr(eng, "model_health", None) or {}).get("models"):
            embeds.append(E.model_health(eng))                      # 模型近期失準 rides along with data health
        await it.response.send_message(embeds=embeds)

    @tree.command(name="inbox", description="事件收件匣：最近 24 小時的官方事件、送達與延遲、待送與重試")
    async def inbox(it: discord.Interaction):
        await it.response.send_message(embed=E.inbox(store.event_rows(24), private=True), ephemeral=True)

    @tree.command(name="setchannel", description="把目前頻道設為 警報 / 定時簡報 推播頻道")
    @app_commands.choices(kind=[app_commands.Choice(name="即時警報", value="alerts"),
                                app_commands.Choice(name="定時簡報", value="briefings")])
    async def setchannel(it: discord.Interaction, kind: app_commands.Choice[str]):
        if it.guild and not it.user.guild_permissions.manage_guild:
            await it.response.send_message("❌ 需要「管理伺服器」權限", ephemeral=True)
            return
        store.kv_set(f"{kind.value}_channel", it.channel_id)
        where = "私訊" if it.guild is None else f"<#{it.channel_id}>"
        await it.response.send_message(f"✅ 已將 {where} 設為 **{kind.name}** 推播目的地")

    @tree.command(name="dmme", description="把我設為私訊收件人：簡報與警報都會私訊給我")
    @app_commands.choices(alerts=[app_commands.Choice(name="全部警報", value="all"),
                                  app_commands.Choice(name="只有緊急警報", value="critical"),
                                  app_commands.Choice(name="不私訊警報", value="none")])
    async def dmme(it: discord.Interaction, alerts: Optional[app_commands.Choice[str]] = None,
                   briefings: bool = True):
        owner = store.kv_get("owner_id") or OWNER_USER_ID
        if owner and str(owner) != str(it.user.id):
            await it.response.send_message("❌ 私訊收件人已設定為其他使用者", ephemeral=True)
            return
        store.kv_set("owner_id", str(it.user.id))
        d = SETTINGS.raw.setdefault("delivery", {})
        d["dm_alerts"] = alerts.value if alerts else d.get("dm_alerts", "all")
        d["dm_briefings"] = briefings
        store.kv_set("delivery", d)
        await it.response.send_message(
            f"✅ 之後會私訊給你：定時簡報 **{'開' if briefings else '關'}**、警報 **{alerts.name if alerts else d['dm_alerts']}**", ephemeral=True)
        try:
            await it.user.send("👋 WallStreet Sentinel 私訊測試：你會在這裡收到簡報與警報。輸入 `/testbrief` 可立即產生一份簡報。")
        except discord.Forbidden:
            await it.followup.send("⚠️ 我無法私訊你：請到該伺服器的「隱私設定」開啟「允許來自伺服器成員的私人訊息」", ephemeral=True)

    @tree.command(name="mute", description="暫停警報推播 N 分鐘（0 = 解除）")
    @app_commands.default_permissions(manage_guild=True)
    async def mute(it: discord.Interaction, minutes: app_commands.Range[int, 0, 1440]):
        store.kv_set("mute_until", time.time() + minutes * 60)
        await it.response.send_message("🔕 已靜音 %d 分鐘" % minutes if minutes else "🔔 警報已恢復")

    @tree.command(name="refresh", description="立即強制刷新全部資料源")
    @app_commands.default_permissions(manage_guild=True)
    async def refresh(it: discord.Interaction):
        await it.response.defer(thinking=True)
        ex = eng.holding_tickers()
        await asyncio.gather(eng.market.refresh_quotes(ex), eng.fred.refresh(), eng.crypto.refresh(),
                             eng.options.refresh(), eng.news.refresh(), return_exceptions=True)
        await eng.recompute()
        await it.followup.send("✅ 已刷新", embed=E.status(eng))

    @tree.command(name="hedge", description="避險成本計算器：保護持倉要花多少、跌 10%/20% 能拿回多少")
    async def hedge(it: discord.Interaction):
        await P.defer_reply(it, private=True)
        if not await ready_or_wait(it):
            return
        chains = {}
        for u in ("SPY", "QQQ"):
            try:
                chains[u] = await fetch_chain(u)
            except Exception as ex:  # noqa: BLE001
                log.warning("chain %s failed: %s", u, ex)
        if not chains:
            await it.followup.send("❌ 無法取得 CBOE 選擇權報價，稍後再試", ephemeral=True)
            return
        res = HG.analyze(eng.portfolio, chains, eng.stress.score if eng.stress else None)
        await P.deliver(it, slides=lambda: _S().deck_hedge(eng, res), embeds=lambda: E.hedge(eng, res))

    @tree.command(name="scorecard", description="警報成績單：警報發出後大盤真的跌了嗎？（對比歷史基準機率）")
    async def scorecard(it: discord.Interaction):
        own = is_owner(it)
        await P.defer_reply(it, private=own)
        res = SC.evaluate(store.tracked_alerts(365, include_private=own), eng.market.series("^GSPC"))
        await P.deliver(it, slides=lambda: _S().deck_scorecard(eng, res), embeds=lambda: E.scorecard(eng, res))

    @tree.command(name="earnings", description="持股財報：即將公布的隱含波動，或最新一次財報的 AI 快評")
    @app_commands.describe(ticker="美股代號，例如 NVDA", mode="preview=財報前預告 / review=最新財報快評")
    @app_commands.choices(mode=[app_commands.Choice(name="財報快評（最新一次）", value="review"),
                                app_commands.Choice(name="財報前預告（隱含波動）", value="preview")])
    async def earnings(it: discord.Interaction, ticker: str, mode: Optional[app_commands.Choice[str]] = None):
        await P.defer_reply(it, private=True)
        t = ticker.strip().upper()
        if mode and mode.value == "preview":
            ev = next((e for e in eng.calendar.events if e.get("ticker") == t), None)
            if not ev:
                await it.followup.send(f"找不到 {t} 未來 60 天的財報日期（只追蹤持股）", ephemeral=True)
                return
            from ..data.options import implied_move
            try:
                im = implied_move(await fetch_chain(t), ev["date"])
            except Exception as ex:  # noqa: BLE001
                im = None
                log.warning("implied %s: %s", t, ex)
            pos = next((p for p in (eng.portfolio or {}).get("positions", []) if p.get("sym") == t), {})
            rec = {"ticker": t, "date": ev["date"], "implied": im, "value": pos.get("value_usd", 0.0),
                   "shares": pos.get("shares")}
            store.kv_set(f"implied_last:{t}", rec)
            ptxt = await ER.preview_text(eng, rec)
            await P.deliver(it, slides=lambda: P.v_earnings_preview(eng, rec), embeds=lambda: E.earnings_preview(eng, rec),
                            text=ptxt, title=f"{t} 財報前預告")
            return
        item = await ER.latest_release(eng, t)
        if not item:
            await it.followup.send(f"找不到 {t} 近期的財報申報（8-K Item 2.02 / 6-K）", ephemeral=True)
            return
        await P.deliver(it, text=await ER.analyze_release(eng, item), title=f"{t} 財報快評")

    @tree.command(name="morning", description="華爾街晨會簡報：隔夜市場、板塊輪動、異動、今日財報與交易點子")
    async def morning(it: discord.Interaction):
        await P.defer_reply(it, private=True)
        if not await ready_or_wait(it):
            return
        await bot.send_morning([it], "華爾街晨會簡報", "即時")

    @tree.command(name="taiwan", description="台股籌碼情報：三大法人、外資期貨、台指期日夜盤、權值股月營收")
    async def taiwan_cmd(it: discord.Interaction):
        await P.defer_reply(it, private=True)
        await bot.send_taiwan([it])

    @tree.command(name="earnings_week", description="華爾街財報季看板：本週重要財報 + 上週超預期/不如預期與股價反應")
    async def earnings_week(it: discord.Interaction):
        own = is_owner(it)
        await P.defer_reply(it, private=own)
        await bot.send_earnings_board([it], private=own)

    ALERT_OPS = [app_commands.Choice(name="價格高於", value="above"), app_commands.Choice(name="價格低於", value="below"),
                 app_commands.Choice(name="單日漲幅達 %", value="up_pct"), app_commands.Choice(name="單日跌幅達 %", value="down_pct")]

    @tree.command(name="alert", description="設定價格警示（觸發後私訊你一次）例：NVDA 價格低於 165")
    @app_commands.describe(ticker="Yahoo 代號，如 NVDA、2330.TW、^VIX、^TNX", condition="條件", value="數值（價格或 %）",
                           note="備註（選填），例如「跌破就加碼」")
    @app_commands.choices(condition=ALERT_OPS)
    async def alert(it: discord.Interaction, ticker: str, condition: app_commands.Choice[str], value: float,
                    note: Optional[str] = None):
        await it.response.defer(ephemeral=True, thinking=True)
        t = ticker.strip().upper()
        if t.isdigit() and len(t) == 4:
            t += ".TW"                                   # 台股代號自動補 .TW
        q = eng.market.q(t)
        price = q["price"] if q else None
        if price is None:
            try:
                ser = await fetch_single(t, "5d")
                price = float(ser.dropna().iloc[-1]) if len(ser.dropna()) else None
            except Exception:  # noqa: BLE001
                price = None
        if price is None:
            await it.followup.send(f"❌ 找不到 **{t}** 的報價。請用 Yahoo 代號，例如 NVDA、2330.TW、^VIX、BTC-USD。", ephemeral=True)
            return
        aid = store.palert_add(str(it.user.id), t, condition.value, value, note or "")
        await it.followup.send(f"✅ 警示 #{aid} 已設定：**{t} {condition.name} {value:g}**（現價 {price:.4g}）", ephemeral=True)

    @tree.command(name="alerts", description="查看我設定中的價格警示")
    async def alerts_list(it: discord.Interaction):
        rows = store.palert_list(str(it.user.id))
        names = {c.value: c.name for c in ALERT_OPS}
        if not rows:
            await it.response.send_message("目前沒有設定中的價格警示。用 `/alert` 新增。", ephemeral=True)
            return
        lines = []
        for aid, _, t, op, val, note, *_ in rows:
            q = eng.market.q(t)
            lines.append(f"#{aid}　**{t}** {names.get(op, op)} {val:g}" + (f"　現價 {q['price']:.4g}" if q else "") +
                         (f"　_{note}_" if note else ""))
        await it.response.send_message("\n".join(lines) + "\n\n刪除：`/alert_remove 編號`", ephemeral=True)

    @tree.command(name="alert_remove", description="刪除一個價格警示")
    async def alert_remove(it: discord.Interaction, alert_id: int):
        ok = store.palert_remove(alert_id, str(it.user.id))
        await it.response.send_message("🗑️ 已刪除" if ok else "找不到這個編號（或不是你的警示）", ephemeral=True)

    @tree.command(name="style", description="切換呈現方式：投影片大字圖卡 / 傳統 Discord 卡片")
    @app_commands.choices(mode=[app_commands.Choice(name="投影片（大字）", value="slides"),
                                app_commands.Choice(name="傳統卡片", value="classic")])
    async def style_cmd(it: discord.Interaction, mode: app_commands.Choice[str]):
        store.kv_set("style", mode.value)
        await it.response.send_message(f"✅ 之後改用：**{mode.name}**", ephemeral=True)

    HOLD_FILE = DATA_DIR / "holdings.json"

    def _holdings_doc() -> dict:
        if HOLD_FILE.exists():
            try:
                return json.loads(HOLD_FILE.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                pass
        # first edit: start from whatever the engine currently holds (e.g. the legacy sim_trading.json)
        return {"holdings": [{"sym": s, "name": h.get("name", s), "shares": h["shares"], "cost": h["cost"],
                              "currency": h.get("currency", "USD")} for s, h in (eng.holdings or {}).items()]}

    def _holdings_save(doc: dict) -> None:
        doc["last_updated"] = datetime.now(E.TZ).isoformat(timespec="minutes")
        tmp = HOLD_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(HOLD_FILE)

    def _holdings_table() -> str:
        pf = eng.portfolio or {}
        if not eng.holdings:
            return "（目前沒有持股）"
        rows = []
        pos = {p["sym"]: p for p in pf.get("positions", []) if "value_usd" in p}
        for s, h in sorted(eng.holdings.items(), key=lambda kv: -(pos.get(kv[0], {}).get("value_usd") or 0)):
            p = pos.get(s)
            rows.append(f"`{s:<9}` {h['shares']:>9,.0f} 股 @ {h['cost']:,.2f} {h.get('currency', 'USD')}"
                        + (f" → ${p['value_usd']:,.0f}（{p['pnl_pct']:+.1f}%，今日 {p['d1_pct']:+.2f}%）" if p else " → 報價待更新"))
        tot = f"\n**總市值 ${pf['total_value_usd']:,.0f}，未實現 {pf['pnl_pct']:+.1f}%，今日 " + (f"${pf['day_pnl_usd']:+,.0f}" if pf.get("day_pnl_usd") is not None else "—") + "**" if pf.get("total_value_usd") else ""
        return "\n".join(rows) + tot

    holdings_grp = app_commands.Group(name="holdings", description="我的持股（只有你看得到；存在本機 data_cache/holdings.json）")

    @holdings_grp.command(name="list", description="列出持股與即時損益（只私下回覆你）")
    async def holdings_list(it: discord.Interaction):
        if not is_owner(it):
            await it.response.send_message("🔒 僅限擁有者", ephemeral=True)
            return
        on = SETTINGS.get("portfolio", {}).get("enabled", False)
        await it.response.send_message(("" if on else "⚠️ settings.local.yaml 未開啟 portfolio.enabled，持倉分析停用中\n")
                                       + _holdings_table(), ephemeral=True)

    @holdings_grp.command(name="set", description="新增或更新一檔：代號、股數、每股成本（0 股 = 刪除）")
    @app_commands.describe(ticker="Yahoo 代號：NVDA、2330.TW、0700.HK", shares="股數（0 = 刪除）", cost="每股成本（選填，沿用舊值）",
                           name="顯示名稱（選填）")
    async def holdings_set(it: discord.Interaction, ticker: str, shares: float, cost: Optional[float] = None,
                           name: Optional[str] = None):
        if not is_owner(it):
            await it.response.send_message("🔒 僅限擁有者", ephemeral=True)
            return
        t = ticker.strip().upper()
        if t.isdigit():
            t += ".TW"
        doc = _holdings_doc()
        rows = [h for h in doc["holdings"] if h["sym"] != t]
        old = next((h for h in doc["holdings"] if h["sym"] == t), None)
        if shares > 0:
            c = cost if cost is not None else (old or {}).get("cost", 0)
            if not c or c <= 0:
                await it.response.send_message("請給每股成本（第一次新增必填）", ephemeral=True)
                return
            cur = "TWD" if t.endswith((".TW", ".TWO")) else "HKD" if t.endswith(".HK") else "USD"
            rows.append({"sym": t, "name": name or (old or {}).get("name", t), "shares": shares, "cost": c, "currency": cur})
        doc["holdings"] = rows
        _holdings_save(doc)
        await it.response.defer(ephemeral=True, thinking=True)
        eng.holdings = PF.load_holdings()
        await eng.market.refresh_quotes(eng.holding_tickers())
        if shares > 0:                                     # the rule check needs a year of prices, the balance sheet and EPS
            await eng.market.add_history([t])
            for job in (eng.refresh_distress(), eng.refresh_earnings(force=True)):
                try:
                    await asyncio.wait_for(job, 120)
                except Exception as e:  # noqa: BLE001
                    log.info("holdings set %s: background refresh %s", t, e)
        await eng.recompute()
        await it.followup.send(("🗑️ 已刪除 " if shares <= 0 else "✅ 已儲存 ") + t + "\n" + _holdings_table(), ephemeral=True)

    @holdings_grp.command(name="rules", description="依你的規則逐檔檢查：出場／減碼／加碼條件（只私下回覆你）")
    async def holdings_rules(it: discord.Interaction):
        if not is_owner(it):
            await it.response.send_message("🔒 僅限擁有者", ephemeral=True)
            return
        rbk = getattr(eng, "rulebook", None) or {}
        if not rbk.get("available"):
            await it.response.send_message("規則檢查還沒有結果（持股、報價或歷史股價尚未載入）", ephemeral=True)
            return
        await it.response.send_message(embed=rules_embed(rbk), ephemeral=True)

    @holdings_grp.command(name="events", description="未來兩週持股財報＋重大總經事件、資料檢查、今日損益拆解（只私下回覆你）")
    async def holdings_events(it: discord.Interaction):
        if not is_owner(it):
            await it.response.send_message("🔒 僅限擁有者", ephemeral=True)
            return
        d = await asyncio.to_thread(PERS.build, eng)
        if not d.get("available"):
            await it.response.send_message("目前沒有持股資料", ephemeral=True)
            return
        await it.response.send_message(embed=personal_embed(d), ephemeral=True)

    @holdings_grp.command(name="remove", description="刪除一檔持股")
    async def holdings_remove(it: discord.Interaction, ticker: str):
        await holdings_set.callback(it, ticker, 0.0, None, None)

    tree.add_command(holdings_grp)

    @tree.command(name="rebuild", description="立即重建公開網站（擁有者）：fast=True 跳過全市場掃描，約 5 分鐘")
    @app_commands.describe(fast="快速建置（不做全市場掃描）")
    async def rebuild(it: discord.Interaction, fast: bool = True):
        await it.response.defer(thinking=True, ephemeral=True)
        ok, m = await SITE.dispatch(f"manual:{it.user.id}", fast=fast, force=True)
        await it.followup.send(("✅ " if ok else "⚠️ ") + m, ephemeral=True)

    @tree.command(name="restart", description="重新啟動 bot（套用新設定/程式碼）")
    async def restart(it: discord.Interaction):
        owner = store.kv_get("owner_id") or OWNER_USER_ID
        if str(it.user.id) != str(owner) and not (it.guild and it.user.guild_permissions.manage_guild):
            await it.response.send_message("❌ 無權限", ephemeral=True)
            return
        (DATA_DIR / "restart.flag").write_text("1", encoding="utf-8")
        await it.response.send_message("♻️ 將在 1 分鐘內重新啟動（由守護程式自動拉起）", ephemeral=True)

    @tree.command(name="testbrief", description="立即產生一次簡報並推播到所有設定的目的地（頻道/私訊）")
    async def testbrief(it: discord.Interaction):
        await it.response.send_message("📡 產生中（AI 研判約需 30–90 秒）…")
        targets = await bot._targets("briefings")
        if it.channel and all(getattr(t, "id", None) != it.channel_id for t in targets):
            targets.append(it.channel)
        await bot.send_briefing(targets, "手動測試簡報", "us_pre")

    @tree.command(name="ipo", description="全域美股 IPO 預知預警與外溢效應雷達（雙信號倒數、對標持股與掛單行動）")
    @app_commands.describe(query="搜尋特定公司或代號，如 ANT、Anthropic、CoreWeave；留空查看全部重大案件")
    async def ipo_cmd(it: discord.Interaction, query: Optional[str] = None):
        await it.response.defer(thinking=True, ephemeral=True)
        from ..analytics import ipo_radar as IR
        events = IR.scan_all_ipos()
        if query:
            q = query.strip().lower()
            events = [e for e in events if q in e.company_name.lower() or (e.symbol and q in e.symbol.lower()) or (e.cik and q in e.cik)]
        else:                                    # 12-08: long-listed IPOs no longer fill the 15 slots ahead of live ones
            events = [e for e in events if IR.is_live(e)]
        rep = IR.format_full_radar_report(events[:15], live_only=not query)
        if len(rep) <= 1900:
            await it.followup.send(rep, ephemeral=True)
        else:
            chunks = [rep[i:i + 1900] for i in range(0, len(rep), 1900)]
            for ch in chunks:
                await it.followup.send(ch, ephemeral=True)

    @tree.command(name="kronos", description="台、美、港、日個股預測、實際 K 線疊圖與命中率，或指數影子預測（權重 0%）")
    @app_commands.describe(market="選擇指數，兩欄都留空則查看兩大指數",
                           symbol="個股代號，例如 2330、NVDA、0700.HK、7203.T 或 285A.T，請留空 market",
                           origin="選填個股預測起點，格式 YYYY-MM-DD，或輸入 replay 查歷史回放")
    @app_commands.choices(market=[app_commands.Choice(name="台灣加權", value="TWII"),
                                  app_commands.Choice(name="標普 500", value="GSPC")])
    async def kronos(it: discord.Interaction, market: Optional[str] = None, symbol: Optional[str] = None,
                     origin: Optional[str] = None):
        if origin and not symbol:
            return await it.response.send_message("查詢預測起點時請填入個股代號 symbol。", ephemeral=True)
        if symbol is not None:
            if market is not None:
                return await it.response.send_message("請擇一填入個股 symbol 或指數 market。", ephemeral=True)
            from ..data import kronos_stock
            return await kronos_stock.lookup(it, symbol, origin)
        from ..data import kronos_shadow as KS
        if market is not None and market not in KS.MARKETS:
            await it.response.send_message("請選台灣加權或標普 500。", ephemeral=True)
            return
        local = KS.load(DATA_DIR / "kronos_lab" / "v1")
        published = KS.load()
        if not local and not published:
            await it.response.send_message(f"尚無通過核對的影子預測，可稍後再試或查看 {KS.URL}", ephemeral=True)
            return
        link = KS.URL + ("#" + market + "-candles" if market else "")
        card = discord.Embed(title="Kronos 影子預測 · 查看模擬 K 線 ↗", url=link, color=0x196AC3,
                             description="每個市場各抽樣 64 條路徑。報酬以起點收盤為準，區間曾低估波動。\n查個股請輸入 `/kronos symbol:2330` 或 `/kronos symbol:NVDA`。")
        for symbol, name in KS.MARKETS.items():
            if not market or market == symbol:
                row = max((src["markets"][symbol] for src in (local, published) if src), key=lambda r: r["asof"])
                card.add_field(name=name, value=KS.format_market(symbol, row), inline=False)
        card.set_footer(text="正式權重 0% · 不觸發警報 ｜ 曾跌 ≥5% 指期間任一天收盤較起點下跌至少 5%")
        await it.response.send_message(embed=card)
