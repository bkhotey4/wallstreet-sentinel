"""SEC EDGAR watcher for portfolio holdings: 8-K material events,
Form 4 insider trades, 13D/G activist stakes, S-1/424B dilution."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

from ..config import SEC_USER_AGENT, SETTINGS
from ..health import HEALTH
from .. import store
from . import http

log = logging.getLogger(__name__)
WATCH_FORMS = {"8-K": "重大事件", "4": "內部人交易", "SC 13D": "主動投資人持股", "SC 13G": "大股東持股", "SCHEDULE 13D": "主動投資人持股", "SCHEDULE 13G": "大股東持股",
               "S-1": "增資/上市", "S-3": "儲架增資", "424B5": "增資發行", "10-Q": "季報", "10-K": "年報",
               "6-K": "外國發行人公告", "NT 10-Q": "延遲申報(警訊)", "NT 10-K": "延遲申報(警訊)"}

# 8-K 項目編號 → 白話（只給標題用；「重大事件」本身什麼都沒說）
ITEM_ZH = {"1.01": "簽訂重大合約", "1.02": "終止重大合約", "1.03": "破產或接管", "1.05": "重大資安事件",
           "2.01": "完成收購或出售資產", "2.02": "財報", "2.03": "新增重大債務", "2.04": "債務被要求提前清償",
           "2.05": "裁員或重整", "2.06": "資產減損", "3.01": "下市或不符上市規定通知", "3.02": "未登記發行股票",
           "3.03": "股東權利變更", "4.01": "更換會計師", "4.02": "過去財報不可再信賴", "5.01": "控制權變動",
           "5.02": "董事或高層異動", "5.03": "修改公司章程", "5.07": "股東會投票結果", "7.01": "公平揭露資訊",
           "8.01": "其他事件"}
ET = ZoneInfo("America/New_York")
SEC16 = {"3", "4", "5", "3/A", "4/A", "5/A"}


def items_zh(items: str) -> str:
    """"7.01,9.01" → "公平揭露資訊、其他事件"… (9.01 exhibits and unknown items are left out)."""
    out = [ITEM_ZH[i.strip()] for i in (items or "").split(",") if i.strip() in ITEM_ZH]
    return "、".join(dict.fromkeys(out))


def public_ts(accepted: float, form: str = "") -> float:
    """When EDGAR let the public see a filing.  12-09: a NU 6-K accepted 20:15 ET first showed up at 06:05 ET the next morning
    (EDGAR holds filings accepted after 17:30 ET — Section 16 forms 3/4/5 excepted — and on weekends until the next business
    day's 06:00 ET), and the health check counted those 10 hours as our delay.  Holidays are not modelled."""
    et = datetime.fromtimestamp(accepted, ET)
    if form not in SEC16 and et.weekday() < 5 and (et.hour, et.minute) < (17, 30) and et.hour >= 6:
        return accepted
    if form in SEC16 and et.weekday() < 5 and 6 <= et.hour < 22:
        return accepted
    d = et.date() if et.hour < 6 else et.date() + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return max(accepted, datetime(d.year, d.month, d.day, 6, 0, tzinfo=ET).timestamp())


def event_ts(f: dict) -> Optional[float]:
    """EDGAR acceptance time ("2026-10-27 16:05:12 UTC") → when it became public (Unix time)."""
    try:
        acc = datetime.strptime((f.get("accepted") or "")[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    return public_ts(acc, f.get("form", ""))


class SecWatcher:
    def __init__(self) -> None:
        self.cik: Dict[str, str] = {}
        self.recent: List[dict] = []
        self.last_fresh: List[dict] = []
        self.ts = 0.0

    async def _load_map(self) -> None:
        if self.cik:
            return
        from .edgar_holdings import ticker_map             # one shared, week-cached map with a stale fallback
        self.cik = {t: str(v["cik"]).zfill(10) for t, v in (await ticker_map()).items()}

    async def fetch(self, ticker: str) -> List[dict]:
        """Read-only: a ticker's recent watched filings (does not mark them seen or touch self.recent)."""
        await self._load_map()
        cik = self.cik.get(ticker.upper().replace(".", "-"))
        if not cik:
            return []
        js = await http.get(f"https://data.sec.gov/submissions/CIK{cik}.json", headers={"User-Agent": SEC_USER_AGENT})
        return self._parse(ticker, cik, js)

    def _parse(self, t: str, cik: str, js: dict) -> List[dict]:
        r = js.get("filings", {}).get("recent", {})
        n = len(r.get("form", []))
        col = lambda k: (r.get(k) or [""] * n)  # noqa: E731
        out = []
        for form, dt, acc, desc, items, doc, acpt in list(zip(
                col("form"), col("filingDate"), col("accessionNumber"),
                col("primaryDocDescription"), col("items"), col("primaryDocument"), col("acceptanceDateTime")))[:25]:
            if form not in WATCH_FORMS:
                continue
            earnings = (form == "8-K" and "2.02" in (items or "")) or \
                       (form == "6-K" and any(k in (desc or "").lower() for k in ("result", "earning", "quarter")))
            out.append({"ticker": t, "form": form, "label": "財報公布" if earnings else WATCH_FORMS[form],
                        "date": dt, "desc": desc, "items": items, "earnings": earnings,
                        "cik": int(cik), "acc": acc, "doc": doc,
                        # when EDGAR accepted it (UTC): the event time, so the delay to our alert can be measured
                        "accepted": (acpt or "")[:19].replace("T", " ") + (" UTC" if acpt else ""),
                        "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/"})
        return out

    async def refresh(self, tickers: List[str]) -> List[dict]:
        """Returns newly-seen filings."""
        every = SETTINGS["refresh"]["sec"]
        fresh: List[dict] = []
        try:
            await self._load_map()
            recent = []
            ok = 0
            failed: List[str] = []
            for t in tickers:
                cik = self.cik.get(t.upper().replace(".", "-"))
                if not cik:
                    continue
                try:                     # one ticker's error must not abort the whole round
                    js = await http.get(f"https://data.sec.gov/submissions/CIK{cik}.json",
                                        headers={"User-Agent": SEC_USER_AGENT})
                    items = self._parse(t, cik, js)
                    ok += 1
                except Exception as e:  # noqa: BLE001
                    failed.append(t)
                    log.info("SEC %s failed: %s", t, e)
                    recent.extend(x for x in self.recent if x.get("ticker") == t)     # keep its last known filings
                    await asyncio.sleep(0.12)
                    continue
                for item in items:
                    recent.append(item)
                    if store.seen_check_and_mark(f"sec:{item['acc']}"):
                        fresh.append(item)
                await asyncio.sleep(0.12)  # SEC fair-access: <10 req/s
            recent.sort(key=lambda x: x["date"], reverse=True)
            self.recent = recent[:300]           # holdings + watchlist: a 60 cap let megacap Form 4s push holdings out
            self.last_fresh = fresh
            if failed:
                log.warning("SEC: %d ticker(s) failed this round: %s", len(failed), ", ".join(failed[:10]))
            if failed and not ok:
                raise RuntimeError(f"all {len(failed)} SEC lookups failed")
            self.ts = time.time()
            HEALTH.ok("sec_edgar", len(recent), every=every)
        except Exception as e:  # noqa: BLE001
            log.warning("SEC failed: %s", e)
            HEALTH.fail("sec_edgar", e, every=every)
        return fresh


def _html_to_text(html: str) -> str:
    try:
        from bs4 import BeautifulSoup
        txt = BeautifulSoup(html, "html.parser").get_text(" ")
    except Exception:  # noqa: BLE001
        txt = re.sub(r"<[^>]+>", " ", html)
    txt = re.sub(r"&nbsp;|&#160;", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


async def fetch_press_release(item: dict, max_chars: int = 18000) -> str:
    """Earnings press release text: prefer Exhibit 99.x, else the primary document."""
    base = item["url"]
    hdr = {"User-Agent": SEC_USER_AGENT}
    idx = await http.get(base + "index.json", headers=hdr)
    names = [f["name"] for f in idx.get("directory", {}).get("item", [])]
    ex = [n for n in names if re.search(r"ex-?99|exhibit99|ex99", n, re.I) and n.lower().endswith((".htm", ".html", ".txt"))]
    target = sorted(ex)[0] if ex else item.get("doc")
    if not target:
        return ""
    html = await http.get(base + target, headers=hdr, kind="text")
    return _html_to_text(html)[:max_chars]
