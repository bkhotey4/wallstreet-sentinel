"""Discord 警報分級＋整點摘要（2026-12-08，使用者選的第 2 項）。

起因：一輪重大訊息可以有同一家公司 6 則（11-12 緯創 ×6、廣達 ×5），一則嵌入最多 10 個欄位，真正緊急的被擠到下一輪。
  1. 同一輪、同一家公司、同一類 → 合併成一則（標「N 則」），所有原始 key 都在送達後才標記。
  2. 🚨 立即送；⚠️／ℹ️ 先放進摘要盒，最舊一則放滿 digest_minutes（預設 60 分）就合成一則「過去一小時」送出。
     停牌、Fed 公告、SEC 申報這類時間敏感的類別（immediate_prefixes）不等摘要。
     （12-09：SEC 申報原本也進摘要，發生到通知的中位數從 3～10 分鐘變成 66 分鐘，系統健康亮紅燈；改回立即送。
      觀察清單一天只有一兩則，同一輪同一家公司照樣合併成一則。）
     （12-20：美股IPO速報 同樣進了摘要，系統健康量到中位數 61 分鐘；IPO 定價、價格區間是幾天內就要用的消息，改成立即送。）
  3. 持股相關（私訊）不分級，照舊立即私訊。
摘要盒存在 store 的 kv（alert_digest）：機器人重啟不會丟；送達才標記，送不出去下一輪再試；超過 24 小時還沒送出就丟掉並寫進日誌。
只負責「怎麼排」，不改任何警報的門檻。"""
from __future__ import annotations

import re
import time
from dataclasses import replace
from typing import Dict, List, Optional, Tuple

DEFAULT_IMMEDIATE = ("halt:", "fed:", "sec:", "ipo:")
SEV_RANK = {"🚨": 3, "⚠": 2, "ℹ": 1}
_SEC_SYM = re.compile(r"^SEC：(\S+)")


def rank(sev: str) -> int:
    for k, v in SEV_RANK.items():
        if (sev or "").startswith(k):
            return v
    return 0


def family(key: str) -> str:
    return key.split(":", 1)[0]


def entity(a) -> str:
    """Who an alert is about: the SEC ticker, else the title (a 台股重大訊息 title is 「台股重大訊息：2330 台積電」)."""
    m = _SEC_SYM.match(a.title or "")
    return m.group(1) if m else (a.title or a.key)


def members(a) -> Tuple:
    return getattr(a, "members", ()) or (a,)


def expand(alerts: List) -> List:
    return [m for a in alerts for m in members(a)]


def group(alerts: List) -> List:
    """Merge alerts of the same family about the same company within one round, keeping order of first appearance."""
    buckets: Dict[Tuple[str, str], List] = {}
    order: List[Tuple[str, str]] = []
    for a in alerts:
        k = (family(a.key), entity(a))
        if k not in buckets:
            order.append(k)
        buckets.setdefault(k, []).append(a)
    out = []
    for k in order:
        xs = buckets[k]
        if len(xs) == 1:
            out.append(xs[0])
            continue
        top = max(xs, key=lambda a: rank(a.severity))
        lines, links = [], []
        for a in xs:
            body = [ln for ln in (a.detail or "").split("\n") if ln.strip()]
            links += [ln for ln in body if ln.startswith("http")]
            txt = " · ".join(ln for ln in body if not ln.startswith("http"))[:180]
            lines.append(f"・{txt or a.title}")
        detail = "\n".join(lines)
        tail = "\n" + "\n".join(dict.fromkeys(links)) if links else ""
        if len(detail) + len(tail) > 1024:
            detail = detail[:1024 - len(tail) - 2] + "…"
        g = replace(top, title=f"{xs[0].title}（{len(xs)} 則）", detail=detail + tail,
                    event_ts=min((a.event_ts for a in xs if a.event_ts), default=None))
        object.__setattr__(g, "members", tuple(xs))
        out.append(g)
    return out


def split(alerts: List, cfg: Optional[Dict] = None) -> Tuple[List, List]:
    """(send now, put in the digest).  🚨 and the immediate families go now; ⚠️／ℹ️ wait for the digest."""
    cfg = cfg or {}
    if not cfg.get("enabled", True):
        return list(alerts), []
    imm = tuple(cfg.get("immediate_prefixes") or DEFAULT_IMMEDIATE)
    now_, later = [], []
    for a in alerts:
        (now_ if rank(a.severity) >= 3 or a.key.startswith(imm) else later).append(a)
    return now_, later


def queue(box: Dict, alerts: List, now: Optional[float] = None) -> Dict:
    """Add to the digest box {key: {s, t, d, e, ts}}; an alert already waiting keeps its first time."""
    now = now or time.time()
    for a in alerts:
        if a.key not in box:
            box[a.key] = {"s": a.severity, "t": a.title, "d": a.detail, "e": a.event_ts, "ts": now}
    return box


def due(box: Dict, now: Optional[float] = None, minutes: float = 60) -> bool:
    now = now or time.time()
    return bool(box) and now - min(float(v["ts"]) for v in box.values()) >= minutes * 60


def prune(box: Dict, sent, now: Optional[float] = None, max_age_s: float = 24 * 3600) -> Tuple[Dict, List[str]]:
    """Drop what was delivered some other way and what waited too long.  → (box, keys dropped as expired)."""
    now = now or time.time()
    expired = [k for k, v in box.items() if not sent(k) and now - float(v["ts"]) > max_age_s]
    return {k: v for k, v in box.items() if not sent(k) and k not in expired}, expired


def digest_fields(box: Dict, make, max_fields: int = 20) -> Tuple[List, str]:
    """Group the waiting alerts (same rules as one round) → (fields as alerts, overflow note).
    make(key, v) builds an Alert from a box entry."""
    alerts = sorted((make(k, v) for k, v in box.items()), key=lambda a: (-rank(a.severity), a.event_ts or 0))
    g = group(alerts)
    note = ""
    if len(g) > max_fields:
        rest = g[max_fields:]
        note = f"另外還有 {len(rest)} 組（{sum(len(members(a)) for a in rest)} 則）沒列出，下一份摘要會接著列。"
        g = g[:max_fields]
    return g, note


EMBED_MAX = 5800          # Discord rejects an embed whose title+description+fields+footer pass 6,000 characters (HTTP 400)


def fit_embed(e, limit: int = EMBED_MAX) -> int:
    """Drop fields from the end until the embed fits Discord's 6,000-character total; → how many fields are left.
    12-08 audit: 10 merged alerts (≤ 1,024 characters each) or a 20-field digest could pass the limit, every send then
    failed, nothing was marked and the same oversize embed was retried until it expired.  The dropped ones stay
    unmarked, so they go out in the next round / the next digest."""
    try:
        while len(e) > limit and len(e.fields) > 1:
            e.remove_field(len(e.fields) - 1)
        return len(e.fields)
    except TypeError:                         # an embed stand-in without a length (tests): keep everything
        return len(getattr(e, "fields", None) or []) or 10**6

