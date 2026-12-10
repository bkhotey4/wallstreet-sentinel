"""台股季報深度體檢（12-10）：財報頁解析、警訊、全市場掃描、seed、待讀清單、卡片。Run: python -m tests.test_twq"""
import json
import tempfile
from datetime import date
from pathlib import Path

from wsb.data import twq as Q

BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區")


def nf(name, ctx, v, sign=""):
    s = f' sign="-"' if sign else ""
    return f'<td><pre><ix:nonFraction name="tifrs-notes:{name}" contextRef="{ctx}" scale="3" unitRef="TWD"{s}>{v}</ix:nonFraction></pre></td>'


def nn(name, ctx, v, ns="tifrs-notes"):
    return f'<td><pre><ix:nonNumeric name="{ns}:{name}" contextRef="{ctx}" escape="true">{v}</ix:nonNumeric></pre></td>'


def page(firm="甲聯合會計師事務所", going=True, ratio="62.50", loan_rel="否", bad="1,000", missing=False) -> bytes:
    """Same tag shapes as the real 觀測站 t164sb01 page (big5), cut to what the parser reads."""
    if missing:
        return "<html><body>查無資料</body></html>".encode("cp950")
    nav = "".join(f'<li><a href="#{k}">{k}</a></li>' for k in ("BalanceSheet", "StatementOfComprehensiveIncome", "ReportOfIndependentAuditors",
                                                              "MajorIssues", "TradeAndOtherReceivables", "LoansToOthers", "EndorsementGuaranteeProvidedToOthers"))
    q, ly = "From20260701To20260930", "From20250701To20250930"
    bs = ('<div id="BalanceSheet"></div><table><tr>'
          '<td><ix:nonFraction name="ifrs-full:EquityAttributableToOwnersOfParent" contextRef="AsOf20260930">1,000,000</ix:nonFraction></td>'
          '<td><ix:nonFraction name="ifrs-full:Assets" contextRef="AsOf20260930">3,000,000</ix:nonFraction></td>'
          '<td><ix:nonFraction name="tifrs-bsci-ci:AccountsReceivableNet" contextRef="AsOf20260930">900,000</ix:nonFraction></td>'
          '<td><ix:nonFraction name="tifrs-bsci-ci:AccountsReceivableNet" contextRef="AsOf20250930">500,000</ix:nonFraction></td></tr></table>')
    inc = ('<div id="StatementOfComprehensiveIncome"></div><table><tr>'
           f'<td><ix:nonFraction name="ifrs-full:Revenue" contextRef="{q}">1,100,000</ix:nonFraction></td>'
           f'<td><ix:nonFraction name="ifrs-full:Revenue" contextRef="{ly}">1,000,000</ix:nonFraction></td>'
           f'<td><ix:nonFraction name="ifrs-full:ProfitLoss" contextRef="{q}" sign="-">20,000</ix:nonFraction></td>'
           f'<td><ix:nonFraction name="ifrs-full:ProfitLoss" contextRef="{ly}">50,000</ix:nonFraction></td></tr></table>')
    body = ("乙公司 公鑒：\n前言\n本會計師核閱竣事。\n"
            + ("繼續經營有關之重大不確定性\n如附註所述，乙公司連續虧損，流動負債超過流動資產，顯示繼續經營之能力存在重大不確定性。\n" if going else "")
            + "核閱結論\n並未發現有未依照準則編製之情事。")
    ar = ('<div id="ReportOfIndependentAuditors"></div><table>'
          + "<tr>" + nn("AccountantName", "AsOf20261110", firm, "tifrs-ar") + "</tr>"
          + "<tr>" + nn("ReviewAuditDate", "AsOf20261110", "2026-11-10", "tifrs-ar") + "</tr>"
          + "<tr>" + nn("ReviewReport", "AsOf20261110", "Y", "tifrs-ar") + "</tr>"
          + "<tr>" + nn("UnqualifiedOpinionAbstract", "AsOf20261110", "Y", "tifrs-ar") + "</tr>"
          + "<tr>" + nn("AccountantsReportBody", "AsOf20261110", body, "tifrs-ar") + "</tr></table>")
    mj = ('<div id="MajorIssues"></div><table><tr>'
          + nn("SignificantContingentLiabilitiesAndUnrecognisedContractualCommitments", "From20260101To20260930", "本公司遭客戶提起訴訟求償 3 億元，目前審理中。")
          + nn("SignificantEventsAfterTheEndOfThePeriod", "From20260101To20260930", "本公司於 10 月辦理私募。") + "</tr></table>")
    rc = ('<div id="TradeAndOtherReceivables"></div><table>'
          + "".join(f'<tr>{nn("AgeDistribution", "AsOf20260930", lab)}{nf("Amount2", "AsOf20260930", v)}{nf("Amount2", "AsOf20251231", "1")}</tr>'
                    for lab, v in (("未逾期", "700,000"), ("91-180天", "50,000"), ("361天以上", "150,000"), ("合計", "900,000"))) + "</table>")
    loans = ('<div id="LoansToOthers"></div><table><tr><th>資金貸與他人</th></tr><tr><ix:tuple name="tifrs-notes:LoansToOthers">'
             + nn("No.", "x", "0") + nn("Lender1", "x", "乙公司") + nn("Counterparty1", "x", "丙建設") + nn("RelatedPartyTransaction", "x", loan_rel)
             + nf("MaximumBalanceForThePeriod1", "x", "300,000") + nf("EndingBalance1", "x", "250,000") + nf("ActualAmountProvided", "x", "250,000")
             + nn("NatureOfLoans", "x", "2") + nf("AllowanceForBadDebts", "x", bad) + nf("LimitOfLoanAmountForIndividualCounterparty", "x", "200,000")
             + "</ix:tuple></tr></table>")
    gu = ('<div id="EndorsementGuaranteeProvidedToOthers"></div><table><tr><ix:tuple name="tifrs-notes:EndorsementGuaranteeProvidedToOthers">'
          + nn("No.", "x", "0") + nn("CompanyNameOfTheEndorserGuarantor", "x", "乙公司") + '<ix:tuple name="tifrs-notes:Counterparty2">'
          + nn("NameOfTheCompany", "x", "丁公司") + nn("Relationship1", "x", "1") + "</ix:tuple>"
          + nf("LimitOnEndorsementGuaranteeAmountProvidedToIndividualCounterparty", "x", "2,000,000") + nf("EndingBalance2", "AsOf20260930", "625,000")
          + f'<td><ix:nonFraction name="tifrs-notes:RatioOfAccumulatedEndorsementGuaranteeAmountToNetAssetOfTheCompanyPerLatestFinancialStatements" contextRef="x">{ratio}</ix:nonFraction>%</td>'
          + nn("EndorsementsGuaranteesProvidedToCompanyInMainlandChina", "x", "N") + "</ix:tuple></tr></table>")
    html = f"<html><head><META charset=big5></head><body><ul>{nav}</ul>{bs}{inc}{ar}{mj}{rc}{loans}{gu}</body></html>"
    return html.encode("cp950")


def test_parse_and_flags():
    x = Q.parse(page(), "2026Q3")
    m, a = x["m"], x["agg"]
    assert m["rev"] == 1100000 and m["ni"] == -20000 and m["eq"] == 1000000, m
    assert a["loan_out"] == 250000 and a["loan_bad"] == 1000 and a["loan_over"] == ["丙建設"], a
    assert a["g_ratio"] == 62.5 and a["g_out"] and a["g_out"][0][1] == "有業務往來", a
    assert a["ar_old_pct"] == 16.7 and a["ar_yoy"] == 80.0 and a["rev_yoy"] == 10.0, a
    assert "重大不確定性" in x["text"]["report"] and "核閱竣事" not in x["text"]["report"], x["text"]["report"]
    fl = Q.flags(x, {"period": "2026Q2", "aud": {"firm": "戊聯合會計師事務所"}, "agg": {"g_end": 100000}})
    for k in ("going", "loan_out", "loan_bad", "loan_over", "guar_high", "guar_out", "guar_jump", "ar_old", "ar_fast", "litig", "loss", "auditor"):
        assert k in fl, (k, fl)
    assert "qualified" not in fl and "adverse" not in fl
    sc, why = Q.score(fl, True)
    assert sc >= Q.URGENT and "會計師提到繼續經營有重大不確定性" in why
    clean = Q.flags(Q.parse(page(going=False, ratio="5", loan_rel="是", bad="0"), "2026Q3"),
                    {"period": "2026Q2", "aud": {"firm": "甲 聯合會計師事務所"}, "agg": {"g_end": 600000}})
    assert not {"going", "loan_out", "loan_bad", "guar_high", "auditor", "guar_jump"} & set(clean), clean
    d = Q.dossier("1234", "乙公司", x, fl, sc, "C")
    assert d["id"] == "1234-2026Q3" and "t164sb01" in d["url"] and d["loans"][0]["to"] == "丙建設"
    assert d["numbers_億"]["營收（本季）"] == 11.0 and "SSEASON=3" in d["url"]


def test_periods():
    assert Q.latest_ended(date(2026, 12, 10)) == (2026, 3)
    assert Q.latest_ended(date(2027, 2, 1)) == (2026, 4)
    assert Q.deadline(2026, 4) == date(2027, 3, 31) and Q.prev_period(2026, 1) == (2025, 4)
    now = 1.8e9
    assert Q.due({}, "2026Q3", date(2026, 12, 10), now)
    assert not Q.due({"have": "2026Q3"}, "2026Q3", date(2026, 12, 10), now)
    assert not Q.due({"ts": now - 3600}, "2026Q3", date(2026, 11, 1), now)          # before the deadline: 2-day wait
    assert Q.due({"ts": now - 90000}, "2026Q3", date(2026, 11, 20), now)            # after it: daily
    assert Q.order(["9999", "1111", "2330"], {"9999": {"ts": 5}}, {"2330": "台積電"}, now)[0] == "2330"


def test_scan_seed_queue_card():
    from tools import site_routines as R
    from tools import site_twq as S
    tmp = Path(tempfile.mkdtemp())
    real = (Q.FILE, Q.SEED, Q.FEED, Q.market, Q.pool, Q.PAUSE)
    try:
        Q.FILE, Q.SEED, Q.FEED, Q.PAUSE = tmp / "c.json", tmp / "tw_qdeep_seed.json", tmp / "twq_deep.json", 0
        Q.market = lambda: {"1234": {"name": "乙公司"}, "5678": {"name": "丙公司"}, "9012": {"name": "丁公司"}}
        Q.pool = lambda: {"5678": "丙公司"}
        calls = []

        def get(u):
            calls.append(u)
            if "CO_ID=1234" in u:
                return page()
            if "CO_ID=5678" in u:                 # files individual (A) reports only; the previous quarter has another firm
                if "REPORT_ID=C" in u:
                    return page(missing=True)
                return page(going=False, ratio="5", loan_rel="是", bad="0", firm="甲聯合會計師事務所" if "SSEASON=3" in u else "己聯合會計師事務所")
            return page(missing=True)              # 9012 has not filed
        d = Q.refresh(get=get, now=1.8e9, today=date(2026, 12, 10))
        assert set(d["rows"]) == {"1234", "5678"} and d["st"]["9012"]["miss"] == "2026Q3", d["st"]
        assert d["rows"]["5678"]["r"] == "A" and "auditor" in d["rows"]["5678"]["f"], d["rows"]["5678"]   # prev quarter fetched for the pool
        assert set(d["dos"]) == {"1234-2026Q3", "5678-2026Q3"}
        n = len(calls)
        Q.refresh(get=get, now=1.8e9 + 60, today=date(2026, 12, 10))
        assert len(calls) == n, "nothing due a minute later"
        r = Q.write_seed(Q.SEED, Q.FEED)
        assert r["rows"] == 2 and r["dos"] == 2 and "fetched" in r
        assert "kept" in Q.write_seed(Q.SEED, Q.FEED), "unchanged data is not rewritten"
        sd = Q.seed()
        q = Q.queue(sd, {}, now=1.8e9)
        assert q["run"] and q["n_pending"] == 2 and q["pending"][0]["code"] == "1234" and q["pending"][0]["urgent"], q
        out = tmp / "site"
        out.mkdir()
        Q.write_out(out, sd)
        assert (out / "twq_queue.json").exists() and (out / "twq" / "1234-2026Q3.json").exists()
        b = Q.board(sd)
        assert b["n"] == 2 and b["count"]["going"] == 1 and b["top"][0][0] == "1234", b
        h = S.sec_twq()
        assert "台股季報深度體檢" in h and "乙公司" in h and "排隊等 AI 讀" in h, h[:400]
        assert R.twq_idle() is False
        Q.FEED.write_text(json.dumps({"updated": "2026-12-11 11:30 台北", "items": [
            {"id": "1234-2026Q3", "code": "1234", "name": "乙公司", "period": "2026Q3", "form": "第3季財務報告（核閱）", "url": "https://x",
             "analyzed": "2026-12-11", "verdict": "警訊", "one": "會計師點出繼續經營疑慮，貸給丙建設 2.5 億已超過限額",
             "findings": [{"area": "會計師報告", "text": "連續虧損", "quote": "繼續經營之能力存在重大不確定性", "where": "核閱報告"}],
             "flags_check": [{"flag": "資金貸與給非關係人", "read": "確認"}], "customers": "季報未揭露，查無公開資料", "watch": "年報查核意見"}],
            "skipped": [{"id": "5678-2026Q3", "code": "5678", "why": "測試"}]}, ensure_ascii=False), encoding="utf-8")
        q2 = Q.queue(Q.seed(), Q.feed(), now=1.8e9)
        assert q2["n_pending"] == 0 and not q2["run"], q2
        h = S.sec_twq()
        assert "🔴" in h and "客戶集中" in h and not any(w in h for w in BANNED)
        assert R.twq_idle() is True
        assert Q.write_seed(Q.SEED, Q.FEED)["dos"] == 0, "read dossiers leave the seed"
    finally:
        Q.FILE, Q.SEED, Q.FEED, Q.market, Q.pool, Q.PAUSE = real


def test_blocked_stops():
    tmp = Path(tempfile.mkdtemp())
    real = (Q.FILE, Q.market, Q.pool, Q.PAUSE)
    try:
        Q.FILE, Q.PAUSE = tmp / "c.json", 0
        Q.market = lambda: {"1234": {"name": "乙"}, "5678": {"name": "丙"}}
        Q.pool = lambda: {}
        calls = []

        def get(u):
            calls.append(u)
            return "<html>查詢過於頻繁，請稍後再試</html>".encode("cp950")
        d = Q.refresh(get=get, now=1.8e9, today=date(2026, 12, 10))
        assert len(calls) == 1 and "頻繁" in d["last"]["err"] and not d["rows"]
    finally:
        Q.FILE, Q.market, Q.pool, Q.PAUSE = real


def main() -> None:
    test_parse_and_flags()
    test_periods()
    test_scan_seed_queue_card()
    test_blocked_stops()
    print("test_twq OK")


if __name__ == "__main__":
    main()
