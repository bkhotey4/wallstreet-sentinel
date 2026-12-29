"""Publish the four public screens, their event timelines and a per-session data audit.

Only public market data is accepted. No portfolio, search log, account or Discord state.
"""
import json
import logging
import math
import shutil
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from tools import asia_sources, asia_update, company_study
from tools.site_company_events import Timeline, context, read_obj, day, clean, ZONES
from wsb.data.stock_id import MARKETS, identify, resolve

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "tools" / "company"
logger = logging.getLogger(__name__)
FIELDS = "name board ind tech rank px r1d r1m r6 rsi st stl why patl vm vnow vpct vasof history_asof source".split()
CUTOFF = {"tw": 840, "us": 1020, "hk": 990, "jp": 960}


def number(x):
    return isinstance(x, (float, int)) and math.isfinite(x) and not isinstance(x, bool)


def records(table):
    for values in table.get("rows") or []:
        if isinstance(values, list):
            yield dict(zip(table.get("cols") or [], values))


def roster(table, mk):
    rows = {}
    for row in records(table):
        try:
            sym, _ = identify(row.get("sym"), mk)
        except ValueError:
            continue
        if sym != row.get("sym") or sym in rows:
            continue
        r = {k: row[k] for k in FIELDS if number(row.get(k)) or isinstance(row.get(k), str) and row[k]}
        r["date"] = day(row.get("quote_asof")) or day(row.get("history_asof"))
        rows[sym] = r
    return rows


def enrich(stocks, fixed, fundamentals, mk):
    for x in fixed.get("rows") or []:
        r = stocks.get(x.get("sym"))
        if r is None or not number(x.get("score")):
            continue
        r["fixed"] = {"score": x["score"], "rank": x.get("rank"), "n": len(fixed["rows"]),
                      "asof": day(fixed.get("asof")), "intel": x.get("intel")}
        r["flows"] = [clean(v["zh"]) for v in x.get("intel_inputs") or []
                      if v.get("key") in ("tw_flow", "insider", "gurus") and v.get("zh")]
    for x in records(fundamentals):
        try:
            sym, _ = resolve(x.get("sym"), stocks, mk)
        except ValueError:
            continue
        if sym in stocks and x.get("q"):
            stocks[sym]["fund"] = {k: x[k] for k in ("q", "label", "g", "fcf", "gm", "nm", "accel")
                                   if number(x.get(k)) or isinstance(x.get(k), str)}
    # One-day returns must be compared on the same date, not across stale or suspended stocks.
    samples = defaultdict(list)
    for r in stocks.values():
        if number(r.get("r1d")) and r["date"]:
            samples[(r["date"], "")].append(r["r1d"])
            if r.get("ind") not in (None, "", "港股", "未分類", "其他"):
                samples[(r["date"], r["ind"])].append(r["r1d"])
    stats = {k: [round(median(v), 3), len(v)] for k, v in samples.items() if len(v) >= 2}
    for r in stocks.values():
        for name, group in (("marketMedian", ""), ("peer", r.get("ind"))):
            if (r["date"], group) in stats and (name != "peer" or group):
                r[name] = stats[(r["date"], group)]


def expected_sessions(calendar, mk, now):
    local = now.astimezone(ZoneInfo(ZONES[mk]))
    d = local.date().isoformat()
    if not calendar or not calendar[0] <= d <= calendar[-1]:
        return []
    return [x for x in calendar if x < d or x == d and local.hour*60+local.minute >= CUTOFF[mk]][-22:]


def audit(stocks, dates, frames):
    """O traded close, Z zero volume, M missing, V volume unknown, U outside available cache."""
    import numpy as np
    import pandas as pd
    prices, volumes = frames
    syms = list(stocks)

    def matrix(df):
        if df is None or df.empty:
            return np.full((len(syms), len(dates)), np.nan)
        f = df.tail(65).copy()
        f.index = pd.to_datetime(f.index).strftime("%Y-%m-%d")
        return f[~f.index.duplicated(keep="last")].reindex(index=dates, columns=syms).to_numpy(dtype=float).T

    close, vol = matrix(prices), matrix(volumes)
    valid = np.isfinite(close) & (close > 0)
    codes = np.where(~valid, "M", np.where(~np.isfinite(vol) | (vol < 0), "V", np.where(vol == 0, "Z", "O")))
    # A completely unavailable price archive is not evidence of individual missing trades.
    if prices is None or prices.empty:
        codes[:] = "U"
    counts = [dict(Counter(column.tolist())) for column in codes.T]
    for s, c, bars, mask in zip(syms, codes, close, valid):
        r = stocks[s]
        r["qc"] = "".join(c)
        r["series"] = [round(float(x), 5) if ok else None for x, ok in zip(bars, mask)]
        if dates and r["date"] < dates[-1]:
            r["lag"] = True
        elif dates and r["date"] > dates[-1]:
            r["intraday"] = True
    return counts


def price_notices(timeline):
    """Keep a daily price move separate from news. No inference of causality."""
    for s, r in timeline.stocks.items():
        dates = timeline.dates
        for i in range(1, len(dates)):
            if dates[i] >= r["date"] or r["qc"][i-1:i+1] != "OO":
                continue
            v0, v1 = r["series"][i-1:i+1]
            if v0 and v1:
                pct = (v1 / v0 - 1) * 100
                if abs(pct) >= 3:
                    timeline.add(s, dates[i], "行情", f"調整收盤價變動 {pct:+.2f}% · 原因待查",
                                 "全市場歷史", key=("price", dates[i]))


def build_market(out, feed, mk, now, calendar, frames, fixed, news, previous, asia=None):
    start = time.monotonic()
    table = read_obj(out / "market" / (mk+".json"))
    stocks = roster(table, mk)
    if not stocks:
        return None
    enrich(stocks, fixed, read_obj(out / "market" / f"fundtrend_{mk}.json"), mk)
    dates = expected_sessions(calendar.get(mk, []), mk, now)
    frames = tuple(frames)  # Price adapters can yield a one-pass iterator.
    health = audit(stocks, dates, frames)
    t = Timeline(stocks, mk, now, previous)
    t.dates = dates
    if asia and mk in ("hk", "jp"):
        today = t.today.isoformat()
        if mk == "hk":
            asia_sources.supplement(stocks, dates, asia.get("rows", {}), today)
            health = [dict(Counter(r["qc"][i] for r in stocks.values())) for i in range(len(dates))]
        else:
            asia_sources.add_financials(stocks, asia.get("rows", {}), today)
        asia_sources.disclosures(t, asia.get("news", []))
    t.collect(out, feed, news)
    price_notices(t)
    events = t.finish()
    study = company_study.annotate(events, stocks, dates, frames, calendar.get(mk, []), mk)
    docs = [x for x in events if x["kind"] in ("申報", "公告", "庫藏股")]
    delays = []
    for x in docs:
        if x["at"]:
            announced = datetime.fromisoformat(x["date"]+"T"+x["at"]).replace(tzinfo=ZoneInfo(ZONES[mk]))
            delta = (datetime.fromisoformat(x["first"])-announced).total_seconds()
            if delta >= 0:
                delays.append(delta/60)
    delays.sort()
    stats = dict(study=study, ms=round((time.monotonic()-start)*1000), submissions=t.submissions, merged=t.merged,
                 documents=len(docs), linked=sum(any(s["url"] for s in x["sources"]) for x in docs),
                 timed=len(delays), medianMin=round(median(delays)) if delays else None,
                 p95Min=round(delays[math.ceil(.95*len(delays))-1]) if delays else None)
    if asia and mk in ("hk", "jp"):
        stats.update(disclosureAsOf=day(asia.get("newsAt")), partial=bool(asia.get("partial")),
                     issuers=len({e["s"] for e in docs}))
        if mk == "jp":
            stats.update(financials=sum("jpFinance" in r for r in stocks.values()),
                         quarterly=sum("q" in r.get("jpFinance", {}) for r in stocks.values()),
                         annual=sum("fy" in r.get("jpFinance", {}) for r in stocks.values()))
        elif dates:
            stats["recovery"] = []
            baseline = asia.get("baseline", {})
            for i, d in enumerate(dates):
                audit_date = d == baseline.get("day") and bool(baseline.get("symbols"))
                if audit_date:
                    pending = [stocks[s] for s in set(baseline["symbols"]) if s in stocks]
                    for r in pending:
                        r["gapOn"] = d
                else:
                    pending = [r for r in stocks.values() if r.get("primary", r["qc"])[i] == "M"]
                flags = Counter(r["qc"][i] for r in pending)
                stats["recovery"].append(dict(day=d, missing=len(pending), baseline=bool(audit_date),
                     traded=flags["R"]+flags["O"], zero=flags["N"]+flags["Z"]+flags["V"],
                     basis=flags["B"], unresolved=flags["M"]+flags["U"], haltSeen=sum(
                         bool(r.get("haltSeen")) and r["qc"][i] in "MU" for r in pending)))
    return dict(schema=1, market=mk, built=t.now, localDate=t.today.isoformat(), stats=stats,
                asof=day(table.get("asof")), stocks=stocks,
                ranked=sum(number(r.get("rank")) for r in stocks.values()), dates=dates, health=health,
                events=events, context=context(feed, mk, now))


def local_journal(data, previous):
    """Audit candidates in the build cache only. No recipients or notification calls."""
    # Persist evidence only. Recompute all links, prices and classifications on each build.
    fields = ("id", "s", "date", "at", "kind", "title", "first", "changed", "correction",
              "sources", "versions", "reports", "facts", "changes")
    history = [{k: x[k] for k in fields if k in x} for x in data["events"] if x["kind"] not in ("行情", "預定")]
    days = data["dates"]
    if not days:
        return {"events": history, "review": {}}
    review = {k: v for k, v in (previous.get("review") or {}).items()
              if isinstance(v, dict) and day(v.get("date")) >= days[0] and v.get("s") in data["stocks"]}
    for x in data["events"]:
        if x["date"] < days[-1] or x["kind"] == "預定":
            continue
        if x["kind"] not in ("行情", "公告", "申報", "庫藏股") and not x["correction"]:
            continue
        item = {k: x[k] for k in ("s", "date", "title", "kind", "correction")}
        if x.get("facts"):
            item["facts"] = x["facts"]
        old = review.get(x["id"], {})
        if x.get("changes"):
            item["changes"] = x["changes"]
        if (item["title"] != old.get("title") or item["correction"] != old.get("correction")
                or item.get("facts") != old.get("facts") or item.get("changes") != old.get("changes")):
            item.update(first=old.get("first", data["built"]), changed=data["built"])
            review[x["id"]] = item
    result = {"events": history, "review": review}
    if data.get("market") == "hk":
        result["pending"] = [s for s, r in data["stocks"].items() if r["qc"][-1] in "MZVN" and r.get("haltSeen", "") < days[-1]]
    return result


def publish(out, scores, news, *, cache=None, feed=None, now=None, prices=None):
    from wsb.data.fullmarket import load_prices
    dates = read_obj(out / "kronos" / "stocks" / "sessions.json")
    now = now or datetime.now(timezone.utc)
    dest = out / "intel"
    dest.mkdir(parents=True, exist_ok=True)
    for filename in ("index.html", "hub.mjs", "hub.css", "asia.mjs", "events.mjs"):
        shutil.copyfile(STATIC / filename, dest / filename)
    status = {}
    for mk in MARKETS:
        old = cache / f"fullmarket_intel_{mk}.json" if cache else None
        try:
            previous = read_obj(old) if old else {}
            data = build_market(out, feed or ROOT / "research_feed", mk, now, dates,
                                (prices or load_prices)(mk), (scores or {}).get("markets", {}).get(mk) or {},
                                news or {}, previous, asia_update.read(cache, mk) if mk in ("hk", "jp") else None)
            if not data:
                status[mk] = None
                continue
            packed = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            (dest / (mk+".json")).write_text(packed, "utf8")
            status[mk] = dict(asof=data["asof"], count=len(data["stocks"]), events=len(data["events"]),
                              dates=data["dates"], health=data["health"], study=data["stats"]["study"],
                              partial=data["stats"].get("partial", False))
            if old:
                tmp = old.with_suffix(".tmp")
                tmp.write_text(json.dumps(local_journal(data, previous),
                                          ensure_ascii=False, separators=(",", ":")), "utf8")
                tmp.replace(old)
        except Exception:
            logger.exception("Company intelligence unavailable for %s", mk)
            status.setdefault(mk, None)
    (dest / "index.json").write_text(json.dumps(status, ensure_ascii=False), "utf8")
