"""PC → public site data relay that uploads by itself (2026-11-26).

The cloud build is refused by a few official sources the PC reads fine: 公開資訊觀測站 revenue and 法說會, TWSE chips and
margin pages, 主計總處 stat pages, Invesco's QQQ flows.  tools.relay_seeds / etf_flows.write_seed copy the PC's clean rows
into research_feed/*_seed.json.  Until today those files reached the site only when the 10:40 daily task remembered to
commit them, so on 11-26 the ETF flows card sat at 11-23 for 37 hours (the seed was written locally and never pushed).

This module writes the seeds into its own shallow clone of the public repo (data_cache/relay_repo), commits only
research_feed/*_seed.json files that parse as JSON, and pushes.  Nothing else in that clone is ever edited, so it never
touches a working tree someone (or another session) is editing.  tools/sec_push launches it on the PC every EVERY seconds
between 06:00 and 23:59 Taipei; the seeds keep their own fetch time, so relayed rows never look fresher than they are.
Run: python -m tools.relay_push"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wsb.config import DATA_DIR  # noqa: E402

MAIN = ROOT.parent / "wallstreet-sentinel"
CLONE = DATA_DIR / "relay_repo"
STATE = DATA_DIR / "relay_push.json"
LOG = DATA_DIR / "relay_push.log"
EVERY = 3 * 3600
HOURS = range(6, 24)                    # Taipei hours a run may start (official pages publish in the day)
RUNNING_MAX = 30 * 60                   # a run older than this is treated as dead
SEED = re.compile(r"research_feed/[a-z0-9_]+_seed\.json")


def _run(coro):
    """asyncio.run that closes the shared HTTP session inside the same loop (see wsb/data/http.run)."""
    from wsb.data import http as _H
    return _H.run(coro)


def _tpe_hour(now: float) -> int:
    return datetime.fromtimestamp(now, timezone(timedelta(hours=8))).hour


def load() -> Dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save(d: Dict) -> None:
    STATE.write_text(json.dumps(d, ensure_ascii=False, default=str), encoding="utf-8")


def due(st: Dict, now: float) -> bool:
    """Pure: start a run?  Not while one is running (unless it is older than RUNNING_MAX), not at night."""
    if _tpe_hour(now) not in HOURS:
        return False
    started = float(st.get("started") or 0)
    if st.get("running") and now - started < RUNNING_MAX:
        return False
    return now - started >= EVERY


def keep(paths: List[str]) -> List[str]:
    """Pure: only seed files under research_feed may be committed."""
    return [p for p in paths if SEED.fullmatch(p)]


def _empty(v) -> bool:
    return v is None or v == {} or v == [] or v == ""


def merge_empty(old, new):
    """Pure: a part that came back empty this run (the official page had not published yet, or a fetch failed at night:
    11-26 22:47 the large-trader and margin-ratio parts were blank) keeps the last good value; each part carries its own
    date, so the card still shows how old it is.  Only top-level keys and one level below are merged."""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return new
    out = dict(new)
    for k, ov in old.items():
        nv = new.get(k)
        if _empty(nv) and not _empty(ov):
            out[k] = ov
        elif isinstance(nv, dict) and isinstance(ov, dict):
            out[k] = {**nv, **{kk: vv for kk, vv in ov.items() if _empty(nv.get(kk)) and not _empty(vv)}}
    return out


def git(*a: str, cwd: Path = CLONE, check: bool = True, timeout: int = 180) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", *a], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(a)}: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def prepare() -> None:
    if not (CLONE / ".git").is_dir():
        url = git("remote", "get-url", "origin", cwd=MAIN).stdout.strip()
        git("clone", "-q", "--depth", "5", url, str(CLONE), cwd=DATA_DIR, timeout=600)
    git("rebase", "--abort", check=False)              # 11-30: a conflicted rebase left the clone detached; reset alone keeps that state
    git("fetch", "-q", "--depth", "5", "origin", "main")
    git("checkout", "-q", "-B", "main", "origin/main")
    git("reset", "-q", "--hard", "origin/main")        # this clone is ours alone: nobody edits files in it


def write(feed: Path) -> Dict:
    from tools import relay_seeds as RS
    out = RS.main(feed)
    try:
        from wsb.data import etf_flows as EF
        out["etf"] = EF.write_seed(feed / "etf_flows_seed.json")
    except Exception as e:  # noqa: BLE001
        out["etf"] = {"error": str(e)}
    try:                                                # 11-26: TrendForce press list (cloud reach unknown)
        from wsb.data import research_press as RPR
        _run(RPR.refresh())
        out["respress"] = len((RPR.write_seed(feed / "research_press_seed.json") or {}).get("items") or [])
        from wsb.data import mem_spot as MSP
        _run(MSP.refresh())
        out["memspot"] = len((MSP.write_seed(feed / "mem_spot_seed.json") or {}).get("snap") or {})
        if MSP.load().get("last_err") and float(MSP.load().get("ts") or 0) < float(MSP.load().get("ts_try") or 0):
            out["memspot_err"] = MSP.load()["last_err"]      # stale since a failed try: say why in relay_push.log
        from wsb.data import freight as FRT
        _run(FRT.refresh())
        out["freight"] = len((FRT.write_seed(feed / "freight_seed.json") or {}).get("scfi") or [])
        from wsb.data import port_la as PLA                # 11-30: cloud reach unknown
        _run(PLA.refresh())
        out["port_la"] = len((PLA.write_seed(feed / "port_la_seed.json") or {}).get("m") or {})
        from wsb.data import tw_holders as TWH
        _run(TWH.refresh())
        out["holders"] = len((TWH.write_seed(feed / "tw_holders_seed.json") or {}).get("weeks") or {})
    except Exception as e:  # noqa: BLE001
        out["respress"] = {"error": str(e)}
    try:                                                # 12-01: TWSE margin days since 2018 (percentile lights)
        from wsb.data import tw_mg_daily as TMD
        TMD.refresh()
        out["tw_mg"] = TMD.write_seed(feed / "tw_mg_daily_seed.json")
    except Exception as e:  # noqa: BLE001
        out["tw_mg"] = {"error": str(e)}
    try:                                                # 12-04: 台積電權重、外資持股市值比 (TWSE MI_QFIIS × MI_INDEX)
        from wsb.data import tw_mktcap as TMC
        TMC.refresh()
        out["tw_mktcap"] = TMC.write_seed(feed / "tw_mktcap_seed.json")
    except Exception as e:  # noqa: BLE001
        out["tw_mktcap"] = {"error": str(e)}
    try:                                                # 12-04: 上櫃熱度 (TPEx 指數/成交額/當沖/融資/本益比)
        from wsb.data import tw_bubble_otc as BO
        BO.refresh()
        out["tw_otc"] = BO.write_seed(feed / "tw_bubble_otc_seed.json")
    except Exception as e:  # noqa: BLE001
        out["tw_otc"] = {"error": str(e)}
    try:                                                # 12-04: 散戶開戶人數 (TWSE 投資人開戶數年齡分布統計表, monthly)
        from wsb.data import tw_accounts as TAC
        TAC.refresh()
        out["tw_accounts"] = TAC.write_seed(feed / "tw_accounts_seed.json")
    except Exception as e:  # noqa: BLE001
        out["tw_accounts"] = {"error": str(e)}
    try:                                                # 12-28: 證券劃撥存款 (central bank monthly table)
        from wsb.data import tw_broker_cash as TBC
        TBC.refresh()
        out["tw_broker_cash"] = TBC.write_seed(feed / "tw_broker_cash_seed.json")
    except Exception as e:  # noqa: BLE001
        out["tw_broker_cash"] = {"error": str(e)}
    try:                                                # 12-04: 三大法人每日買賣超 for 反彈體檢 (TWSE BFI82U, bounce windows only)
        from tools import site_tw_rebound as RB
        from wsb.data import tw_inst_day as TID
        RB.refresh_inst()
        out["tw_inst"] = TID.write_seed(feed / "tw_inst_day_seed.json")
    except Exception as e:  # noqa: BLE001
        out["tw_inst"] = {"error": str(e)}
    try:                                                # 12-08: 額度管家的估算（tools/quota_budget，本機排程寫）→ 排程健康表
        q = DATA_DIR / "quota_state.json"
        if q.exists():
            d = json.loads(q.read_text(encoding="utf-8"))
            (feed / "quota_state_seed.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            out["quota"] = d.get("level")
    except Exception as e:  # noqa: BLE001
        out["quota"] = {"error": str(e)}
    try:                                                # 12-19: 金管會銀行局 (the cloud read failed for 40 h; PC reads fine)
        from wsb.data import tw_bank as TB
        _run(TB.refresh())
        out["tw_bank"] = TB.write_seed(feed / "tw_bank_seed.json")
    except Exception as e:  # noqa: BLE001
        out["tw_bank"] = {"error": str(e)}
    try:                                                # 12-02: 主計總處預告發布時間表 (stat.gov.tw)
        from wsb.data import tw_relcal as TRC
        TRC.refresh()
        out["tw_relcal"] = TRC.write_seed(feed / "tw_relcal_seed.json")
    except Exception as e:  # noqa: BLE001
        out["tw_relcal"] = {"error": str(e)}
    try:                                                # 12-27: 中國國家統計局發布日程 (stats.gov.cn; the cloud may be blocked)
        from wsb.data import cn_relcal as CRC
        CRC.refresh()
        out["cn_relcal"] = CRC.write_seed(feed / "cn_relcal_seed.json")
    except Exception as e:  # noqa: BLE001
        out["cn_relcal"] = {"error": str(e)}
    try:                                                # 12-31: 中國官方 PMI 結果（同一個網站的新聞稿）
        from wsb.data import cn_pmi as CPM
        CPM.refresh()
        out["cn_pmi"] = CPM.write_seed(feed / "cn_pmi_seed.json")
    except Exception as e:  # noqa: BLE001
        out["cn_pmi"] = {"error": str(e)}
    for k, why in old_seeds(feed, time.time()).items():
        out.setdefault(f"{k}_err", why)                 # sys_health.relay_source_issues tells the owner
    return out


# 12-31: port_la_seed.json stood at 12-05 for 25 days while every run logged "port_la: 94" (the months in the old file).
# {file: (name in relay_push.log, days its own "last read" time may be old)}; only sources asked every day, weekends included.
SEED_MAX_D = {"port_la_seed.json": ("port_la", 5), "freight_seed.json": ("freight", 5), "mem_spot_seed.json": ("memspot", 5),
              "research_press_seed.json": ("respress", 3), "bill_watch_seed.json": ("bill_watch", 3),
              "house_votes_seed.json": ("house_votes", 5), "cn_relcal_seed.json": ("cn_relcal", 10)}


def old_seeds(feed: Path, now: float) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for name, (key, days) in SEED_MAX_D.items():
        try:
            ts = float(json.loads((feed / name).read_text(encoding="utf-8")).get("ts") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if ts and now - ts > days * 86400:
            out[key] = f"上次讀成功是 {(now - ts) / 86400:.0f} 天前"
            if key == "port_la":
                from wsb.data import port_la as PLA
                out[key] += f"（{PLA.load().get('last_err') or '沒有錯誤訊息'}）"
    return out


def changed() -> List[str]:
    s = git("status", "--porcelain", "--", "research_feed").stdout
    return [ln[3:].strip().strip('"') for ln in s.splitlines() if ln.strip()]


def run(push: bool = True) -> Dict:
    now = time.time()
    st = load()
    _save({**st, "running": True, "started": now, "pid": os.getpid()})
    res: Dict = {"started": now}
    try:
        prepare()
        res["seeds"] = write(CLONE / "research_feed")
        paths = changed()
        bad = [p for p in paths if p not in keep(paths)]
        if bad:                                         # a writer touched something else: never upload it
            git("checkout", "--", *[p for p in bad if (CLONE / p).exists()], check=False)
            res["dropped"] = bad
        paths = keep(paths)
        for p in list(paths):
            try:
                cur = json.loads((CLONE / p).read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                git("checkout", "--", p, check=False)
                paths.remove(p)
                res.setdefault("broken", []).append(p)
                continue
            r = git("show", f"HEAD:{p}", check=False)
            if r.returncode == 0:
                try:
                    merged = merge_empty(json.loads(r.stdout), cur)
                    if merged != cur:
                        (CLONE / p).write_text(json.dumps(merged, ensure_ascii=False), encoding="utf-8")
                        res.setdefault("kept_old", []).append(p)
                except Exception:  # noqa: BLE001
                    pass
        paths = [p for p in paths if p in changed()]     # a file may now equal HEAD again
        res["files"] = paths
        if paths and push:
            git("add", "--", *paths)
            names = "、".join(Path(p).stem.replace("_seed", "") for p in paths)
            stamp = datetime.fromtimestamp(now, timezone(timedelta(hours=8))).strftime("%m-%d %H:%M")
            git("commit", "-q", "-m", f"電腦端接力資料自動上傳（{stamp}）：{names}")
            for i in range(3):
                r = git("push", "-q", "origin", "HEAD:main", check=False)
                if r.returncode == 0:
                    res["pushed"] = len(paths)
                    break
                git("fetch", "-q", "--depth", "5", "origin", "main")
                # 11-30: other sessions also commit seed files (tw_pcr_seed.json was added on both sides → conflict, clone
                # stuck mid-rebase).  Our seeds were fetched seconds ago, so on a clash they win; never leave a rebase open.
                rb = git("rebase", "-q", "-X", "theirs", "origin/main", check=False)
                if rb.returncode != 0:
                    git("rebase", "--abort", check=False)
                    res["error"] = "rebase failed: " + (rb.stderr or rb.stdout or "").strip()[:200]
                    break
            else:
                res["error"] = "push refused 3 times: " + (r.stderr or "").strip()[:200]
    except Exception as e:  # noqa: BLE001
        res["error"] = str(e)[:400]
    res["ts"] = time.time()
    _save({"running": False, "started": now, "last": res})
    return res


def launch(now: Optional[float] = None) -> bool:
    """Called from tools.sec_push every few minutes on the PC: start a detached run when due; never waits for it."""
    now = time.time() if now is None else now
    if not due(load(), now):
        return False
    _save({**load(), "running": True, "started": now})
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    with open(LOG, "a", encoding="utf-8") as log:
        subprocess.Popen([sys.executable, "-X", "utf8", "-m", "tools.relay_push"], cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, creationflags=flags)
    return True


def summary(st: Dict, now: float) -> Optional[str]:
    """For daily_audit / sys_health: say so when uploads stopped (PC off, git refused) — None when fine."""
    last = st.get("last") or {}
    ts = float(last.get("ts") or st.get("started") or 0)
    if last.get("error"):
        return f"電腦端接力資料上傳失敗：{last['error'][:160]}"
    if ts and now - ts > 2 * EVERY + 9 * 3600:
        return f"電腦端接力資料 {(now - ts) / 3600:.0f} 小時沒有上傳（電腦關機或排程沒跑）"
    return None


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, default=str))
