"""Read-only public intelligence for /company and /stock. Network requests carry only the market."""
import asyncio
import json
import logging
import time
from urllib.parse import quote

import aiohttp
import discord

from .stock_id import HISTORY, MARKETS, SITE

log = logging.getLogger(__name__)
_cache = {}
_labels = {"B": "價格基準待查", "N": "補查報價，量待查", "M": "收盤缺價", "V": "量未知", "Z": "零量", "U": "無歷史檔"}
_failure = {"GAP": "缺價或異常", "SHORT": "日 K 不足", "FEED": "行情失敗", "STALE": "待收盤資料",
            "OUTPUT": "輸出未通過", "BASIS": "價格基準改變", "LATE": "逾時", "MISSING": "缺批"}


def url(s):
    return SITE+"intel/?symbol="+quote(s, safe="")


async def _read(session, mk, kind):
    key = mk, kind
    old = _cache.get(key)
    if old and time.monotonic()-old[0] < 180:
        return old[1]
    paths = [(SITE+"intel/", 6), ("https://bkhotey4.github.io/wallstreet-sentinel/intel/", 12)] if kind == "hub" else [
        (HISTORY+"screen/", 9)]
    for path, timeout in paths:
        try:
            async with session.get(path+mk+".json", timeout=aiohttp.ClientTimeout(total=timeout)) as response:
                response.raise_for_status()
                obj = await asyncio.to_thread(json.loads, await response.read())
            if obj.get("market") != mk:
                continue
            if kind == "hub":
                if (obj.get("schema") != 1 or not isinstance(obj.get("stocks"), dict)
                        or not isinstance(obj.get("events"), list) or not isinstance(obj.get("dates"), list)):
                    continue
            else:
                if obj.get("version") != 1:
                    continue
                obj = {x["s"]: x for x in obj["items"]}
            _cache[key] = (time.monotonic(), obj)
            return obj
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError, AttributeError):
            continue
    log.warning("Public %s feed unavailable for %s", kind, mk)
    return None


async def public_book(mk):
    if mk not in MARKETS:
        raise ValueError("MARKET")
    async with aiohttp.ClientSession() as session:
        return await _read(session, mk, "hub")


async def feeds(mk):
    if mk not in MARKETS:
        raise ValueError("MARKET")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=9)) as session:
        return await asyncio.gather(_read(session, mk, "hub"), _read(session, mk, "kronos"))


def pct(n):
    return "—" if n is None else f"{n:+.2f}%"


def brief(value, limit=114):
    return discord.utils.escape_markdown(discord.utils.escape_mentions(str(value)))[:limit]


def add(card, name, text):
    card.add_field(name=name, value=text[:1024], inline=False)


def jp_summary(row, sym):
    report = row.get("jpFinance", {})
    currency = report.get("currency", "JPY")
    divisor, unit = (100, "億日圓") if currency == "JPY" else (1, "百萬 "+currency)
    lines = []
    for key, label in (("q", "單季"), ("fy", "全年")):
        if not report.get(key):
            continue
        latest = report[key][-1]
        changes = report.get(key+"YoY", {})
        entries = []
        for i, (name, k) in enumerate((("營收", "revenue"), ("營業利益", "operating"),
                                       ("淨利", "net"), ("自由現金流", "cash")), 1):
            v = "—" if latest[i] is None else f"{latest[i]/divisor:,.2f}"
            if k in changes:
                v += f"（年增 {pct(changes[k])}）"
            entries.append(name+" "+v)
        lines.append(f"{latest[0]} {label} · {unit}\n"+" ｜ ".join(entries))
    if not lines:
        return "本期未取得可核對的財報，請參考決算公告。"
    lines.append(f"[逐期圖表]({url(sym)}#financials) · Yahoo Finance · 取數 {report.get('updated') or '待查'}")
    return "\n".join(lines)


def document_events(data, sym):
    return [e for e in (data or {}).get("events", [])
            if e.get("s") == sym and e.get("kind") in ("公告", "申報", "庫藏股")]


def filing_line(event):
    from urllib.parse import urlsplit
    title = brief(event["title"], 155)
    link = next((x.get("url") for x in event["sources"] if x.get("url")), "")
    if link.startswith("https://") and len(link) < 390 and not any(c in link for c in "() <>\\\r\n"):
        if urlsplit(link).hostname in {"www.release.tdnet.info", "pdf.dfcfw.com", "mops.twse.com.tw",
                                      "www.sec.gov", "sec.gov"}:
            title += f" [原文或查詢]({link})"
    return (event["date"]+" "+event.get("at", "")+" · "+("更正／更新 · " if event.get("correction") else "")+title)


def filings(sym, mk, data):
    name = (data or {}).get("stocks", {}).get(sym, {}).get("name", "")
    docs = document_events(data, sym)
    card = discord.Embed(title=f"{brief(name)} {sym} · 公告與申報", url=url(sym)+"#events", color=0x156F68)
    if not data:
        card.description = "公開情報站暫時無法連線，請稍後重試。"
    elif sym not in data["stocks"]:
        card.description = "本次市場名單未收錄此代號。"
    elif not docs:
        card.description = "本站暫無收錄，未收錄不代表沒有公告。"
    else:
        card.description = f"共收錄 {len(docs)} 筆，以下最多列出最近 6 筆。"
        for event in docs[:6]:
            add(card, event["kind"]+" · "+brief(event["sources"][0]["source"], 50), filing_line(event))
    stats = (data or {}).get("stats", {})
    stamp = stats.get("disclosureAsOf") or (data or {}).get("built", "")[:10]
    card.set_footer(text=f"{MARKETS[mk][0]} · {stamp} · 依來源收錄，可能延遲"+(" · 本輪未完整更新" if stats.get("partial") else ""))
    return card


def add_public(card, sym, mk, data, screen):
    label, currency = MARKETS[mk]
    base = url(sym)
    card.url = base
    row = (data or {}).get("stocks", {}).get(sym)
    if row:
        peer = row.get("peer")
        market = row.get("marketMedian")
        price = row.get("px")
        price = f"{price:,.4f}".rstrip("0").rstrip(".") if price is not None else "—"
        rank = row.get("rank")
        ranking = (f"{rank} / {data['ranked']}" if rank and not row.get("lag") and
                   row.get("st") not in ("stale", "quote_only") else "暫無可比排名")
        comparison = []
        for what, sample in (("同業", peer), ("市場", market)):
            if sample:
                comparison.append(f"{what}中位 {pct(sample[0])}（{sample[1]} 檔）")
        if row.get("intraday"):
            price += "（盤中）"
        add(card, f"{label}全市場 · {row.get('date') or '報價日待查'}",
            f"{price} {currency} ｜ 日變動 {pct(row.get('r1d'))} ｜ 技術排名 {ranking}\n"
            + (" · ".join(comparison) or "同日比較資料不足"))
        if row.get("fixed") and "評分池" not in (card.description or ""):
            fixed = row["fixed"]
            add(card, "固定評分池", f"{fixed.get('asof') or '日期待查'} · 綜合 {fixed['score']:.1f} 分 · "
                + (f"排名 {fixed['rank']} / {fixed['n']}" if fixed.get("rank") else "未公布排名"))
        f = row.get("fund")
        if f:
            lines = [f"{f['q']} · {f.get('label') or '待查'} ｜ 營收年增 {pct(f.get('g'))}"]
            for title, k in (("毛利率", "gm"), ("淨利率", "nm"), ("自由現金流率", "fcf")):
                if f.get(k) is not None:
                    lines.append(f"{title}年變化 {f[k]:+.1f} 個百分點")
        else:
            lines = [jp_summary(row, sym) if mk == "jp" else "本期財報走向未收錄"]
        if row.get("vm") and row.get("vnow") is not None:
            lines.append(f"{row['vm']} {row['vnow']}（{row.get('vasof') or '日期待查'}）")
        add(card, "財報與估值", " · ".join(lines))
        events = [x for x in data["events"] if x["s"] == sym]
        past = [x for x in events if x["kind"] != "預定"]
        upcoming = [x for x in events if x["kind"] == "預定"]
        recent = ([upcoming[-1]] if upcoming else []) + past[:3]
        lines = []
        for x in recent:
            tag = ("更正／" if x["correction"] else "")+x["kind"]
            lines.append(f"{x['date']} · {tag} · {brief(x['title'])}")
        if not lines:
            lines.append("目前未收錄個股事件。")
        if mk in ("hk", "jp"):
            docs = document_events(data, sym)
            if docs:
                lines.insert(0, "最近公告 · "+filing_line(docs[0]))
            else:
                lines.append("暫無已收錄公告，來源可能延遲。")
            if data.get("stats", {}).get("partial"):
                lines.append("本輪索引未完整更新。")
            if data.get("context"):
                m = data["context"][0]
                lines.append(f"市場背景 · {m['date']} · {m['title']}")
        flow = next((x for x in past if x["kind"] == "資金"), None)
        if flow and flow not in recent:
            lines.append(f"{flow['date']} · {brief(flow['title'])}")
        lines.extend(brief(line) for line in row.get("flows", []))
        add(card, "重大事件與資金動向", "\n".join(lines))
        gaps = [d[5:]+" "+_labels[flag] for d, flag in zip(data.get("dates", []), row.get("qc", "")) if flag in _labels]
        if not row.get("qc") or set(row["qc"]) == {"U"}:
            quality = "無可核對的歷史行情"
        elif gaps:
            quality = f"近 {len(row['qc'])} 日有 {len(gaps)} 日待查 · "+"、".join(gaps[-3:])
        else:
            quality = f"近 {len(row['qc'])} 日收盤與量能完整"
        qc = row.get("qc", "")
        last = max(qc.rfind("O"), qc.rfind("R"))
        if gaps and 0 <= last < len(data.get("dates", [])):
            quality += " ｜ 最近有價量 "+data["dates"][last]
        if row.get("lag"):
            quality += " ｜ 原始報價未跟上"
        if row.get("haltSeen"):
            quality += f"\n{row['haltSeen']} 騰訊財經顯示停牌，僅代表觀察日。"
        if row.get("rawHK"):
            raw = row["rawHK"]
            d = max(raw)
            c, v, source = raw[d]
            vol = f"{v:,} 股" if v else "來源零量，成交待查"
            provider = "騰訊財經" if source == "T" else "Yahoo Finance"
            ref = row.get("basisCheck", {}).get(d)
            if ref:
                quality += f"\n{d} 基準待查 · {provider} 收盤 {c:g} ／ {ref[0]} 騰訊前收 {ref[1]:g} HKD"
            else:
                quality += f"\n{d} 補查原始收盤 {c:,.4f} HKD · {vol} · {provider}（共補查 {len(raw)} 日）"
    else:
        quality = "本站名單未收錄此代號" if data is not None else "本站資料暫時無法連線"
    x = (screen or {}).get(sym)
    if screen is None:
        shadow = "封存服務暫時無回應"
    elif not x:
        shadow = "最新追蹤名單未收錄"
    elif x.get("status"):
        shadow = _failure.get(x["status"], "未完成封存")
    else:
        parts = []
        for h, values in zip((1, 5, 12), x.get("h", [])):
            if len(values) >= 7:
                n, hits = values[5:7]
                parts.append(f"{h}日 {hits}/{n}" if n else f"{h}日待到期")
        shadow = (x.get("asof") or "")+" · 方向命中 "+"、".join(parts)
    add(card, "資料檢查與影子預測", quality+"\nKronos "+shadow+
        f"\n[事件與出處]({base}#events) ｜ [四市場缺漏]({base}#quality) ｜ "
        f"[預測疊圖]({SITE}kronos/stocks/?symbol={quote(sym)}#tracking)")
    return card


def standalone(sym, mk, data, screen):
    r = (data or {}).get("stocks", {}).get(sym, {})
    card = discord.Embed(title=f"{brief(r.get('name', ''))}（{sym}）", color=0x156F68)
    if r:
        label = r.get("stl") or "型態待查"
        card.description = (f"{label} · RSI {r.get('rsi', '—')} ｜ 月報酬 {pct(r.get('r1m'))} ｜ "
                            f"半年 {pct(r.get('r6'))}\n{brief(r.get('why', ''), 350)}")
    card.set_footer(text="技術排名與固定評分池分開計算 · Kronos 正式權重 0%")
    return add_public(card, sym, mk, data, screen)
