"""美國倒閉銀行（2026-12-04，使用者問「銀行會不會倒閉、引發連環爆」）：FDIC 官方 BankFind API 的倒閉清單。

https://banks.data.fdic.gov/api/failures — 每一家被 FDIC 接管的銀行：名稱、城市、倒閉日、倒閉時資產與存款（千美元）、
FDIC 存款保險基金估計損失（COST，千美元）、處理方式（PA＝被另一家銀行承接、PI＝只承接受保存款、PO＝直接賠付）。
快取 data_cache/fdic_failures.json，一天更新一次。"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date, datetime
from typing import Dict, List, Optional

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "fdic_failures.json"
URL = "https://banks.data.fdic.gov/api/failures"
PAGE = "https://www.fdic.gov/bank-failures/failed-bank-list"
TTL = 24 * 3600
HDR = {"User-Agent": "wallstreet-sentinel/1.0 (public research site)"}
RES = {"PA": "由其他銀行承接", "PI": "其他銀行只承接受保存款", "PO": "FDIC 直接賠付存款人"}


def parse(js: Dict) -> List[Dict]:
    out = []
    for x in (js or {}).get("data") or []:
        d = x.get("data") or {}
        try:
            fd = datetime.strptime(str(d["FAILDATE"]), "%m/%d/%Y").date().isoformat()
        except (KeyError, ValueError):
            continue
        out.append({"name": str(d.get("NAME") or "").title(), "city": d.get("CITYST") or "", "date": fd,
                    "assets": (d.get("QBFASSET") or 0) / 1e3, "deposits": (d.get("QBFDEP") or 0) / 1e3,   # 百萬美元
                    "cost": (d.get("COST") or 0) / 1e3 if d.get("COST") is not None else None, "res": d.get("RESTYPE1") or ""})
    return sorted(out, key=lambda r: r["date"], reverse=True)


def _get() -> Dict:
    import requests
    r = requests.get(URL, params={"fields": "NAME,CERT,FAILDATE,CITYST,QBFASSET,QBFDEP,COST,RESTYPE1", "sort_by": "FAILDATE",
                                  "sort_order": "DESC", "limit": 1000, "format": "json"}, headers=HDR, timeout=40)
    r.raise_for_status()
    return r.json()


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except (OSError, ValueError):
        return {}


def refresh(force: bool = False, get=None) -> Dict:
    d = load()
    if not force and time.time() - float(d.get("ts") or 0) < TTL and d.get("rows"):
        return d
    if get is None and os.environ.get("WSB_OFFLINE"):
        return d
    try:
        rows = parse((get or _get)())
    except Exception as e:  # noqa: BLE001
        log.info("FDIC failures: %s", e)
        return d
    if len(rows) < 100:                            # the API answered but not the list: keep the old copy
        return d
    d = {"rows": rows, "ts": time.time()}
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, FILE)
    except OSError:
        pass
    return d


def view(d: Optional[Dict] = None, today: Optional[date] = None) -> Dict:
    """Failures in the last 12 months vs each year since 2000, and the largest recent ones."""
    rows = (d or load()).get("rows") or []
    if not rows:
        return {}
    today = today or date.today()
    y1 = date(today.year - 1, today.month, min(today.day, 28)).isoformat()
    last12 = [r for r in rows if r["date"] > y1]
    by_year: Dict[int, Dict] = {}
    for r in rows:
        y = int(r["date"][:4])
        if y >= 2000:
            b = by_year.setdefault(y, {"n": 0, "assets": 0.0})
            b["n"] += 1
            b["assets"] += r["assets"]
    return {"last12": last12, "n12": len(last12), "assets12": sum(r["assets"] for r in last12), "latest": rows[0],
            "by_year": dict(sorted(by_year.items())), "peak": max(by_year.items(), key=lambda kv: kv[1]["n"]) if by_year else None,
            "ts": (d or load()).get("ts")}
