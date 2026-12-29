"""Bounded refresh for the read-only HK/JP company pages, independent of trading ledgers."""
from __future__ import annotations

import concurrent.futures
import json
import logging
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from tools import asia_sources as src
from tools.site_company_events import read_obj, day, ZONES

SEED = Path(__file__).resolve().parent / "asia_seed"
log = logging.getLogger(__name__)
Y_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{}?range=1mo&interval=1d"


def read(cache, mk):
    old = read_obj(cache / f"fullmarket_asia_{mk}.json") if cache else {}
    base = read_obj(SEED / f"{mk}.json")
    if not old or old.get("version") != 1 or old.get("market") != mk:
        return base
    if base.get("seed", "") > old.get("seed", ""):
        return base
    return old


def save(target, snapshot):
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), allow_nan=False), "utf8")
    tmp.replace(target)


def get(url, text=False):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; WallStreetSentinel/1.0)"})
    with urlopen(req, timeout=8) as response:
        raw = response.read(6_000_001)
    if len(raw) > 6_000_000:
        raise ValueError("Feed too large")
    return raw.decode("gb18030", "replace") if text else json.loads(raw)


def merge_notices(old, incoming, today, symbols):
    # Keep a small overlap for late publications. Stable IDs retain revisions in Timeline.
    since = (today - timedelta(days=30)).isoformat()
    result = {}
    for records in (old, incoming):
        for item in records:
            sym, d, _, ident, _ = item
            if sym in symbols and since <= d <= today.isoformat():
                result[(sym, ident)] = item
    return sorted(result.values(), key=lambda x: (x[1], x[2], x[3]), reverse=True)


def refresh_notices(mk, snapshot, now, symbols, end):
    today = now.date()
    last = day(snapshot.get("newsAt"))
    first = max(today-timedelta(days=7), datetime.fromisoformat(last).date()-timedelta(days=1)) if last else today-timedelta(days=6)
    collected, complete = [], False
    try:
        if mk == "jp":
            url = src.JP_NEWS + f"{first:%Y%m%d}-{today:%Y%m%d}.json?limit=5000"
            payload = get(url)
            collected.extend(src.jp_notices(payload))
            complete = int(payload["total_count"]) <= len(payload["items"])
        else:
            for page in range(1, 26):
                if time.monotonic() >= end:
                    break
                params = dict(sr=-1, page_size=100, page_index=page, ann_type="H",
                              begin_time=first.isoformat(), end_time=today.isoformat())
                payload = get(src.HK_NEWS+"?"+urlencode(params))
                batch = list(src.hk_notices(payload))
                collected.extend(batch)
                if page*100 >= int(payload["data"]["total_hits"]):
                    complete = True
                    break
                if not batch:
                    break
                time.sleep(.6)
    except Exception as exc:
        log.warning("%s disclosures refresh: %s", mk, type(exc).__name__)
    snapshot["news"] = merge_notices(snapshot.get("news", []), collected, today, symbols)
    if collected:
        snapshot["newsAt"] = now.isoformat(timespec="minutes")
    snapshot["partial"] = not complete or not collected


def observe_status(row, status, calendar):
    d, halted, previous = status
    if halted:
        row["haltSeen"] = d
    elif row.get("haltSeen") == d:
        row.pop("haltSeen", None)
    if previous and d in calendar and calendar.index(d) > 0:
        before = calendar[calendar.index(d)-1]
        refs = row.setdefault("references", {})
        refs[before] = [d, previous]
        row["references"] = {k: refs[k] for k in sorted(refs)[-22:]}


def update_halts(snapshot, symbols, now, end, calendar):
    rows = snapshot["rows"]
    codes = sorted(symbols)
    for i in range(0, len(codes), 70):
        if time.monotonic() >= end:
            break
        keys = ",".join("hk"+s[:-3].zfill(5) for s in codes[i:i+70])
        try:
            flags = src.status_batch(get("https://qt.gtimg.cn/q="+keys, text=True))
            for sym, status in flags.items():
                if sym in symbols and status[0] == now.date().isoformat():
                    observe_status(rows.setdefault(sym, {}), status, calendar)
        except Exception as exc:
            log.info("HK status refresh: %s", type(exc).__name__)
            break
        time.sleep(.6)


def merge_bars(row, batch, days):
    # Never replace a confirmed trade with zero or a gap, even when retrying a failed feed.
    bars = row.setdefault("bars", {})
    for d, value in batch.get("bars", {}).items():
        if d in days and (not bars.get(d) or value[1] and (not bars[d][1] or value[2] == "T")):
            bars[d] = value
    row["bars"] = {d: v for d, v in bars.items() if d in days}
    if batch.get("haltSeen"):
        row["haltSeen"] = batch["haltSeen"]


def merge_financials(row, batch, today):
    if not (batch.get("q") or batch.get("fy")):
        return
    currency = batch.get("currency", "JPY")
    if currency not in src.CURRENCIES or ((row.get("q") or row.get("fy"))
                                          and row.get("currency", "JPY") != currency):
        return
    row["currency"] = currency
    for freq in ("q", "fy"):
        records = {r[0]: r[:] for r in row.get(freq, [])}
        for r in batch.get(freq, []):
            prev = records.get(r[0], [None]*len(r))
            records[r[0]] = [v if v is not None else prev[i] for i, v in enumerate(r)]
        row[freq] = [records[d] for d in sorted(records)[-5:]]
    row["updated"] = today


def refresh_rows(mk, snapshot, now, symbols, sessions, end, calendar):
    rows = snapshot["rows"]
    attempts = snapshot.setdefault("attempts", {})
    today = now.date().isoformat()
    epoch = int(now.timestamp())
    if mk == "hk":
        if not sessions:
            return
        update_halts(snapshot, symbols, now, min(end, time.monotonic()+50), calendar)
    earnings = {s for s, d, _, _, title in snapshot["news"]
                if "決算短信" in title and d >= (now.date()-timedelta(days=5)).isoformat()}
    priority = set(snapshot.get("pending", [])) if mk == "hk" else earnings

    def due(sym):
        previous = attempts.get(sym, 0)
        r = rows.get(sym, {})
        if mk == "jp":
            target = 86400 if sym in earnings or not r.get("updated") else 8*86400
            return epoch-previous >= target
        if sessions[-1] in r.get("bars", {}):
            return False
        if r.get("haltSeen") == today:
            return False
        return epoch-previous >= 3600 or day(datetime.fromtimestamp(previous, now.tzinfo)) < sessions[-1]

    queue = sorted(filter(due, symbols), key=lambda s: (s not in priority, attempts.get(s, 0), s))
    blocked = set()
    failures = 0
    for s in queue:
        if time.monotonic() >= end or failures >= 5:
            break
        attempts[s] = epoch
        row = rows.setdefault(s, {})
        sources = ("T", "Y") if mk == "hk" else ("F",)
        success = False
        for vendor in sources:
            if vendor in blocked or time.monotonic() >= end:
                continue
            try:
                if vendor == "F":
                    batch = src.financials(get(src.financial_url(s, epoch)), s, today)
                    merge_financials(row, batch, today)
                    success = True
                else:
                    if vendor == "T":
                        batch = src.bars(get(src.HK_DAY.format(s[:-3].zfill(5))), s, sessions)
                    else:
                        batch = src.yahoo_bars(get(Y_CHART.format(s)), s, sessions)
                    merge_bars(row, batch, sessions)
                    success = sessions[-1] in row["bars"] or bool(row.get("haltSeen"))
                if success:
                    break
            except HTTPError as exc:
                if exc.code in (403, 429, 501):
                    blocked.add(vendor)
            except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError):
                pass
        failures = 0 if success else failures+1
        time.sleep(.62)
    log.info("%s company refresh: %d in rotation, %d unavailable sources", mk, len(queue), len(blocked))


def refresh_market(cache, mk, calendar, now, budget):
    from tools.site_company import expected_sessions
    end = time.monotonic()+budget
    now = now.astimezone(ZoneInfo(ZONES[mk]))
    snapshot = read(cache, mk)
    table = read_obj(cache/f"fullmarket_{mk}.json")
    symbols = set(snapshot.get("rows", {}))
    if mk == "hk":
        snapshot["pending"] = read_obj(cache/"fullmarket_intel_hk.json").get("pending", [])
    if "sym" in table.get("cols", []):
        col = table["cols"].index("sym")
        symbols.update(r[col] for r in table["rows"] if len(r) > col)
    symbols = {s for s in symbols if isinstance(s, str) and re.fullmatch(src.SYMBOL[mk], s)}
    if not symbols:
        return
    snapshot.setdefault("rows", {})
    snapshot.update(version=1, market=mk)
    refresh_notices(mk, snapshot, now, symbols, min(end, time.monotonic()+55))
    sessions = expected_sessions(calendar.get(mk, []), mk, now)
    refresh_rows(mk, snapshot, now, symbols, sessions, end, calendar.get(mk, []))
    save(cache/f"fullmarket_asia_{mk}.json", snapshot)


def refresh(cache, calendar, now, budget=235):
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(refresh_market, cache, m, calendar, now, budget) for m in ("hk", "jp")]
        for task in tasks:
            try:
                task.result()
            except Exception:
                log.exception("Company source unavailable, keeping previous snapshot")
