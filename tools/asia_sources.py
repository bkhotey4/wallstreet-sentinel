"""Public projections for Hong Kong and Japan. No holdings or user input.

All dates are exchange-local. Never store upstream response bodies in published
files. Hong Kong supplementary closes are unadjusted, not inputs for scoring.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlencode

from tools.site_company_events import clean, day

CURRENCIES = {"JPY", "USD", "MYR"}
TYPES = {"OperatingRevenue": 1, "TotalRevenue": 1, "OperatingIncome": 2,
         "NetIncome": 3, "FreeCashFlow": 4, "GrossProfit": 5}
PREFIX = {"annual": ("fy", "12M"), "quarterly": ("q", "3M")}
HK_DAY = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=hk{},day,,,40,"
JPY = "https://query1.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/"
HK_NEWS = "https://np-anotice-stock.eastmoney.com/api/security/ann"
JP_NEWS = "https://webapi.yanoshin.jp/webapi/tdnet/list/"
TDNET = "https://www.release.tdnet.info/inbs/"
EM = "https://pdf.dfcfw.com/pdf/"
SYMBOL = {"jp": r"[0-9][A-Z0-9][0-9][A-Z0-9]\.T", "hk": r"[0-9]{4,5}\.HK"}
CORRECTION = re.compile("訂正|取消|撤回|修正|更正|补充公告|補充公告|澄清|勘誤|修訂|修订|更新版")


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def financial_url(sym, epoch):
    types = ",".join(prefix + name for prefix in PREFIX for name in TYPES)
    return JPY + sym + "?" + urlencode(dict(symbol=sym, type=types, period1=epoch-6*366*86400, period2=epoch))


def financials(payload, sym, today):
    """Millions in the issuer’s reporting currency. Never combine different currencies."""
    currencies = set()
    result = {"q": {}, "fy": {}}
    for item in payload.get("timeseries", {}).get("result") or []:
        meta = item.get("meta", {})
        if meta.get("symbol") != [sym]:
            continue
        tag = (meta.get("type") or [""])[0]
        for prefix, (key, length) in PREFIX.items():
            if not tag.startswith(prefix) or tag[len(prefix):] not in TYPES:
                continue
            name = tag[len(prefix):]
            idx = TYPES[name]
            for fact in item.get(tag) or []:
                period = day(fact.get("asOfDate"))
                amount = (fact.get("reportedValue") or {}).get("raw")
                if (not period or period > today
                        or fact.get("periodType") != length or not number(amount)):
                    continue
                currencies.add(fact.get("currencyCode"))
                row = result[key].setdefault(period, [period] + [None]*5)
                if name != "OperatingRevenue" or row[idx] is None:
                    row[idx] = round(amount / 1e6, 4)
    if len(currencies) != 1 or not currencies <= CURRENCIES:
        return {"q": [], "fy": []}
    rows = {k: sorted(v for v in periods.values() if any(number(x) for x in v[1:4]))[-5:]
            for k, periods in result.items()}
    if any(rows.values()):
        rows["currency"] = currencies.pop()
    return rows


def comparable(rows):
    """Use the same fiscal month one year ago. Do not divide by a loss or by zero."""
    if not rows:
        return {}
    current = rows[-1]
    d = date.fromisoformat(current[0])
    prior = next((r for r in reversed(rows[:-1]) if r[0][:7] == f"{d.year-1}-{d.month:02d}"), None)
    if not prior:
        return {}
    out = {"prior": prior[0]}
    for i, name in ((1, "revenue"), (2, "operating"), (3, "net"), (4, "cash")):
        if number(current[i]) and number(prior[i]) and prior[i] > 0:
            out[name] = round(100*(current[i]/prior[i]-1), 2)
    return out


def bars(payload, sym, sessions):
    """Only exact, completed sessions for the requested HK counter. No forward fill."""
    code = sym.split(".")[0].zfill(5)
    key = "hk" + code
    data = (payload.get("data") or {}).get(key) or {}
    quote = (data.get("qt") or {}).get(key) or []
    if len(quote) < 3 or quote[2] != code or not sessions:
        return {}
    result, duplicates = {}, set()
    for row in data.get("day") or []:
        if not isinstance(row, list) or len(row) < 6 or row[0] not in sessions:
            continue
        d = row[0]
        if d in result:
            duplicates.add(d)
            continue
        try:
            o, c, h, low, volume = map(float, row[1:6])
        except (ValueError, TypeError):
            continue
        if (not all(map(number, (o, c, h, low, volume))) or min(o, low, c) <= 0 or h < max(o, c)
                or low > min(o, c) or volume < 0 or not volume.is_integer()):
            continue
        result[d] = [c, int(volume), "T"]
    for d in duplicates:
        result.pop(d, None)
    out = {"bars": result}
    if len(quote) > 40 and quote[40] == "S":
        # This is a dated status observation, never a historical suspension calendar.
        stamp = day(str(quote[30]).replace("/", "-"))
        if stamp:
            out["haltSeen"] = stamp
    return out


def yahoo_bars(payload, sym, sessions):
    """Use only actual dated closes. Yahoo sometimes reports zero for a traded HK session."""
    chart = ((payload.get("chart") or {}).get("result") or [{}])[0]
    meta = chart.get("meta") or {}
    if (meta.get("symbol") != sym or meta.get("currency") != "HKD"
            or meta.get("exchangeTimezoneName") != "Asia/Hong_Kong"):
        return {}
    quote = ((chart.get("indicators") or {}).get("quote") or [{}])[0]
    dates = chart.get("timestamp") or []
    closes, vol = quote.get("close") or [], quote.get("volume") or []
    if len(closes) != len(vol) or len(dates) != len(vol):
        return {}
    result = {}
    for t, c, v in zip(dates, closes, vol):
        if not (number(c) and c > 0 and number(v) and v >= 0 and int(v) == v and number(t)):
            continue
        d = datetime.fromtimestamp(t, ZoneInfo("Asia/Hong_Kong")).date().isoformat()
        if d in sessions:
            result[d] = [round(c, 4), int(v), "Y"]
    return {"bars": result}


def status_batch(text):
    statuses = {}
    for line in text.splitlines():
        match = re.fullmatch(r'v_hk([0-9]{5})="([^"]*)";', line.strip())
        if not match:
            continue
        q = match[2].split("~")
        if len(q) > 40 and match[1] == q[2]:
            stamp = day(q[30].replace("/", "-"))
            if stamp:
                try:
                    prev = float(q[4])
                except ValueError:
                    prev = None
                statuses[f"{int(q[2]):04d}.HK"] = (stamp, q[40] == "S", prev if number(prev) and prev > 0 else None)
    return statuses


def hk_notices(payload):
    for item in (payload.get("data") or {}).get("list") or []:
        ident = item.get("art_code", "")
        if not re.fullmatch(r"AN[0-9]{14,22}", str(ident)):
            continue
        title = clean(item.get("title_ch") or item.get("title"), 220)
        d = day(item.get("notice_date"))
        stamp = str(item.get("display_time") or "")
        at = stamp[11:16] if day(stamp) == d else ""
        for stock in item.get("codes") or []:
            code = str(stock.get("stock_code") or "")
            if (stock.get("ann_type") == "H" and str(stock.get("market_code")) == "116"
                    and re.fullmatch("[0-9]{4,5}", code) and int(code) and d and title):
                yield [f"{int(code):04d}.HK", d, at, ident, title]


def jp_notices(payload):
    for item in payload.get("items") or []:
        x = item.get("Tdnet") or {}
        code = str(x.get("company_code") or "").upper()
        match = re.fullmatch(r"(?:https://webapi\.yanoshin\.jp/rd\.php\?)?"
                             r"https://www\.release\.tdnet\.info/inbs/([0-9]{15,20})\.pdf",
                             str(x.get("document_url") or ""))
        stamp = str(x.get("pubdate") or "")
        title = clean(x.get("title"), 220)
        if match and day(stamp) and re.fullmatch(r"[0-9][A-Z0-9][0-9][A-Z0-9]0", code) and title:
            yield [code[:4]+".T", day(stamp), stamp[11:16], match[1], title]


def disclosures(timeline, records):
    jp = timeline.mk == "jp"
    for rec in records:
        if not isinstance(rec, list) or len(rec) != 5:
            continue
        sym, d, at, ident, title = rec
        if sym not in timeline.stocks or not re.fullmatch(r"[0-9]{15,20}" if jp else r"AN[0-9]{14,22}", str(ident)):
            continue
        if jp:
            source, url = "TDnet 原文 · やのしん索引", TDNET+ident+".pdf"
        else:
            source, url = "公司公告 · 東方財富", EM+"H2_"+ident+"_1.pdf"
        timeline.add(sym, d, "公告", title, source, url, at=at, key=("issuer", ident),
                     correction=bool(CORRECTION.search(title)))


def add_financials(stocks, data, today):
    for sym, item in data.items():
        if sym not in stocks or not isinstance(item, dict):
            continue
        currency = item.get("currency", "JPY")
        if currency not in CURRENCIES:
            continue
        result = {"updated": day(item.get("updated")), "currency": currency}
        for kind in ("q", "fy"):
            rows = [r for r in item.get(kind, []) if isinstance(r, list) and len(r) == 6
                    and day(r[0]) and r[0] <= today and all(x is None or number(x) for x in r[1:])]
            if rows:
                result[kind] = sorted(rows, key=lambda r: r[0])[-5:]
                result[kind+"YoY"] = comparable(result[kind])
        if result.get("fy") or result.get("q"):
            stocks[sym]["jpFinance"] = result


def supplement(stocks, dates, data, today):
    """Retain adjusted inputs. R/N describe raw bars and B flags incompatible price bases."""
    for sym, row in stocks.items():
        item = data.get(sym) or {}
        halt = day(item.get("haltSeen"))
        if halt and halt <= today and dates and halt >= dates[0]:
            row["haltSeen"] = halt
        extra = {}
        original = row["qc"]
        flags = list(original)
        for i, d in enumerate(dates):
            value = (item.get("bars") or {}).get(d)
            if not isinstance(value, list) or len(value) != 3 or value[2] not in ("T", "Y"):
                continue
            c, v, vendor = value
            if not (number(c) and c > 0 and number(v) and v >= 0 and int(v) == v):
                continue
            ref = (item.get("references") or {}).get(d)
            if (isinstance(ref, list) and len(ref) == 2 and d < day(ref[0]) <= today
                    and number(ref[1]) and ref[1] > 0 and not math.isclose(c, ref[1], abs_tol=.0001, rel_tol=.00001)):
                row.setdefault("basisCheck", {})[d] = ref
                flags[i] = "B"
            elif original[i] == "O" or v == 0 and (original[i] == "Z" or row.get("haltSeen") == d):
                continue
            else:
                flags[i] = "R" if v else "N"
            extra[d] = [c, v, vendor]
        if extra:
            row.update(rawHK=extra, primary=original, qc="".join(flags))
