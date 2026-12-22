"""預測中心第二批用的兩個非 FRED 資料（2026-12-21）：

* Zillow 觀察租金指數 ZORI（全美，月資料，2015 起）：files.zillowstatic.com 公開 CSV，只留第一列 United States。
  新簽約的租金比 CPI 的房租早大約一年反映（CPI 房租是所有在租的人，合約一年才換一次）。
* AAII 散戶情緒調查（每週，1987 起）：aaii.com 公開的 sentiment.xls（看多／中立／看空比例）。
  12-21 家裡電腦抓到的檔案最新一筆是 2026-09-10，AAII 可能沒有每週更新公開檔；卡片照實標日期，舊了就說舊了。
NAAIM 經理人曝險指數的歷史要付費訂閱（網頁的數字是 JavaScript 填的），所以沒有放。
每天抓一次；失敗就用上次的檔案。"""
from __future__ import annotations

import io
import json
import logging
import time
from typing import Dict

from ..config import DATA_DIR
from . import http

log = logging.getLogger(__name__)
FILE = DATA_DIR / "econ_fc_extra.json"
TTL = 20 * 3600
ZORI_URL = "https://files.zillowstatic.com/research/public_csvs/zori/Metro_zori_uc_sfrcondomfr_sm_month.csv"
AAII_URL = "https://www.aaii.com/files/surveys/sentiment.xls"
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}


def load() -> Dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    except Exception as e:  # noqa: BLE001
        log.warning("%s unreadable: %s", FILE.name, e)
        return {}


def _save(d: Dict) -> None:
    try:
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(FILE)
    except OSError as e:
        log.warning("%s not saved: %s", FILE.name, e)


def parse_zori(txt: str) -> Dict[str, float]:
    """The United States row of Zillow's metro CSV → {YYYY-MM: rent}."""
    lines = txt.splitlines()
    if len(lines) < 2:
        return {}
    head = lines[0].split(",")
    for ln in lines[1:4]:
        cells = ln.split(",")
        if len(cells) == len(head) and cells[2].strip('"') == "United States":
            out = {}
            for h, v in zip(head[5:], cells[5:]):
                try:
                    out[h[:7]] = round(float(v), 2)
                except ValueError:
                    continue
            return out
    return {}


def parse_aaii(raw: bytes) -> Dict[str, list]:
    """AAII sentiment.xls → {YYYY-MM-DD: [bullish, neutral, bearish]} (shares, 0–1)."""
    import pandas as pd
    df = pd.read_excel(io.BytesIO(raw), sheet_name=0, header=None)
    out = {}
    for _i, r in df.iterrows():
        d = pd.to_datetime(r[0], errors="coerce")
        if pd.isna(d):
            continue
        try:
            b, n, s = float(r[1]), float(r[2]), float(r[3])
        except (TypeError, ValueError):
            continue
        if any(x != x for x in (b, n, s)):
            continue
        out[d.strftime("%Y-%m-%d")] = [round(b, 4), round(n, 4), round(s, 4)]
    return out


async def refresh(force: bool = False) -> Dict:
    d = load()
    now = time.time()
    if not force and now - float(d.get("ts_try", 0)) < TTL:
        return d
    d["ts_try"] = now
    bad = []
    try:
        z = parse_zori(await http.get(ZORI_URL, kind="text", headers=HDR, timeout=60, retries=1))
        if len(z) > 24:
            d["zori"], d["ts_zori"] = z, now
        else:
            bad.append("zori: no United States row")
    except Exception as e:  # noqa: BLE001
        bad.append(f"zori: {e if str(e) else type(e).__name__}")
    try:
        a = parse_aaii(await http.get(AAII_URL, kind="bytes", headers=HDR, timeout=60, retries=1))
        if len(a) > 100:
            d["aaii"], d["ts_aaii"] = a, now
        else:
            bad.append("aaii: too few rows")
    except Exception as e:  # noqa: BLE001
        bad.append(f"aaii: {e if str(e) else type(e).__name__}")
    d["bad"] = bad
    if bad:
        log.info("fc_extra: %s", "; ".join(bad))
    _save(d)
    return d
