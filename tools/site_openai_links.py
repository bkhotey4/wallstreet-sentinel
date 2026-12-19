"""OpenAI 依賴地圖（2026-12-05）。

使用者 12/5 問「新聞說 OpenAI 營收不如預期，你是有哪一部分沒辦法抓到?」。站上的新聞與聲音版當天就寫了報導和連帶下跌，
真正的缺口是：OpenAI 沒上市、沒有官方營收，站上也沒有一張表說「哪些上市公司的訂單、投資、擔保綁在 OpenAI 身上、綁多深」，
所以只能說「AI 股一起跌」，說不出誰受傷最重。這張卡只放各公司交給 SEC 的原文寫了什麼（research_feed/openai_links.json，
Claude 逐家讀過才放上來），並且每天檢查：那家公司如果交了比表上更新的 10-Q／10-K，該列標「有新財報、待重讀」。"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Dict, List, Optional

from tools.sitekit import T, card, esc

log = logging.getLogger(__name__)
FILE = Path(__file__).resolve().parents[1] / "research_feed" / "openai_links.json"
DEPTH = {1: "綁最深", 2: "綁很深", 3: "看未來訂單", 0: "文件沒寫"}
TTL = 24 * 3600


def load(path: Optional[Path] = None) -> Dict:
    p = Path(path or FILE)
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _cache_file() -> Path:
    from wsb.config import DATA_DIR
    return DATA_DIR / "sec_latest_periodic.json"


def latest_periodic(ciks: List[int], get=None) -> Dict[str, str]:
    """Latest 10-Q / 10-K filing date per CIK (SEC submissions API), cached a day."""
    f = _cache_file()
    try:
        c = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except (OSError, ValueError):
        c = {}
    # 12-19: the cache is shared by two maps.  A fresh file filled for the OpenAI map used to be returned to the NVIDIA map as is,
    # so Super Micro, TSMC and Micron were never looked up; freshness is now per company.
    tried = c.get("tried") or {}
    if get is None and not os.environ.get("WSB_OFFLINE"):
        ciks = [k for k in ciks if time.time() - float((c.get("ok") or {}).get(str(k)) or 0) >= TTL
                and time.time() - float(tried.get(str(k)) or 0) >= 3600]
        if not ciks:
            return c.get("d") or {}
    if get is None and os.environ.get("WSB_OFFLINE"):
        return c.get("d") or {}
    if get is None:
        import requests
        from wsb.data.earnings_data import SEC_HDR

        def get(cik):
            r = requests.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=SEC_HDR, timeout=30)
            r.raise_for_status()
            return r.json()
    out, ok = dict(c.get("d") or {}), dict(c.get("ok") or {})
    for cik in ciks:
        tried[str(cik)] = time.time()
        try:
            rec = (get(cik).get("filings") or {}).get("recent") or {}
            ds = [d for fm, d in zip(rec.get("form") or [], rec.get("filingDate") or []) if fm in ("10-Q", "10-K", "20-F")]
            if ds:
                out[str(cik)] = max(ds)
                ok[str(cik)] = time.time()
        except Exception as e:  # noqa: BLE001
            log.info("SEC submissions %s: %s", cik, e)
        time.sleep(0.15)
    try:
        f.write_text(json.dumps({"d": out, "ok": ok, "tried": tried, "ts": time.time()}), encoding="utf-8")
    except OSError:
        pass
    return out


def stale(items: List[Dict], latest: Dict[str, str]) -> Dict[str, str]:
    """sym → newer periodic filing date, when the company filed a 10-Q/10-K after the one the row was read from.
    12-19: rows without a `period` (read from an S-3 or a full-text search: AMD, Broadcom) count too — Broadcom's 12/16 10-K
    was never flagged; only rows with no company behind them (cik 0) are skipped."""
    out = {}
    for x in items:
        d = latest.get(str(x.get("cik")))
        filed = str(x.get("filed") or "")
        if d and x.get("cik") and filed and d > filed[:10]:
            out[x["sym"]] = d
    return out


def checked_ts(d: Dict, extra: Optional[Dict[int, str]] = None) -> Optional[float]:
    """When the map was last confirmed current: the oldest per-company SEC check, if every company was checked and none has a
    newer report than the one read.  None otherwise, so the card's time stays at the last hand reading and goes stale.
    (12-19: the daily check ran clean for days but only `updated` counted — the same kind as the FINRA `checked` stamp.)"""
    try:
        c = json.loads(_cache_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    items, latest, ok = d.get("items") or [], c.get("d") or {}, c.get("ok") or {}
    ciks = {str(x["cik"]) for x in items if x.get("cik")} | {str(k) for k in extra or {}}
    if not ciks or any(k not in ok for k in ciks) or stale(items, latest):
        return None
    if any(str(latest.get(str(k)) or "") > str(filed or "") for k, filed in (extra or {}).items()):
        return None
    return min(float(ok[k]) for k in ciks)


def lead(d: Dict) -> str:
    it = [x for x in d.get("items") or [] if x.get("depth")]
    if not it:
        return ""
    deep = [x["zh"] for x in it if x.get("depth") == 1]
    return (f"OpenAI 沒有上市、沒有公開財報，但至少 {len(it)} 家上市公司的營收、投資或擔保綁在它身上；"
            f"綁最深的是{'、'.join(deep)}（看下表前兩列）。OpenAI 的營收只要放慢，"
            "最先要問的是：它答應付的算力合約和租金，付不付得出來。")


def sec_openai_links(eng=None) -> str:
    d = load()
    items = d.get("items") or []
    if len(items) < 3:
        return ""
    try:
        st = stale(items, latest_periodic(sorted({int(x["cik"]) for x in items if x.get("cik")})))
    except Exception:  # noqa: BLE001
        st = {}
    rows = []
    for x in items:
        flag = (f'<div class="small"><b>⚠️ {esc(x["zh"])} {esc(st[x["sym"]])} 交了新財報，這列待重讀</b></div>' if x["sym"] in st else "")
        src = f'<a href="{esc(x["url"])}" target="_blank" rel="noopener">{esc(x["form"])}</a>' + (
            f'、<a href="{esc(x["url2"])}" target="_blank" rel="noopener">另一份</a>' if x.get("url2") else "")
        rows.append(f'<tr><td class="nw"><b>{esc(x["zh"])}</b> <span class="muted small">{esc(x["sym"])}</span>'
                    f'<div class="small muted">{esc(x["role"])}・{DEPTH.get(x.get("depth"), "")}</div></td>'
                    f'<td>{esc(x["what"])}<div class="small"><b>如果 OpenAI 付不出來</b>：{esc(x["if"])}</div>{flag}</td>'
                    f'<td class="small nw">{src}<br>{esc(x.get("filed") or "")}</td></tr>')
    nw = d.get("news") or {}
    news = (f'<p class="small"><b>OpenAI 自己的營收</b>（{esc(nw.get("date", ""))}{"" if nw.get("verified") else "，未證實"}）：{esc(nw.get("text", ""))}'
            '這是唯一的來源；OpenAI 沒有義務公布財報，所以本站沒有官方數字可以核對。</p>' if nw.get("text") else "")
    chain = ('<p class="small"><b>壓力會怎麼傳</b>：OpenAI 營收放慢 → 要靠繼續募資付算力帳單（亞馬遜、軟銀、微軟是主要出資者）→ '
             '募資變難時，先受影響的是靠 OpenAI 合約去借錢蓋機房的公司（甲骨文、CoreWeave、Cerebras）和替它擔保的輝達 → '
             '再傳到 GPU 訂單（輝達、AMD）→ 台灣的晶圓代工、伺服器、散熱和電源供應鏈。股價上，12/4 是晶片股先跌；'
             '但從合約看，營收占比最高、還有借款往來的是 Cerebras，擔保金額最大的是輝達。</p>')
    body = (f'<p class="rimp big2"><b>{T("一句話看懂：" + lead(d), "")}</b></p>'
            + news
            + f'<div class="scroll"><table class="mini"><thead><tr><th>公司</th><th>官方文件寫了什麼</th><th>出處</th></tr></thead>'
              f'<tbody>{"".join(rows)}</tbody></table></div>'
            + f'<details class="sgx"><summary>{T("看壓力怎麼傳、這張表的限制", "Details")}</summary>' + chain
            + '<p class="small"><b>限制</b>：甲骨文、CoreWeave 只揭露全部客戶合計的剩餘履約義務，沒拆出 OpenAI；博通和軟銀'
              '（日本上市，不交 SEC 文件）查不到官方數字；OpenAI 和各家的合約常有「有條件」的條款（交貨、股價、評等），'
              '表上寫的是上限或承諾，不是一定會付的錢。</p></details>'
            + f'<p class="note">只放各公司交給美國 SEC 的原文（10-Q、10-K、8-K、S-3、發債文件）寫了什麼，不估算。每天檢查各公司有沒有交更新的 10-Q／10-K，'
              f'有的話該列標 ⚠️ 待重讀；都沒有新財報時，卡片的更新時間就是這次檢查的時間。整理時間：{esc(d.get("updated", ""))}。描述現況，不是預測。</p>')
    return card("OpenAI 依賴地圖：誰的訂單、投資、擔保綁在 OpenAI 身上", "OpenAI dependency map", body, "wide")
