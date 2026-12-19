"""EIA weekly petroleum status: US distillate fuel oil stocks (thousand barrels, weekly, since 1982).

Optional: needs a free key from https://www.eia.gov/opendata/ in EIA_API_KEY; without it the feed stays empty and the
能源傳導鏈 card simply leaves the stocks line out.  Downloaded at most once a day and cached."""
from __future__ import annotations

import json
import logging
import time

import pandas as pd

from ..config import DATA_DIR, env
from ..health import HEALTH
from . import http

log = logging.getLogger(__name__)
URL = "https://api.eia.gov/v2/seriesid/PET.WDISTUS1.W"
# 12-19 audit: api.eia.gov now answers 403 to the shared browser-style User-Agent (and to no key / DEMO_KEY alike) but
# serves the same request, same key, when the client says what it is.  It was not the key: send aiohttp's own UA.
try:
    from aiohttp.http import SERVER_SOFTWARE as _AIO
except Exception:  # noqa: BLE001
    _AIO = "Python aiohttp"
HDR = {"User-Agent": _AIO}
FILE = DATA_DIR / "econ_eia_distillate.json"        # econ_* is kept by the site workflow's cache


def parse(js: dict) -> pd.Series:
    rows = ((js or {}).get("response") or {}).get("data") or []
    out = {}
    for r in rows:
        try:
            out[pd.Timestamp(str(r["period"]))] = float(r["value"])
        except (KeyError, TypeError, ValueError):
            continue
    s = pd.Series(out, dtype=float).sort_index()
    if len(s) < 52:
        raise ValueError("EIA distillate stocks: too few rows")
    return s


WEEKLY = {"crude": ("PET.WCESTUS1.W", "原油（不含戰略儲備）"), "gasoline": ("PET.WGTSTUS1.W", "汽油")}
FILE_W = DATA_DIR / "econ_eia_weekly.json"


def weekly_view(series: dict, today=None) -> dict:
    """11-30 (Gemini SITE-3, 11-19): the voice routine said oil fell with no cause on a day EIA showed a big stock build.
    Each weekly stock: the latest week, its change vs the week before (million barrels), and vs the same week's 5-year average
    (the 5 previous years, ±1 week).  EIA releases the report Wednesday 10:30 ET for the week ending the previous Friday."""
    out = {}
    for k, s in (series or {}).items():
        if s is None or len(s) < 2:
            continue
        last, d = s.index[-1], float(s.iloc[-1])
        prev = [s.loc[(s.index >= last - pd.DateOffset(years=y, weeks=1)) & (s.index <= last - pd.DateOffset(years=y) + pd.DateOffset(weeks=1))]
                for y in range(1, 6)]
        base = [float(x.mean()) for x in prev if len(x)]
        out[k] = {"week": last.strftime("%Y-%m-%d"), "level_mb": round(d / 1000, 1), "chg_mb": round((d - float(s.iloc[-2])) / 1000, 1),
                  "vs5y_pct": round((d / (sum(base) / len(base)) - 1) * 100, 1) if len(base) >= 3 else None,
                  "zh": WEEKLY[k][1] if k in WEEKLY else "餾分油（柴油等）" if k == "distillate" else k}
    return out


class EIAData:
    def __init__(self) -> None:
        self.distillate = pd.Series(dtype=float)
        self.ts = 0.0
        try:
            d = json.loads(FILE.read_text(encoding="utf-8"))
            self.distillate = pd.Series({pd.Timestamp(k): v for k, v in d["data"].items()}, dtype=float).sort_index()
            self.ts = float(d.get("ts", 0))
        except (OSError, ValueError, KeyError):
            pass
        self.weekly = {}
        try:
            w = json.loads(FILE_W.read_text(encoding="utf-8"))
            self.weekly = {k: pd.Series({pd.Timestamp(a): b for a, b in v.items()}, dtype=float).sort_index() for k, v in w["data"].items()}
        except (OSError, ValueError, KeyError):
            pass

    def view(self) -> dict:
        return weekly_view({"crude": self.weekly.get("crude"), "gasoline": self.weekly.get("gasoline"), "distillate": self.distillate})

    async def refresh(self, force: bool = False) -> None:
        key = env("EIA_API_KEY")
        if not key:
            return
        if not force and len(self.distillate) and self.weekly and time.time() - self.ts < 86400:
            return
        try:
            js = await http.get(URL, params={"api_key": key, "length": 5000}, headers=HDR, timeout=30, retries=1)
            s = parse(js)
            self.distillate, self.ts = s, time.time()
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps({"ts": self.ts, "data": {k.strftime("%Y-%m-%d"): v for k, v in s.items()}}), encoding="utf-8")
            tmp.replace(FILE)
            HEALTH.ok("eia", len(s), every=86400)
        except Exception as e:  # noqa: BLE001
            log.warning("EIA distillate stocks failed: %s", e)
            HEALTH.fail("eia", e, every=86400)
        got = {}
        for k, (sid, _zh) in WEEKLY.items():                 # crude and gasoline stocks (same key, same daily limit)
            try:
                got[k] = parse(await http.get("https://api.eia.gov/v2/seriesid/" + sid, params={"api_key": key, "length": 5000},
                                              headers=HDR, timeout=30, retries=1))
            except Exception as e:  # noqa: BLE001
                log.warning("EIA %s stocks failed: %s", k, e)
        if got:
            self.weekly.update(got)
            try:
                tmp = FILE_W.with_suffix(".tmp")
                tmp.write_text(json.dumps({"ts": time.time(), "data": {k: {i.strftime("%Y-%m-%d"): v for i, v in s.items()}
                                                                       for k, s in self.weekly.items()}}), encoding="utf-8")
                tmp.replace(FILE_W)
            except OSError as e:
                log.warning("EIA weekly cache: %s", e)
