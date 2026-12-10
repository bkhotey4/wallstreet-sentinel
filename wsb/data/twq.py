"""台股季報深度體檢：全部上市櫃每季財報的附註掃描＋抽重點（2026-12-10）。

使用者 12-10 先要了美股「追蹤池 10-Q 深度分析，並在每日排程去做掃描+深度分析+研究+結論」「並用自動，不要我手動」，接著問台股：
「附註裡同樣有背書保證、資金貸與、關係人交易、客戶集中這些內容。網站現在的台股季報速讀只看數字，沒有讀這些文字。要我比照美股做一套嗎？
==> 台股比照美股」。

台股的季報（合併財務報告，Q1～Q3 會計師核閱、年報查核）在公開資訊觀測站有一份 iXBRL 版的財報頁
（mopsov.twse.com.tw/server-java/t164sb01），每家公司格式相同，附註已經是有標籤的表格：會計師核閱（查核）報告與報告類型、
重大或有負債及未認列之合約承諾、重大期後事項、重大會計判斷、應收帳款帳齡、關係人交易、資金貸與他人、為他人背書保證、
母子公司間交易、大陸投資、銀行子公司資產品質。所以台股不用像美股那樣從全文切段落，直接讀標籤。

分三段，前兩段不花 AI 額度：
  1. 掃描（家裡電腦，tools.relay_seeds 每 3 小時接力一次；觀測站擋雲端主機）：全部上市櫃普通股約 1,800 家，每家抓最新一季
     （沒交就留上一季），每次在時間預算內輪流，約兩天掃完全市場；追蹤池（個股評分的台股名單）先掃，並補抓上一季做比較。
  2. 抽重點＋程式警訊：會計師提到繼續經營疑慮、否定或無法表示結論、非例行的保留結論、強調事項、換會計師事務所、
     資金貸與非關係人或超過限額或提列呆帳、背書保證占淨值過高或給非子公司或大幅增加、一年以上應收帳款占比高、
     應收帳款成長遠快於營收、關係人銷貨占營收比重高、或有事項提到訴訟或調查、銀行逾放比偏高 → 優先分數。
     全市場每家一列精簡結果；追蹤池或分數夠高的另寫一份重點節錄（dossier）。寫進 research_feed/tw_qdeep_seed.json。
  3. 網站建置讀 seed：twq_queue.json（待讀清單）與 twq/<代號-季別>.json（節錄）；雲端「台股季報深度體檢」排程有待讀的才讀、
     做外部研究、寫結論到 research_feed/twq_deep.json，每週一另寫一週彙整。讀過的（items 或 skipped 裡的 id）不再排進來。
客戶集中：季報（期中報告）依規定不必揭露主要客戶，年報才有；這份財報頁沒有這張表，由 AI 排程從法說會、年報摘要與新聞補。
節錄是公司申報原文，網站不改寫。"""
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
FILE = DATA_DIR / "tw_qdeep.json"                                                   # PC cache (scan state + rows + dossiers)
SEED = Path(__file__).resolve().parents[2] / "research_feed" / "tw_qdeep_seed.json"  # PC → site relay
FEED = Path(__file__).resolve().parents[2] / "research_feed" / "twq_deep.json"      # written by the cloud routine
TPE = ZoneInfo("Asia/Taipei")
SITE = "https://wallstreet-sentinel.pages.dev"
VIEW = "https://mopsov.twse.com.tw/server-java/t164sb01?step=1&CO_ID={co}&SYEAR={y}&SSEASON={q}&REPORT_ID={r}"
PDFS = "https://doc.twse.com.tw/server-java/t57sb01?step=1&colorchg=1&co_id={co}&year={roc}&seamon=&mtype=A&"
AGM = "https://doc.twse.com.tw/server-java/t57sb01?step=1&colorchg=1&co_id={co}&year={roc}&seamon=&mtype=F&"   # 股東會年報、議事手冊
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}

BUDGET_S = 300            # seconds of fetching per relay run (relay_push treats a run older than 30 min as dead)
PAUSE = 0.8               # between requests (12-10 test: each page answers in 0.4-2.4 s)
RETRY_EARLY = 2 * 86400   # not filed yet, before the deadline: look again in 2 days
RETRY_LATE = 86400        # after the deadline: daily (late filers)
RETRY_GONE = 7 * 86400    # 45 days past the deadline: weekly
PER_RUN = 6               # dossiers the routine reads per run
URGENT = 6                # score at which a filing is read even when the run is full
DOS_MIN = 4               # a company outside the 追蹤池 gets a dossier from this score up
KEEP_DOS = 60             # dossiers kept in the seed (highest score first; the rest wait in the PC cache)
DEADLINE = {1: (5, 15), 2: (8, 14), 3: (11, 14), 4: (3, 31)}                         # Q4 = next year's 3/31 (annual report)
END = {1: "0331", 2: "0630", 3: "0930", 4: "1231"}
QSTART = {1: "0101", 2: "0401", 3: "0701", 4: "1001"}


# ------------------------------------------------------------------ periods
def pkey(y: int, q: int) -> str:
    return f"{y}Q{q}"


def pparse(k: str) -> Tuple[int, int]:
    y, q = str(k).split("Q")
    return int(y), int(q)


def prev_period(y: int, q: int) -> Tuple[int, int]:
    return (y, q - 1) if q > 1 else (y - 1, 4)


def latest_ended(today: date) -> Tuple[int, int]:
    """The newest quarter whose last day has passed (12-10 → Q3 of the same year)."""
    q = (today.month - 1) // 3          # quarters fully ended this year
    return (today.year, q) if q else (today.year - 1, 4)


def deadline(y: int, q: int) -> date:
    m, d = DEADLINE[q]
    return date(y + 1 if q == 4 else y, m, d)


def roc(y: int) -> int:
    return y - 1911


# ------------------------------------------------------------------ parsing (pure)
def decode(raw) -> str:
    if isinstance(raw, str):
        return raw
    return (raw or b"").decode("cp950", "replace")      # the page says charset=big5; cp950 covers the extra characters


def sections(page: str) -> Dict[str, str]:
    """anchor id → that part of the page (each note sits under <div id="…">)."""
    ids = [(m.group(1), m.start()) for m in re.finditer(r'<div[^>]*\bid="([A-Za-z][^"]*)"', page)]
    out = {}
    for i, (k, p) in enumerate(ids):
        e = ids[i + 1][1] if i + 1 < len(ids) else len(page)
        out[k] = out.get(k, "") + page[p:e]                     # a few anchors repeat (bank asset quality: loans, then receivables)
    return out


FACT = re.compile(r'<ix:(nonFraction|nonNumeric)\b([^>]*)>(.*?)</ix:\1>', re.S)


def _attr(a: str, k: str) -> str:
    m = re.search(r'\b' + k + r'="([^"]*)"', a)
    return m.group(1) if m else ""


def text_of(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>", "\n", s or "")
    s = re.sub(r"<[^>]+>", "", s)
    s = _html.unescape(s).replace("\r", "")
    s = re.sub(r"[ \t　]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def num(s) -> Optional[float]:
    t = re.sub(r"[,\s$%]", "", str(s or ""))
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def facts(sec: str) -> List[Tuple[str, str, object]]:
    """[(local name, context, value)] in page order; numbers as float (sign attribute applied), text cleaned."""
    out = []
    for m in FACT.finditer(sec or ""):
        kind, a, body = m.groups()
        name = _attr(a, "name").split(":")[-1]
        ctx = _attr(a, "contextRef")
        if kind == "nonFraction":
            v = num(text_of(body))
            if v is not None and _attr(a, "sign") == "-":
                v = -v
        else:
            v = text_of(body)
        out.append((name, ctx, v))
    return out


def rows(sec: str, tup: str) -> List[Dict[str, object]]:
    """One dict per table row that holds a <ix:tuple name="…:tup"> (資金貸與、背書保證 …); first value of each name wins."""
    out = []
    for tr in re.split(r"(?i)<tr\b", sec or ""):
        if f':{tup}"' not in tr:
            continue
        d: Dict[str, object] = {}
        for n, _c, v in facts(tr):
            d.setdefault(n, v)
        if d:
            out.append(d)
    return out


def fact_map(sec: str) -> Dict[Tuple[str, str], object]:
    d: Dict[Tuple[str, str], object] = {}
    for n, c, v in facts(sec):
        d.setdefault((n, c), v)
    return d


def _f(x) -> float:
    return float(x) if isinstance(x, (int, float)) else 0.0


def _clip(s: str, n: int) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rsplit("\n", 1)[0] + "\n…（節錄到這裡，完整原文看財報頁）"


GOING = re.compile(r"繼續經營.{0,30}(?:重大不確定|重大疑慮|存在疑慮)|(?:重大不確定性|重大疑慮).{0,30}繼續經營")
LITIG = re.compile(r"訴訟|仲裁|起訴|求償|調查|裁罰|罰鍰|337|侵權|檢察|假扣押")
REL_OUT = {"1": "有業務往來", "5": "同業依合約互保", "6": "共同投資按持股背書", "7": "預售屋履約連帶保證"}


def auditor(sec: str) -> Dict:
    fm = {n: v for n, _c, v in facts(sec)}
    yes = sorted(n for n, v in fm.items() if v == "Y")
    body = str(fm.get("AccountantsReportBody") or "")
    emph = str(fm.get("DescriptionEmphasizeItemBody") or "").strip()
    other = str(fm.get("DescriptionOtherItemBody") or fm.get("OtherItemBody") or "").strip()
    return {"firm": str(fm.get("AccountantName") or "").strip(), "cpa": [str(fm.get(k) or "").strip() for k in ("AssuranceAccountantName1", "AssuranceAccountantName2") if fm.get(k)],
            "date": str(fm.get("ReviewAuditDate") or ""), "kind": "核閱" if "ReviewReport" in yes else ("查核" if any("Audit" in y for y in yes) else ""),
            "yes": yes, "emph": emph, "other": other, "body": body,
            "unrev_assets": _f(fm.get("EndingBalanceOfAssetsOfSubsidiariesWhoseFinancialStatementsWereOnUnauditedOrUnreviewed"))
            + _f(fm.get("EndingBalanceOfInvestmentsAccountedForUsingEquityMethodWhoseFinancialStatementsWereUnauditedOrUnreviewed"))}


def report_paras(body: str) -> str:
    """The non-boilerplate part of the auditor's report: basis for a qualified/adverse conclusion, emphasis, other matters, going concern."""
    keep, on = [], False
    for ln in (body or "").splitlines():
        t = ln.strip()
        if re.match(r"^(保留|否定|無法表示)?(結論|意見)之基礎|^強調事項|^其他事項|^繼續經營|^與繼續經營", t):
            on = True
        elif re.match(r"^(前言|範圍|結論|保留結論|保留意見|查核意見|核閱結論|管理階層|會計師|關鍵查核事項)", t) and len(t) < 20:
            on = False
        if on:
            keep.append(t)
    return "\n".join(keep)


def parse(raw, period: str) -> Dict:
    """One company's financial-report page → metrics, tables, text and flags (no network).  period 'YYYYQn'."""
    page = decode(raw)
    S = sections(page)
    y, q = pparse(period)
    end = f"{y}{END[q]}"
    ly_end = f"{y - 1}{END[q]}"
    cur_q, ly_q = f"From{y}{QSTART[q]}To{end}", f"From{y - 1}{QSTART[q]}To{ly_end}"
    ytd, ly_ytd = f"From{y}0101To{end}", f"From{y - 1}0101To{ly_end}"
    st = {}
    for k in ("BalanceSheet", "StatementOfComprehensiveIncome"):
        st.update(fact_map(S.get(k, "")))

    def pick(names, ctxs):
        for c in ctxs:
            for n in names:
                v = st.get((n, c))
                if isinstance(v, (int, float)):
                    return v
        return None
    rev_n = ("Revenue", "OperatingRevenue", "TotalOperatingRevenue", "NetRevenue", "TotalNetRevenue", "TotalRevenue",
             "NetIncomeLoss")                                       # financial companies: 淨收益
    qc, lc = (cur_q, ly_q) if q != 4 else (ytd, ly_ytd)
    m = {"rev": pick(rev_n, (qc,)), "rev_ly": pick(rev_n, (lc,)),
         "ni": pick(("ProfitLoss",), (qc,)), "ni_ly": pick(("ProfitLoss",), (lc,)),
         "eq": pick(("EquityAttributableToOwnersOfParent", "Equity"), (f"AsOf{end}",)),
         "assets": pick(("Assets",), (f"AsOf{end}",)),
         "ar": pick(("AccountsReceivableNet",), (f"AsOf{end}",)), "ar_ly": pick(("AccountsReceivableNet",), (f"AsOf{ly_end}",))}
    out: Dict = {"period": period, "m": {k: v for k, v in m.items() if v is not None}, "found": sorted(S)}
    au = auditor(S.get("ReportOfIndependentAuditors", ""))
    out["aud"] = {k: au[k] for k in ("firm", "cpa", "date", "kind", "yes")}
    # 重大事項 (or-有負債與承諾、期後事項) and 重大會計判斷
    mj = {n: v for n, _c, v in facts(S.get("MajorIssues", ""))}
    text = {"contingent": str(mj.get("SignificantContingentLiabilitiesAndUnrecognisedContractualCommitments") or ""),
            "subsequent": str(mj.get("SignificantEventsAfterTheEndOfThePeriod") or ""),
            "judgments": str((dict((n, v) for n, _c, v in facts(S.get("SourcesOfUncertaintyFromSignificantAccountingJudgmentsAssumptionsAndEstimations", "")))
                              .get("SourcesOfUncertaintyFromSignificantAccountingJudgmentsAssumptionsAndEstimations")) or ""),
            "report": report_paras(au["body"]), "emphasis": au["emph"], "other_matter": au["other"]}
    # 資金貸與他人
    loans = []
    for r in rows(S.get("LoansToOthers", ""), "LoansToOthers"):
        loans.append({"from": r.get("Lender1"), "to": r.get("Counterparty1"), "item": r.get("FinancialStatementItem"),
                      "related": str(r.get("RelatedPartyTransaction") or ""), "max": r.get("MaximumBalanceForThePeriod1"),
                      "end": r.get("EndingBalance1"), "used": r.get("ActualAmountProvided"), "rate": r.get("RangeOfInterestRates"),
                      "nature": str(r.get("NatureOfLoans") or ""), "reason": r.get("ReasonForShort-termLoans"),
                      "bad": r.get("AllowanceForBadDebts"), "lim1": r.get("LimitOfLoanAmountForIndividualCounterparty"),
                      "limall": r.get("LimitOfTotalLoanAmount1")})
    # 為他人背書保證
    guars = []
    for r in rows(S.get("EndorsementGuaranteeProvidedToOthers", ""), "EndorsementGuaranteeProvidedToOthers"):
        guars.append({"no": str(r.get("No.") or ""), "from": r.get("CompanyNameOfTheEndorserGuarantor"), "to": r.get("NameOfTheCompany"),
                      "rel": str(r.get("Relationship1") or "").strip(), "lim1": r.get("LimitOnEndorsementGuaranteeAmountProvidedToIndividualCounterparty"),
                      "max": r.get("MaximumBalanceForThePeriod"), "end": r.get("EndingBalance2"), "used": r.get("ActualAmountProvided"),
                      "collat": r.get("AmountOfEndorsementsGuaranteesSecuredWithCollateral"),
                      "ratio": r.get("RatioOfAccumulatedEndorsementGuaranteeAmountToNetAssetOfTheCompanyPerLatestFinancialStatements"),
                      "limall": r.get("LimitOfTotalGuaranteeEndorsementAmount"),
                      "cn": str(r.get("EndorsementsGuaranteesProvidedToCompanyInMainlandChina") or "") == "Y",
                      "p2s": str(r.get("EndorsementsGuaranteesProvidedToSubsidiaryByParentCompany") or "") == "Y"})
    # 應收帳款帳齡
    rc = facts(S.get("TradeAndOtherReceivables", ""))
    aging, lab = [], None
    for n, c, v in rc:
        if n == "AgeDistribution":
            lab = str(v)
        elif n == "Amount2" and lab and c == f"AsOf{end}" and isinstance(v, (int, float)):
            aging.append((lab, v))
            lab = None
    # 關係人交易
    rel = fact_map(S.get("TransactionsBetweenRelatedParties", ""))
    rel_rev = rel.get(("TotalOperationRevenue", qc))
    rel_ar = rel.get(("TotalAmountsReceivableFromRelatedParties", f"AsOf{end}"))
    rel_txt = text_of(S.get("TransactionsBetweenRelatedParties", ""))
    i = rel_txt.find("與關係人間之重大交易事項")
    text["related"] = rel_txt[i:] if i >= 0 else rel_txt
    # 大陸投資
    cn = rows(S.get("InvestmentInMainlandChina", ""), "LimitOnInvestmentInMainlandChina")
    cn_acc = sum(_f(r.get("AccumulatedInvestmentInMainlandChinaAtTheEndOfThePeriod")) for r in cn)
    cn_lim = sum(_f(r.get("UpperLimitOnInvestmentInMainlandChinaImposedByTheInvestmentCommissionOfMOEA")) for r in cn)
    # 銀行子公司資產品質
    bq, co = [], ""
    for n, c, v in facts(S.get("AssetQualityForBankSubsidiaries", "")):      # one block per bank; the last ratio row is the bank total
        if n == "NameOfTheCompany":
            co = str(v)
            bq.append({"co": co, "npl": None, "cov": None})
        elif bq and c == f"AsOf{end}" and isinstance(v, (int, float)) and n in ("Non-PerformingLoansRatio", "CoverageRatio"):
            bq[-1]["npl" if n.startswith("Non") else "cov"] = v
    bq = [b for b in bq if b["npl"] is not None]
    out.update({"loans": loans, "guars": guars, "aging": aging, "text": text,
                "rel": {"rev": rel_rev, "ar": rel_ar}, "cn": {"acc": cn_acc, "lim": cn_lim} if cn else {}, "bank": bq,
                "unrev_assets": au["unrev_assets"]})
    out["agg"] = aggregate(out)
    return out


def aggregate(x: Dict) -> Dict:
    """Totals and ratios the flags and the card use (amounts in NT$ thousand, as filed)."""
    m = x.get("m") or {}
    eq = _f(m.get("eq"))
    loans, guars = x.get("loans") or [], x.get("guars") or []
    loan_end = sum(_f(r.get("end")) for r in loans)
    loan_out = sum(_f(r.get("end")) for r in loans if str(r.get("related")).strip() in ("否", "N", "n"))
    loan_bad = sum(_f(r.get("bad")) for r in loans)
    loan_over = [r.get("to") for r in loans if _f(r.get("lim1")) and _f(r.get("end")) > _f(r.get("lim1")) * 1.001]
    parent = [r for r in guars if r.get("no") in ("0", "")]
    g_end = sum(_f(r.get("end")) for r in guars)
    g_parent = sum(_f(r.get("end")) for r in parent)
    g_ratio = max([_f(r.get("ratio")) for r in parent] or [0.0])
    if not g_ratio and eq and g_parent:
        g_ratio = round(g_parent / eq * 100, 2)
    g_out = [(r.get("to"), REL_OUT[r["rel"]], _f(r.get("end"))) for r in guars if r.get("rel") in REL_OUT and _f(r.get("end")) > 0]
    g_over = [r.get("to") for r in guars if _f(r.get("lim1")) and _f(r.get("end")) > _f(r.get("lim1")) * 1.001]
    aging = x.get("aging") or []
    tot = sum(v for _l, v in aging if not re.search(r"合計|總計|備抵|減", _l)) or 0
    old = sum(v for l, v in aging if re.search(r"361|365|一年以上|1年以上|超過一年|360天以上|366", l))
    over180 = sum(v for l, v in aging if re.search(r"181|271|270-360|361|365|一年|1年|366|180天以上|超過", l))
    rev, rev_ly, ar, ar_ly = (m.get(k) for k in ("rev", "rev_ly", "ar", "ar_ly"))
    g = lambda a, b: round((a / b - 1) * 100, 1) if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b > 0 else None  # noqa: E731
    rr = (x.get("rel") or {}).get("rev")
    return {"loan_end": loan_end, "loan_out": loan_out, "loan_bad": loan_bad, "loan_over": loan_over,
            "g_end": g_end, "g_parent": g_parent, "g_ratio": g_ratio, "g_out": g_out, "g_over": g_over,
            "g_cn": sum(_f(r.get("end")) for r in guars if r.get("cn")),
            "ar_old_pct": round(old / tot * 100, 1) if tot else None, "ar_180_pct": round(over180 / tot * 100, 1) if tot else None,
            "rev_yoy": g(rev, rev_ly), "ar_yoy": g(ar, ar_ly),
            "rel_rev_pct": round(_f(rr) / rev * 100, 1) if isinstance(rr, (int, float)) and isinstance(rev, (int, float)) and rev > 0 else None,
            "unrev_pct": round(_f(x.get("unrev_assets")) / _f(m.get("assets")) * 100, 1) if _f(m.get("assets")) else None,
            "npl": max([_f(b.get("npl")) for b in x.get("bank") or []] or [0.0])}


FLAG_ZH = {"going": ("會計師提到繼續經營有重大不確定性", 6), "adverse": ("會計師出具否定或無法表示的結論", 6),
           "qualified": ("非例行的保留結論", 4), "auditor": ("換了會計師事務所", 4), "loan_over": ("資金貸與超過單一對象限額", 4),
           "loan_out": ("資金貸與給非關係人", 3), "loan_bad": ("資金貸與已提列呆帳", 3), "unrev": ("未經會計師核閱的子公司占總資產兩成以上", 2),
           "emphasis": ("會計師報告有強調事項", 2), "guar_high": ("母公司背書保證超過淨值一半", 2), "guar_out": ("背書保證給非子公司", 2),
           "guar_jump": ("背書保證比上一季大增", 2), "guar_over": ("背書保證超過單一對象限額", 3), "ar_old": ("一年以上應收帳款占一成以上", 2),
           "ar_fast": ("應收帳款成長遠快於營收", 2), "rel_sales": ("關係人銷貨占營收三成以上", 2), "npl": ("銀行子公司逾放比偏高", 2),
           "litig": ("或有事項提到訴訟、仲裁或調查", 1), "loss": ("本季由盈轉虧", 1), "annual": ("年報（查核，內容最完整）", 1)}


def flags(x: Dict, prev: Optional[Dict] = None) -> List[str]:
    a, aud, t, m = x.get("agg") or {}, x.get("aud") or {}, x.get("text") or {}, x.get("m") or {}
    yes = set(aud.get("yes") or [])
    f = []
    if GOING.search((t.get("report") or "") + (t.get("emphasis") or "")):
        f.append("going")
    if any(re.search(r"Adverse|Disclaimer", y) for y in yes):
        f.append("adverse")
    minor = {"QualifiedOpinionAbstract", "FinancialStatementsOfNonmajorSubsidiaryOrInvestmentAccountedForUsingEquityMethodHaveNotBeenAuditedOrReviewed"}
    if "QualifiedOpinionAbstract" in yes and not ({y for y in yes if "Qualified" in y or "NotBeenAudited" in y or "Subsidiar" in y} <= minor):
        f.append("qualified")
    if (a.get("unrev_pct") or 0) >= 20:
        f.append("unrev")
    if (t.get("emphasis") or "").strip():
        f.append("emphasis")
    if prev and (prev.get("aud") or {}).get("firm") and aud.get("firm") and _firm(prev["aud"]["firm"]) != _firm(aud["firm"]):
        f.append("auditor")
    if a.get("loan_over"):
        f.append("loan_over")
    if a.get("loan_out", 0) > 0:
        f.append("loan_out")
    if a.get("loan_bad", 0) > 0:
        f.append("loan_bad")
    if (a.get("g_ratio") or 0) >= 50:
        f.append("guar_high")
    if a.get("g_out"):
        f.append("guar_out")
    if a.get("g_over"):
        f.append("guar_over")
    pa = (prev or {}).get("agg") or {}
    eq = _f(m.get("eq"))
    if pa and a.get("g_end", 0) > 1.5 * _f(pa.get("g_end")) and eq and a.get("g_end", 0) - _f(pa.get("g_end")) >= 0.1 * eq:
        f.append("guar_jump")
    if (a.get("ar_old_pct") or 0) >= 10:
        f.append("ar_old")
    if a.get("ar_yoy") is not None and a.get("rev_yoy") is not None and a["ar_yoy"] >= 30 and a["ar_yoy"] - a["rev_yoy"] >= 30:
        f.append("ar_fast")
    if (a.get("rel_rev_pct") or 0) >= 30:
        f.append("rel_sales")
    if (a.get("npl") or 0) >= 0.5:
        f.append("npl")
    if LITIG.search(t.get("contingent") or ""):
        f.append("litig")
    if isinstance(m.get("ni"), (int, float)) and isinstance(m.get("ni_ly"), (int, float)) and m["ni"] < 0 < m["ni_ly"]:
        f.append("loss")
    if x.get("period", "").endswith("Q4"):
        f.append("annual")
    return f


def _firm(s: str) -> str:
    return re.sub(r"聯合|會計師事務所|事務所|\s", "", s or "")


def score(fl: List[str], pool: bool) -> Tuple[int, List[str]]:
    s, why = 0, []
    for k in fl:
        zh, w = FLAG_ZH.get(k, (k, 1))
        s += w
        why.append(zh)
    return s + (1 if pool else 0), why


def compact(code: str, name: str, x: Dict, fl: List[str], sc: int, rid: str) -> Dict:
    """One line per company for the full-market table (amounts in NT$ 億)."""
    a, m = x.get("agg") or {}, x.get("m") or {}
    yi = lambda v: round(v / 1e5, 1) if isinstance(v, (int, float)) else None  # noqa: E731
    return {"n": name, "p": x.get("period"), "r": rid, "f": fl, "s": sc, "a": (x.get("aud") or {}).get("firm", ""),
            "d": (x.get("aud") or {}).get("date", ""), "k": (x.get("aud") or {}).get("kind", ""),
            "v": {k: v for k, v in {"rev": yi(m.get("rev")), "eq": yi(m.get("eq")), "loan": yi(a.get("loan_end")), "loan_out": yi(a.get("loan_out")),
                                    "g": yi(a.get("g_end")), "g_ratio": a.get("g_ratio") or None, "ar_old": a.get("ar_old_pct"),
                                    "rel": a.get("rel_rev_pct"), "rev_yoy": a.get("rev_yoy"), "ar_yoy": a.get("ar_yoy"),
                                    "npl": a.get("npl") or None}.items() if v not in (None, 0, 0.0)}}


def dossier(code: str, name: str, x: Dict, fl: List[str], sc: int, rid: str, prev: Optional[Dict] = None) -> Dict:
    """The excerpt the AI routine reads first (company text, cut, not rewritten)."""
    y, q = pparse(x["period"])
    t = x.get("text") or {}
    yi = lambda v: round(v / 1e5, 2) if isinstance(v, (int, float)) else None  # noqa: E731
    loans = sorted(x.get("loans") or [], key=lambda r: -_f(r.get("end")))[:12]
    guars = sorted(x.get("guars") or [], key=lambda r: -_f(r.get("end")))[:12]
    pa = (prev or {}).get("agg") or {}
    return {"id": f"{code}-{x['period']}", "code": code, "name": name, "period": x["period"],
            "form": "年度財務報告（查核）" if q == 4 else f"第{q}季財務報告（核閱）",
            "url": VIEW.format(co=code, y=y, q=q, r=rid), "pdfs": PDFS.format(co=code, roc=roc(y)), "agm": AGM.format(co=code, roc=roc(y)),
            "flags": [FLAG_ZH.get(k, (k, 0))[0] for k in fl], "score": sc, "auditor": x.get("aud"),
            "prev_auditor": ((prev or {}).get("aud") or {}).get("firm", ""),
            "numbers_億": {"營收（本季）": yi((x.get("m") or {}).get("rev")), "營收（去年同季）": yi((x.get("m") or {}).get("rev_ly")),
                          "稅後淨利（本季）": yi((x.get("m") or {}).get("ni")), "稅後淨利（去年同季）": yi((x.get("m") or {}).get("ni_ly")),
                          "母公司業主權益": yi((x.get("m") or {}).get("eq")), "應收帳款": yi((x.get("m") or {}).get("ar")),
                          "資金貸與期末合計": yi((x.get("agg") or {}).get("loan_end")), "貸給非關係人": yi((x.get("agg") or {}).get("loan_out")),
                          "背書保證期末合計": yi((x.get("agg") or {}).get("g_end")), "上一季背書保證合計": yi(pa.get("g_end")) if pa else None},
            "ratios_%": {"母公司背書保證占淨值": (x.get("agg") or {}).get("g_ratio"), "一年以上應收帳款占比": (x.get("agg") or {}).get("ar_old_pct"),
                         "半年以上應收帳款占比": (x.get("agg") or {}).get("ar_180_pct"), "營收年增": (x.get("agg") or {}).get("rev_yoy"),
                         "應收帳款年增": (x.get("agg") or {}).get("ar_yoy"), "關係人銷貨占營收": (x.get("agg") or {}).get("rel_rev_pct"),
                         "未核閱子公司占總資產": (x.get("agg") or {}).get("unrev_pct"), "銀行逾放比": (x.get("agg") or {}).get("npl") or None},
            "sections": {"會計師報告（非制式段落）": _clip(t.get("report") or "", 3000), "強調事項": _clip(t.get("emphasis") or "", 1500),
                         "其他事項": _clip(t.get("other_matter") or "", 1000),
                         "重大或有負債及未認列之合約承諾": _clip(t.get("contingent") or "", 3500), "重大期後事項": _clip(t.get("subsequent") or "", 2500),
                         "重大會計判斷與估計": _clip(t.get("judgments") or "", 1800), "關係人交易": _clip(t.get("related") or "", 3000)},
            "loans": [{k: r.get(k) for k in ("from", "to", "related", "end", "used", "rate", "nature", "reason", "bad", "lim1")} for r in loans],
            "guarantees": [{k: r.get(k) for k in ("from", "to", "rel", "end", "used", "collat", "ratio", "cn")} for r in guars],
            "aging": x.get("aging"), "mainland": x.get("cn"), "bank": x.get("bank"),
            "units": "金額除 numbers_億 外都是新臺幣仟元；資金貸與性質 1＝有業務往來、2＝短期融通；背書保證關係 1＝有業務往來、2～4＝子公司或母公司、"
                     "5＝同業依合約互保、6＝共同投資按持股、7＝預售屋履約連帶保證",
            "note": "公開資訊觀測站財報頁（iXBRL）的節錄，網站只去掉 HTML；完整原文看 url（財報頁）與 pdfs（電子書 PDF）；股東會年報與議事手冊看 agm。"}


# ------------------------------------------------------------------ cache / feed
def _read(p: Path) -> Dict:
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def load() -> Dict:
    return _read(FILE)


def seed(path: Optional[Path] = None) -> Dict:
    return _read(Path(path or SEED))


def feed(path: Optional[Path] = None) -> Dict:
    d = _read(Path(path or FEED))
    return d if isinstance(d, dict) else {}


def done_ids(fd: Dict) -> set:
    out = set()
    for k in ("items", "skipped"):
        for x in fd.get(k) or []:
            if isinstance(x, dict) and x.get("id"):
                out.add(str(x["id"]).strip())
    return out


def pool() -> Dict[str, str]:
    """code → 中文名: the public 追蹤池 (個股評分的台股名單)."""
    try:
        from .stocks import universe
        return {s.split(".")[0]: v[0] for s, v in ((universe().get("tw") or {}).get("symbols") or {}).items()}
    except Exception:  # noqa: BLE001
        return {}


def market() -> Dict[str, Dict]:
    """code → {name, ind, board}: listed + OTC common stocks (fullmarket list; 4 digits, 1-9, not ETFs)."""
    try:
        lists = (json.loads((DATA_DIR / "fullmarket_lists.json").read_text(encoding="utf-8")).get("markets") or {}).get("tw") or []
    except (OSError, ValueError):
        lists = []
    out = {}
    for r in lists:
        c = str(r.get("code") or "")
        if re.fullmatch(r"[1-9]\d{3}", c) and r.get("ind") not in ("ETF", "ETN", "受益證券"):
            out[c] = {"name": r.get("name") or c, "ind": r.get("ind") or "", "board": r.get("board") or ""}
    for c, n in pool().items():
        out.setdefault(c, {"name": n, "ind": "", "board": ""})
    return out


# ------------------------------------------------------------------ scan (PC)
def has_report(page: str) -> bool:
    return len(re.findall(r'<li[^>]*>\s*<a[^>]*href="#', page)) >= 5


def blocked(page: str) -> bool:
    return bool(re.search(r"查詢過於頻繁|FOR SECURITY REASONS|系統忙碌|頁面無法執行", page[:6000]))


def order(codes: List[str], st: Dict, pl: Dict, now: float) -> List[str]:
    """Pure: 追蹤池 first, then never-tried, then the longest-waiting."""
    return sorted(codes, key=lambda c: (c not in pl, bool((st.get(c) or {}).get("ts")), float((st.get(c) or {}).get("ts") or 0)))


def due(s: Dict, target: str, today: date, now: float) -> bool:
    """Pure: fetch this company's target quarter now?"""
    if (s or {}).get("have") == target:
        return False
    ts = float((s or {}).get("ts") or 0)
    if not ts:
        return True
    dl = deadline(*pparse(target))
    wait = RETRY_EARLY if today <= dl else (RETRY_LATE if today <= dl + timedelta(days=45) else RETRY_GONE)
    return now - ts >= wait


def fetch_page(get: Callable[[str], bytes], code: str, period: str, rid_first: str = "C") -> Tuple[Optional[str], str, str]:
    """(page or None, report id used, 'ok' | 'none' | 'blocked').  Consolidated (C) first; companies without subsidiaries file A."""
    y, q = pparse(period)
    last = "none"
    for rid in dict.fromkeys([rid_first, "C", "A"]):
        page = decode(get(VIEW.format(co=code, y=y, q=q, r=rid)))
        if blocked(page):
            return None, rid, "blocked"
        if has_report(page):
            return page, rid, "ok"
        time.sleep(PAUSE / 2)
    return None, rid_first, last


def refresh(get: Optional[Callable[[str], bytes]] = None, budget_s: float = BUDGET_S, now: Optional[float] = None,
            today: Optional[date] = None) -> Dict:
    """PC: scan the next batch.  get(url) → bytes (default: mops_session).  Returns the cache."""
    now = time.time() if now is None else now
    today = today or datetime.fromtimestamp(now, TPE).date()
    if get is None:
        from .mops_rt import mops_session
        sess = mops_session()

        def get(u):  # noqa: E306
            r = sess.get(u, headers=HDR, timeout=60)
            return r.content
    d = load()
    st, rws, dos, prv = (dict(d.get(k) or {}) for k in ("st", "rows", "dos", "prev"))
    target = pkey(*latest_ended(today))
    mk, pl = market(), pool()
    t0, n_ok, n_none, err = time.time(), 0, 0, ""
    for c in order(list(mk), st, pl, now):
        if time.time() - t0 > budget_s:
            break
        s = st.get(c) or {}
        if not due(s, target, today, now):
            continue
        try:
            page, rid, how = fetch_page(get, c, target, s.get("rid") or "C")
        except Exception as e:  # noqa: BLE001
            err = f"{c}: {e if str(e) else type(e).__name__}"
            st[c] = {**s, "ts": now - RETRY_LATE + 3600}               # try again in an hour
            continue
        if how == "blocked":
            err = "觀測站回覆查詢過於頻繁，這一輪先停"
            break
        if how == "none":
            st[c] = {**s, "ts": now, "miss": target}
            n_none += 1
            time.sleep(PAUSE)
            continue
        try:
            x = parse(page, target)
        except Exception as e:  # noqa: BLE001
            err = f"{c} parse: {e}"
            st[c] = {**s, "ts": now}
            continue
        prev = prv.get(c) if (prv.get(c) or {}).get("period") == pkey(*prev_period(*pparse(target))) else None
        if not prev and (d.get("full") or {}).get(c, {}).get("period") == pkey(*prev_period(*pparse(target))):
            prev = d["full"][c]
        n_ok += 1
        _store(c, mk[c]["name"], x, rid, prev, c in pl, st, rws, dos, prv, d, now)
        time.sleep(PAUSE)
    # 追蹤池: the previous quarter too (auditor change, guarantee jump), while time is left
    for c in [c for c in pl if c in mk]:
        if time.time() - t0 > budget_s or err.startswith("觀測站"):
            break
        r = rws.get(c) or {}
        pp = pkey(*prev_period(*pparse(r["p"]))) if r.get("p") else None
        if not pp or (prv.get(c) or {}).get("period") == pp or (st.get(c) or {}).get("prev_try") == pp:
            continue
        st[c] = {**(st.get(c) or {}), "prev_try": pp}
        try:
            page, rid, how = fetch_page(get, c, pp, (st.get(c) or {}).get("rid") or "C")
        except Exception:  # noqa: BLE001
            continue
        if how == "blocked":
            break
        if page:
            x = parse(page, pp)
            prv[c] = _slim(x)
            cur = (d.get("full") or {}).get(c)
            if cur and cur.get("period") == r["p"]:                    # re-flag the current quarter against it
                _store(c, mk[c]["name"], cur, r.get("r") or rid, prv[c], True, st, rws, dos, prv, d, now, refetch=False)
        time.sleep(PAUSE)
    d.update({"st": st, "rows": rws, "dos": dos, "prev": prv, "ts": now, "target": target,
              "last": {"ok": n_ok, "none": n_none, "err": err, "secs": round(time.time() - t0)}})
    _save(d)
    log.info("twq: %d parsed, %d not filed, %s", n_ok, n_none, err or "no error")
    return d


def _slim(x: Dict) -> Dict:
    """What a later quarter compares against (no long text)."""
    return {"period": x.get("period"), "aud": x.get("aud"), "agg": x.get("agg"), "m": x.get("m")}


def _store(c, name, x, rid, prev, in_pool, st, rws, dos, prv, d, now, refetch=True) -> None:
    fl = flags(x, prev)
    sc, _why = score(fl, in_pool)
    old = rws.get(c) or {}
    if old.get("p") and old.get("p") != x["period"]:                    # a new quarter: the old one becomes the comparison
        full_old = (d.get("full") or {}).get(c)
        if full_old and full_old.get("period") == old.get("p"):
            prv[c] = _slim(full_old)
    rws[c] = compact(c, name, x, fl, sc, rid)
    d.setdefault("full", {})[c] = x if (in_pool or sc >= DOS_MIN) else _slim(x)
    if in_pool or sc >= DOS_MIN:
        dos[f"{c}-{x['period']}"] = dossier(c, name, x, fl, sc, rid, prev)
    for k in [k for k in dos if k.startswith(c + "-") and k != f"{c}-{x['period']}"]:
        dos.pop(k)
    if refetch:
        st[c] = {**(st.get(c) or {}), "ts": now, "have": x["period"], "rid": rid, "miss": None}


def _save(d: Dict) -> None:
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE)


def write_seed(path: Path = SEED, feed_path: Optional[Path] = None, d: Optional[Dict] = None) -> Dict:
    """PC → site: every company's one-line result + the highest-scoring unread dossiers.  The file is rewritten only when
    a row or a dossier changed (the relay commits every changed seed; ~1 MB every 3 h of identical data would bloat the repo)."""
    d = load() if d is None else d
    if not d.get("rows"):
        return {}
    done = done_ids(feed(feed_path or Path(path).with_name("twq_deep.json")))
    dos = {k: v for k, v in (d.get("dos") or {}).items() if k not in done}
    keep = dict(sorted(dos.items(), key=lambda kv: -int(kv[1].get("score") or 0))[:KEEP_DOS])
    old = _read(Path(path))
    res = {"rows": len(d["rows"]), "dos": len(keep), "last": d.get("last")}
    if old.get("rows") == d["rows"] and old.get("dos") == keep:
        return {**res, "kept": old.get("fetched")}
    out = {"fetched": datetime.fromtimestamp(float(d.get("ts") or time.time()), TPE).strftime("%Y-%m-%d %H:%M 台北"),
           "target": d.get("target"), "rows": d["rows"], "dos": keep, "n_dos": len(dos), "market": len(market()),
           "source": "公開資訊觀測站財報頁（iXBRL，mopsov.twse.com.tw/server-java/t164sb01）"}
    Path(path).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {**res, "fetched": out["fetched"]}


# ------------------------------------------------------------------ site side (queue + dossiers)
def _tpe(now: float) -> datetime:
    return datetime.fromtimestamp(now, TPE)


def week_due(fd: Dict, now: float) -> bool:
    t = _tpe(now)
    if t.weekday() != 0:
        return False
    wk = str(((fd.get("week") or {}).get("date")) or "")
    if wk and wk >= (t.date() - timedelta(days=6)).isoformat():
        return False
    lo = (t.date() - timedelta(days=7)).isoformat()
    return any(str(x.get("analyzed") or "") >= lo for x in fd.get("items") or [] if isinstance(x, dict))


def board(sd: Dict) -> Dict:
    """Full-market tally of the program flags for the newest quarter on file."""
    rws = sd.get("rows") or {}
    tgt = sd.get("target") or max([r.get("p") or "" for r in rws.values()] or [""])
    cur = {c: r for c, r in rws.items() if r.get("p") == tgt}
    cnt: Dict[str, int] = {}
    for r in cur.values():
        for f in r.get("f") or []:
            cnt[f] = cnt.get(f, 0) + 1
    top = sorted(([c, r] for c, r in cur.items() if (r.get("s") or 0) >= DOS_MIN), key=lambda cr: -(cr[1].get("s") or 0))
    return {"period": tgt, "n": len(cur), "n_all": len(rws), "market": sd.get("market"), "count": cnt, "top": top}


def _filings(fs: Optional[Dict], fd: Dict, now: float) -> List[Dict]:
    """台股申報雷達: important (等級 2) filings of the last 10 days the routine has not read yet."""
    try:
        from . import tw_filings as TF
        fs = TF.seed() if fs is None else fs
        done = {str(x.get("key")) for x in fd.get("events") or [] if isinstance(x, dict) and x.get("key")}
        return TF.ai_queue(fs or {}, done, _tpe(now).date())
    except Exception as e:  # noqa: BLE001
        log.info("twq: filings queue skipped: %s", e)
        return []


def queue(sd: Optional[Dict] = None, fd: Optional[Dict] = None, now: Optional[float] = None, fs: Optional[Dict] = None) -> Dict:
    sd = seed() if sd is None else sd
    fd = feed() if fd is None else fd
    now = time.time() if now is None else now
    done = done_ids(fd)
    events = _filings(fs, fd, now)
    pend = []
    for k, x in (sd.get("dos") or {}).items():
        if k in done:
            continue
        sc = int(x.get("score") or 0)
        pend.append({"id": k, "code": x.get("code"), "name": x.get("name"), "period": x.get("period"), "form": x.get("form"),
                     "url": x.get("url"), "pdfs": x.get("pdfs"), "agm": x.get("agm"), "score": sc, "urgent": sc >= URGENT, "why": x.get("flags") or [],
                     "dossier": f"{SITE}/twq/{k}.json", "auditor": (x.get("auditor") or {}).get("firm", "")})
    pend.sort(key=lambda r: (r["score"], str(r["period"])), reverse=True)
    wk = week_due(fd, now)
    b = board(sd)
    why = []
    if pend:
        why.append("有 %d 份季報還沒讀" % len(pend))
    if events:
        why.append("有 %d 則重要申報還沒讀" % len(events))
    if wk:
        why.append("週一彙整")
    return {"updated": sd.get("fetched") or "", "run": bool(pend) or bool(events) or wk,
            "why": "；".join(why) or "沒有新的台股季報或重要申報要讀，也不是彙整日",
            "events": events, "n_events": len(events),
            "week_due": wk, "per_run": PER_RUN, "urgent_at": URGENT, "pending": pend, "n_pending": len(pend),
            "n_waiting": max(0, int(sd.get("n_dos") or 0) - len(sd.get("dos") or {})), "n_done": len(done),
            "period": b["period"], "scanned": b["n"], "market": b["market"],
            "note": "家裡電腦每 3 小時輪流掃全部上市櫃最新一季財報附註，先抽重點與程式警訊；這份清單是給雲端 AI 排程讀的待讀順序（分數高的先讀）。"}


def write_out(out: Path, sd: Optional[Dict] = None) -> Dict:
    sd = seed() if sd is None else sd
    q = queue(sd)
    (out / "twq_queue.json").write_text(json.dumps(q, ensure_ascii=False), encoding="utf-8")
    sub = out / "twq"
    sub.mkdir(parents=True, exist_ok=True)
    for r in q["pending"]:
        x = (sd.get("dos") or {}).get(r["id"])
        if x:
            (sub / f"{r['id']}.json").write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    return q
