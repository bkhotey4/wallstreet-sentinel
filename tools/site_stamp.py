"""每張卡片的「最後更新」標記：這張卡的數字是什麼時候抓到／算出來的，資料是哪一天的。

Each card is mapped to the data sources it is built from.  A source reports two things:
  * when it was last fetched or computed (epoch, from the provider's own ts), and
  * the date of the newest data point it holds (a market's last bar, a FRED observation…).
The card shows the OLDEST fetch time among its sources (the weakest link) and the newest data date, and turns orange
when the data is older than that source normally allows — so a stuck feed is visible on the card itself, not only in
the header.  The page's JS adds "N 分鐘前" from data-ts, so a page opened hours after the build still reads correctly."""
from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from tools.sitekit import T, esc

TPE = ZoneInfo("Asia/Taipei")
Src = Tuple[Optional[float], Optional[str]]          # (fetched epoch, newest data date YYYY-MM-DD)


def _ts(x) -> Optional[float]:
    try:
        v = float(x or 0)
        return v if v > 1e9 else None
    except (TypeError, ValueError):
        return None


def _ym(x) -> Optional[str]:
    s = str(x or "")[:7]
    return s if len(s) == 7 and s[4] == "-" and s[:4].isdigit() and s[5:].isdigit() else None


def _as_day(d: str) -> str:
    """A 'YYYY-MM' stamp compares as its month end (the staleness check works on full dates)."""
    if len(d) == 7:
        y, mo = int(d[:4]), int(d[5:7])
        return (date(y + mo // 12, mo % 12 + 1, 1) - timedelta(days=1)).isoformat()
    return d


def _d(x) -> Optional[str]:
    if x is None:
        return None
    if hasattr(x, "strftime"):
        return x.strftime("%Y-%m-%d")
    s = str(x)[:10]
    return s if len(s) == 10 and s[4] == "-" else None


def _q(eng, t: str) -> Optional[str]:
    try:
        return _d((eng.market.q(t) or {}).get("asof"))
    except Exception:  # noqa: BLE001
        return None


def _last(df) -> Optional[str]:
    try:
        return _d(df.dropna(how="all").index[-1]) if df is not None and len(df) else None
    except Exception:  # noqa: BLE001
        return None


def _fred_date(eng) -> Optional[str]:
    try:
        ds = [str((eng.fred.latest(sid) or {}).get("date") or "")[:10] for sid in ("DGS10", "DGS2", "T10Y3M", "SOFR")]
        ds = [d for d in ds if d]
        return min(ds) if ds else None             # the oldest daily series, so one stuck feed shows on the stamp
    except Exception:  # noqa: BLE001
        return None


def _fedres() -> Dict:
    try:
        from wsb.data import fed_research as FR
        return FR.load()
    except Exception:  # noqa: BLE001
        return {}


def _fedres_date() -> Optional[str]:
    """The month of the newest excess bond premium.  12-30: this took the later string of EBP ("2026-11") and the Minneapolis Fed
    options data ("2026-11-18"), so four cards with the newest EBP read 偏舊 because the other bank stopped updating ("mpd" below)."""
    return ((_fedres().get("ebp") or [[None]])[-1][0] or "")[:7] or None


def _stab_ts(k: str):
    try:
        from wsb.data import stability as ST
        return (ST.load().get("ts_each") or {}).get(k)
    except Exception:  # noqa: BLE001
        return None


def _fm():
    """Full-market scan: the oldest market file and its price date, so one stuck market shows on the stamp."""
    try:
        import json as _j
        from wsb.config import DATA_DIR
        fs = [DATA_DIR / f"fullmarket_{m}.json" for m in ("us", "tw", "hk", "jp")]
        fs = [f for f in fs if f.exists()]
        if not fs:
            return None, None
        ts = min(f.stat().st_mtime for f in fs)
        asof = min((_j.loads(f.read_text(encoding="utf-8")).get("asof") or "9999") for f in fs)
        asof = None if asof == "9999" else asof
        return ts, asof
    except Exception:  # noqa: BLE001
        return None, None


def _oldest(d: Dict, keys) -> Optional[float]:
    """The oldest good fetch among a cache's sources, so one stuck source turns the stamp stale instead of hiding behind the others."""
    each = d.get("ts_each") or {}
    ts = [float(each[k]) for k in keys if each.get(k)]
    return min(ts) if ts else d.get("ts")


def _bondflows():
    """Japan MOF weekly + US TIC: when they were fetched and the newest week covered."""
    try:
        from wsb.data import bondflows as BF
        d = BF.load()
        rows = d.get("mof") or []
        end = None                                    # rows carry the week START; the data runs to the week's last day (+6)
        if rows and rows[-1][1]:
            end = (datetime.strptime(rows[-1][1], "%Y-%m-%d") + timedelta(days=6)).strftime("%Y-%m-%d")
        return _oldest(d, ("mof", "tic", "mmf")), end
    except Exception:  # noqa: BLE001
        return None, None


def _etf_flows():
    """ETF flows: the oldest fetch and oldest latest date across funds, so one stuck issuer shows on the card."""
    try:
        from wsb.data import etf_flows as EF
        return EF.status()
    except Exception:  # noqa: BLE001
        return None, None


def _tw_etf():
    """Taiwan ETFs: when fetched and the TWSE NAV date."""
    try:
        from wsb.data import tw_etf as TE
        d = TE.load()
        days = sorted(d.get("daily") or {})
        return d.get("ts"), (days[-1] if days else None)
    except Exception:  # noqa: BLE001
        return None, None


def _twmacro():
    """Taiwan macro (central bank / NDC / TPEx): when fetched and the newest TPEx curve date."""
    try:
        from wsb.data import twmacro as TM
        d = TM.load()
        daily = sorted(d.get("daily") or {})
        return _oldest(d, ("cbc", "ndc", "taipei")), (daily[-1] if daily else None)
    except Exception:  # noqa: BLE001
        return None, None


def _fund_ts():
    try:
        from wsb.data import fundamentals as F
        from wsb.data.stability import AI_GROUP
        d = F.load()
        ts = [float((d.get(s) or {}).get("ts") or 0) for s in AI_GROUP]
        return max(ts) or None
    except Exception:  # noqa: BLE001
        return None


def _stab_date(k: str) -> Optional[str]:
    try:
        from wsb.data import stability as ST
        d = ST.load()
        if k == "refunding":
            p = (d.get("refunding") or {}).get("policy") or {}
            return _d(p.get("date"))
        if k == "ai":
            v = ST.ai_view()
            return _d(max(r["end"] for r in v["rows"])) if v else None
        rows = d.get(k) or []
        return _d(rows[-1][0]) if rows else None
    except Exception:  # noqa: BLE001
        return None


def _bub_ts(k: str):
    try:
        from wsb.analytics import bubble as BB
        return BB.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _bub_end() -> Optional[str]:
    try:
        from wsb.analytics import bubble as BB
        ff = BB.load().get("ff") or {}
        return str(max(max(v) for v in ff.values()))[:7] if ff else None
    except Exception:  # noqa: BLE001
        return None


def _bub_credit_month() -> Optional[str]:
    try:
        from wsb.analytics import bubble as BB
        c = BB.load().get("credit") or {}
        return str(max(c))[:7] if c else None
    except Exception:  # noqa: BLE001
        return None


def _bub_cftc_date() -> Optional[str]:
    try:
        from wsb.analytics import bubble as BB
        c = BB.load().get("cftc") or {}
        return max(v[-1][0] for v in c.values()) if c else None
    except Exception:  # noqa: BLE001
        return None


def _rel_ts():
    try:
        from wsb.analytics import event_clock as EC
        return EC.load().get("ts")
    except Exception:  # noqa: BLE001
        return None


def _ncd(k: str):
    try:
        from wsb.data import nowcast as NCD
        return NCD.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _ncd_date() -> Optional[str]:
    v = _ncd("ICSA") or {}                          # weekly; the monthly series are dated the 1st and would look stale
    return max(v) if v else None


def _trm(k: str):
    try:
        from wsb.data import transmission as TRM
        return TRM.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _trm_date(k: str) -> Optional[str]:
    v = _trm(k)
    if not v:
        return None
    if k == "fsi":
        return (v.get("dates") or [None])[-1]
    if k == "jpy":                                   # 12-05: FRED H.10 lag filled from Yahoo JPY=X
        try:
            from wsb.data import transmission as TRM
            return max(TRM.jpy_series(TRM.load()) or {None: 0})
        except Exception:  # noqa: BLE001
            pass
    return max(v) if isinstance(v, dict) else None


def _ead(k: str):
    try:
        from wsb.data import euro_asia as EAD
        return EAD.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _ldi():
    """(oldest fetch ts, oldest last date) over the BoE and ECB series, so a stuck one shows."""
    try:
        from wsb.data import pension_ldi as PL
        d = PL.load()
    except Exception:  # noqa: BLE001
        return None, None
    each = d.get("ts_each") or {}
    ts = [float(each[k]) for k in ("uk", "eu") if each.get(k)]
    last = [max(d[k]["long"]) for k in ("uk", "eu") if (d.get(k) or {}).get("long")]
    return (_ts(min(ts)) if ts else None), (min(last) if last else None)


def _country():
    """(when the prices were last fetched, the newest trading day in them)."""
    try:
        from wsb.data import country_risk as CR
        d = CR.load()
    except Exception:  # noqa: BLE001
        return None, None
    last = max((v["d"][-1] for v in (d.get("px") or {}).values() if v.get("d")), default=None)
    return _ts((d.get("ts_each") or {}).get("px")), last


def _fsr():
    """(oldest fetch ts, oldest last quarter) over the OFR, New York Fed and FDIC series, so a stuck one shows."""
    try:
        from wsb.data import fsr_watch as FW
        d = FW.load()
    except Exception:  # noqa: BLE001
        return None, None
    each = d.get("ts_each") or {}
    ts = [float(each[k]) for k in ("hf", "hh", "bank") if each.get(k)]
    last = []
    if (d.get("hf") or {}).get("gav"):
        last.append(d["hf"]["gav"][-1][0])
    if (d.get("hh") or {}).get("flow:AUTO"):
        last.append(max(d["hh"]["flow:AUTO"]))
    if d.get("bank"):
        last.append(d["bank"][-1]["date"])
    return (_ts(min(ts)) if ts else None), (min(last) if last else None)


def _twbubble():
    """(fetch ts, latest TWSE trading day) of the Taiwan bubble-watch cache."""
    try:
        from wsb.data import tw_bubble as TBB
        ts, last = TBB.stamp()
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(ts), last


def _twdesk():
    """(fetch ts, newest data day) of the Taiwan desk cache (disposal list / ex-dividend table)."""
    try:
        from wsb.data import tw_desk as TD
        d = TD.load()
    except Exception:  # noqa: BLE001
        return None, None
    days = [r["from"] for r in d.get("punish") or []]
    return _ts(d.get("ts")), (max(days) if days else None)


def _twpulse():
    """景氣溫度 (PMI + unemployment): fetch time and the older of the two newest months, as month end. Wages lag ~2 months by
    design and are left out so they do not mark the card stale every month (Gemini CODE-1, 11-22: the card had no stamp)."""
    try:
        from wsb.data import tw_macro2 as M
        d = M._with_seed(M._load(M.FILE))
    except Exception:  # noqa: BLE001
        return None, None
    last = [s[-1]["ym"] for s in (d.get("pmi") or [], d.get("unemp") or []) if s and s[-1].get("ym")]
    if not last:
        return _ts(d.get("ts")), None
    import pandas as pd
    return _ts(d.get("ts")), str(min(last))[:7]                    # 11-30: monthly data shows 資料月, not an invented day


def _twcash():
    try:
        from wsb.data import tw_broker_cash as TBC
        d = TBC.load()
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(d.get("ts")), max(d.get("m") or {"": 0}) or None


def _twbank():
    """(oldest fetch ts, oldest data month) over the four Banking Bureau files."""
    try:
        from wsb.data import tw_bank as TB
        d = TB.load()
    except Exception:  # noqa: BLE001
        return None, None
    each = d.get("ts_each") or {}
    ts = [float(each[k]) for k in ("quality", "sme", "npl", "land") if each.get(k)]
    last = [max(d[k]) for k in ("quality", "sme") if d.get(k)] + [d[k]["month"] for k in ("npl", "land") if (d.get(k) or {}).get("month")]
    if not last:
        return (_ts(min(ts)) if ts else None), None
    import pandas as pd
    end = str(min(last))[:7]                                        # 11-30: 'YYYY-MM' shown as 資料月
    return (_ts(min(ts)) if ts else None), end


def _twfuel():
    try:
        from wsb.data import tw_fuel as TF
        d = TF.load()
    except Exception:  # noqa: BLE001
        return None, None
    last = [max(d[k]) for k in ("95", "diesel") if d.get(k)]
    return _ts(d.get("ts")), (min(last) if last else None)


def _chokepoints():
    try:
        from wsb.data import chokepoints as CP
        d = CP.load()
    except Exception:  # noqa: BLE001
        return None, None
    last = [max(v) for v in (d.get("ports") or {}).values() if v]
    return _ts(d.get("ts")), (min(last) if last else None)          # GSCPI is monthly; the daily ship counts set the data date


def _fedspeech():
    try:
        from wsb.data import fed_speeches as FS
        d = FS.load()
    except Exception:  # noqa: BLE001
        return None, None
    sp = d.get("speeches") or []
    return _ts(d.get("ts")), (sp[0].get("time", "")[:10] or None) if sp else None


def _forced():
    try:
        from wsb.data import forced_flows as FF
        d = FF.load()
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(d.get("ts")), ((d.get("view") or {}).get("asof") or {}).get("^GSPC")


def _korea():
    try:
        from wsb.data import korea_exports as KE
        v = KE.view()
    except Exception:  # noqa: BLE001
        return None, None
    rows = v.get("rows") or []
    return _ts(v.get("ts")), (KE.released(rows[0]["key"]).isoformat() if rows else None)


def _china():
    try:
        from wsb.data import china_watch as CW
        d = CW.load()
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(d.get("ts")), ((d.get("mkt") or {}).get("CNY=X") or {}).get("asof")


def _cnpmi():
    """Data date = the last day of the newest month (the release comes out on or right after it)."""
    try:
        import calendar
        from wsb.data import cn_pmi as CP
        d = CP.load()
        k = max(d.get("rows") or {})
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(d.get("ts")), f"{k}-{calendar.monthrange(int(k[:4]), int(k[5:]))[1]:02d}"


def _rulings():
    try:
        from wsb.data import rulings as RL
        d = RL.load()
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(d.get("ts")), max((x.get("date", "") for x in d.get("items") or []), default=None) or None


def _xcal():
    try:
        from wsb.data import exchange_cal as XC
        d = XC.load()
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(d.get("ts")), None


def _corpfund():
    try:
        from wsb.data import distress_data as DD
        from wsb.analytics import distress as DZ
        c, names = DD.load(), DZ.watchlist()
    except Exception:  # noqa: BLE001
        return None, None
    ts = [float((c.get(s) or {}).get("bs_ts") or 0) for s in names if (c.get(s) or {}).get("bs")]
    ends = [((c.get(s) or {}).get("bs") or {}).get("end") or "" for s in names]
    return _ts(max(ts) if ts else None), (max(ends) or None) if ends else None


def _fiscal():
    try:
        from wsb.data import us_fiscal as USF
        d = USF.load()
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(d.get("ts")), ((d.get("debt") or {}).get("asof"))


def _fedreg():
    try:
        from wsb.data import fed_register as FR
        d = FR.load()
    except Exception:  # noqa: BLE001
        return None, None
    docs = d.get("docs") or []
    return _ts(d.get("ts")), (max(x["date"] for x in docs if x.get("date")) if docs else None)


def _respress():
    try:
        from wsb.data import research_press as RP
        d = RP.load()
    except Exception:  # noqa: BLE001
        return None, None
    items = d.get("items") or []
    return _ts(d.get("ts")), (max(x["date"] for x in items if x.get("date")) if items else None)


def _memspot():
    try:
        from wsb.data import mem_spot as MS
        d = MS.load()
    except Exception:  # noqa: BLE001
        return None, None
    ups = [t.get("upd") for t in (d.get("snap") or {}).values() if t.get("upd")]
    return _ts(d.get("ts")), (max(ups)[:10] if ups else None)


def _freight():
    try:
        from wsb.data import freight as F
        d = F.load()
    except Exception:  # noqa: BLE001
        return None, None
    h = d.get("scfi") or []
    return _ts(d.get("ts")), (h[-1][0] if h else None)


def _handjson(mod: str):
    """12-06: hand-read SEC maps (research_feed/*.json) — `updated` is the data day; the fetch time is the later of the hand
    reading and the last clean daily SEC check (12-19; a company with a newer, unread report keeps the old time)."""
    try:
        import importlib
        m = importlib.import_module(f"tools.{mod}")
        d = (m.SOL.load(m.FILE) if hasattr(m, "SOL") else m.load())
    except Exception:  # noqa: BLE001
        return None, None
    from tools.site_routines import parse_updated
    u = str(d.get("updated") or "")
    try:
        chk = m.checked_ts(d)
    except Exception:  # noqa: BLE001
        chk = None
    return max((t for t in (parse_updated(u), chk) if t), default=None), (u[:10] if len(u) >= 10 else None)


def _stablecoin():
    try:
        from wsb.data import stablecoins as SC
        d = SC.load()
    except Exception:  # noqa: BLE001
        return None, None
    h = d.get("hist") or []
    return _ts(d.get("ts")), (h[-1][0] if h else None)


def _fdic():
    try:
        from wsb.data import fdic_failures as FF
        d = FF.load()
    except Exception:  # noqa: BLE001
        return None, None
    t = _ts(d.get("ts"))
    return t, (datetime.fromtimestamp(t, TPE).date().isoformat() if t else None)


def _aiproj():
    try:
        from tools import site_ai_projects as P
        d = P.load()
    except Exception:  # noqa: BLE001
        return None, None
    from tools.site_routines import parse_updated
    items = d.get("items") or []
    return parse_updated(d.get("updated")), (max(str(x.get("date")) for x in items) if items else None)


def _gemini():
    try:
        from wsb.data import gemini_reply as G
        d = G.load()
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(d.get("fetched")), ((d.get("when") or "")[:10] or None)


def _polls():
    try:
        from wsb.data import migration_polls as MP
        d = MP.load()
    except Exception:  # noqa: BLE001
        return None, None
    ps = d.get("approval") or []
    return _ts(d.get("ts")), (ps[-1]["end"] if ps else None)


def _ead_date() -> Optional[str]:
    c = _ead("ciss") or {}
    return max(c) if c else None


def _cxl(k: str):
    try:
        from wsb.analytics import capex_link as CXL
        return CXL.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _sck(k: str):
    try:
        from wsb.analytics import stock_check as SCK
        return SCK.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _fgl(k: str):
    try:
        from wsb.data import fund_global as FG
        return FG.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _ipo(k: str):
    try:
        from wsb.data import ipo_data as IPD
        return IPD.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _finra_month(e) -> Optional[str]:
    """12-02: FINRA margin is monthly; stamp its newest month (資料月), not the fetch time alone."""
    try:
        s = e.margin_debt.series
        return s.index[-1].strftime("%Y-%m") if len(s) else None
    except Exception:  # noqa: BLE001
        return None


def _twf(k: str):
    try:
        from wsb.data import tw_futures as TWF
        return TWF.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _twf_date() -> Optional[str]:
    n = _twf("net") or {}
    return max(n) if n else None


def _erv(k: str):
    try:
        from wsb.data import est_revisions as ERV
        return ERV.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _evr(k: str):
    try:
        from wsb.analytics import event_react as EVR
        return EVR.load().get(k)
    except Exception:  # noqa: BLE001
        return None


def _obs_date() -> Optional[str]:
    try:
        from tools.site_observer import load
        return _d(load().get("updated"))
    except Exception:  # noqa: BLE001
        return None


def _cover_date() -> Optional[str]:
    try:
        from tools.site_stability import coverage
        return _d(coverage().get("updated"))
    except Exception:  # noqa: BLE001
        return None


def _mtime(mod: str, attr: str) -> Optional[float]:
    """When a cache / feed file was last written (11-17: sources that carry a date only now show a real check time)."""
    try:
        import importlib
        p = getattr(importlib.import_module(mod), attr)
        return p.stat().st_mtime if p.exists() else None
    except Exception:  # noqa: BLE001
        return None


def _feed_date() -> Optional[str]:
    try:
        import json
        from tools.site_research import FEED
        return _d(json.loads(FEED.read_text(encoding="utf-8")).get("updated"))
    except Exception:  # noqa: BLE001
        return None


def _feed_updated(mod: str, attr: str = "load") -> Optional[str]:
    """`updated` (or the newest note's date) of a JSON a cloud routine commits — so a stuck routine shows as old."""
    try:
        import importlib
        m = importlib.import_module(f"tools.{mod}")
        if attr == "load_note":
            notes = m.load_note(m.NOTE)
            return (_d(notes[0].get("date")) or _ym(notes[0].get("month"))) if notes else None
        return _d(str(getattr(m, attr)().get("updated") or "")[:10])
    except Exception:  # noqa: BLE001
        return None


def _routines_stamp():
    """Newest `updated` among the cloud-AI files the routine-health card watches."""
    try:
        from tools import site_routines as SR
        t = SR.newest(SR.rows())
        return (t, datetime.fromtimestamp(t, TPE).strftime("%Y-%m-%d")) if t else (None, None)
    except Exception:  # noqa: BLE001
        return None, None


def _feed_stamp(mod: str, attr: str = "load"):
    """(update time, data date) of a routine's JSON: `updated` is written as "YYYY-MM-DD HH:MM 台北"; a date alone gives no time."""
    ts = None
    try:
        import importlib
        raw = str(getattr(importlib.import_module(f"tools.{mod}"), attr)().get("updated") or "")
        m = re.search(r"(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)", raw)     # "2026-11-17 20:15（台北）", "2026-11-17T20:15+08:00" …
        if m:
            ts = datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M").replace(tzinfo=TPE).timestamp()
    except Exception:  # noqa: BLE001
        pass
    return ts, _feed_updated(mod, attr)


def _sessions_day() -> Optional[str]:
    """US trading day of the session notes (not the Taipei date of the run); lag 4 days like US quotes (3-day weekends)."""
    try:
        from tools import site_sessions
        return _d(site_sessions.trading_day() or "")
    except Exception:  # noqa: BLE001
        return None


def _guru_period(eng) -> Optional[str]:
    ms = _g(eng, "gurus", "data", "managers") or {}
    ps = [f.get("period") for m in ms.values() if isinstance(m, dict) for f in (m.get("filings") or []) if f.get("period")]
    return max(ps) if ps else None


def _form4_day(eng) -> Optional[str]:
    fs = _g(eng, "insiders", "data", "forms") or {}
    ds = [f.get("filed") for f in fs.values() if isinstance(f, dict) and f.get("filed")]
    return max(ds) if ds else None


def _g(eng, *path):
    o = eng
    for p in path:
        o = o.get(p) if isinstance(o, dict) else getattr(o, p, None)
        if o is None:
            return None
    return o


# name → (label zh, label en, getter, days the data may lag before it counts as old)
def _tpe_ts(txt) -> Optional[float]:
    """'2026-11-28 22:41' (Taipei) → epoch."""
    m = re.search(r"(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)", str(txt or ""))
    return datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M").replace(tzinfo=TPE).timestamp() if m else None


def _month_end(ym: str) -> Optional[str]:
    """11-30: monthly / quarterly data is stamped with its month ('YYYY-MM' → 「資料月」), never an invented day."""
    return _ym(ym)


def _twirs() -> Src:
    """11-29 台股財報頁: 法說會一覽表 fetch time + newest monthly revenue month (month end)."""
    try:
        from wsb.data import tw_irs as I
        from tools import site_tw_earn as STE
        ms = STE.months()
        return _tpe_ts(I.refresh().get("fetched")), _month_end(max(ms)) if ms else None
    except Exception:  # noqa: BLE001
        return None, None


def _twfin() -> Src:
    """Quarterly results seed (relayed from the PC): fetch time + the newest quarter's end (ROC year)."""
    try:
        from wsb.data import tw_chips as C
        d = json.loads(C.FIN_SEED.read_text(encoding="utf-8")) if C.FIN_SEED.exists() else {}
        ks = sorted(d.get("snaps") or {}, key=lambda k: (int(k.split("Q")[0]), int(k.split("Q")[1])))
        if not ks:
            return _tpe_ts(d.get("fetched")), None
        y, q = int(ks[-1].split("Q")[0]) + 1911, int(ks[-1].split("Q")[1])
        return _tpe_ts(d.get("fetched")), _month_end(f"{y}-{q * 3:02d}")
    except Exception:  # noqa: BLE001
        return None, None


def _twchips() -> Src:
    """tw_chips cache (pledges are monthly): fetch time + the pledge table's month end."""
    try:
        from wsb.data import tw_chips as C
        d = json.loads(C.FILE.read_text(encoding="utf-8")) if C.FILE.exists() else {}
        p = d.get("pledge") or []
        ym = str(p[0].get("ym") or "") if p else ""
        if re.fullmatch(r"\d{5,6}", ym):                      # ROC 11510 → 2026-10
            ym = f"{int(ym[:-2]) + 1911}-{ym[-2:]}"
        return _ts(d.get("ts")), _month_end(ym) if ym else None
    except Exception:  # noqa: BLE001
        return None, None


def _twafter() -> Src:
    """Taiwan post-earnings reads: when the feed files were last written + the newest Taiwan item's date."""
    try:
        from tools import site_after as SAF
        tw = [x for x in SAF._items() if x.get("mk") == "tw"]
        ts = max((f.stat().st_mtime for f in SAF.FILE.parent.glob("earn_after*.json")), default=None)
        return ts, (max(str(x["date"])[:10] for x in tw) if tw else None)
    except Exception:  # noqa: BLE001
        return None, None


SOURCES: Dict[str, Tuple[str, str, Callable[[object], Src], int]] = {
    "px": ("美股報價", "US quotes", lambda e: (_ts(_g(e, "market", "quotes_ts")), _q(e, "^GSPC")), 4),
    "tw": ("台股報價", "Taiwan quotes", lambda e: (_ts(_g(e, "market", "quotes_ts")), _q(e, "^TWII")), 4),
    "ssi": ("風險模型", "Risk model", lambda e: (_ts(_g(e, "recompute_ts")), _d(_g(e, "stress", "history").index[-1]) if _g(e, "stress", "history") is not None and len(_g(e, "stress", "history")) else None), 4),
    "fred": ("FRED 總經", "FRED", lambda e: (_ts(_g(e, "fred", "ts")), _fred_date(e)), 6),
    "econ": ("財經日曆", "Econ calendar", lambda e: (_ts(_g(e, "econ", "ts")), None), 0),
    "fedwatch": ("利率期貨", "Fed funds futures", lambda e: (_ts(_g(e, "fedwatch", "ts")), _d(_g(e, "fedwatch_view", "asof"))), 4),
    "options": ("CBOE 選擇權", "CBOE options", lambda e: (_ts(_g(e, "options", "ts")), _d(_g(e, "options", "spx", "asof"))), 4),
    "darkpool": ("FINRA 暗池", "FINRA dark pool", lambda e: (_mtime("wsb.data.darkpool", "_FILE"), _d(_g(e, "darkpool", "result", "asof"))), 7),
    "jgb": ("日本財務省公債殖利率", "MOF JGB yields", lambda e: (_ts(_g(e, "global_yields", "ts")),
            _d(e.global_yields.jgb.index[-1]) if getattr(getattr(e, "global_yields", None), "jgb", None) is not None and len(e.global_yields.jgb) else None), 5),
    "bondflows": ("日本財務省週資料／美國 TIC", "MOF weekly / TIC", lambda e: (_ts(_bondflows()[0]), _bondflows()[1]), 16),   # MOF posts ~6 days after the week ends, weekly
    "etf_flows": ("State Street／Invesco／iShares 官方資料", "Issuer fund data", lambda e: (_ts(_etf_flows()[0]), _etf_flows()[1]), 5),
    "twetf": ("證交所 ETF 淨值／集保", "TWSE ETF NAV / TDCC", lambda e: (_ts(_tw_etf()[0]), _tw_etf()[1]), 4),
    "twmacro": ("台灣央行／國發會／櫃買中心", "Taiwan CBC / NDC / TPEx", lambda e: (_ts(_twmacro()[0]), _twmacro()[1]), 7),
    "fullmkt": ("全市場股價與估值", "Full-market scan", lambda e: (_ts(_fm()[0]), _fm()[1]), 4),
    "stocks": ("個股股價", "Stock prices", lambda e: (_ts(_g(e, "stockprices", "ts")), _last(_g(e, "stockprices", "close"))), 4),
    "earnings": ("財報資料", "Earnings data", lambda e: (_ts(_g(e, "earnings", "ts")), None), 0),
    "sec": ("SEC 申報", "SEC filings", lambda e: (_ts(_g(e, "sec", "ts")), None), 0),
    "news": ("新聞", "News", lambda e: (_ts(_g(e, "news", "ts")), None), 0),
    "calendar": ("事件日曆", "Event calendar", lambda e: (_ts(_g(e, "calendar", "ts")), None), 0),
    "crypto": ("加密情緒", "Crypto sentiment", lambda e: (_ts(_g(e, "crypto", "ts")), None), 0),
    "treasury": ("美債標售", "Treasury auctions", lambda e: (_ts(_g(e, "treasury", "ts")), None), 0),
    "canary": ("金絲雀", "Canary lights", lambda e: (_ts(_g(e, "canary", "ts")), max([str(r.get("asof"))[:10] for r in (_g(e, "canary", "rows") or []) if r.get("asof")] or [None])), 0),
    # 11-30: data date = the newest 13F quarter end (filed up to 45 days later, so up to ~150 days old is normal) and the newest Form 4 filing day
    "gurus": ("13F 持倉", "13F filings", lambda e: (_ts(_g(e, "gurus", "data", "ts")), _guru_period(e)), 150),
    "insiders": ("內部人申報", "Form 4", lambda e: (_ts(_g(e, "insiders", "data", "ts")), _form4_day(e)), 7),
    "margin": ("FINRA 融資（每月）", "FINRA margin (monthly)", lambda e: (_ts(_g(e, "margin_debt", "ts")), _finra_month(e)), 60),
    "taiwan": ("台股籌碼", "Taiwan flows", lambda e: (_ts(_g(e, "taiwan", "ts")), _d(_g(e, "taiwan", "asof"))), 4),
    "street": ("華爾街觀點", "Street views", lambda e: (_ts(_g(e, "street", "ts")), _d(_g(e, "street", "pos", "asof") or _g(e, "street", "asof"))), 10),
    "fedres": ("聯準會研究資料", "Fed research data", lambda e: (_ts(_fedres().get("ts")), _fedres_date()), 45),   # monthly: November came out 12-11, so a month end + ~6 weeks
    "feed": ("學術動態", "Research feed", lambda e: (None, _feed_date()), 10),   # git checkout mtime is not an update time
    "routines": ("雲端 AI 排程", "Cloud AI routines", lambda e: _routines_stamp(), 2),
    "after": ("財報後解讀（雲端 AI）", "Post-earnings notes", lambda e: _feed_stamp("site_after"), 2),
    "preview": ("財報前瞻（雲端 AI）", "Earnings previews", lambda e: _feed_stamp("site_preview"), 2),
    "sessions": ("美股時段快報（雲端 AI）", "US session notes", lambda e: (_feed_stamp("site_sessions")[0], _sessions_day()), 4),
    "forecast": ("一個月預判（雲端 AI）", "One-month calls", lambda e: _feed_stamp("site_forecast"), 5),
    "twforecast": ("台灣總經展望（AI 依官方資料撰寫）", "Taiwan outlook", lambda e: _feed_stamp("site_twforecast"), 14),
    "afterall": ("財報判讀補寫（雲端 AI）", "Earnings reads", lambda e: _feed_stamp("site_after", "load_all"), 3),
    "longhist": ("人類與市場長歷史（AI 整理）", "Long history", lambda e: _feed_stamp("site_longhist"), 0),
    "bondread": ("債市深度判讀（雲端 AI）", "Bond read", lambda e: _feed_stamp("site_bondread"), 3),
    "voice": ("每日總經語音（雲端 AI）", "Daily macro audio", lambda e: _feed_stamp("site_forecast", "voice"), 3),
    "learn": ("每日學習筆記（雲端 AI）", "Daily notes", lambda e: _feed_stamp("site_learn"), 2),
    "deep": ("每日深度研判（雲端 AI）", "Daily deep read", lambda e: _feed_stamp("site_deep"), 4),
    "twnote": ("台灣每月筆記（雲端 AI）", "Taiwan monthly note", lambda e: (None, _feed_updated("site_twmacro", "load_note")), 35),
    "indnote": ("每週產業筆記（雲端 AI）", "Weekly industry note", lambda e: (None, _feed_updated("site_indnote", "load_note")), 9),
    "refund": ("財政部再融資", "Treasury refunding", lambda e: (_ts(_stab_ts("refunding")), _stab_date("refunding")), 100),
    "funding": ("紐約聯準會 SOFR", "NY Fed SOFR", lambda e: (_ts(_stab_ts("sofr")), _stab_date("sofr")), 4),
    "cftc": ("CFTC 持倉", "CFTC positions", lambda e: (_ts(_stab_ts("cftc")), _stab_date("cftc")), 14),   # Tuesday data, released Friday; a federal holiday pushes it to Monday (11-03 data still newest on 11-16)
    "fund": ("SEC 財報（XBRL）", "SEC XBRL", lambda e: (_ts(_fund_ts()), _stab_date("ai")), 120),
    "ff49": ("產業歷史（Ken French，每月更新）", "Ken French industries", lambda e: (_ts(_bub_ts("ts_check")), _bub_end()), 75),
    "baa": ("穆迪公司債利差（FRED，每月）", "Moody's Baa−Aaa", lambda e: (_ts(_bub_ts("ts_check")), _bub_credit_month()), 75),
    "cftc_eq": ("CFTC 股指期貨持倉（每週）", "CFTC equity futures", lambda e: (_ts(_bub_ts("ts_check")), _bub_cftc_date()), 14),   # same weekly CFTC schedule
    "nowcast": ("FRED CPI／PPI／PCE／ADP／初領／GDPNow", "FRED nowcast inputs", lambda e: (_ts(_ncd("ts")), _ncd_date()), 14),
    "rel": ("FRED 發布日程", "FRED release dates", lambda e: (_ts(_rel_ts()), None), 0),
    "ofr": ("OFR 金融壓力指數（每日）", "OFR FSI", lambda e: (_ts(_trm("ts_check")), _trm_date("fsi")), 7),
    "custody": ("紐約聯準會託管美債（每週）", "Fed custody holdings", lambda e: (_ts(_trm("ts_check")), _trm_date("custody")), 14),
    "swpt": ("FRED 換匯額度／GDPNow", "FRED SWPT / GDPNOW", lambda e: (_ts(_trm("ts_check")), _trm_date("swaps")), 14),
    "jpy": ("日圓匯率＋CFTC 日圓部位", "Yen and CFTC", lambda e: (_ts(_trm("ts_check")), _trm_date("jpy")), 10),
    "polls": ("VoteHub 民調彙整", "VoteHub polls", lambda e: _polls(), 45),
    "gemini": ("Gemini 排程回答（Google 文件）", "Gemini scheduled answers", lambda e: _gemini(), 3),
    "ldi": ("英國央行與歐洲央行長天期公債", "BoE / ECB long yields", lambda e: _ldi(), 7),
    "aiproj": ("AI 資料中心專案清單（官方公告）", "AI data-center projects", lambda e: _aiproj(), 120),
    "openailinks": ("OpenAI 依賴地圖（SEC 原文）", "OpenAI dependency map", lambda e: _handjson("site_openai_links"), 120),
    "nvdalinks": ("輝達依賴地圖（SEC 原文）", "NVIDIA dependency map", lambda e: _handjson("site_nvda_links"), 120),
    "stablecoin": ("DefiLlama 穩定幣", "DefiLlama stablecoins", lambda e: _stablecoin(), 3),
    "fdic": ("FDIC 倒閉銀行名單", "FDIC failed banks", lambda e: _fdic(), 3),
    "freight": ("上海航運交易所 SCFI 綜合指數", "Shanghai Shipping Exchange SCFI", lambda e: _freight(), 10),
    "memspot": ("DRAMeXchange 記憶體現貨價", "DRAMeXchange memory spot prices", lambda e: _memspot(), 5),
    "respress": ("TrendForce 新聞稿列表", "TrendForce press releases", lambda e: _respress(), 21),
    "fedreg": ("美國聯邦公報（總統文件、出口管制、301 關稅）", "Federal Register", lambda e: _fedreg(), 30),
    "fedspeech": ("聯準會理事與達拉斯聯準會總裁演講、行事曆＋財政部 2 年期殖利率", "Fed Board + Dallas Fed speeches & calendar + Treasury 2y", lambda e: _fedspeech(), 45),
    "fiscal": ("GovInfo 撥款法律原文＋財政部每日報表（債務上限）", "GovInfo laws + Daily Treasury Statement", lambda e: _fiscal(), 5),
    "forced": ("Yahoo 日線（指數成交量、趨勢）＋聯準會金融帳 Z.1", "Yahoo daily + Fed Z.1", lambda e: _forced(), 4),
    "korea": ("韓國關稅廳出口快報", "Korea Customs Service", lambda e: _korea(), 15),
    "china": ("FRED（OECD 中國貿易）＋IMF 世界經濟展望＋Yahoo 行情", "FRED / IMF WEO / Yahoo", lambda e: _china(), 5),
    "cnpmi": ("中國國家統計局 PMI 新聞稿", "NBS China PMI release", lambda e: _cnpmi(), 36),   # monthly; February's comes out on 3/1
    "rulings": ("最高法院判決頁＋SEC／CFTC／司法部新聞稿", "Supreme Court + SEC / CFTC / DOJ releases", lambda e: _rulings(), 30),
    "xcal": ("紐約證交所規則＋證交所市場開休市日期", "NYSE rules + TWSE holiday schedule", lambda e: _xcal(), 30),
    "distress": ("SEC 財報（資產負債與獲利，企業危機雷達用）", "SEC filings (balance sheet, earnings)", lambda e: _corpfund(), 130),   # 11-30: same cache as corpfund
    "corpfund": ("SEC 財報（債務到期表、股數、買回、增資文件）", "SEC filings (maturities, shares, buybacks)", lambda e: _corpfund(), 130),   # quarterly filings: the period end is weeks old by design
    "ports": ("IMF PortWatch 航道船隻數", "IMF PortWatch chokepoints", lambda e: _chokepoints(), 14),
    "twfuel": ("中油每週牌價", "CPC weekly pump prices", lambda e: _twfuel(), 10),
    "twbank": ("金管會銀行局（逾放、資產品質、土地放款）", "Taiwan Banking Bureau", lambda e: _twbank(), 150),
    # PMI posts on the 1st working day of the next month, unemployment ~the 22nd: a month-end data date is at most ~52 days old
    "twpulse": ("國發會 PMI／主計總處失業率", "NDC PMI / DGBAS unemployment", lambda e: _twpulse(), 60),
    "twcash": ("中央銀行證券劃撥存款", "CBC brokerage deposits", lambda e: _twcash(), 60),      # month M is out ~the 23rd of M+1: up to 53 days old just before the next one
    "twbubble": ("臺灣證券交易所（成交、當沖、融資、本益比）", "TWSE trading / day-trade / margin / valuation", lambda e: _twbubble(), 12),
    "twdesk": ("證交所／櫃買 OpenAPI（除權息、處置股）＋ ETF 規模", "TWSE / TPEx OpenAPI desk data", lambda e: _twdesk(), 5),
    "fsr": ("OFR 避險基金、紐約聯準會家庭貸款、FDIC 銀行（季資料）", "OFR / NY Fed / FDIC quarterly", lambda e: _fsr(), 200),
    "ecb": ("歐洲央行 CISS＋各國公債（FRED 月資料）", "ECB CISS / FRED", lambda e: (_ts(_ead("ts_check")), _ead_date()), 7),
    "country": ("歐洲央行參考匯率、Yahoo 國家 ETF、國際貨幣基金、世界銀行、FRED 外匯存底", "ECB / Yahoo / IMF / World Bank / FRED", lambda e: _country(), 6),
    "capexq": ("SEC 季報（資本支出／營收）", "SEC quarterly", lambda e: (_ts(_cxl("ts")), None), 0),
    "stockchk": ("SEC 季報＋每週股價（個股體檢）", "SEC filings + weekly prices", lambda e: (_ts(_sck("ts")), None), 0),
    "fundgl": ("財報（SEC／FinMind／Yahoo 年報）", "Filings (SEC / FinMind / Yahoo)", lambda e: (_ts(_fgl("ts")), None), 0),
    "ipo": ("IPO 申報（SEC／證交所／櫃買）", "IPO filings (SEC / TWSE / TPEx)", lambda e: (_ts(_ipo("ts")), _d((_ipo("us") or {}).get("disc_to"))), 3),
    "estrev": ("分析師獲利預估（Nasdaq／Alpha Vantage）", "Analyst EPS estimates (Nasdaq / Alpha Vantage)", lambda e: (_ts(_erv("ts")), _d(_erv("asof"))), 4),
    "evreact": ("Nasdaq 經濟日曆歷史", "Nasdaq calendar history", lambda e: (_ts(_evr("ts")), _d(_evr("asof"))), 45),
    "twfoi": ("外資台指期部位（FinMind）", "TAIFEX foreign OI", lambda e: (_ts(_twf("ts_check")), _twf_date()), 5),
    "observer": ("獨立 AI 觀察員", "AI observer", lambda e: (_ts(_stab_ts("ai_view")), _obs_date()), 4),
    "cover": ("覆蓋盤點", "Coverage audit", lambda e: (_ts(_stab_ts("coverage")), _cover_date()), 40),
    "twirs": ("公開資訊觀測站法說會一覽表＋每月營收", "MOPS investor conferences + monthly revenue", lambda e: _twirs(), 45),
    "twfin": ("公開資訊觀測站季報（綜合損益表，單季由累計數相減）", "MOPS quarterly results", lambda e: _twfin(), 190),   # Q3 stays the newest until the annual report (03-31)
    "twchips": ("證交所 OpenAPI 董監持股與質押（每月）", "TWSE insider holdings & pledges", lambda e: _twchips(), 75),
    "twafter": ("每日排程寫的台股財報解讀", "Daily Taiwan earnings reads", lambda e: _twafter(), 10),
    "model": ("模型體檢", "Model check", lambda e: (_ts(_g(e, "_quality_ts")) or _ts(_g(e, "lab", "ts")) or _ts(_g(e, "recompute_ts")), None), 0),
}

TAB_DEFAULT: Dict[str, List[str]] = {
    "overview": ["px", "ssi"], "premarket": ["px"], "tw_ai": ["twmacro"], "tw_desk": ["twdesk"], "tw_bonds": ["twmacro"], "tw_credit": ["twmacro"], "tw_econ": ["twmacro"], "tw_money": ["twmacro", "tw"], "tw_life": ["twmacro"], "tw_etf": ["twetf", "tw"], "outlook": ["ssi", "px"], "portfolio": ["px"], "scores": ["stocks"], "signals": ["stocks"],
    "intel": ["stocks", "sec"], "econ": ["econ"], "tech": ["earnings"], "growth": ["earnings", "stocks"], "themes": ["stocks"],
    "industry": ["sec", "fred"], "mood": ["px"], "risk": ["ssi"], "flows": ["options"], "forced": ["forced"], "gurus": ["gurus"], "bonds": ["fred", "px"],
    "rotation": ["px"], "energy": ["px", "fred"], "crisis": ["ssi"], "valuation": ["fred", "px"], "markets": ["px"], "taiwan": ["tw", "taiwan"],
    "news": ["news"], "history": ["ssi"], "entry": ["px", "ssi"], "gbonds": ["fred"], "jgb": ["fred"], "ebonds": ["fred"], "wbonds": ["fred"], "cbonds": ["fred"],
    "cb_us": ["fred"], "cb_eu": ["fred"], "cb_em": ["fred"], "inputs": ["px", "fred"], "ai": ["px"], "stability": ["funding"],
    "tw_earn": ["twirs"],
}
CARD: Dict[str, List[str]] = {
    "sec_premarket": ["px"], "sec_focus": ["px", "fedwatch", "econ"], "sec_vix_hot": ["px"], "sec_vix_explain": ["px"],
    "sec_econ_mini": ["econ"], "sec_fg_mini": ["px", "crypto"], "sec_scores_mini": ["stocks"], "sec_trends": ["px"],
    "sec_ssi": ["ssi"], "sec_radar": ["ssi"], "sec_odds": ["ssi"],
    "sec_ai_entry": ["px", "ssi", "ofr"], "sec_cool_check": ["px", "ssi", "ofr"], "sec_cool_history": ["px"], "sec_bull_env": ["px", "fred", "canary"],
    "sec_cheap": ["fred", "px"], "sec_phased": ["px"], "sec_marks": ["fullmkt"], "sec_gb_brief": ["fred", "bondflows"], "sec_gb_sovereign": ["fred"],
    "sec_gb_corp": ["fred"], "sec_gb_flows": ["bondflows"], "sec_etf_flows": ["etf_flows"], "sec_gb_rotation": ["fred", "px", "bondflows"], "sec_gb_tic": ["bondflows"], "sec_gb_mof": ["bondflows"],
    "sec_gb_jgb": ["jgb"], "sec_gb_europe": ["fred"], "sec_cb_brief": ["fred"], "sec_cb_us": ["fred"], "sec_cb_eu": ["fred"], "sec_cb_em": ["fred"],
    "sec_tw_brief": ["twmacro"], "sec_tw_calendar": ["twmacro"], "sec_tw_gov": ["twmacro", "fred"], "sec_tw_corp": ["twmacro"], "sec_tw_econ": ["twmacro"], "sec_tw_pulse": ["twpulse"],
    "sec_tw_money": ["twmacro", "tw"], "sec_tw_bank": ["twbank"], "sec_tw_bubble": ["twbubble", "twcash"], "sec_tw_flowcal": ["twdesk", "twetf"], "sec_tw_valband": ["twdesk", "twbubble"], "sec_tw_revheat": ["twdesk"], "sec_calib": ["twforecast"], "sec_tw_regime": ["twbubble", "twmacro"], "sec_tw_forecast": ["twforecast"], "sec_tw_life": ["twmacro"],
    "sec_fomc": ["fedwatch", "econ"], "sec_fomc_drift": ["px", "econ"], "sec_event_react": ["evreact", "px", "tw"], "sec_est_rev": ["estrev"], "sec_econ_week": ["econ"], "sec_nowcast": ["econ", "nowcast"], "sec_rule_sim": ["stocks"], "sec_econ_list": ["econ"],
    "sec_canary": ["canary"], "sec_macro": ["fred"], "sec_quality": ["model"], "sec_regime_split": ["model"], "sec_model_health": ["model"], "sec_analogs": ["fred", "px"],
    "sec_sector_brief": ["px", "fred", "earnings"], "sec_sector_table": ["px", "fred", "earnings"],
    "sec_bottom": ["px", "crypto"], "sec_crisis_track": ["ssi", "px"], "sec_credit_health": ["px", "sec"], "sec_ebp": ["fedres"], "sec_research_feed": ["feed"], "sec_st_brief": ["refund", "funding", "cftc"], "sec_st_refunding": ["refund", "fred"], "sec_st_funding": ["funding", "fred"], "sec_st_basis": ["cftc"], "sec_st_ldi": ["ldi", "fred", "jgb"], "sec_st_fsr": ["fsr", "fred"], "sec_st_sloos": ["fred"], "sec_dots": ["sec", "fedreg"], "sec_gemini": ["gemini"], "sec_migration_polls": ["fred", "polls"], "sec_st_ai": ["fund"], "sec_st_coverage": ["cover"], "sec_tr_fsi": ["ofr", "px"], "sec_ai_observer": ["observer"], "sec_tw_foi": ["twfoi", "tw"], "sec_vix_term": ["px"], "sec_nh_nl": ["stocks", "px"], "sec_tr_custody": ["custody"], "sec_tr_dollar": ["swpt"], "sec_tr_yen": ["jpy", "px"], "sec_ai_cross": ["px", "ssi"], "sec_ai_brief": ["px", "ssi"], "sec_ai_score": ["px"], "sec_ai_heat": ["px", "fred", "fedres"], "sec_ai_bubble": ["ff49", "baa", "px"], "sec_ai_chain": ["stocks", "px", "ff49"], "sec_ai_capex": ["capexq"], "sec_stock_check": ["stockchk"], "sec_fund_trend": ["fundgl"], "sec_ipo": ["ipo"], "sec_drop_check": ["fundgl", "px"], "sec_crisis": ["px"], "sec_timemachine": ["ssi"], "sec_dual": ["ssi", "px", "fred", "ofr"], "sec_europe": ["ecb", "px"], "sec_asia": ["px"], "sec_country": ["country", "px"], "sec_event_clock": ["rel", "econ", "px"], "sec_ai_elephant": ["cftc_eq"], "sec_ai_intro": ["px"], "sec_ai_turb": ["px"], "sec_ai_flock": ["px"], "sec_ai_quake": ["px"], "sec_ai_analog": ["px"], "sec_research_now": ["ssi", "fedres", "fred"], "sec_mpd": ["fedres"], "sec_vulnerability": ["fred", "fedres"], "sec_credit_rates": ["fred", "px"], "sec_distress": ["distress", "sec"], "sec_ai_ledger": ["fund"], "sec_transmission": ["fund", "ssi", "px"], "sec_themes_health": ["fund"], "sec_company_health": ["fund"], "sec_shock": ["ssi"], "sec_playbook_breaks": ["ssi", "px"],
    "sec_gamma": ["options"], "sec_darkpool": ["darkpool"], "sec_positioning": ["crypto", "px"],
    "sec_gurus": ["gurus"], "sec_insiders": ["insiders"], "sec_rates_radar": ["fred", "px"], "sec_bonds": ["fred", "treasury"],
    "sec_news": ["news"], "sec_calendar": ["calendar"], "sec_news_digest": ["news"], "sec_street": ["street"],
    "sec_fg": ["px", "crypto"], "sec_link": ["tw", "px"], "sec_taiwan": ["tw", "taiwan"], "sec_taiwan_trends": ["tw"],
    "sec_signal_scorecard": ["stocks"], "sec_earn_moves": ["earnings", "stocks"], "sec_analyst": ["earnings"],
    "sec_dividends": ["stocks"], "sec_filings": ["sec"], "sec_rev_exposure": ["sec"],
    "sec_earn_after": ["after"], "sec_earn_after_us": ["after"], "sec_earn_all": ["afterall"], "sec_longhist": ["longhist"], "sec_earn_preview": ["preview"], "sec_learn": ["learn"], "sec_deep": ["deep"], "sec_sessions": ["sessions"], "sec_macro_voice": ["voice"], "sec_bond_read": ["bondread"], "sec_forecast": ["forecast"], "sec_human": ["fred"],
    "sec_changes": ["px", "ssi", "canary", "fred"], "sec_track_record": ["preview", "model", "earnings"], "sec_routine_health": ["routines"],
    "sec_tw_note": ["twnote"], "sec_industry_note": ["indnote"],
    "sec_tw_rev": ["earnings"], "sec_us_read": ["earnings"], "sec_earn_cal": ["earnings"], "sec_earn_verdict": ["earnings"], "sec_latest_reports": ["earnings"],
}
NONE = {"sec_research", "sec_research_status", "sec_research_points", "sec_fees", "sec_terms", "sec_privacy", "sec_explainer", "sec_sizing", "sec_entry_links", "sec_research_bonds", "sec_today_slot", "sec_more_slot"}   # static content
LIVE = {"sec_lookup", "sec_watch", "sec_intraday", "sec_tw_live", "sec_ext_gaps", "sec_news_live", "sec_tracker", "sec_event_board"}
MAX_AGE_H = {"fund": 9 * 24, "capexq": 9 * 24, "stockchk": 9 * 24, "fundgl": 9 * 24}      # refreshed weekly by design                                    # fetched in the viewer's browser when the page opens


MAX_AGE_H.update({k: 24 * (SOURCES[k][3] + 1) for k in ("after", "preview", "sessions", "forecast", "bondread", "voice", "afterall", "learn", "deep")})
MAX_AGE_H["sessions"] = 72                 # run time still ages as before (2-day lag); only the data date moved to the US day
# 12-22: 財報後解讀 showed ⚠ 偏舊 on Mon/Tue of a holiday week (last write Fri 07:11) while the routine ran daily and had
# nothing new to read — site_routines already calls that 「已跟上」 (every SEC results release has a read).  Same rule here,
# capped at IDLE_MAX_H so a routine that stopped AND a release feed that also stopped still turns ⚠ within a week.
IDLE_MAX_H = 7 * 24
IDLE_OK = {"after", "afterall", "preview", "sessions"}      # 12-27: same class — 總表 reads the same file, 財報前瞻 has its own idle rule (preview_idle)


def sessions_idle(day: Optional[str], now: Optional[float] = None) -> bool:
    """12-28: Thursday close + Christmas + weekend = 76 h without a US session, and the session notes read 偏舊.  They are up to
    date while no New York session has opened (09:30) after the day they describe."""
    from wsb.data.exchange_cal import us_open
    if not day:
        return False
    t = datetime.fromtimestamp(time.time() if now is None else now, ZoneInfo("America/New_York"))
    d = date.fromisoformat(day[:10]) + timedelta(days=1)
    while d < t.date() or (d == t.date() and (t.hour, t.minute) >= (9, 30)):
        if us_open(d):
            return False
        d += timedelta(days=1)
    return True


def _idle_ok(k: str) -> bool:
    try:
        if k == "sessions":
            return sessions_idle(_sessions_day())
        from tools import site_routines as R
        return bool(R.preview_idle() if k == "preview" else R.caught_up(R.FEED_DIR) or R.after_quiet())
    except Exception:  # noqa: BLE001
        return False


def _quiet(k: str) -> bool:
    """12-30: the 7-day cap ran out in the holiday gap.  With the earnings calendar as proof that nobody reported, no cap here
    (site_routines.QUIET_MAX_D ends it after 21 days)."""
    if k not in ("after", "afterall"):
        return False
    from tools import site_routines as R
    return R.after_quiet() is True


MAX_AGE_H["rel"] = 8 * 24            # refreshed weekly by design
MAX_AGE_H["xcal"] = 8 * 24            # holiday calendars: wsb/data/exchange_cal.TTL is 7 days (11-17: flagged 偏舊 5 days a week)
MAX_AGE_H["twfin"] = 10 * 24             # 11-29: quarterly results; the PC relay re-reads them when filings change, not daily
MAX_AGE_H["longhist"] = 24 * 3650          # researched history: its age is not a fault
MAX_AGE_H["twforecast"] = 24 * 4           # 11-30: Mon–Fri 15:50 routine — Fri/Sat edition → Mon 15:50 is ≥ 72 h every weekend.
                                           # A missed weekday run is caught by site_routines.SCHED (🟡 晚了), not by this stamp.
MAX_AGE_H["aiproj"] = 24 * 14              # 11-30: hand-curated list (research_feed/ai_projects.json), no daily fetch;
                                           # the 120-day data-date lag in SOURCES is its real staleness guard.
MAX_AGE_H["darkpool"] = 24 * 5             # 11-23: its check time is the archive mtime, which moves only when FINRA posts a new
                                           # trading day (Fri file → Sat 07:00, Mon file → Tue 07:00 TPE = 72 h, +1 day per holiday,
                                           # Thanksgiving week). A real failure still trips the 7-day data-date lag.


CARD.update({                               # cards that had fallen back to their tab's sources (11-08 audit)
    "sec_outlook_hero": ["ssi", "fred", "px"], "sec_outlook_dims": ["ssi", "fred", "px"], "sec_outlook_mini": ["ssi", "fred", "px"],
    "sec_intel": ["news", "px", "ssi"], "sec_real_economy": ["fred", "sec"], "sec_energy_chain": ["px", "fred", "twfuel"], "sec_chokepoints": ["ports", "px"], "sec_fed_speeches": ["fedspeech", "fred"], "sec_fiscal": ["fiscal"], "sec_index_events": ["forced"], "sec_mech_funds": ["forced"], "sec_rebalance": ["forced", "px"], "sec_exchange_cal": ["xcal"], "sec_korea_exports": ["korea"], "sec_china": ["china", "cnpmi"], "sec_rulings": ["rulings", "px"], "sec_maturity_wall": ["corpfund", "fred"], "sec_share_supply": ["corpfund"], "sec_fed_register": ["fedreg", "px"], "sec_research_press": ["respress", "px"], "sec_mem_spot": ["memspot"], "sec_freight": ["freight", "px"], "sec_ai_projects": ["aiproj"], "sec_macro_map": ["fred", "px"], "sec_policy_calendar": ["fedreg"], "sec_rate_pressure": ["fred", "px"],
})


# 11-29: the 台股財報 page's cards fell back to 「說明／工具」 (no tab default), and STCHP.sec_tw_forecast (財測達成) shares its
# name with the 台灣總經展望 card, so it showed that routine's time.  "tab::fname" wins over the plain name.
CARD.update({"sec_openai_links": ["openailinks"], "tw_earn::sec_tw_cashflow": ["twfin"], "sec_nvda_links": ["nvdalinks"], "sec_stablecoins": ["stablecoin", "px"],
             "sec_bank_chain": ["funding", "fdic", "fred", "px"]})    # 12-06: new cards had fallen back to their tab's sources
MAX_AGE_H.update({"openailinks": 24 * 14, "nvdalinks": 24 * 14})
CARD.update({"tw_earn::sec_tw_earn_preview": ["twirs"], "tw_earn::sec_tw_earn_verdict": ["twirs", "twfin", "fullmkt"],
             "tw_earn::sec_tw_earn_after": ["twafter"], "tw_earn::sec_tw_quarter": ["twfin"], "tw_earn::sec_tw_qall": ["twfin"],
             "tw_earn::sec_tw_forecast": ["twfin"], "tw_earn::sec_tw_pledge": ["twchips"]})


def _hkjp(part: str):
    """12-16: 港股・日股 page.  part = 'hk' (latest southbound day), 'jp' (latest JPX week end), 'boj' (schedule page)."""
    try:
        from wsb.data import hkjp as H
        d = H.load()
    except Exception:  # noqa: BLE001
        return None, None
    if part == "hk":
        return _ts(d.get("hk_ts")), max(d.get("hk") or {"": 0}) or None
    if part == "jp":
        jp = d.get("jp") or {}
        return _ts(d.get("jp_ts")), (jp[max(jp)].get("end") if jp else None)
    return _ts(d.get("boj_ts")), None


def _short_int():
    try:
        from wsb.data import short_interest as SI
        d = SI.load()
    except Exception:  # noqa: BLE001
        return None, None
    # 12-18: 'ts' moves only when a new settlement arrives (twice a month), so the 24 h check age went stale between
    # releases although the PC asked FINRA every 6 h.  'checked' is set only when every candidate answered cleanly.
    return _ts(max(float(d.get("ts") or 0), float(d.get("checked") or 0)) or None), d.get("settle")


def _house_votes():
    try:
        from wsb.data import house_votes as HV
        d = HV.load()
    except Exception:  # noqa: BLE001
        return None, None
    v = d.get("votes") or []
    return _ts(d.get("ts")), (v[0].get("date") if v else None)


SOURCES.update({
    "hksouth": ("港交所滬深港通每日統計", "HKEX Stock Connect daily statistics", lambda e: _hkjp("hk"), 5),      # holidays: Christmas/New Year
    "jpxinv": ("JPX 投資部門別週報", "JPX trading by investor type (weekly)", lambda e: _hkjp("jp"), 14),     # posted the Thursday after the week
    "bojsched": ("日銀會議日程", "BOJ meeting schedule", lambda e: _hkjp("boj"), 0),
    "shortint": ("FINRA 空單餘額", "FINRA short interest", lambda e: _short_int(), 30),                     # twice a month, ~8 business days late
    "housevotes": ("眾議院官方表決紀錄", "House Clerk roll calls", lambda e: _house_votes(), 0),            # recess: no votes is not staleness
})
MAX_AGE_H.update({"hksouth": 24, "jpxinv": 24, "bojsched": 24 * 3, "shortint": 24, "housevotes": 6})
CARD.update({"sec_hk_southbound": ["hksouth"], "sec_jp_investors": ["jpxinv"], "sec_boj": ["bojsched", "jgb", "fred"],
             "sec_short_interest": ["shortint"], "sec_votes": ["housevotes", "px"]})     # 12-16: 港股・日股 page, short interest, House votes


def _implied():
    try:
        from wsb.analytics import implied_dist as ID
        d = ID.load()
    except Exception:  # noqa: BLE001
        return None, None
    spx = (d.get("u") or {}).get("_SPX") or {}
    return _ts(d.get("ts")), (spx.get("asof") or "")[:10] or None


SOURCES.update({"impdist": ("Cboe 選擇權延遲報價", "Cboe delayed option quotes", lambda e: _implied(), 4)})   # 12-17: Friday quotes read on a Taipei Monday + a holiday

def _mpd_date() -> Optional[str]:
    return ((_fedres().get("mpd") or {}).get("sp6m") or [[None]])[-1][0]


# 12-21: the Minneapolis Fed card shared "fedres" (40-day lag, sized for the monthly EBP) and its own max(), so weekly MPD data
# stuck at 11-18 (the Fed's whole CSV stopped there) showed no ⚠ after 33 days.  Its own source: weekly + holiday slack.
SOURCES.update({"mpd": ("明尼亞波利斯聯準銀行選擇權機率", "Minneapolis Fed market-based probabilities",
                        lambda e: (_ts(_fedres().get("ts")), _mpd_date()), 14)})
CARD.update({"sec_mpd": ["mpd"]})

MAX_AGE_H.update({"impdist": 6})
CARD.update({"sec_implied": ["impdist", "px"], "sec_scenarios": ["px", "ssi", "impdist"], "sec_earn_odds": ["options", "px"],
             "sec_event_odds": ["impdist", "px"]})


def _txo():
    try:
        from wsb.analytics import txo_implied as TX
        d = TX.load()
    except Exception:  # noqa: BLE001
        return None, None
    return _ts(d.get("ts")), d.get("day") or None


SOURCES.update({"txo": ("期交所選擇權每日行情（家裡電腦接力）", "TAIFEX daily option report (PC relay)", lambda e: _txo(), 5)})  # Lunar New Year
MAX_AGE_H.update({"txo": 12})
CARD.update({"sec_txo": ["txo", "tw"], "sec_vix_signal": ["px", "impdist"]})       # 12-19
CARD.update({"sec_fc_ensemble": ["px", "fred", "ssi", "impdist"], "sec_fc_analog": ["px", "fred"],     # 12-21 預測中心
             "sec_fc_taylor": ["fred", "fedwatch"], "sec_fc_ust_fair": ["fred"]})


def sources_for(fname: str, tab: str) -> List[str]:
    if fname in NONE or fname in LIVE:
        return []
    return CARD.get(f"{tab}::{fname}") or CARD.get(fname) or TAB_DEFAULT.get(tab, [])


def system_stamp(now: float) -> str:
    """For cards whose content does not come from a feed (explanations, terms, tools): when the page was built."""
    when = datetime.fromtimestamp(now, TPE).strftime("%m-%d %H:%M")
    return (f'<p class="upd" title="{esc("這張卡的內容不隨行情變動；時間是網站最後一次重新產生的時間")}">🕒 {T("說明／工具，不隨行情變動・網站產生", "Static content · built")} {when}'
            f' <span class="ago" data-ts="{int(now)}"></span></p>')


LIVE_TEXT = {"sec_news_live": "即時：打開頁面時抓最新新聞，之後每 5 分鐘自動更新"}   # 11-29: the news card said 「報價」 and showed no time


def live_stamp(fname: str = "") -> str:
    """Live cards fetch in the browser; the card's own script writes the fetch time into .lvupd (blank until it loads)."""
    txt = LIVE_TEXT.get(fname, "即時：每次打開頁面時向報價服務抓取（Cloudflare 版），報價約有數分鐘延遲")
    return f'<p class="upd">🕒 {T(txt, "Live: fetched when the page opens (Cloudflare site)")}<span class="lvupd"></span></p>'


def pending_stamp(tips) -> str:
    return (f'<p class="upd old" title="{esc("；".join(tips))}">🕒 {T("尚未取得資料", "No data yet")}'
            f'<span class="updd">{T("（" + "；".join(tips) + "）", "")}</span></p>')


# cards whose sources update on different clocks (daily / weekly / monthly): list each source's last check visibly
DETAIL = {"sec_europe", "sec_tw_foi", "sec_tr_fsi", "sec_tr_custody", "sec_tr_yen", "sec_event_clock", "sec_ai_bubble", "sec_ai_elephant", "sec_st_brief", "sec_st_refunding", "sec_st_funding", "sec_st_basis", "sec_st_ldi", "sec_st_fsr", "sec_st_sloos", "sec_st_ai", "sec_st_coverage"}


def stamp(eng, fname: str, tab: str, now: Optional[float] = None) -> str:
    keys = sources_for(fname, tab)
    now = now or time.time()
    if fname in LIVE:
        return live_stamp(fname)
    if not keys:
        return system_stamp(now)
    try:
        from wsb.data.econcal import us_today
        today = us_today()
    except Exception:  # noqa: BLE001
        today = date.today()
    fetched, dates, old, tips = [], [], False, []
    for k in keys:
        if k not in SOURCES:
            continue
        zh, en, get, lag = SOURCES[k]
        try:
            ts, d = get(eng)
        except Exception:  # noqa: BLE001
            ts, d = None, None
        if ts:
            fetched.append(ts)
        if d:
            dates.append(d)
            if lag and _as_day(d) < (today - timedelta(days=lag)).isoformat() and not (
                    k in IDLE_OK and _as_day(d) >= (today - timedelta(hours=IDLE_MAX_H)).isoformat() and _idle_ok(k)) and not _quiet(k):
                old = True
        if ts and now - ts > MAX_AGE_H.get(k, 36) * 3600 and not (k in IDLE_OK and now - ts < IDLE_MAX_H * 3600 and _idle_ok(k)) and not _quiet(k):
            old = True
        w = datetime.fromtimestamp(ts, TPE).strftime("%m-%d %H:%M") if ts else "—"
        tips.append(f"{zh} 檢查 {w}" + ((f"・資料月 {d}" if len(d) == 7 else f"・資料日 {d}") if d else ""))
    if not fetched and not dates:
        return pending_stamp(tips)                    # it has sources but none has reported yet: say so, not the build time
    ts = min(fetched) if fetched else None
    d = max(dates, key=_as_day) if dates else None
    when = datetime.fromtimestamp(ts, TPE).strftime("%m-%d %H:%M") if ts else None
    # a date-only source never claims "最後更新" (it may be a partial pass) — it says the time is not given (11-17)
    parts = ([f'{T("最後更新", "Updated")} {when}'] if when else []) + ([(f'{T("資料月", "data month")} {esc(d)}' if len(d) == 7 else f'{T("資料日", "data")} {esc(d[5:])}')] if d else [])         + ([T("（來源只標日期）", " (date only)")] if d and not when else [])
    txt = "🕒 " + "・".join(parts)
    if fname in DETAIL and tips:
        txt += f'<span class="updd">{T("（各來源最後檢查：" + "；".join(tips) + "）", "")}</span>'
    ago = f' <span class="ago" data-ts="{int(ts)}"></span>' if ts else ""
    return (f'<p class="upd{" old" if old else ""}" title="{esc("；".join(tips))}">{txt}{ago}'
            + (f' <b>⚠ {T("資料偏舊", "stale")}</b>' if old else "") + "</p>")


def inject(html: str, st: str) -> str:
    """Put the stamp right under each card's title (every card a section returned); a card without a title gets it first."""
    if not st:
        return html
    import re
    starts = [m.start() for m in re.finditer(r'<section\b[^>]*\bclass="card', html)]     # id="…" may come before class
    out, i = [], 0
    for n, j in enumerate(starts):
        k = html.find("</h2>", j)
        nxt = starts[n + 1] if n + 1 < len(starts) else -1
        if k < 0 or (0 <= nxt < k):                    # no title in this card: right after its opening tag
            k = html.find(">", j)
            if k < 0:
                continue
            out.append(html[i:k + 1] + st)
            i = k + 1
            continue
        k += len("</h2>")
        out.append(html[i:k] + st)
        i = k
    out.append(html[i:])
    return "".join(out)


CSS = (".upd{font-size:11.5px;color:var(--tx2,#8a8f98);margin:-4px 0 8px}.updd{display:block;margin-top:2px;line-height:1.5}.upd.old{color:#e8a33d}.upd.old b{font-weight:700}"
       ".upd .ago{opacity:.8}")
JS = r"""
(function(){function f(){var n=Date.now()/1e3;document.querySelectorAll('.upd .ago').forEach(function(s){var a=n-(+s.dataset.ts);if(!(a>=0))return;
var en=document.documentElement.lang==='en';var t=a<90?(en?'just now':'剛剛'):a<5400?Math.round(a/60)+(en?' min ago':' 分鐘前'):a<172800?Math.round(a/3600)+(en?' h ago':' 小時前'):Math.round(a/86400)+(en?' d ago':' 天前');
s.textContent='（'+t+'）';});}f();setInterval(f,60000);})();
"""


def _daytrade():
    """當沖情報 (12-19 audit: its cards had no source and said 「不隨行情變動」, so a stuck scan could never turn orange).
    Run time = the scan pass; data day = the OLDEST market's newest session in the backtest ledger (only real bars add one)."""
    try:
        from wsb.daytrade import public as PB
        st = PB.load()
    except Exception:  # noqa: BLE001
        return None, None
    ts = None
    try:
        t = datetime.fromisoformat(str(st.get("ts") or ""))
        ts = (t if t.tzinfo else t.replace(tzinfo=TPE)).timestamp()
    except ValueError:
        pass
    last = [max(v["days"]) for v in (st.get("ledger") or {}).values() if isinstance(v, dict) and v.get("days")]
    return ts, (min(last) if last else None)


def _congress():
    try:
        from wsb.daytrade import public as PB
        from wsb.data import congress_ptr as CG
        st = CG.load_state(PB._path("econ_congress.json")) or {}
    except Exception:  # noqa: BLE001
        return None, None
    filed = [str(v.get("filed") or "") for v in (st.get("filings") or {}).values() if isinstance(v, dict)]
    filed = [f for f in filed if len(f) == 10]
    return _ts(st.get("ts")), (max(filed) if filed else None)


SOURCES.update({"daytrade": ("四個市場 5 分鐘線（開盤區間突破掃描與回測）", "5-minute bars, 4 markets (ORB scan + ledger)", lambda e: _daytrade(), 6),
                "congress": ("眾議院財務揭露（PTR）", "House Clerk PTR filings", lambda e: _congress(), 0)})   # recess: no filings is not staleness
MAX_AGE_H.update({"daytrade": 12, "congress": 24})
CARD.update({"sec_dt_orb": ["daytrade"], "sec_dt_backtest": ["daytrade"], "sec_dt_congress": ["congress"]})   # sec_dt_private: login page


def _fcx(key: str):
    try:
        from wsb.data import fc_extra as FX
        d = FX.load()
    except Exception:  # noqa: BLE001
        return None, None
    s = d.get(key) or {}
    return _ts(d.get("ts_" + key)), (max(s) if s else None)


# 12-21 預測中心第 2 批.  AAII's public file can lag by months, so the sentiment card marks that one row itself instead of
# putting ⚠ on a card whose VIX/RSI rows are fresh.  ZORI is monthly, published mid-month for the month before.
SOURCES.update({"zori": ("Zillow 新簽約租金指數 ZORI", "Zillow Observed Rent Index", lambda e: _fcx("zori"), 75)})
CARD.update({"sec_fc_leadlag": ["px"], "sec_fc_sentiment": ["px"], "sec_fc_labour": ["fred"],
             "sec_fc_inflation": ["fred", "zori"], "sec_fc_funding": ["fred"], "sec_fc_fallen": ["fred"]})


def _deals():
    try:
        from wsb.analytics import merger_arb as MA
        d = MA.load()
    except Exception:  # noqa: BLE001
        return None, None
    days = [x.get("px_day") for x in (d.get("deals") or {}).values() if x.get("px_day")]
    return _ts(d.get("ts")), (max(days) if days else None)


SOURCES.update({"deals": ("SEC 併購申報＋雅虎股價", "SEC merger filings + Yahoo prices", lambda e: _deals(), 4)})
def _fradar():
    try:
        from wsb.data import filings_radar as FR
        d = FR.load()
    except Exception:  # noqa: BLE001
        return None, None
    days = [x.get("date") for x in (d.get("ins") or {}).values() if x.get("date")]
    return _ts(d.get("ts")), (max(days) if days else None)


SOURCES.update({"fradar": ("SEC 全市場 Form 4", "SEC Form 4, all US filers", lambda e: _fradar(), 5)})
CARD.update({"sec_fc_merger": ["deals"], "sec_fc_spx_add": ["fund"], "sec_fc_quality": ["fund"], "sec_fc_insider": ["fradar"],
             "sec_fc_whatif": ["px"]})


def _bis_cn(eng):
    try:
        d = str((eng.fred.latest("CRDQCNAPABIS") or {}).get("date") or "")[:10]
    except Exception:  # noqa: BLE001
        d = ""
    return _ts(_g(eng, "fred", "ts")), (d or None)


# 12-21 預測中心第 4 批. BIS publishes China credit ~5 months after the quarter; the FRED date is the quarter START,
# so a healthy reading is up to ~3 + 5 + 3 months old.
SOURCES.update({"bis_cn": ("BIS 中國信貸（季）", "BIS China credit (quarterly)", lambda e: _bis_cn(e), 340)})
CARD.update({"sec_fc_china": ["bis_cn", "px"], "sec_fc_season": ["earnings", "stocks"], "sec_fc_disagree": ["px", "fred", "fedwatch", "impdist"],
             "sec_fc_weekly": ["px", "fred"]})
