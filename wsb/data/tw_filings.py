"""台股申報雷達：對照美股各類申報，把公開資訊觀測站的台股申報分類收齊（2026-12-10）。

使用者 12-10 先要美股各類申報都列入（/A 修正版、8-K、20-F／6-K、DEF 14A、Form 4、13F、13D／13G、S-1／424B、NT），接著問「那針對台股呢」，
確認清單後說「把上述也都加進去」「加入排成任務吧」。台股對應：
  財報更正／重編（10-Q/A）、重大訊息（8-K，再細分更換會計師、財務危機、經營權與公開收購、司法裁罰、高層異動、營運事故、籌資…）、
  內部人持股轉讓事前申報與董監持股變動（Form 4）、持股逾 10% 大股東與經營權異動（13D／13G）、股東會（DEF 14A）、
  現增／私募／可轉債（S-1／424B）、庫藏股、每月資金貸與及背書保證、月營收。
已經有的不重做：內部人轉讓與庫藏股（wsb/data/tw_corp.py，台股財報頁「公司自己的動作」）、月營收（tw_desk）、董監質押（tw_chips）、
重大訊息即時推播（mops_rt，只推追蹤池）。這裡補上：
  1. 重大訊息全市場存檔＋分類（證交所／櫃買 OpenAPI t187ap04，每天的整批檔；留 45 天，例行的法說會、營收、股利不存）
  2. 持股逾 10% 大股東名單（t187ap02）快照比對：新進、退出
  3. 董監事持股餘額（t187ap11，每月）：董監本人持股合計比上月少 5% 以上
  4. 股東會公告（t187ap38）：臨時會與擬現金增資
  5. 金管會裁罰（t187ap22）、經營權異動（t187ap24）
  6. 私募有價證券一覽（觀測站 t116sb01）快照比對：新案
  7. 每月資金貸與及背書保證（觀測站 t05st11）：追蹤池每月一次，母公司背書保證或集團資金貸與單月增加達淨值一成
觀測站擋雲端主機、OpenAPI 雲端不一定連得到，所以全部由家裡電腦接力（tools.relay_seeds 每 3 小時）寫 research_feed/tw_filings_seed.json；
網站卡片「台股申報雷達」在台股財報頁；等級 2 的事件排進雲端「台股季報深度體檢」排程，AI 每次最多讀 10 則、寫兩句白話解讀。"""
from __future__ import annotations

import html as _html
import json
import logging
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from ..config import DATA_DIR

log = logging.getLogger(__name__)
FILE = DATA_DIR / "tw_filings.json"
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_filings_seed.json"
TPE = ZoneInfo("Asia/Taipei")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
OA = {"news": ("https://openapi.twse.com.tw/v1/opendata/t187ap04_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O"),
      "big10": ("https://openapi.twse.com.tw/v1/opendata/t187ap02_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap02_O"),
      "dirs": ("https://openapi.twse.com.tw/v1/opendata/t187ap11_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap11_O"),
      "meet": ("https://openapi.twse.com.tw/v1/opendata/t187ap38_L",),
      "fine": ("https://openapi.twse.com.tw/v1/opendata/t187ap22_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap22_O"),
      "ctrl": ("https://openapi.twse.com.tw/v1/opendata/t187ap24_L", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap24_O")}
U_PRIV = "https://mopsov.twse.com.tw/mops/web/ajax_t116sb01"
U_LG = "https://mopsov.twse.com.tw/mops/web/ajax_t05st11"
NEWS_URL = "https://mops.twse.com.tw/mops/#/web/t05st01?companyId={co}"
KEEP_DAYS = 45
DESC_MAX = 600

# (key, 中文分類, 對照美股, 等級, 主旨關鍵字)：由上往下第一個符合的算。2＝重要（排 AI 讀）、1＝一般、0＝例行（不存）
CATS = (
    ("restate", "財報更正／重編", "10-Q/A、10-K/A", 2, r"(?:更正|重編|補正|重行公告).{0,24}(?:財務報告|財報|財務報表)|重編.{0,8}財"),
    ("auditor", "更換會計師", "8-K 4.01", 2, r"更換.{0,8}會計師|會計師.{0,8}(?:更換|異動|變更)|會計師事務所.{0,6}(?:內部調整|輪調)"),
    ("raise_end", "現增、私募、可轉債、公司債", "S-1、424B", 1, r"(?:公司債|轉換債).{0,24}(?:終止上(?:市|櫃)|到期)"),   # a bond's own delisting
    ("distress", "財務危機", "8-K 2.04、破產", 2, r"退票|違約|無法(?:償還|清償)|重整|破產|解散|停止買賣|終止上市|終止上櫃|變更交易方法|全額交割|繼續經營|債務協商|紓困"),
    ("control", "經營權、公開收購、合併", "SC TO、13D", 2, r"公開收購|經營權|股份轉換|合併(?:案|契約|基準日)|概括承受|取得.{0,15}(?:控制|過半|經營)|收購.{0,12}(?:股權|股份|公司)"),
    ("legal", "司法、調查與裁罰", "8-K 8.01", 2, r"搜索|約談|起訴|檢調|羈押|訴訟|仲裁|假扣押|假處分|裁罰|罰鍰|處分書|判決|裁定"),
    ("mgmt", "高層異動", "8-K 5.02", 2, r"(?:董事長|總經理|執行長|財務長|財務主管|會計主管|稽核主管|發言人|資安長|公司治理主管).{0,12}(?:異動|辭任|辭職|解任|請辭|變動|逝世|新任|接任|任免)"),
    ("ops", "營運事故", "8-K 8.01", 2, r"火災|爆炸|災害|地震|停工|停產|停電|毒化|外洩|資安事件|資通安全|遭駭|駭客|網路攻擊|網路入侵|入侵事件"),
    ("raise", "現增、私募、可轉債、公司債", "S-1、424B", 1, r"現金增資|私募|轉換公司債|可轉換|公司債|海外存託|發行新股|增資發行|減資|GDR|ECB"),
    ("lg", "資金貸與、背書保證", "8-K 2.03", 1, r"資金貸與|背書保證|為他人背書"),
    ("buyback", "庫藏股", "回購（10b-18）", 1, r"庫藏股|買回本公司股份"),
    ("meeting", "股東會", "DEF 14A", 1, r"股東(?:臨時|常)會|股東會"),
    ("deal", "取得或處分資產", "8-K 2.01", 1, r"取得|處分"),
    ("clarify", "澄清媒體報導", "—", 1, r"澄清|媒體報導"),
    ("routine", "例行（法說會、營收、股利）", "", 0, r"法人說明會|法說|受邀參加|業績發表|營業收入|營收|自結|股利|配息|除權|除息|停止過戶|更名|捐贈"),
)
CAT_ZH = {k: (zh, us, lv) for k, zh, us, lv, _p in CATS}
CAT_ZH["other"] = ("其他重大訊息", "8-K 其他", 1)
CAT_ZH.update({"big10_in": ("新進持股逾 10% 大股東", "13D／13G", 1), "big10_out": ("退出持股逾 10% 大股東", "13D／13G 修正", 1),
               "dirs_cut": ("董監持股單月減少 5% 以上", "Form 4", 2), "fine": ("金管會裁罰", "SEC 執法", 2),
               "ctrl": ("經營權異動", "13D、8-K 5.01", 2), "priv": ("新的私募案", "Reg D、S-1", 1),
               "egm": ("召開股東臨時會", "DEF 14A（臨時會）", 1), "lg_jump": ("背書保證或資金貸與單月大增", "8-K 2.03", 2)})
DESC_HIT = re.compile(r"更換.{0,6}會計師|重編|公開收購|繼續經營|違約|退票|重整|私募|經營權")


FINE_RX = re.compile(r"罰鍰\s*(?:新(?:臺|台)幣)?\s*([\d,.]+)\s*(億|萬)|(?:新(?:臺|台)幣)\s*([\d,.]+)\s*(億|萬)(?:元)?(?:整)?\s*(?:之)?\s*罰鍰")
SMALL_FINE = 1000          # 萬元: a regulator fine below NT$10 million is routine for a bank or broker → listed, not sent to the AI


FINE_YUAN_RX = re.compile(r"裁罰金額\(元\)[:：](?:新(?:臺|台)幣)?([\d,]+)元?|(?:新(?:臺|台)幣)([\d,]{7,})元(?:整)?(?:之)?罰鍰")   # 重大訊息 template: amounts in 元


def fine_wan(text: str) -> Optional[float]:
    """Largest NT$ fine (萬元) named in the text, None when no amount is given."""
    best = None
    t = re.sub(r"\s+", "", text or "")
    hits = [(a or b, u or v) for a, u, b, v in FINE_RX.findall(t)] + [(a or b, "元") for a, b in FINE_YUAN_RX.findall(t)]
    for n, u in hits:
        try:
            x = float(n.replace(",", "")) * {"億": 10000, "萬": 1, "元": 1e-4}[u]
        except (ValueError, KeyError):
            continue
        best = x if best is None else max(best, x)
    return best


def demote_small_fine(cat: str, lv: int, text: str) -> int:
    if cat in ("legal", "fine") and lv >= 2 and not re.search(r"停業|停止|撤銷|解任|搜索|起訴|羈押", text or ""):
        w = fine_wan(text)
        if w is not None and w < SMALL_FINE:
            return 1
    return lv


def classify(subject: str, desc: str = "") -> Tuple[str, int]:
    s = re.sub(r"\s+", "", subject or "")
    for k, _zh, _us, lv, pat in CATS:
        if re.search(pat, s):
            return k, lv
    m = DESC_HIT.search(desc or "")                         # 「代子公司公告」-style subjects carry the event only in 說明
    if m:
        for k, _zh, _us, lv, pat in CATS:
            if re.search(pat, m.group(0)):
                return k, lv
    return "other", 1


def roc_iso(s) -> str:
    d = re.sub(r"\D", "", str(s or ""))
    if len(d) < 6:
        return ""
    try:
        return date(int(d[:-4]) + 1911, int(d[-4:-2]), int(d[-2:])).isoformat()
    except ValueError:
        return ""


def _n(s) -> Optional[float]:
    t = re.sub(r"[,\s%]", "", str(s or ""))
    try:
        return float(t)
    except ValueError:
        return None


def _k(r: Dict) -> Dict:
    return {str(k).strip(): v for k, v in (r or {}).items()}


def _code(r: Dict) -> str:
    return str(r.get("公司代號") or r.get("SecuritiesCompanyCode") or r.get("股票代號") or "").strip()


def _name(r: Dict) -> str:
    return str(r.get("公司名稱") or r.get("CompanyName") or "").strip()


# ------------------------------------------------------------------ parsers (pure)
def parse_news(rows, board: str) -> List[Dict]:
    out = []
    for r in rows if isinstance(rows, list) else []:
        r = _k(r)
        code = _code(r)
        d = roc_iso(r.get("發言日期"))
        if not code or not d:
            continue
        subj = re.sub(r"\s+", " ", str(r.get("主旨") or "")).strip()
        desc = str(r.get("說明") or "").replace("\r", "").strip()
        cat, lv = classify(subj, desc[:400])
        cat = "raise" if cat == "raise_end" else cat
        lv = demote_small_fine(cat, lv, subj + " " + desc[:DESC_MAX])
        if lv == 0:
            continue
        t = re.sub(r"\D", "", str(r.get("發言時間") or "")).zfill(6)
        out.append({"key": f"{code}|{d}|{t}|{subj[:40]}", "code": code, "name": _name(r), "board": board, "date": d,
                    "time": f"{t[:2]}:{t[2:4]}", "cat": cat, "lv": lv, "subject": subj, "clause": str(r.get("符合條款") or "").strip(),
                    "desc": desc[:DESC_MAX] if lv >= 2 or cat in ("raise", "lg", "control") else desc[:200]})
    return out


def parse_big10(rows) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    for r in rows if isinstance(rows, list) else []:
        r = _k(r)
        c, who = _code(r), str(r.get("大股東名稱") or "").strip()
        if c and who:
            out.setdefault(c, []).append(who)
    return {c: sorted(set(v)) for c, v in out.items()}


def parse_dirs(rows) -> Tuple[str, Dict[str, Dict]]:
    """(資料年月 YYYYMM, code → {name, own: 董監本人目前持股合計, pledge: 設質合計})."""
    ym, out = "", {}
    for r in rows if isinstance(rows, list) else []:
        r = _k(r)
        c = _code(r)
        if not c:
            continue
        y = re.sub(r"\D", "", str(r.get("資料年月") or ""))
        if len(y) >= 5:
            ym = max(ym, f"{int(y[:-2]) + 1911}{y[-2:]}")
        title = str(r.get("職稱") or "")
        if "代表人" in title:                                   # the legal-person director's own line already carries the shares
            continue
        x = out.setdefault(c, {"name": _name(r), "own": 0.0, "pledge": 0.0})
        x["own"] += _n(r.get("目前持股")) or 0.0
        x["pledge"] += _n(r.get("設質股數")) or 0.0
    return ym, out


def parse_meet(rows, since: str) -> List[Dict]:
    out = []
    for r in rows if isinstance(rows, list) else []:
        r = _k(r)
        c, d = _code(r), roc_iso(r.get("股東常(臨時)會日期-日期"))
        if not c or not d or d < since:
            continue
        cash = _n(r.get("擬現金增資金額(元)"))
        extra = {k: str(v).strip()[:200] for k, v in r.items() if re.search(r"事由|議案|選任|私募|減資|合併|分割", k) and str(v).strip()}
        out.append({"code": c, "name": _name(r), "date": d, "kind": str(r.get("股東常(臨時)會日期-常或臨時") or "").strip(),
                    "cash_raise": cash or None, "extra": extra})
    return sorted(out, key=lambda x: x["date"])


def parse_fines(rows) -> List[Dict]:
    out = []
    for r in rows if isinstance(rows, list) else []:
        r = _k(r)
        c = _code(r)
        if c:
            out.append({"code": c, "name": _name(r), "date": roc_iso(r.get("發函日期")), "why": str(r.get("違規事由") or "").strip()[:DESC_MAX],
                        "law": str(r.get("違反法規") or "").strip()[:200], "penalty": str(r.get("裁處情形") or "").strip()[:200]})
    return out


def parse_ctrl(rows) -> List[Dict]:
    out = []
    for r in rows if isinstance(rows, list) else []:
        r = _k(r)
        c = _code(r)
        if c:
            out.append({"code": c, "name": _name(r), "date": roc_iso(r.get("經營權異動日期")),
                        "why": str(r.get("經營權異動說明") or "").strip()[:DESC_MAX]})
    return out


def _cells(tr: str) -> List[str]:
    return [re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", tr)]


def parse_priv(page: str) -> List[Dict]:
    """私募有價證券一覽表 rows: code, name, kind, then the board-resolution / pricing / payment / use-of-funds cells."""
    out = []
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", page or ""):
        c = _cells(tr)
        if len(c) >= 3 and re.fullmatch(r"\d{4,6}", c[0]):
            out.append({"code": c[0], "name": c[1], "kind": c[2], "cells": [x for x in c[3:] if x]})
    return out


LG_RX = re.compile(r"(本公司|各子公司)\s*(有|無)\s*(資金貸放餘額|背書保證資訊)\s*([-\d,]+)?\s*([-\d,]+)?\s*([-\d,]+)?")


def parse_lg(page: str) -> Dict:
    """One company's 每月資金貸與及背書保證 page → {loan_parent: (本月, 上月, 限額), loan_sub, g_parent: (本月增減, 累計, 限額), g_sub}."""
    t = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", page or ""))).replace("&nbsp;", " ")
    out: Dict = {}
    for who, has, kind, a, b, c in LG_RX.findall(t):
        k = ("loan_" if kind.startswith("資金") else "g_") + ("parent" if who == "本公司" else "sub")
        if k in out:
            continue
        out[k] = [_n(a), _n(b), _n(c)] if has == "有" else [0.0, 0.0, None]
    ym = re.search(r"民國\s*(\d{2,3})\s*年\s*(\d{1,2})\s*月", t)
    if ym:
        out["ym"] = f"{int(ym.group(1)) + 1911}{int(ym.group(2)):02d}"
    return out


# ------------------------------------------------------------------ diffs → events (pure)
def big10_events(old: Dict[str, List[str]], new: Dict[str, List[str]], d: str, names: Dict[str, str]) -> List[Dict]:
    if not old or not new:
        return []                                                 # first snapshot = baseline
    ev = []
    for c in set(old) | set(new):
        o, n = set(old.get(c) or []), set(new.get(c) or [])
        if c not in new or c not in old:                         # a whole company appearing/leaving is a list change, not a holder change
            continue
        for who in sorted(n - o):
            ev.append(_ev("big10_in", c, names.get(c, ""), d, f"{who} 列入持股逾 10% 大股東"))
        for who in sorted(o - n):
            ev.append(_ev("big10_out", c, names.get(c, ""), d, f"{who} 不再列於持股逾 10% 大股東"))
    return ev


def dirs_events(old: Dict[str, Dict], new: Dict[str, Dict], ym: str, d: str, cut: float = 0.05) -> List[Dict]:
    ev = []
    for c, x in new.items():
        o = old.get(c)
        if not o or not o.get("own") or x["own"] >= o["own"] * (1 - cut):
            continue
        pct = round((1 - x["own"] / o["own"]) * 100, 1)
        ev.append(_ev("dirs_cut", c, x.get("name", ""), d, f"{ym[:4]}/{ym[4:]} 董監本人持股合計比上月少 {pct}%（{o['own'] / 1000:,.0f} → {x['own'] / 1000:,.0f} 張）",
                      extra={"pct": pct}))
    return ev


def priv_events(old: List[Dict], new: List[Dict], d: str) -> List[Dict]:
    """A company's count of private placements of one kind went up (the list has one row per case, cells are only links)."""
    if not old:
        return []
    cnt = lambda rows: {k: sum(1 for x in rows if (x["code"], x["kind"]) == k) for k in {(x["code"], x["kind"]) for x in rows}}  # noqa: E731
    o, n = cnt(old), cnt(new)
    names = {x["code"]: x["name"] for x in new}
    return [_ev("priv", c, names.get(c, ""), d, f"新的私募案：{kind}" + (f"（今年第 {k} 件）" if k > 1 else ""))
            for (c, kind), k in sorted(n.items()) if k > o.get((c, kind), 0)]


def lg_events(code: str, name: str, cur: Dict, prev: Dict, eq_k: Optional[float], d: str) -> List[Dict]:
    """eq_k = 母公司業主權益（仟元）.  Guarantees: 本月增減 of the parent; loans: group balance month-over-month."""
    if not eq_k or eq_k <= 0:
        return []
    ev = []
    g = (cur.get("g_parent") or [None])[0]
    if g and g >= 0.1 * eq_k:
        ev.append(_ev("lg_jump", code, name, d, f"{cur.get('ym', '')[:4]}/{cur.get('ym', '')[4:]} 母公司背書保證單月增加 {g / 1e5:,.1f} 億元（淨值的 {g / eq_k * 100:.0f}%）"))
    lo = sum((cur.get(k) or [0])[0] or 0 for k in ("loan_parent", "loan_sub"))
    lp = sum((cur.get(k) or [0, 0])[1] or 0 for k in ("loan_parent", "loan_sub"))
    if lo - lp >= 0.1 * eq_k:
        ev.append(_ev("lg_jump", code, name, d, f"{cur.get('ym', '')[:4]}/{cur.get('ym', '')[4:]} 集團資金貸與餘額單月增加 {(lo - lp) / 1e5:,.1f} 億元（淨值的 {(lo - lp) / eq_k * 100:.0f}%）"))
    return ev


def _ev(cat: str, code: str, name: str, d: str, subject: str, extra: Optional[Dict] = None) -> Dict:
    zh, _us, lv = CAT_ZH[cat]
    return {"key": f"{cat}|{code}|{d}|{subject[:40]}", "code": code, "name": name, "date": d, "cat": cat, "lv": lv,
            "subject": subject, "desc": "", **(extra or {})}


# ------------------------------------------------------------------ refresh (PC)
def _read(p: Path) -> Dict:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    return _read(FILE)


def seed(path: Optional[Path] = None) -> Dict:
    return _read(Path(path or SEED))


def _pool() -> Dict[str, str]:
    try:
        from .twq import pool
        return pool()
    except Exception:  # noqa: BLE001
        return {}


def refresh(get_json: Optional[Callable[[str], object]] = None, post: Optional[Callable[[str, Dict], bytes]] = None,
            now: Optional[float] = None, budget_s: float = 150) -> Dict:
    """PC: every source once per run (each is one request, except the 追蹤池 monthly 資金貸與／背書保證 pages)."""
    now = time.time() if now is None else now
    today = datetime.fromtimestamp(now, TPE).date()
    d0 = today.isoformat()
    if get_json is None or post is None:
        import requests
        from .mops_rt import mops_session
        sess = mops_session()
        get_json = get_json or (lambda u: requests.get(u, headers=UA, timeout=90).json())
        post = post or (lambda u, data: sess.post(u, data=data, headers=UA, timeout=90).content)
    d = load()
    events = {e["key"]: e for e in d.get("events") or []}
    errs, t0 = [], time.time()

    def grab(name):
        rows = []
        for u in OA[name]:
            try:
                j = get_json(u)
                rows.append((u, j if isinstance(j, list) else []))
            except Exception as e:  # noqa: BLE001
                errs.append(f"{name}: {e if str(e) else type(e).__name__}")
        return rows
    for u, rows in grab("news"):
        for e in parse_news(rows, "上櫃" if "tpex" in u else "上市"):
            events.setdefault(e["key"], e)
    names: Dict[str, str] = dict(d.get("names") or {})
    b10: Dict[str, List[str]] = {}
    got = grab("big10")
    for _u, rows in got:
        b10.update(parse_big10(rows))
        for r in rows:
            r = _k(r)
            names.setdefault(_code(r), _name(r))
    if b10 and len(got) == len(OA["big10"]):
        for e in big10_events(d.get("big10") or {}, b10, d0, names):
            events.setdefault(e["key"], e)
        d["big10"] = b10
    dirs_all, ym = {}, ""
    got = grab("dirs")
    for _u, rows in got:
        y, x = parse_dirs(rows)
        ym = max(ym, y)
        dirs_all.update(x)
    dm = d.get("dirs") or {}
    if dirs_all and ym and len(got) == len(OA["dirs"]) and ym != dm.get("ym"):
        if dm.get("ym") and ym > dm["ym"]:
            for e in dirs_events(dm.get("rows") or {}, dirs_all, ym, d0):
                events.setdefault(e["key"], e)
        d["dirs"] = {"ym": ym, "rows": {c: {"name": x["name"], "own": x["own"], "pledge": x["pledge"]} for c, x in dirs_all.items()}}
    meets = []
    for _u, rows in grab("meet"):
        meets += parse_meet(rows, (today - timedelta(days=7)).isoformat())
    if meets:
        d["meet"] = meets
        for m in meets:
            if "臨時" in m["kind"]:
                e = _ev("egm", m["code"], m["name"], d0, f"{m['date']} 召開股東臨時會" + (f"，擬現金增資 {m['cash_raise'] / 1e8:,.1f} 億元" if m.get("cash_raise") else ""))
                e["key"] = f"egm|{m['code']}|{m['date']}"          # one event per meeting, dated when first seen
                events.setdefault(e["key"], e)
    for _u, rows in grab("fine"):
        for f in parse_fines(rows):
            k = f"fine|{f['code']}|{f['date']}|{f['penalty'][:20]}"
            if f["date"] and f["date"] >= (today - timedelta(days=KEEP_DAYS)).isoformat():
                e = _ev("fine", f["code"], f["name"], f["date"], f"{f['penalty'] or '裁罰'}：{f['law']}")
                e["key"], e["desc"] = k, f["why"]
                e["lv"] = demote_small_fine("fine", e["lv"], f["penalty"])
                events.setdefault(k, e)
    for _u, rows in grab("ctrl"):
        for c in parse_ctrl(rows):
            k = f"ctrl|{c['code']}|{c['date']}"
            if c["date"] and c["date"] >= (today - timedelta(days=KEEP_DAYS)).isoformat():
                e = _ev("ctrl", c["code"], c["name"], c["date"], "經營權異動")
                e["key"], e["desc"] = k, c["why"]
                events.setdefault(k, e)
    # 私募 list: once a day
    if now - float(d.get("priv_ts") or 0) > 20 * 3600:
        allp, ok = [], 0
        for typek in ("sii", "otc"):
            try:
                pg = post(U_PRIV, {"encodeURIComponent": "1", "step": "1", "firstin": "1", "off": "1", "TYPEK": typek, "year": str(today.year - 1911)})
                rows = parse_priv(pg.decode("utf-8", "replace") if isinstance(pg, bytes) else str(pg))
                if rows:
                    allp += rows
                    ok += 1
                time.sleep(2)
            except Exception as e:  # noqa: BLE001
                errs.append(f"priv {typek}: {e}")
        if ok == 2:
            for e in priv_events(d.get("priv") or [], allp, d0):
                events.setdefault(e["key"], e)
            d["priv"], d["priv_ts"] = allp, now
    # 每月資金貸與及背書保證: 追蹤池, after the 12th (filed by the 10th), once per month
    want = (today.replace(day=1) - timedelta(days=1)).strftime("%Y%m")
    lg = dict(d.get("lg") or {})
    if today.day >= 12:
        try:
            from .twq import seed as twq_seed, load as twq_load
            rws = (twq_load().get("rows") or twq_seed().get("rows") or {})
        except Exception:  # noqa: BLE001
            rws = {}
        for c, nm in _pool().items():
            if time.time() - t0 > budget_s:
                break
            cur = lg.get(c) or {}
            if cur.get("ym") == want or (cur.get("tried") == want and now - float(cur.get("ts") or 0) < 86400):
                continue
            try:
                pg = post(U_LG, {"encodeURIComponent": "1", "step": "1", "firstin": "1", "off": "1", "queryName": "co_id", "inpuType": "co_id",
                                 "TYPEK": "all", "isnew": "false", "co_id": c, "year": str(int(want[:4]) - 1911), "month": str(int(want[4:]))})
                x = parse_lg(pg.decode("utf-8", "replace") if isinstance(pg, bytes) else str(pg))
            except Exception as e:  # noqa: BLE001
                errs.append(f"lg {c}: {e}")
                x = {}
            if x.get("ym") == want:
                eq = ((rws.get(c) or {}).get("v") or {}).get("eq")
                for e in lg_events(c, nm, x, cur, eq * 1e5 if eq else None, d0):
                    events.setdefault(e["key"], e)
                lg[c] = {**x, "ts": now}
            else:
                lg[c] = {**cur, "tried": want, "ts": now}
            time.sleep(1.2)
        d["lg"] = lg
    for e in events.values():                              # rules can tighten later: re-check events already on file
        e["lv"] = demote_small_fine(e["cat"], e.get("lv", 1), (e.get("subject") or "") + " " + (e.get("desc") or "")[:DESC_MAX])
    cut = (today - timedelta(days=KEEP_DAYS)).isoformat()
    d["events"] = sorted((e for e in events.values() if (e.get("date") or "") >= cut), key=lambda e: (e["date"], e.get("time", "")), reverse=True)
    d.update({"names": names, "ts": now, "errs": errs[:8]})
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE)
    log.info("tw_filings: %d events kept, %s", len(d["events"]), "; ".join(errs[:3]) or "no error")
    return d


def write_seed(path: Path = SEED, d: Optional[Dict] = None) -> Dict:
    """PC → site.  Rewritten only when the events, meetings or monthly table changed."""
    d = load() if d is None else d
    if not d.get("events"):
        return {}
    pl = _pool()
    lg = {c: {k: v for k, v in x.items() if k in ("ym", "loan_parent", "loan_sub", "g_parent", "g_sub")} for c, x in (d.get("lg") or {}).items() if c in pl and x.get("ym")}
    body = {"events": d["events"], "meet": d.get("meet") or [], "lg": lg, "dirs_ym": (d.get("dirs") or {}).get("ym"),
            "n_big10": sum(len(v) for v in (d.get("big10") or {}).values())}
    old = _read(Path(path))
    if all(old.get(k) == v for k, v in body.items()):
        return {"events": len(d["events"]), "kept": old.get("fetched")}
    out = {"fetched": datetime.fromtimestamp(float(d.get("ts") or time.time()), TPE).strftime("%Y-%m-%d %H:%M 台北"), **body,
           "source": "證交所／櫃買中心 OpenAPI（重大訊息、持股逾10%大股東、董監持股、股東會公告、裁罰、經營權異動）＋公開資訊觀測站（私募一覽、每月資金貸與及背書保證）"}
    Path(path).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {"events": len(d["events"]), "fetched": out["fetched"]}


# ------------------------------------------------------------------ site side
def summary(sd: Dict, today: Optional[date] = None, days: int = 7) -> Dict:
    today = today or datetime.now(TPE).date()
    lo = (today - timedelta(days=days)).isoformat()
    cnt: Dict[str, int] = {}
    for e in sd.get("events") or []:
        if (e.get("date") or "") >= lo:
            cnt[e["cat"]] = cnt.get(e["cat"], 0) + 1
    return {"since": lo, "count": cnt}


def ai_queue(sd: Dict, done: set, today: Optional[date] = None, days: int = 10, limit: int = 10) -> List[Dict]:
    """等級 2 events of the last `days` days the routine has not read: 追蹤池 first, newest first."""
    today = today or datetime.now(TPE).date()
    lo = (today - timedelta(days=days)).isoformat()
    pl = _pool()
    ev, seen = [], set()
    for e in sd.get("events") or []:
        sig = (e.get("code"), re.sub(r"\s+", "", e.get("subject") or ""))
        if e.get("lv", 0) >= 2 and (e.get("date") or "") >= lo and e["key"] not in done and sig not in seen:   # the same notice filed twice
            seen.add(sig)
            ev.append(e)
    ev.sort(key=lambda e: (e["code"] in pl, e.get("date") or "", e.get("time") or ""), reverse=True)
    return [{"key": e["key"], "code": e["code"], "name": e.get("name"), "date": e.get("date"), "cat": CAT_ZH.get(e["cat"], (e["cat"],))[0],
             "us": CAT_ZH.get(e["cat"], ("", ""))[1], "subject": e.get("subject"), "desc": e.get("desc"), "pool": e["code"] in pl,
             "url": NEWS_URL.format(co=e["code"])} for e in ev[:limit]]
