"""總經口播每 3 小時掃一輪（2026-11-29，使用者：「每日總經不分平日跟假日，每3小時掃一輪，如果沒有變動，網頁內容不用動，如果有就更新」）。

The 掃描班 routine runs this first, every 3 hours, every day.  It compares *now* with the moment of the last edition
(research_feed/macro_voice.json `updated`), using only the site's own public endpoints, and prints one JSON line:
  {"changed": true/false, "since": "...", "hours": h, "reasons": [...]}
`changed` false → the routine stops without writing or committing (the page stays as it is).  Fixed rules:
  1 行情：since the last edition, any key market moved at least its threshold (about one normal day's move for that market;
    a 3-hour window rarely gets there without news).  Weekends: crypto and the few markets that trade still count.
  2 新聞：a story several newsrooms picked up at once (api/news bursts: 3 outlets for a company story, 2 for a market event),
    an event word (公投, 當選, 地震, 軍演 …; EVENT_WORDS) in headlines from 2 outlets, a non-routine central-bank notice (alert), or an
    official release (Fed / ECB / BOJ / 金管會 / House China committee) after the last edition.
  3 SEC 重大申報 (sec_alerts.json) or the breaking rule (breaking.json fire) after the last edition.
  4 排定的總經數據 (upcoming.json, kind macro) whose release time has passed since the last edition.
Within 2.5 hours of the last edition nothing counts (a fixed edition just covered it).  Standard library only — the cloud
routine has no project virtualenv.  Run: python tools/voice_scan.py
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

SITE = "https://wallstreet-sentinel.pages.dev"
TPE = timezone(timedelta(hours=8))
FEED = Path(__file__).resolve().parents[1] / "research_feed"
MIN_GAP_H = 2.5
# symbol: (name, kind, threshold) — kind "pct" = % change, "pt" = absolute change in the quote's own unit
TH = {"ES=F": ("美股期貨（標普 500）", "pct", 1.0), "NQ=F": ("美股期貨（那斯達克 100）", "pct", 1.3),
      "^TWII": ("台股加權", "pct", 1.2), "^N225": ("日經 225", "pct", 1.5), "^KS11": ("韓國綜合", "pct", 1.5),
      "^HSI": ("恒生指數", "pct", 1.5), "^TNX": ("美債 10 年殖利率", "pt", 0.08), "DX-Y.NYB": ("美元指數", "pct", 0.5),
      "TWD=X": ("美元兌新台幣", "pct", 0.4), "JPY=X": ("美元兌日圓", "pct", 0.8), "BZ=F": ("布蘭特原油", "pct", 2.5),
      "GC=F": ("黃金", "pct", 1.5), "^VIX": ("VIX 恐慌指數", "pt", 2.5), "BTC-USD": ("比特幣", "pct", 4.0)}


def _get(path: str, timeout: int = 30):
    req = urllib.request.Request(SITE + path, headers={"User-Agent": "Mozilla/5.0 (WallStreet Sentinel voice scan)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def since_ts(voice: Dict) -> Optional[float]:
    s = str(voice.get("updated") or "").replace("T", " ")[:16]
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=TPE).timestamp()
    except ValueError:
        return None


def market_reasons(q: Dict) -> List[str]:
    """Pure: {sym: {now, then}} → one line per market past its threshold."""
    out = []
    for sym, (zh, kind, th) in TH.items():
        v = q.get(sym) or {}
        now, then = v.get("now"), v.get("then")
        if not isinstance(now, (int, float)) or not isinstance(then, (int, float)) or then == 0:
            continue
        d = (now / then - 1) * 100 if kind == "pct" else now - then
        if abs(d) >= th:
            out.append(f"{zh} {d:+.2f}{'%' if kind == 'pct' else ''}（門檻 ±{th}{'%' if kind == 'pct' else ''}）")
    return out


# 重大事件詞（2026-11-29）：11/28 晚上核電公投通過（同意 61.99%），自由、中央社、BBC 三家都報了，但標題用字不同，
# 沒有被歸成同一個「多家媒體同時報導」，10:35 的掃描判成沒有變動。下面這些詞代表會直接改變規則、政策或實體世界的事件，
# 上一班之後只要有 2 家不同媒體的標題出現同一個詞，就算變動。
EVENT_WORDS = ("公投", "勝選", "敗選", "罷免", "戒嚴", "政變", "強震", "海嘯", "颱風假", "停班停課", "大停電",
               "軍演", "封鎖", "斷交", "referendum", "election result", "martial law", "coup", "blockade")


def event_reasons(news: Dict, t0: float, min_src: int = 2, covered: str = "") -> List[str]:
    """Pure: an event word in headlines from at least `min_src` different outlets after t0.  A word the last edition
    already covered (its one-liner or script) is skipped: follow-up stories on the same referendum would otherwise
    write an edition every 3 hours; a real next step (an official plan) comes in through the official-release rule."""
    out = []
    for w in EVENT_WORDS:
        if w.lower() in (covered or "").lower():
            continue
        hit = [x for x in news.get("items") or [] if float(x.get("ts") or 0) > t0 and w.lower() in str(x.get("t") or "").lower()]
        src = {x.get("s") for x in hit}
        if len(src) >= min_src:
            out.append(f"重大事件（{w}）：{len(src)} 家媒體報導，例如「{str(hit[0].get('t'))[:40]}」")
    return out


def news_reasons(news: Dict, t0: float) -> List[str]:
    """Pure: bursts that started after t0, central-bank alerts and official releases after t0."""
    out = []
    for b in news.get("bursts") or []:
        # 11-29: a 2-outlet company story (a Musk quote about SpaceX) is not worth an edition; companies need 3 outlets, the same
        # bar as the Discord push (sec_push.BURST_MIN); a market-wide event still counts from 2
        need = 3 if b.get("kind") == "co" else 2
        if float(b.get("first") or 0) > t0 and int(b.get("n") or 0) >= need:
            out.append(f"多家媒體同時報導：{b.get('label')}（{b.get('n')} 家）")
    for x in news.get("items") or []:
        if float(x.get("ts") or 0) <= t0:
            continue
        if x.get("alert"):
            out.append(f"央行非例行公告：{x.get('s')}「{str(x.get('t'))[:40]}」")
        elif x.get("off") and x.get("tags"):           # a market-tagged official release; untagged speeches/interviews don't count
            out.append(f"官方發布：{x.get('s')}「{str(x.get('t'))[:40]}」")
    return out


def other_reasons(sec: Dict, brk: Dict, up: Dict, t0: float, now: float) -> List[str]:
    """Pure: SEC alerts and the breaking rule after t0; scheduled macro releases between t0 and now."""
    out = []
    for x in sec.get("items") or []:                  # same severity bar as the 加班 rule (breaking.events, 11-14)
        if float(x.get("ts") or 0) > t0 and float(x.get("sev") or 0) >= 3:
            out.append(f"SEC 重大申報：{x.get('sym') or ''}「{str(x.get('t') or '')[:40]}」")
    if brk.get("fire") and float(brk.get("ts") or 0) > t0:
        out.append("發車訊號（行情大動或族群急跌）：" + "、".join(str(r) for r in (brk.get("reasons") or [])[:3]))
    for x in up.get("items") or []:
        if x.get("kind") != "macro":
            continue
        try:
            t = datetime.strptime(str(x.get("tpe"))[:16], "%Y-%m-%d %H:%M").replace(tzinfo=TPE).timestamp()
        except ValueError:
            continue
        if t0 < t <= now:
            out.append(f"數據已公布：{x.get('zh')}（{str(x.get('tpe'))[5:16]}）")
    return out


def decide(t0: Optional[float], now: float, reasons: List[str]) -> Dict:
    if t0 is None:
        return {"changed": True, "hours": None, "reasons": ["找不到上一班的時間"]}
    h = (now - t0) / 3600
    if h < MIN_GAP_H:
        return {"changed": False, "hours": round(h, 1), "reasons": [], "note": f"上一班 {h:.1f} 小時前才發，不重複"}
    return {"changed": bool(reasons), "hours": round(h, 1), "reasons": reasons}


def main() -> int:
    now = time.time()
    try:
        voice = json.loads((FEED / "macro_voice.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        voice = {}
    t0 = since_ts(voice)
    reasons: List[str] = []
    errs: List[str] = []
    if t0 is not None and (now - t0) / 3600 >= MIN_GAP_H:
        try:
            q = (_get(f"/api/quote?s={','.join(TH)}&at={int(t0)}").get("q")) or {}
            if not any(isinstance((v or {}).get("then"), (int, float)) for v in q.values()):
                raise ValueError("沒有上一班那一刻的價格")      # a blind check must not read as "nothing moved"
            reasons += market_reasons(q)
        except Exception as e:  # noqa: BLE001
            errs.append(f"行情：{e}")
        covered = f"{voice.get('one') or ''} {voice.get('script') or ''}"
        for path, fn in (("/api/news", lambda d: news_reasons(d, t0) + event_reasons(d, t0, covered=covered)),):
            try:
                reasons += fn(_get(path))
            except Exception as e:  # noqa: BLE001
                errs.append(f"新聞：{e}")
        try:
            reasons += other_reasons(_get("/sec_alerts.json"), _get("/breaking.json"), _get("/upcoming.json"), t0, now)
        except Exception as e:  # noqa: BLE001
            errs.append(f"其他：{e}")
    out = decide(t0, now, reasons)
    out["since"] = voice.get("updated")
    if errs:
        out["errors"] = errs
        if not reasons and len(errs) >= 2:            # could not look: write an edition rather than stay silent on a blind check
            out["changed"], out["reasons"] = True, ["掃描讀不到資料，保守起見照常發一班"]
    try:
        sys.stdout.reconfigure(encoding="utf-8")       # Windows consoles default to cp950 (a headline with "č" crashed it)
    except Exception:  # noqa: BLE001
        pass
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
