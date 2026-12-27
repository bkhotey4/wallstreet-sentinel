"""Wall Street-style morning meeting & earnings-season board.

morning_call(): gathers overnight moves, sector rotation, biggest σ movers,
today's macro events + major earnings (Nasdaq), runs the AI "morning
meeting host", and returns (facts, ai_text, engine_name) for the slide deck.
earnings_board(): week-ahead major reporters + last week's beat/miss and
price reactions, with an AI summary."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .ai import context, llm, prompts
from .config import SETTINGS
from .data import street

log = logging.getLogger(__name__)



def _mcap(r) -> str:
    return f"{r['mcap'] / 1e9:,.0f}B" if r.get("mcap") else "資料缺"

def movers(engine, n: int = 10, *, private: bool = True) -> List[Dict]:
    names = SETTINGS.names()
    rows = []
    held = set(engine.holding_tickers()) if private else set()
    for t in set(names) | held:
        sg = engine.market.sigma_move(t)
        q = engine.market.q(t)
        if sg is None or not q or q.get("chg_pct") is None:
            continue
        rows.append({"ticker": t, "name": names.get(t, t), "chg": q["chg_pct"], "sigma": sg, "price": q["price"],
                     "holding": t in held})
    return sorted(rows, key=lambda r: -abs(r["sigma"]))[:n]


def sectors(engine) -> List[Dict]:
    names = SETTINGS.names()
    rows = engine.market.returns_table(SETTINGS.group("sectors"))
    for r in rows:
        r["name"] = names.get(r["ticker"], r["ticker"])
    return sorted(rows, key=lambda r: -(r.get("d1") or -99))


async def morning_call(engine, title: str, session: str, private: bool = True) -> Tuple[Dict, str, str]:
    d = street.ny_trade_date()
    try:
        er = street.important(await street.earnings_on(d), engine.holding_tickers() if private else [])[:10]
    except Exception as e:  # noqa: BLE001
        log.warning("earnings calendar failed: %s", e)
        er = []
    today_macro = [e for e in engine.calendar.events
                   if e["date"] in (d.isoformat(), (d + timedelta(days=1)).isoformat()) and e["type"] != "earnings"]
    mv = movers(engine, private=private)
    facts = {"trade_date": d.isoformat(), "earnings": er, "macro": today_macro, "movers": mv,
             "sectors": sectors(engine)}
    extra = [f"美股交易日：{d.isoformat()}（紐約時間）"]
    extra += ["今日重要財報：" + "; ".join(
        f"{r['symbol']} {r['name']}（" + "，".join(x for x in (r['when'], f"EPS 預估 {r['eps_fc']}" if r.get('eps_fc') is not None else "",
                                                               f"去年 {r['eps_ly']}" if r.get('eps_ly') is not None else "",
                                                               f"市值 {_mcap(r)}") if x) + "）"
        for r in er) if er else "今日重要財報：資料缺或無"]
    extra += ["今日/明日總經事件：" + ("; ".join(f"{e['date']} {e['event']}" for e in today_macro) or "無（或需 FRED 金鑰）")]
    extra += ["最大異動（σ）：" + "; ".join(f"{m['name']}({m['ticker']}) {m['chg']:+.2f}% {m['sigma']:+.1f}σ" for m in mv[:8])]
    extra += ["板塊 1 日：" + "; ".join(f"{s['name']} " + (f"{s['d1']:+.2f}%" if s.get('d1') is not None else "資料缺") for s in facts["sectors"])]
    pack = context.build(engine, "us", private=private)
    txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.MORNING_CALL.format(
        title=title, session=session, extra="\n".join(extra)), 3500)
    return facts, txt, name


async def earnings_board(engine, private: bool = True) -> Tuple[Dict, str, str]:
    held = engine.holding_tickers() if private else []          # public requests must not reveal which names are held
    ahead = await street.week_ahead(held)
    past = await street.last_week_results(held)
    a_txt = "\n".join(f"{d}: " + ", ".join(f"{r['symbol']}({r['when']}, EPS預估 {r['eps_fc']})" for r in rows)
                      for d, rows in ahead.items() if rows) or "資料缺"
    p_txt = "\n".join(f"{r['symbol']}: 實際 {r.get('eps_act')} vs 預估 {r.get('eps_est')}，驚喜 {r.get('surprise')}%，反應 {r.get('reaction')}%"
                      for r in past) or "資料缺"
    pack = context.build(engine, "us", private=private)
    txt, name = await llm.complete(prompts.SYSTEM, pack + "\n\n" + prompts.EARNINGS_WEEK.format(ahead=a_txt, past=p_txt), 2000)
    return {"ahead": ahead, "past": past, "asof": datetime.now().isoformat(timespec="minutes")}, txt, name


VOICE_RAW = "https://raw.githubusercontent.com/bkhotey4/wallstreet-sentinel/main/research_feed/macro_voice.json"


def site_theme(now: Optional[float] = None, max_age_h: float = 12) -> str:
    """The site's own one-sentence read of the day (每日總經情勢 'one', written by the voice routine) when the bot's AI is
    off — 11-18: the morning brief's 今日主題 said only 「AI 研判已停用」 while the site had 「輝達財報營收翻倍…」."""
    import json
    import time
    import urllib.request
    try:
        js = json.loads(urllib.request.urlopen(urllib.request.Request(VOICE_RAW, headers={"User-Agent": "WallStreetSentinel bot"}),
                                               timeout=15).read().decode("utf-8"))
        up = datetime.strptime(str(js.get("updated", ""))[:16], "%Y-%m-%d %H:%M").timestamp()
        if (now or time.time()) - up > max_age_h * 3600:
            return ""
        return str(js.get("one") or "").strip()[:80]
    except Exception:  # noqa: BLE001
        return ""


def first_section(md: str) -> str:
    """Pull the one-line theme from the AI text for the cover slide; with the bot's AI off, the site's own read of the day."""
    from .ai import llm
    if md == llm.OFF_NOTE or not md:
        return site_theme() or ("AI 研判已停用，深度解讀請看網站" if md else "")
    from .bot.slides import parse_sections
    for h, items in parse_sections(md):
        if items and ("主題" in h or not h):
            return " ".join(str(c) for k, c in items if k in ("para", "bullet"))[:80]
    return ""


def today_label() -> str:
    return date.today().strftime("%Y/%m/%d")
