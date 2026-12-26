"""會到期的政策與許可（2026-12-26）：沒有官方行事曆可抓、但報導寫明日期的期限，例如美國給三星、SK 海力士中國廠的一年期設備許可
（12/31 到期）。這一條是 Gemini 回答「法案排除外國工廠夠不夠」時才帶出來的，倒數與口播都沒有。

資料在 research_feed/policy_dates.json，每日排程讀過原文才寫：date（到期日）、zh、why、src、url、checked（上次核對日）。
有結果時填 done（日期）與 result，倒數就不再列；過了到期日自動消失。日期來自報導，不是官方文件時 official=false，卡片會寫「報導」。
每日稽核（tools/daily_audit.stale_policy_dates）在到期前 7 天內、超過 2 天沒核對時提醒重查。"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

NAME = "policy_dates.json"
ROOT = Path(__file__).resolve().parents[2]
FEEDS = (ROOT / "research_feed", ROOT.parent / "wallstreet-sentinel" / "research_feed")
NEED = ("key", "date", "zh", "why", "src", "url", "checked")


def load() -> List[Dict]:
    """Rows that carry every field and a real date; anything else is left out instead of guessed."""
    for f in FEEDS:
        try:
            rows = json.loads((f / NAME).read_text(encoding="utf-8")).get("items") or []
        except (OSError, ValueError, AttributeError):
            continue
        out = []
        for r in rows:
            try:
                date.fromisoformat(r["date"]), date.fromisoformat(r["checked"])
            except (KeyError, TypeError, ValueError):
                continue
            if all(r.get(k) for k in NEED):
                out.append(r)
        return out
    return []


def items(now: datetime, days: int, rows: Optional[List[Dict]] = None) -> List[Dict]:
    """upcoming.json rows for open deadlines in the next `days` days (date only: reports give a day, not an hour)."""
    today = now.date()
    out = []
    for r in load() if rows is None else rows:
        d = date.fromisoformat(r["date"])
        if r.get("done") or not today <= d <= today + timedelta(days=days):
            continue
        out.append({"kind": "policy", "key": "date:" + r["key"], "zh": r["zh"], "et": "", "tpe": r["date"] + " 23:58", "date_only": True,
                    "why": r["why"], "src": r["url"], "src_zh": r["src"], "checked": r["checked"], "official": bool(r.get("official"))})
    return out


def stale(today: date, rows: Optional[List[Dict]] = None, within: int = 7, max_age: int = 2) -> List[str]:
    """Open deadlines close enough to matter that nobody re-checked for more than `max_age` days."""
    out = []
    for r in load() if rows is None else rows:
        d, c = date.fromisoformat(r["date"]), date.fromisoformat(r["checked"])
        if not r.get("done") and 0 <= (d - today).days <= within and (today - c).days > max_age:
            out.append(f"{r['zh']}（{r['date']} 到期，上次核對 {r['checked']}）")
    return out
