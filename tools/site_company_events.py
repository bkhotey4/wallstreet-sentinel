"""Merge public disclosures, scheduled events and stock news. Keep provenance and revisions."""
import hashlib
import json
import logging
import re
import unicodedata
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from wsb.data.stock_id import resolve
from tools.company_study import DOCUMENTS, buyback_plan, changes, fact_list, tw_changes, tw_facts, title_key

log = logging.getLogger(__name__)
HKEX = "https://www.hkex.com.hk/Mutual-Market/Stock-Connect/Statistics/Historical-Daily?sc_lang=zh-HK"
MOPS = "https://mops.twse.com.tw/mops/#/web/t05st01"
JPX = "https://www.jpx.co.jp/english/markets/statistics-equities/investor-type/index.html"
ZONES = {"tw": "Asia/Taipei", "us": "America/New_York", "hk": "Asia/Hong_Kong", "jp": "Asia/Tokyo"}


def read_obj(p):
    try:
        if p.is_file():
            data = json.loads(p.read_text("utf-8-sig"))
            if isinstance(data, dict):
                return data
    except (ValueError, OSError) as e:
        log.warning("Skipped %s (%s)", p.name, type(e).__name__)
    return {}


def day(value):
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return ""


def clean(value, limit=180):
    return " ".join(str(value or "").split())[:limit]


def link(value):
    try:
        parts = urlsplit(str(value or ""))
        if parts.scheme != "https" or not parts.hostname or parts.username or "\\" in parts.netloc:
            return ""
        if any(c in str(value) for c in "\r\n\t<>") or len(str(value)) > 1700:
            return ""
        return urlunsplit(parts)
    except ValueError:
        return ""


def digest(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()[:24]


def identity(url, title):
    # Documents within one EDGAR accession refer to the same filing.
    m = re.search(r"/edgar/data/\d+/(\d{18})/", url, re.I)
    if m:
        return "edgar/" + m[1]
    if url and "news.google." not in url:
        p = urlsplit(url)
        args = "&".join(x for x in p.query.split("&") if not x.lower().startswith(("utm_", "fbclid=", "gclid=")))
        if p.path not in ("", "/"):
            return urlunsplit((p.scheme, p.netloc, p.path, args, ""))
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", title).casefold())


class Timeline:
    def __init__(self, stocks, market, now, previous):
        self.stocks, self.mk = stocks, market
        self.now = now.isoformat(timespec="seconds")
        self.today = now.astimezone(ZoneInfo(ZONES[market])).date()
        self.start = (self.today - timedelta(days=120)).isoformat()
        self.entries = {}
        self.seen = set()
        self.links = {}
        self.headlines = {}
        self.submissions = 0
        self.merged = 0
        for item in previous.get("events", []):
            if not isinstance(item, dict) or item.get("s") not in stocks or day(item.get("date")) < self.start:
                continue
            if item.get("kind") in ("預定", "行情"):
                continue
            try:
                entry = {k: item[k] for k in ("id", "s", "date", "at", "kind", "title", "first", "changed", "correction")}
                entry["sources"] = [{"source": clean(x["source"], 50), "url": link(x["url"])}
                                    for x in item["sources"]]
                if entry["kind"] == "申報":
                    entry["title"] = entry["title"].replace("從儲架實際增資（424B5）", "儲架發行補充說明書（424B5）")
                    entry["title"] = entry["title"].replace("私募發行新股（稀釋）", "未登記發行申報")
                entry["versions"] = []
                for version in item["versions"]:
                    v = {k: version[k] for k in ("date", "at", "title", "changed")}
                    if version.get("changes"):
                        v["changes"] = changes(version["changes"])
                    if version.get("facts"):
                        v["facts"] = fact_list(version["facts"])
                    entry["versions"].append(v)
                if item.get("facts"):
                    entry["facts"] = fact_list(item["facts"])
                if item.get("changes"):
                    entry["changes"] = changes(item["changes"])
                if item.get("reports"):
                    entry["reports"] = [self.report(x["title"], x["source"], x["url"], x["first"])
                                        for x in item["reports"]]
            except (KeyError, TypeError):
                continue
            self.entries[entry["id"]] = entry
            self.index(entry)

    def index(self, entry):
        prefix = (entry["s"], entry["date"])
        for source in entry["sources"]:
            url = source["url"]
            if url and not url.startswith((MOPS, HKEX)) and "news.google." not in url:
                if doc := identity(url, ""):
                    self.links[(*prefix, doc)] = entry["id"]
        if entry["kind"] in ("新聞", "公告", "申報"):
            headline = " ".join(unicodedata.normalize("NFKC", entry["title"]).casefold().split())
            if len(headline) >= 10:
                key = (*prefix, headline)
                other = self.entries.get(self.headlines.get(key))
                if key not in self.headlines or other and other["kind"] == "新聞":
                    self.headlines[key] = entry["id"]
                elif other and other["id"] != entry["id"] and entry["kind"] != "新聞":
                    self.headlines[key] = None

    @staticmethod
    def report(title, source, url, first):
        return dict(title=clean(title, 230), source=clean(source, 50), url=link(url), first=clean(first, 35))

    def add_report(self, doc, title, evidence, first):
        item = self.report(title, evidence["source"], evidence["url"], first)
        items = doc.setdefault("reports", [])
        if not any(x["source"] == item["source"] and x["title"] == item["title"]
                   and x["url"] == item["url"] for x in items):
            items.append(item)

    def symbol(self, raw):
        try:
            s, _ = resolve(raw, self.stocks, self.mk)
            return s if s in self.stocks else None
        except ValueError:
            return None

    def add(self, ticker, when, kind, title, source, url="", key="", at="", correction=False, facts=None, comparisons=None):
        s, d, title, url = self.symbol(ticker), day(when), clean(title, 230), link(url)
        if not s or not title or not d or d < self.start or d > (self.today + timedelta(days=120)).isoformat():
            return
        if kind != "預定" and d > self.today.isoformat():
            return
        if kind == "預定" and d < self.today.isoformat():
            return
        stamp = at if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(at or "")) else ""
        ident = digest(s, key or (kind, d, identity(url, title)))
        if kind != "行情":
            self.submissions += 1
        if kind == "新聞" and not key:
            # Require the same security and local day plus a document or exact long headline.
            headline = " ".join(unicodedata.normalize("NFKC", title).casefold().split())
            ident = self.links.get((s, d, identity(url, title)), self.headlines.get((s, d, headline)) or ident)
        evidence = {"source": clean(source, 50), "url": url}
        old = self.entries.get(ident)
        if old:
            if evidence not in old["sources"]:
                old["sources"].append(evidence)
                self.index(old)
            if kind != "行情" and ident in self.seen:
                self.merged += 1
            if kind == "新聞" and old["kind"] != "新聞":
                self.add_report(old, title, evidence, self.now)
                return  # A retelling never replaces an issuer's record.
            unchanged = (old["title"] == title and old["date"] == d and (old["at"] == stamp or kind == "新聞"))
            if unchanged and comparisons and not old.get("changes"):
                old["changes"] = comparisons
            if unchanged and facts and not old.get("facts"):
                old["facts"] = facts
            if ident in self.seen or (unchanged and (not facts or old.get("facts") == facts)
                                      and (not comparisons or old.get("changes") == comparisons)):
                old["correction"] |= bool(correction)
                self.seen.add(ident)
                return
            old["versions"].append({k: old[k] for k in ("date", "at", "title", "changed", "facts", "changes") if k in old})
            if old["title"] != title and not comparisons:
                old.pop("changes", None)
            if old["title"] != title:
                old.pop("facts", None)
            old.update(title=title, date=d, at=stamp, changed=self.now, correction=True)
        else:
            self.entries[ident] = dict(id=ident, s=s, date=d, at=stamp, kind=kind, title=title,
                                       first=self.now, changed=self.now, correction=bool(correction),
                                       sources=[evidence], versions=[])
        if comparisons:
            self.entries[ident]["changes"] = comparisons
        if facts:
            self.entries[ident]["facts"] = facts
        self.seen.add(ident)
        if kind != "行情":
            self.index(self.entries[ident])

    def collect(self, out, feed, news):
        if self.mk == "tw":
            for x in read_obj(feed / "tw_filings_seed.json").get("events", []):
                title = x.get("subject") or ""
                self.add(x.get("code"), x.get("date"), "公告", title, "公開資訊觀測站查詢", MOPS,
                         key=("mops", x.get("key") or (x.get("date"), title)), at=x.get("time"),
                         correction=bool(re.search("更正|修正|重編|撤回", title)), facts=tw_facts(x), comparisons=tw_changes(x))
            for x in read_obj(out / "tw_corp.json").get("buybacks", []):
                self.add(x.get("code"), x.get("date"), "庫藏股",
                         f"買回計畫 · {x.get('purpose') or '用途待查'} · {x.get('start')} 至 {x.get('end')}",
                         "公開資訊觀測站", "https://mops.twse.com.tw/mops/#/web/t35sc09",
                         key=("buyback", x.get("date"), x.get("purpose_id")), facts=buyback_plan(x))
        if self.mk == "us":
            filings = read_obj(out / "filings_radar.json")
            for name in ("events", "proxies", "late", "offerings", "foreign", "activists", "holder_updates", "insiders"):
                for x in filings.get(name, []):
                    form = x.get("form") or "Form 4"
                    desc = x.get("what") or x.get("why") or x.get("filer") or "公司申報"
                    if isinstance(desc, list):
                        desc = "、".join(map(str, desc))
                    # A prospectus does not prove how many shares were issued.
                    desc = desc.replace("從儲架實際增資（424B5）", "儲架發行補充說明書（424B5）")
                    desc = desc.replace("私募發行新股（稀釋）", "未登記發行申報")
                    facts = fact_list([["申報持股比例", x.get("pct"), "%"]]) if name == "holder_updates" else []
                    self.add(x.get("sym"), x.get("date") or x.get("last"), "申報", form+" · "+desc,
                             "SEC", x.get("url"), correction=form.endswith("/A"), facts=facts)
            for x in read_obj(out / "earn_releases.json").get("items", []):
                self.add(x.get("sym"), x.get("date"), "申報", "公司財報新聞稿", "SEC 財報附件", x.get("url"))
            for d, rows in read_obj(out / "earn_cal.json").get("days", {}).items():
                for x in rows:
                    self.add(x.get("sym"), d, "預定", "預計公布財報 · "+(x.get("time") or "時段待確認"),
                             "本站財報日曆", key=("earnings", d))
        if self.mk == "hk":
            for d, row in read_obj(feed / "hkjp_seed.json").get("hk", {}).items():
                for code, _, buy, sell in row.get("top", []):
                    self.add(code, d, "資金", f"南向活躍股 · 淨買入 {(buy-sell)/1e6:+,.1f} 百萬港元",
                             "港交所", HKEX, key=("southbound", d))
        for name in ("earn_after", "earn_after_more", "earn_after_asia", "earn_after_rest"):
            for x in read_obj(feed / (name+".json")).get("items", []):
                if x.get("mk") == self.mk:
                    self.add(x.get("sym"), x.get("date"), "財報解讀", x.get("one"), "本站研究",
                             key=("results", x.get("date")))
        for s, stories in (news.items() if isinstance(news, dict) else ()):
            if s not in self.stocks:
                continue
            for story in stories:
                try:
                    t = datetime.fromtimestamp(story["ts"], ZoneInfo(ZONES[self.mk]))
                except (KeyError, TypeError, ValueError, OverflowError, OSError):
                    continue
                self.add(s, t.date(), "新聞", story.get("t"), story.get("src") or "公開新聞",
                         story.get("l"), at=t.strftime("%H:%M"))
        for s, r in self.stocks.items():
            pct = r.get("r1d")
            if pct is not None and abs(pct) >= 3:
                self.add(s, r["date"], "行情", f"單日變動 {pct:+.2f}% · 原因待查", "全市場掃描",
                         key=("price", r["date"]))

    def finish(self):
        # Catch a filing that arrived after its retellings. Only one unambiguous
        # issuer document on the same local date may absorb a news item.
        candidates = {}
        def keys(e):
            title = title_key(e["title"])
            if len(title) >= 12:
                yield e["s"], e["date"], "headline", title
            for src in e["sources"]:
                url = src["url"]
                if url and not url.startswith((MOPS, HKEX)) and "news.google." not in url:
                    if doc := identity(url, ""):
                        yield e["s"], e["date"], "link", doc
        for e in self.entries.values():
            if e["kind"] in DOCUMENTS:
                for k in keys(e):
                    candidates.setdefault(k, set()).add(e["id"])
        for ident, story in list(self.entries.items()):
            if story["kind"] != "新聞" or story["versions"]:
                continue
            hits = set().union(*(candidates.get(k, set()) for k in keys(story)))
            if len(hits) == 1:
                doc = self.entries[hits.pop()]
                for evidence in story["sources"]:
                    self.add_report(doc, story["title"], evidence, story["first"])
                    if evidence not in doc["sources"]:
                        doc["sources"].append(evidence)
                self.index(doc)
                self.entries.pop(ident)
                if ident in self.seen:
                    self.merged += 1
        return sorted(self.entries.values(), key=lambda e: (e["date"], e["at"], e["id"]), reverse=True)


def context(feed, mk, now):
    if mk not in ("hk", "jp"):
        return []
    src = read_obj(feed / "hkjp_seed.json")
    out = []
    if mk == "jp":
        rows = src.get("jp") or {}
        for start in sorted(rows, reverse=True)[:5]:
            r = rows[start]
            m = r.get("markets", {}).get("All", {})
            if m.get("for_inst") and m.get("for_ind"):
                v = (m["for_inst"][2]+m["for_ind"][2])/1e5
                out.append({"date": day(r["end"]), "title": f"全市場海外投資人週淨買入 {v:+,.1f} 億日圓",
                            "url": link(r.get("url")) or JPX})
        today = now.astimezone(ZoneInfo(ZONES[mk])).date().isoformat()
        for x in src.get("boj", []):
            if day(x.get("start")) >= today:
                out.append({"date": x["start"], "title": "日銀會議預定開始", "url": "https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm"})
                break
    else:
        rows = src.get("hk") or {}
        for d in sorted(rows, reverse=True)[:5]:
            if all(rows[d].get(k) for k in ("sse", "szse")):
                net = sum(rows[d][k][0]-rows[d][k][1] for k in ("sse", "szse"))
                out.append({"date": day(d), "title": f"全市場南向淨買入 {net:+,.1f} 百萬港元", "url": HKEX})
    return out
