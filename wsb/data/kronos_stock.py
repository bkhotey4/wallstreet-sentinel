"""On-demand, public ticker data only. The bot never starts the daily index pipeline."""
import asyncio
import json
import os
import shutil
import subprocess
from functools import lru_cache
from io import BytesIO

from .kronos_shadow import ROOT, URL

LAB = ROOT / "experiments" / "kronos"
_gate = asyncio.Lock()
CURRENCIES = {"tw": "TWD", "us": "USD", "hk": "HKD", "jp": "JPY"}


def run_model(symbol, origin=None):
    from tools.site_stock_calendar import active_calendar
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Missing Node.js")
    clean = {k: v for k, v in os.environ.items() if k.upper() in
             {"PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR", "SYSTEMDRIVE", "HOME", "USERPROFILE"}}
    proc = subprocess.run([node, str(LAB / "stock_cli.mjs")], cwd=LAB,
                          input=json.dumps({"input": symbol, "origin": origin or "", "calendar": active_calendar()}).encode(),
                          capture_output=True, timeout=105, check=True, env=clean,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return json.loads(proc.stdout)


def chart(data):
    """Keep chart labels portable on Windows and headless Linux."""
    from PIL import Image, ImageDraw, ImageFont
    tracking = data.get("tracking")
    compare = bool(tracking and tracking["f"])
    image = Image.new("RGB", (1060, 940 if compare else 480), "#ffffff")
    draw = ImageDraw.Draw(image)
    ink, muted = "#122f4b", "#48617b"

    @lru_cache(maxsize=6)
    def font(size):
        for name in ("arial.ttf", "DejaVuSans.ttf"):
            try:
                return ImageFont.truetype(name, size)
            except OSError:
                pass
        return ImageFont.load_default(size=size)

    def label(x, y, msg, size=18, color=muted, anchor="lm"):
        draw.text((x, y), msg, fill=color, font=font(size), anchor=anchor)

    rows = data["history"] + data["points"]
    values = [n for row in rows for n in (row["bar"] or [row["med"]])]
    values += [n for row in data["points"] for n in (row["lo"], row["hi"])]
    low, high = min(values), max(values)
    spread = max(high - low, 0.01)

    def xy(i, price):
        return 48 + i * 38, int(370 - 268 * (price - low) / spread)

    label(30, 29, data["symbol"] + "    /    Kronos-mini", 25, ink)
    label(1020, 29, "As of " + data["asof"] + "    |    " + CURRENCIES[data["market"]], anchor="rm")
    label(30, 69, "12 daily candles")
    label(500, 69, "12 simulated candles   /   P10-P90 close", color="#1755aa")
    draw.rectangle((485, 86, 941, 387), fill="#f1f7ff")
    for k in range(5):
        value = low + spread * k / 4
        y = xy(0, value)[1]
        draw.line((29, y, 941, y), fill="#d4e1ed")
        label(950, y, f"{value:,.2f}", 16)
    envelope = [xy(i, row["hi"]) for i, row in enumerate(rows[12:], 12)]
    envelope += [xy(i, rows[i]["lo"]) for i in range(23, 11, -1)]
    draw.polygon(envelope, fill="#c7dffb")
    draw.line((485, 86, 485, 388), fill="#2166b8", width=2)
    for i, row in enumerate(rows):
        if i in (0, 5, 11, 16, 23):
            label(xy(i, low)[0], 408, row["day"][5:], anchor="mm")
        if row["bar"] is None:
            x, y = xy(i, row["med"])
            draw.ellipse((x-3, y-3, x+3, y+3), fill=ink)
            continue
        o, h, l, c = row["bar"]
        color = "#be384b" if c >= o else "#078069"
        draw.line([xy(i, h), xy(i, l)], fill=color, width=2)
        x, y = xy(i, max(o, c))
        draw.rectangle((x-9, y, x+9, max(y+2, xy(i, min(o, c))[1])), fill=color)
    label(30, 450, "Red: up    Green: down    |    64 paths    |    Dots: close only    |    Shadow forecast", 17)
    if compare:
        f = tracking["f"]
        rows = f["points"]
        actual = [r.get("actual") for r in tracking["rows"]]
        values = [n for row in rows for n in (row["bar"] or [row["med"]])]
        values += [n for r in actual if r for n in r]
        values += [n for row in rows for n in (row["lo"], row["hi"])]
        low, high = min(values), max(values)
        spread = max(high-low, .01)

        def pos(i, price):
            return 66 + 76 * i, int(836 - 245 * (price-low)/spread)

        def candle(i, bar, outline):
            o, h, l, c = bar
            color = "#2355c1" if outline else "#bd354a" if c > o else "#067762" if c < o else muted
            half = 21 if outline else 10
            draw.line([pos(i, h), pos(i, l)], fill=color, width=5 if outline else 2)
            x, y = pos(i, max(o, c))
            draw.rectangle((x-half, y, x+half, max(y+3, pos(i, min(o, c))[1])),
                           fill="#eef5ff" if outline else color, outline=color, width=2)

        draw.line((28, 478, 1032, 478), fill="#d4e1ed", width=2)
        mode = "Historical replay" if tracking["replay"] else "Frozen forecast"
        label(30, 507, mode + "    /    " + f["asof"], 24, ink)
        label(1020, 507, "Actual candles: " + str(tracking["summary"]["n"]) + " / 12", anchor="rm")
        label(30, 548, "Blue outline: forecast    |    Solid: actual    |    Band: P10-P90 close", color="#2355c1")
        for k in range(5):
            value = low + spread * k / 4
            y = pos(0, value)[1]
            draw.line((29, y, 941, y), fill="#d4e1ed")
            label(950, y, f"{value:,.2f}", 16)
        band = [pos(i, row["hi"]) for i, row in enumerate(rows)]
        band += [pos(i, rows[i]["lo"]) for i in range(11, -1, -1)]
        draw.polygon(band, fill="#e3effc")
        for i, row in enumerate(rows):
            label(pos(i, low)[0], 872, row["day"][5:], 16, anchor="mm")
            if row["bar"]:
                candle(i, row["bar"], True)
            else:
                x, y = pos(i, row["med"])
                draw.ellipse((x-4, y-4, x+4, y+4), fill="#2355c1")
            if actual[i]:
                candle(i, actual[i], False)
        label(30, 911, "Replay is excluded from forward accuracy." if tracking["replay"]
              else "Only completed sessions count towards accuracy.", 17)
    out = BytesIO()
    image.save(out, "PNG")
    out.seek(0)
    return out


def response(data):
    import discord
    symbol, ref = data["symbol"], data["ref"]
    card = discord.Embed(title=f"{symbol} · Kronos-mini 模擬日 K ↗", color=0x196AC3,
                         url=URL + "stocks/?symbol=" + symbol,
                         description=f'{data["asof"]} 收盤 {ref:,.2f} {CURRENCIES[data["market"]]}'
                                     " ｜ 40 日行情，64 條模擬路徑\n左側 12 根實際日 K，右側為模擬中位數。紅漲綠跌，藍帶為收盤 P10–P90。")
    for i in (5, 12):
        row = data["points"][i-1]
        card.add_field(name=f'第 {i} 個交易日 · {row["day"]}', inline=False,
                       value=f'收盤中位數 **{row["med"]:,.2f}**（{row["med"]/ref-1:+.2%}）'
                             f' ｜ P10–P90 {row["lo"]:,.2f}–{row["hi"]:,.2f}\n'
                             f'期間收盤曾較起點跌至少 5% 的路徑占 {row["risk"]:.1%}')
    if any(not r["bar"] for r in data["points"]):
        card.add_field(name="圖表說明", value="開高低收中位數不合 K 線關係的日期，僅標示收盤點。")
    if data.get("stale"):
        card.description = "最新行情未通過檢查，下方僅顯示先前封存。\n" + card.description
    from .company import url
    card.add_field(name="個股情報中心", inline=False,
                   value=f"[財報與同業]({url(symbol)}) ｜ [重大事件]({url(symbol)}#events) ｜ [資料缺漏]({url(symbol)}#quality)")
    tracking = data.get("tracking")
    if tracking:
        lines = []
        for score in tracking["scores"]:
            n = score["n"]
            hits = f'{score["hits"]/n:.1%}（{score["hits"]}/{n}）' if n else "—（0 筆）"
            error = f'{score["mape"]:.2%}' if n else "—"
            inside = f'{score["covered"]/n:.1%}' if n else "—"
            lines.append(f'第 {score["h"]} 日　**{hits}**　收盤誤差 {error}　區間涵蓋 {inside}'
                         f'　待到期 {score["pending"]}　缺 {score["missing"]}')
        note = (f'截至 {tracking["through"]} 已有 {tracking["count"]} 個事前起點。'
                if tracking["count"] else "尚無事前封存。")
        if data.get("archiveError"):
            note = "封存資料暫時無法讀取，事前統計暫停顯示。"
        card.add_field(name="事前預測 · 方向命中率",
                       value=note + "漲跌平相對起點收盤計算。\n" + "\n".join(lines), inline=False)
        if tracking["f"]:
            stats = tracking["summary"]
            n = stats["n"]
            tag = "歷史回放，不列入事前命中率" if tracking["replay"] else "事前封存"
            summary = (f'方向命中 {stats["hits"]}/{n}　K 棒顏色 {stats["colors"]}/{stats["colorN"]}'
                       f'　收盤平均絕對誤差率 {stats["mape"]:.2%}　區間涵蓋 {stats["covered"]}/{n}'
                       if n else "等待實際收盤，尚無到期樣本。")
            card.add_field(name=f'下圖 · {tracking["f"]["asof"]} 起點 · {tag}',
                           value="藍框為預測，紅綠實心為實際 K 線。\n" + summary, inline=False)
    else:
        card.add_field(name="預測追蹤", value="封存暫無資料，回放需要 52 根完整日 K。", inline=False)
    card.set_image(url="attachment://kronos.png")
    card.set_footer(text="個股追蹤中 · 正式權重 0% · 不觸發警報 ｜ 點標題看逐日核對")
    return card, discord.File(chart(data), filename="kronos.png")


async def lookup(it, symbol, origin=None):
    if origin and origin != "replay":
        from datetime import date
        try:
            if date.fromisoformat(origin).isoformat() != origin:
                raise ValueError
        except ValueError:
            return await it.response.send_message("請填入 YYYY-MM-DD 或 replay。", ephemeral=True)
    if len(symbol) > 16 or not symbol.strip():
        return await it.response.send_message("請輸入個股代號，例如 2330、NVDA、0700.HK 或 7203.T。", ephemeral=True)
    if _gate.locked():
        return await it.response.send_message("個股模型使用中，請稍後再試，或直接查詢 " + URL + "stocks/", ephemeral=True)
    async with _gate:
        await it.response.defer(thinking=True, ephemeral=True)
        try:
            result = await asyncio.to_thread(run_model, symbol, origin)
            if "error" in result:
                reply = {"content": result["error"]}
            else:
                card, file = await asyncio.to_thread(response, result)
                reply = {"embed": card, "file": file}
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, KeyError, ImportError):
            reply = {"content": "個股模型暫時無法使用，請改用網頁查詢 " + URL + "stocks/"}
        return await it.followup.send(**reply, ephemeral=True)
