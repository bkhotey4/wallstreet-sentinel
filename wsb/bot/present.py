"""Delivery layer: sends each view as PPT-style slides (default) or classic
embeds, to an interaction or a channel/DM. Falls back to embeds if slide
rendering fails, so nothing is ever lost."""
from __future__ import annotations

import asyncio
import io
import logging
from typing import Callable, List, Optional, Sequence, Union

import discord

from ..ai import llm
from ..config import SETTINGS
from .. import store
from . import embeds as E

log = logging.getLogger(__name__)


def style() -> str:
    return store.kv_get("style") or SETTINGS.get("display", {}).get("mode", "slides")


async def defer_reply(it: discord.Interaction, *, private: bool) -> None:
    """Keep the same audience for the initial response and every subsequent batch."""
    it.extras["wsb_private_reply"] = private
    await it.response.defer(thinking=True, ephemeral=private)


def private_reply(it: discord.Interaction) -> bool:
    return bool(it.extras.get("wsb_private_reply"))


async def _send(dest, content: Optional[str] = None, **kw):
    if isinstance(dest, discord.Interaction):
        if private_reply(dest):
            kw["ephemeral"] = True
        try:
            return await dest.followup.send(content=content, **kw)
        except (discord.NotFound, discord.HTTPException) as e:
            if kw.get("ephemeral"):
                # A normal channel send cannot preserve the interaction's visibility.
                log.warning("Private followup failed (%s), no channel retry", type(e).__name__)
                return None
            # Only a public response may fall back to the original channel.
            log.warning("followup failed (%s) → falling back to channel", e)
            ch = dest.channel if dest.channel is not None else await dest.user.create_dm()
            dest = ch
            for f in kw.get("files") or []:
                try:
                    f.reset()                                  # rewind file buffers consumed by the failed attempt
                except Exception:  # noqa: BLE001
                    pass
    try:
        return await dest.send(content=content, **kw)       # a Message on success; None when the send failed
    except discord.Forbidden:
        log.warning("no permission to send to %s", dest)
    except Exception as e:  # noqa: BLE001
        log.warning("send failed to %s: %s", dest, e)
    return None


async def send_pngs(dest, pngs: Sequence[bytes], content: Optional[str] = None, **kw) -> bool:
    ok = False
    for i in range(0, len(pngs), 10):
        files = [discord.File(io.BytesIO(b), filename=f"sentinel_{i + j + 1:02d}.png")
                 for j, b in enumerate(pngs[i:i + 10])]
        ok = bool(await _send(dest, content if i == 0 else None, files=files, **kw)) or ok
    return ok


def night_kw(dest, probe: str) -> dict:
    """Night tiering (wsb/quiet.py): a push at night whose headline is not 🔴 / 🚨 goes out as a silent message — it
    arrives at once but the phone does not ring.  Replies to a command are never silenced."""
    if isinstance(dest, discord.Interaction):
        return {}
    try:
        from .. import quiet as Q
        if Q.silent(probe or ""):
            Q.note(probe or "", "bot")
            return {"silent": True}
    except Exception:  # noqa: BLE001
        pass
    return {}


def headline(embeds) -> Optional[str]:
    """One line of plain text for a push that is otherwise only pictures: the embed's title and its first field names.
    A message made of slide images arrives on the phone as a notification with no words; with this line the lock screen
    says what the alert is.  None when there is nothing to say."""
    try:
        em = embeds() if callable(embeds) else embeds
        em = (em if isinstance(em, list) else [em])[0]
        names = [f.name for f in (em.fields or [])[:3] if f.name]
        txt = (em.title or "") + ("：" + "；".join(names) if names else "")
        return txt[:300] or None
    except Exception:  # noqa: BLE001
        return None


SITE_URL = "https://wallstreet-sentinel.pages.dev"


def off_line() -> str:
    """What a briefing says in place of the AI read when this PC's bot runs with WSB_AI_OFF=1 (by design: the site's cloud
    build does the AI work).  12-08: the bare 「⚠️ AI 研判已停用」 read like an error; now it carries the site's own
    one-line read of the day when there is a fresh one."""
    try:
        from ..morning import site_theme
        one = site_theme()
    except Exception:  # noqa: BLE001
        one = ""
    if one:
        return f"📝 今日重點（網站 AI 判讀）：{one}\n深度解讀：{SITE_URL}"
    return f"ℹ️ 本機機器人不另做 AI 解讀（AI 由網站負責），深度解讀請看 {SITE_URL}"


async def deliver(dest, *, slides: Optional[Callable[[], List[bytes]]] = None,
                  embeds: Optional[Callable[[], Union[discord.Embed, List[discord.Embed]]]] = None,
                  text: Optional[str] = None, title: str = "AI 研判", engine_name: str = "",
                  content: Optional[str] = None) -> bool:
    """Render and send. `text` = AI markdown (becomes slides, or chunked text in classic mode).
    Returns True when at least one message was actually delivered."""
    if callable(embeds):
        # build the embeds ONCE, in a worker thread: embeds.dashboard reads every market series and blocked the event loop long
        # enough for Discord to warn "heartbeat blocked" (11-17 22:00, the morning brief); later calls reuse the result
        try:
            _built = await asyncio.to_thread(embeds)
            embeds = (lambda b=_built: b)
        except Exception as _e:  # noqa: BLE001  (same failure surfaces where embeds() is used below)
            def embeds(_e=_e):
                raise _e
    if text == llm.OFF_NOTE:                                 # one line of text, not a slide of its own
        line = await asyncio.to_thread(off_line)
        content, text = "\n".join(x for x in (content, line) if x), None
    qk = night_kw(dest, (headline(embeds) if embeds else None) or content or (text and title) or "")
    if style() == "slides" and (slides or text):
        try:
            from . import slides as S
            pngs: List[bytes] = []
            if slides:
                pngs += await asyncio.to_thread(slides)
            if text:
                pngs += await asyncio.to_thread(S.deck_text, title, text, engine_name)
            if pngs:
                if content is None and embeds and not isinstance(dest, discord.Interaction):   # a push, not a reply to a command
                    content = headline(embeds)
                return await send_pngs(dest, pngs, content, **qk)
        except Exception:  # noqa: BLE001
            log.exception("slide rendering failed → falling back to embeds")
    sent = False
    if embeds:
        em = embeds()
        em = em if isinstance(em, list) else [em]
        for i in range(0, len(em), 10):
            sent = bool(await _send(dest, content if i == 0 else None, embeds=em[i:i + 10], **qk)) or sent
        content = None
    if text:
        head = f"**🧠 {title}**（{engine_name}）\n" if engine_name else ""
        if content:                                          # never glue content onto a 1900-char chunk
            sent = bool(await _send(dest, content[:2000], **qk)) or sent
        for part in E.chunks(head + text):
            sent = bool(await _send(dest, part, **qk)) or sent
    elif content and not embeds:
        sent = bool(await _send(dest, content, **qk)) or sent
    return sent


# ---------------------------------------------------------------- extra view decks
def v_market_group(engine, group: str) -> List[bytes]:
    from . import slides as S
    names = SETTINGS.names()
    items = []
    for r in engine.market.returns_table(SETTINGS.group(group)):
        sig = r.get("sigma")
        flag = f"  {sig:+.1f}σ" if sig is not None and abs(sig) >= 2 else ""
        ser = engine.market.series(r["ticker"])
        items.append((names.get(r["ticker"], r["ticker"]), S.fmt(r["price"], 2),
                      f"{S.fmt(r['d1'], 2, pct=True, sign=True)}  月 {S.fmt(r.get('m1'), 1, pct=True, sign=True)}{flag}",
                      S.chg_color(r["ticker"], r["d1"]), [float(x) for x in ser.iloc[-23:].values] if len(ser) >= 5 else None))
    return S.deck_tiles(E.GROUP_TITLES.get(group, group).split(" ", 1)[-1], items,
                        "每格：最新價 ／ 今日漲跌 ／ 近一個月漲跌（σ = 今日波動是平常的幾倍）")


def v_macro(engine) -> List[bytes]:
    from . import slides as S
    rg = engine.regime or {}
    out = S.deck_kpis("總經情勢", [
        ("總經象限", (rg.get("quadrant") or "—").split(" ")[0], S.PURPLE),
        ("成長動能 z", S.fmt(rg.get("growth_z"), 2), S.pn(rg.get("growth_z"))),
        ("通膨動能 z", S.fmt(rg.get("inflation_z"), 2), S.pn(-(rg.get("inflation_z") or 0))),
        ("風險偏好", (rg.get("risk_mode") or "—").split(" ")[0], S.ACCENT)],
        [rg.get("playbook", ""),
         f"聯準會淨流動性：{S.fmt(rg.get('net_liquidity_bn'), 0)} 十億美元，13 週變化 {S.fmt(rg.get('net_liquidity_chg_13w_bn'), 0, sign=True)}（{rg.get('liquidity_mode', '需要 FRED 金鑰')}）"])
    rows = []
    for sid, name in SETTINGS.get("fred_series", {}).items():
        x = engine.fred.latest(sid)
        if x:
            pc = x.get("pctile_3y")
            rows.append([(name, S.TEXT), (S.fmt(x["value"], 2), S.TEXT), (S.fmt(x["chg_1m"], 2, sign=True), S.MUTED),
                         (S.fmt(x["chg_1y"], 2, sign=True), S.MUTED),
                         (S.fmt(pc, 0), S.RED if (pc or 0) > 80 else S.TEXT), (x["date"][5:], S.MUTED)])
    if rows:
        out += S.deck_table("FRED 總經 / 信用 / 流動性", ["指標", "最新", "1個月變化", "1年變化", "3年百分位", "日期"],
                            rows, [0.34, 0.13, 0.14, 0.13, 0.14, 0.12], size=34, per_page=11)
    else:
        out += S.deck_kpis("FRED 資料", [("狀態", "尚未取得", S.ORANGE)],
                           ["FRED 在你的網路上連線逾時。請到 fred.stlouisfed.org 申請免費 API 金鑰，填入 .env 的 FRED_API_KEY。"])
    return out


def v_gamma(engine) -> List[bytes]:
    from . import slides as S
    op = engine.options.spx or {}
    gex = op.get("gex_usd_bn_per_1pct")
    return S.deck_kpis("SPX 選擇權造市商部位（Gamma）", [
        ("SPX 現價", S.fmt(op.get("spot"), 0), S.TEXT),
        ("零 Gamma 翻轉點", S.fmt(op.get("zero_gamma"), 0), S.YELLOW),
        ("現價相對翻轉點", S.fmt(op.get("spot_vs_flip_pct"), 2, pct=True, sign=True), S.pn(op.get("spot_vs_flip_pct"))),
        ("GEX（十億美元/1%）", S.fmt(gex, 2, sign=True), S.pn(gex)),
        ("Call 牆（壓力）", S.fmt(op.get("call_wall"), 0), S.RED),
        ("Put 牆（支撐）", S.fmt(op.get("put_wall"), 0), S.GREEN),
        ("Put/Call 未平倉比", S.fmt(op.get("put_call_oi"), 2), S.TEXT),
        ("Put/Call 成交比", S.fmt(op.get("put_call_volume"), 2), S.TEXT)],
        ["正 Gamma：造市商逆勢避險，波動被壓抑；負 Gamma（現價低於翻轉點）：造市商順勢追殺，波動放大。",
         "資料來源 CBOE 延遲報價，只計 60 天內到期合約。"] if op else ["CBOE 資料載入中或失敗。"])


def v_news(engine, query=None, latest=False) -> List[bytes]:
    from . import slides as S
    items = engine.news.latest(12) if latest else engine.news.top(12, query)
    md = "\n".join(f"- 【風險 {n.score}】{n.title}（{n.source.split('/')[0]}）" if n.score else f"- {n.title}（{n.source.split('/')[0]}）"
                   for n in items) or "暫無資料"
    return S.deck_text("全球金融情報流" + (f"：{query}" if query else ""), md)


def v_calendar(engine, show_holdings: bool = False) -> List[bytes]:
    from . import slides as S
    kind = {"fomc": ("FOMC 利率決議", S.RED), "macro": ("總經數據", S.YELLOW), "earnings": ("持股財報", S.ACCENT),
            "liquidity": ("流動性事件", S.PURPLE)}
    rows = [[(ev["date"], S.TEXT), (kind.get(ev["type"], ("", S.TEXT))[0], kind.get(ev["type"], ("", S.TEXT))[1]),
             (ev["event"], S.TEXT)] for ev in engine.calendar.upcoming(14) if show_holdings or ev.get("type") != "earnings"]
    if not rows:
        rows = [[("—", S.MUTED), ("—", S.MUTED), ("暫無事件（總經行事曆需要 FRED 金鑰）", S.MUTED)]]
    return S.deck_table("未來 14 天關鍵事件", ["日期", "類型", "事件"], rows, [0.2, 0.22, 0.58], size=38, per_page=10)


def v_quote(t: str, name: str, st: dict, info: dict) -> List[bytes]:
    from . import slides as S
    notes = []
    if info:
        keep = [("sector", "產業"), ("forwardPE", "預估本益比"), ("trailingPE", "本益比"), ("marketCap", "市值"),
                ("targetMeanPrice", "分析師平均預估價"), ("recommendationKey", "評等"), ("shortPercentOfFloat", "空單比例")]
        parts = []
        for k, lab in keep:
            v = info.get(k)
            if v is None:
                continue
            if k == "marketCap":
                v = f"{v/1e9:,.0f} 十億美元"
            elif isinstance(v, float):
                v = f"{v*100:.1f}%" if k == "shortPercentOfFloat" else f"{v:,.2f}"
            parts.append(f"{lab} {v}")
        if parts:
            notes.append("　·　".join(parts))
    return S.deck_kpis(f"{name}（{t}）", [
        ("最新價", S.fmt(st["price"], 2), S.TEXT),
        ("今日", S.fmt(st["d1"], 2, pct=True, sign=True), S.pn(st["d1"])),
        ("近 3 個月", S.fmt(st.get("3M"), 1, pct=True, sign=True), S.pn(st.get("3M"))),
        ("距 52 週高點", S.fmt(st["from_52w_high"], 1, pct=True), S.pn(st["from_52w_high"])),
        ("相對 200 日線", S.fmt(st.get("vs_ma200"), 1, pct=True, sign=True), S.pn(st.get("vs_ma200"))),
        ("RSI(14)", S.fmt(st["rsi14"], 0), S.RED if st["rsi14"] > 70 else S.GREEN if st["rsi14"] < 30 else S.TEXT),
        ("20 日年化波動", S.fmt(st["vol20_ann"], 0, pct=True), S.TEXT),
        ("對標普 β", S.fmt(st.get("beta_1y"), 2), S.TEXT)], notes)


def v_earnings_preview(engine, rec: dict) -> List[bytes]:
    from . import slides as S
    im = rec.get("implied") or {}
    risk = rec["value"] * im["move_pct"] / 100 if im and im.get("move_pct") is not None and rec.get("value") is not None else None
    return S.deck_kpis(f"{rec['ticker']} 財報前預告", [
        ("公布日", rec["date"], S.TEXT),
        ("選擇權隱含波動", f"±{im['move_pct']:.1f}%" if im else "—", S.ORANGE),
        ("你的部位", S.fmt(rec.get("value"), 0, money=True), S.TEXT),
        ("隱含單次風險", f"±{S.fmt(risk, 0, money=True)}" if risk else "—", S.RED)],
        [f"以 {im.get('expiry')} 到期、履約 {S.fmt(im.get('strike'), 0)} 的跨式價格推算（市場預期財報後的平均波動幅度）。"] if im else [])
