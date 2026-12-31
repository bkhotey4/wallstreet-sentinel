"""中國官方採購經理人指數（PMI）的結果（2026-12-31）：12-27 起網站倒數它的公布日，公布後卻沒有地方看得到數字。

來源：中國國家統計局新聞稿「<年>年<月>月中国采购经理指数运行情况」（https://www.stats.gov.cn/sj/zxfb/ 清單，一篇含最近 13 個月）。
讀三張表：表 1 製造業（PMI、生產、新訂單…）、表 2（新出口訂單…）、表 3 非製造業（商務活動）。欄數不對就不收，不猜。
快取 data_cache/econ_cn_pmi.json；日程表說「該公布了」才找新的一篇，平常一天看一次；雲端讀不到時用電腦接力的 cn_pmi_seed.json。"""
from __future__ import annotations

import html as _html
import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from ..config import DATA_DIR
from .cn_relcal import HDR, TPE, _read

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_cn_pmi.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "cn_pmi_seed.json"
LIST = "https://www.stats.gov.cn/sj/zxfb/"
LIST_PAGES = 3                                            # about 20 releases a page; the PMI may sit two pages back mid-month
TTL = 86400
RETRY = 1200                                              # released by the calendar but not read yet
LINE = 50.0                                               # the index's own definition: above = better than last month
TITLE = re.compile(r"(20\d\d)\s*年\s*(\d{1,2})\s*月中国采购经理指数运行情况")
# (table heading, number of columns, {our key: column})
TABLES = (("中国制造业 PMI 及构成指数", 6, {"mfg": 0, "output": 1, "orders": 2}),
          ("中国制造业 PMI 其他相关指标", 8, {"exports": 0}),
          ("中国非制造业主要分类指数", 6, {"svc": 0}))
_ROW = re.compile(r"(20\d\d) 年 (\d{1,2}) 月((?: \d{1,3}\.\d)+)(?= |$)")


def text_of(page: str) -> str:
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page or "")
    t = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", t)))
    return re.sub(r"(20\d\d) ?年 ?(\d{1,2}) ?月", r"\1 年 \2 月", t)


def parse(page: str) -> Dict[str, Dict[str, float]]:
    """{"2026-12": {mfg, output, orders, exports, svc}}; a table whose rows do not have the known number of columns is dropped."""
    t, out = text_of(page), {}
    for head, n, cols in TABLES:
        i = t.find(head)
        if i < 0:
            continue
        j = t.find(" 表 ", i + len(head))
        for y, m, nums in _ROW.findall(t[i:j if j > 0 else None]):
            v = [float(x) for x in nums.split()]
            if len(v) != n:
                log.warning("NBS PMI table '%s' %s-%s has %d columns, expected %d", head, y, m, len(v), n)
                continue
            out.setdefault(f"{y}-{int(m):02d}", {}).update({k: v[c] for k, c in cols.items()})
    return {k: v for k, v in sorted(out.items()) if "mfg" in v}


def find(listing: str) -> Dict[str, str]:
    """{"2026-12": url} of the PMI releases on one list page."""
    out: Dict[str, str] = {}
    for tag in re.findall(r"(?s)<a\b[^>]*>[^<]*", listing or ""):
        m, h = TITLE.search(tag), re.search(r'href="([^"]+)"', tag)
        if m and h:
            out.setdefault(f"{m[1]}-{int(m[2]):02d}", h[1] if h[1].startswith("http") else LIST + h[1].lstrip("./"))
    return out


def load() -> Dict:
    """Whichever of the own cache and the PC relay copy knows the newer month."""
    a, b = _read(FILE), _read(SEED)
    return max((a, b), key=lambda d: (max(d.get("rows") or {"": 0}), float(d.get("ts") or 0)))


def write_seed(path=SEED) -> int:
    d = _read(FILE)
    n = len(d.get("rows") or {})
    if n >= 12:                                           # never overwrite the relay copy with a broken read
        Path(path).write_text(json.dumps({k: d.get(k) for k in ("rows", "url", "ts")}, ensure_ascii=False), encoding="utf-8")
    return n


def due(now: float, cal: Optional[Dict] = None) -> str:
    """The newest month whose release time has passed, by the statistics office's own calendar ('' when unknown)."""
    from . import cn_relcal as CR
    cal = CR.load() if cal is None else cal
    t = datetime.fromtimestamp(now, TPE).strftime("%Y-%m-%d %H:%M")
    past = [r["period"] for v in (cal.get("years") or {}).values() for r in v.get("rows") or []
            if r["key"] == "cn_pmi" and f"{r['date']} {r.get('time') or '23:58'}" <= t]
    return max(past, default="")


def refresh(force: bool = False, get=None, now: Optional[float] = None, cal: Optional[Dict] = None) -> Dict:
    """Synchronous; `get(url) -> str` can be faked.  A failed or half-understood read keeps the last good numbers."""
    now = now or time.time()
    st = load()
    last, want = max(st.get("rows") or {"": 0}), due(now, cal)
    own = _read(FILE)
    wait = RETRY if want > last else TTL
    if (not force and now - max(float(own.get("try") or 0), float(st.get("ts") or 0) if want <= last else 0) < wait) \
            or (get is None and os.environ.get("WSB_OFFLINE")):
        return st
    if get is None:
        import requests

        def get(url: str) -> str:
            r = requests.get(url, headers=HDR, timeout=15)
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.text
    new = {"rows": st.get("rows") or {}, "url": st.get("url"), "ts": st.get("ts"), "try": now}
    try:
        hit: Dict[str, str] = {}
        for p in range(LIST_PAGES):
            hit = find(get(LIST if p == 0 else f"{LIST}index_{p}.html"))
            if hit:
                break
        if hit:
            k = max(hit)
            rows = parse(get(hit[k]))
            if len(rows) >= 12 and k in rows:
                new.update(rows={**new["rows"], **rows}, url=hit[k], ts=now)
            else:
                log.warning("NBS PMI %s: page found but its tables were not understood (%d months): %s", k, len(rows), hit[k])
    except Exception as e:  # noqa: BLE001
        log.info("NBS PMI: %s", e)
    try:
        FILE.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        log.info("NBS PMI cache: %s", e)
    return new if new["rows"] else st


def missing(now: float, d: Optional[Dict] = None, cal: Optional[Dict] = None, grace_h: float = 3) -> str:
    """Daily audit: a month released more than `grace_h` hours ago whose number the site does not have ('' = fine)."""
    d = load() if d is None else d
    want = due(now - grace_h * 3600, cal)
    return want if want and want > max(d.get("rows") or {"": 0}) else ""


def view(d: Optional[Dict] = None) -> Optional[Dict]:
    """{ym, cur, prev, below: consecutive months under 50 (manufacturing), url, ts} or None."""
    d = load() if d is None else d
    rows = d.get("rows") or {}
    ks: List[str] = sorted(rows)
    if not ks:
        return None
    y, m = int(ks[-1][:4]), int(ks[-1][5:])
    pk = f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"
    below = 0
    for k in reversed(ks):
        if rows[k]["mfg"] >= LINE:
            break
        below += 1
    return {"ym": ks[-1], "cur": rows[ks[-1]], "prev": rows.get(pk) or {}, "below": below, "url": d.get("url") or LIST, "ts": d.get("ts")}


def sentence(v: Optional[Dict]) -> str:
    """One plain Chinese sentence for a beginner; every word follows from the numbers."""
    if not v:
        return ""
    c, p = v["cur"], v["prev"]

    def step(k: str) -> str:
        if p.get(k) is None or c.get(k) is None:
            return ""
        x = round(c[k] - p[k], 1)
        return "，和上月相同" if x == 0 else f"，比上月{'高' if x > 0 else '低'} {abs(x):.1f}"

    s = (f"中國 {int(v['ym'][5:])} 月官方製造業 PMI {c['mfg']:.1f}{step('mfg')}："
         + ("高於 50，工廠景氣比上月好" if c["mfg"] > LINE else "剛好 50，工廠景氣和上月持平" if c["mfg"] == LINE
            else "低於 50，代表工廠景氣還在變差" + (f"（連續 {v['below']} 個月）" if v["below"] >= 2 else "")
            + ("，只是變差的速度放慢" if p.get("mfg") is not None and p["mfg"] < c["mfg"] else "")))
    if c.get("output") is not None and c.get("orders") is not None:
        s += (f"。生產 {c['output']:.1f}、新訂單 {c['orders']:.1f}"
              + ("：工廠還在增產，訂單卻在減少，東西可能更難賣、更容易降價" if c["output"] > LINE > c["orders"] else ""))
    if c.get("exports") is not None:
        s += f"。新出口訂單 {c['exports']:.1f}{step('exports')}"
    if c.get("svc") is not None:
        s += f"；服務業與營建（非製造業）{c['svc']:.1f}{step('svc')}"
    return s + "。"
