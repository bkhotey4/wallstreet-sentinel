"""Claude 額度預算＋自動降級（2026-12-08，使用者選的第 1 項）。

起因：11/24 12:00Z～11/25 01:00Z 每週額度用完，一次 5 盞紅燈；補寫型排程寫完了還在空跑。
本站看不到帳號的真實用量，所以這裡用「排程本身」估：
  每個雲端排程一週跑幾次（從 cron 算）× 最近一次跑了幾分鐘（list_triggers 的 last_run）＝ 一週大約佔用幾分鐘。
執行時間只是用量的代理指標（讀很多網頁的班次比較貴），所以全部標「估算」。

預算（每週分鐘數）：settings.yaml quota.budget_min_week；沒填就用「11/24 那週」自動校準——
  那週從額度重置（11/18 週三 01:00Z）到用完（11/24 週二 12:00Z）約 6.46 天：當時開著的排程一週的量 × 6.46 / 7 ≈ 一整週額度。
  （互動對話、本機排程也吃同一份額度，所以只當粗估，門檻留 30% 空間。）

燈號與動作（只動 settings 列為可暫停的雲端排程，core 永遠不動，never_touch 名單完全不碰）：
  * 估算 < 70% 預算：正常；之前因額度暫停的排程恢復。
  * 70～90%：省電——暫停「可暫停」層（補寫型、加班車之外的次要班次）。
  * ≥ 90%，或最近 24 小時有 ≥ 2 個排程因額度失敗：緊急——再暫停「一般」層，直到下一次每週重置。
只會恢復「自己暫停的」排程；使用者自己關掉的不會被打開。
估算用的是「想開著的排程」（含被本工具暫停的），所以不會一暫停就馬上恢復、來回跳。

「額度管家」排程這樣用（要用使用者自己的身分執行：雲端排程大多是用 API 建的，雲端對話裡的 agent 只能改自己建的排程，
所以管家是本機 Claude 桌面版的排程任務，用 RemoteTrigger 讀寫）：
  1. 列出全部雲端排程（RemoteTrigger list，翻完所有頁），把 data 存成 triggers.json。
  2. python tools/quota_budget.py triggers.json
     → 寫 data_cache/quota_state.json（電腦端接力 relay_push 帶到網站：research_feed/quota_state_seed.json），印出 actions（[{id, name, enable, why}]）。
  3. 只對 actions 裡的 id 更新 enabled，其他排程一律不碰。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("WSB_DATA_DIR") or ROOT / "data_cache") / "quota_state.json"      # PC (same folder as wsb.config.DATA_DIR); tools/relay_push copies it to the site as research_feed/quota_state_seed.json
DEFAULT = {
    "budget_min_week": None,                      # None → calibrate from the 11/24 week
    "save_pct": 70, "tight_pct": 90, "fail_trip": 2, "default_run_min": 3.0,
    "reset_weekday": 2, "reset_hour_utc": 1,      # 每週額度重置：週三 01:00Z（11/25 週三 01:00Z 恢復）
    "calib": {"start": "2026-11-18T01:00:00Z", "end": "2026-11-24T12:00:00Z"},
    "never_touch": ["WordWar"],                   # 其他專案的排程：只算進用量，絕不暫停
    "core": ["額度管家", "美股時段快報", "每日深度研判", "財報前瞻", "早班", "晚班", "加班車", "台灣總經展望",
             "週六班", "週日班", "數據班", "10-Q", "台股季報", "午班", "債市深度判讀", "獨立 AI 觀察員", "財報後白話解讀", "掃描班"],   # same as settings.yaml
    "pausable": ["補寫", "產業分析筆記", "覆蓋盤點"],
}


# ------------------------------------------------------------------ cron → 一年跑幾次
def _field(spec: str, lo: int, hi: int) -> Set[int]:
    out: Set[int] = set()
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = int(s)
        if part in ("*", ""):
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-", 1))
        else:
            a = b = int(part)
            if step > 1:
                b = hi
        out |= set(range(a, b + 1, step))
    return {x for x in out if lo <= x <= hi}


def fires_per_week(cron: Optional[str]) -> float:
    """Average fires per week of a 5-field cron (CRON_TZ= prefix ignored: the count does not depend on the zone)."""
    if not cron:
        return 0.0
    f = cron.split()
    if f and f[0].startswith("CRON_TZ="):
        f = f[1:]
    if len(f) != 5:
        return 0.0
    mins, hrs = _field(f[0], 0, 59), _field(f[1], 0, 23)
    dom, mon = _field(f[2], 1, 31), _field(f[3], 1, 12)
    dow = {d % 7 for d in _field(f[4].replace("7", "0"), 0, 6)}
    dom_any, dow_any = f[2] == "*", f[4] == "*"
    d0, n = date(2026, 1, 1), 0
    for i in range(365):
        d = d0 + timedelta(days=i)
        if d.month not in mon:
            continue
        cd = (d.weekday() + 1) % 7                 # cron: 0 = Sunday
        ok = (d.day in dom or cd in dow) if not (dom_any or dow_any) else (d.day in dom and cd in dow)
        n += ok
    return n * len(mins) * len(hrs) / (365 / 7)


def _ts(x: Optional[str]) -> Optional[datetime]:
    if not x:
        return None
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None


def run_min(t: Dict, default: float) -> float:
    lr = t.get("last_run") or {}
    a, b = _ts(lr.get("fired_at")), _ts(lr.get("finished_at"))
    if a and b and b > a:
        return max(0.5, (b - a).total_seconds() / 60)
    return default


def _has(name: str, words: Iterable[str]) -> bool:
    return any(w and w in (name or "") for w in words)


def tier(name: str, cfg: Dict) -> str:
    if _has(name, cfg.get("never_touch") or []):
        return "other"
    if _has(name, cfg.get("core") or []):
        return "core"
    if _has(name, cfg.get("pausable") or []):
        return "pausable"
    return "normal"


def rows_of(snap: List[Dict], cfg: Dict, paused: Set[str]) -> List[Dict]:
    out = []
    for t in snap:
        fw = fires_per_week(t.get("cron_expression"))
        if fw <= 0:
            continue                                # one-shot / poke-only
        rm = run_min(t, float(cfg["default_run_min"]))
        want = bool(t.get("enabled")) or t.get("id") in paused
        out.append({"id": t.get("id"), "name": t.get("name") or "", "enabled": bool(t.get("enabled")), "want": want,
                    "tier": tier(t.get("name") or "", cfg), "fires_week": round(fw, 2), "run_min": round(rm, 1),
                    "week_min": round(fw * rm, 1), "paused_by_quota": t.get("id") in paused,
                    "last_status": (t.get("last_run") or {}).get("status", ""), "last_fired": (t.get("last_run") or {}).get("fired_at", "")})
    return sorted(out, key=lambda r: -r["week_min"])


def calibrate(snap: List[Dict], cfg: Dict) -> Optional[float]:
    """Weekly budget ≈ what was switched on in the week the quota ran out, scaled by how much of the week it lasted."""
    c = cfg.get("calib") or {}
    start, end = _ts(c.get("start")), _ts(c.get("end"))
    if not start or not end:
        return None
    tot = 0.0
    for t in snap:
        created, updated = _ts(t.get("created_at")), _ts(t.get("updated_at"))
        on_then = bool(t.get("enabled")) or (updated is not None and updated > end)    # switched off only after that week
        if created and created > start or not on_then:
            continue
        tot += fires_per_week(t.get("cron_expression")) * run_min(t, float(cfg["default_run_min"]))
    if tot <= 0:
        return None
    days = (end - start).total_seconds() / 86400
    return round(tot * days / 7, 1) if days > 0 else None              # ran out after `days` days at `tot` per week


def next_reset(now: datetime, cfg: Dict) -> datetime:
    d = now.replace(hour=int(cfg["reset_hour_utc"]), minute=0, second=0, microsecond=0)
    d += timedelta(days=(int(cfg["reset_weekday"]) - d.weekday()) % 7)
    return d if d > now else d + timedelta(days=7)


def quota_fails(snap: List[Dict], now: datetime) -> int:
    n = 0
    for t in snap:
        lr = t.get("last_run") or {}
        when = _ts(lr.get("fired_at"))
        st = f"{lr.get('status', '')} {lr.get('failure_reason', '')}".upper()
        if when and now - when < timedelta(hours=24) and "FAIL" in st and any(k in st for k in ("RATE", "QUOTA", "LIMIT", "USAGE")):
            n += 1
    return n


def plan(snap: List[Dict], cfg: Optional[Dict] = None, state: Optional[Dict] = None, now: Optional[datetime] = None) -> Dict:
    cfg = {**DEFAULT, **(cfg or {})}
    state = state or {}
    now = now or datetime.now(timezone.utc)
    paused = set(state.get("paused") or [])
    rows = rows_of(snap, cfg, paused)
    budget = cfg.get("budget_min_week") or state.get("budget_min_week") or calibrate(snap, cfg)
    est = round(sum(r["week_min"] for r in rows if r["want"]), 1)
    pct = round(est / budget * 100, 1) if budget else None
    tight_until = _ts(state.get("tight_until"))
    fails = quota_fails(snap, now)
    if fails >= int(cfg["fail_trip"]):
        tight_until = next_reset(now, cfg)
    if tight_until and tight_until <= now:
        tight_until = None
    if tight_until or (pct is not None and pct >= cfg["tight_pct"]):
        level, stop = "tight", {"pausable", "normal"}
    elif pct is not None and pct >= cfg["save_pct"]:
        level, stop = "save", {"pausable"}
    else:
        level, stop = ("normal" if pct is not None else "unknown"), set()
    actions = []
    for r in rows:
        if r["tier"] in stop and r["enabled"]:
            actions.append({"id": r["id"], "name": r["name"], "enable": False,
                            "why": f"額度{'緊急' if level == 'tight' else '省電'}：暫停{'一般' if r['tier'] == 'normal' else '可暫停'}層"})
            paused.add(r["id"])
        elif r["paused_by_quota"] and r["tier"] not in stop:
            actions.append({"id": r["id"], "name": r["name"], "enable": True, "why": "額度回到安全範圍：恢復之前因額度暫停的排程"})
            paused.discard(r["id"])
    known = {r["id"] for r in rows}
    paused &= known                                   # a deleted trigger is forgotten
    return {"updated": now.strftime("%Y-%m-%d %H:%M UTC"), "level": level, "budget_min_week": budget,
            "budget_src": "settings" if cfg.get("budget_min_week") else ("上次校準" if state.get("budget_min_week") else "11/24 那週推估"),
            "est_min_week": est, "pct": pct, "quota_fails_24h": fails,
            "tight_until": tight_until.strftime("%Y-%m-%dT%H:%M:%SZ") if tight_until else None,
            "paused": sorted(paused), "actions": actions, "rows": rows,
            "note": "估算：一週跑幾次 × 最近一次執行分鐘數；執行時間只是用量的代理指標，互動對話與本機排程也吃同一份額度。"}


def load_cfg() -> Dict:
    try:
        import yaml
        return (yaml.safe_load((ROOT / "settings.yaml").read_text(encoding="utf-8")) or {}).get("quota") or {}
    except Exception:  # noqa: BLE001
        return {}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("snapshot", help="list_triggers 的 data（JSON 陣列，或含 data 的物件）")
    ap.add_argument("--state", default=str(STATE))
    a = ap.parse_args(argv)
    raw = json.loads(Path(a.snapshot).read_text(encoding="utf-8"))
    snap = raw.get("data", raw) if isinstance(raw, dict) else raw
    sp = Path(a.state)
    try:
        state = json.loads(sp.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        state = {}
    out = plan(snap, load_cfg(), state)
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"level": out["level"], "pct": out["pct"], "est_min_week": out["est_min_week"],
                      "budget_min_week": out["budget_min_week"], "actions": out["actions"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
