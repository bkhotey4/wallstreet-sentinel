"""政府做了什麼：主題判斷、行政雜項過濾、刊登當天反應、卡片輸出（不連網）。"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd


def main() -> None:
    from wsb.data import fed_register as FR
    assert FR.topic("Adjusting Imports of Robotics, Industrial Machinery, and Their Parts")["topic"] == "關稅與貿易"
    assert FR.topic("Extension of the Suspension of Expansion of End-User Controls for Affiliates")["sym"] == "SMH"
    assert FR.topic("Continuation of the National Emergency With Respect to Iran")["topic"] == "能源與制裁"
    assert FR.topic("Agency Information Collection Activities; Submission to OMB for semiconductor") is None
    assert FR.topic("Anti-Communism Week, 2026") is None
    assert FR.topic("Establishment of the Oval Office National Monument") is None
    assert FR.topic("Order Renewing Order Temporarily Denying Export Privileges") is None
    # 12-06: weapons-export law is not chip export control; "important" is not an import
    syria = ("Presidential Determination on Eligibility of the Syrian Arab Republic To Receive Defense Articles and Defense "
             "Services Under the Foreign Assistance Act of 1961 and the Arms Export Control Act")
    assert FR.topic(syria) is None
    assert FR.topic("Revisions to Export Control Classification for Advanced Computing Items")["sym"] == "SMH"
    assert FR.topic("An important notice on pension plans") is None
    raw = {"document_number": "2026-1", "title": "Adjusting Imports of Wind Turbines", "publication_date": "2026-11-10",
           "subtype": "Proclamation", "html_url": "https://www.federalregister.gov/d/2026-1", "agencies": [{"name": "Executive Office of the President"}]}
    k = FR.keep(raw)
    assert k["topic"] == "關稅與貿易" and k["sym"] == "^GSPC" and FR.type_zh(k["type"]) == "總統公告"

    import tools.site_fedreg as S
    idx = pd.bdate_range("2026-06-01", "2026-11-10")
    px = pd.Series(100 * np.cumprod(1 + np.random.default_rng(2).normal(0, 0.005, len(idx))), index=idx)
    px.iloc[-1] = px.iloc[-2] * 1.03                                               # +3% on the publication day
    m = S.day_move(px, "2026-11-10")
    assert round(m["pct"], 1) == 3.0 and m["k"] > 2, m
    assert S.day_move(px, "2026-11-08") is None
    px.loc["2026-11-02"] = px.loc["2026-10-30"] * 0.97                            # -3% on Monday after a Sunday signing
    ms = S.day_move(px, "2026-11-01", roll=True)
    assert ms["day"] == "2026-11-02" and round(ms["pct"], 1) == -3.0, ms
    assert S.day_move(px, "2026-11-01") is None and S.day_move(px, None, roll=True) is None
    k["signed"] = "2026-11-01"

    S._today = lambda: date(2026, 11, 11)
    d = {"docs": [k]}
    FR.load, real = (lambda: d), FR.load

    class M:
        def series(self, sym):
            return px

    class E:
        market = M()
    try:
        html = S.sec_fed_register(E())
    finally:
        FR.load = real
    assert "正式刊登 1 項" in html and "關稅與貿易 1 項" in html and "標普 500 +3.0%，大動" in html, html[:500]
    assert "簽署 2026-11-01（遇休市，看下一個交易日 2026-11-02）：標普 500 -3.0%" in html, html
    for w in ("買進", "賣出", "目標價", "低估", "高估"):
        assert w not in html
    print("test_fed_register ok")


if __name__ == "__main__":
    main()


def test_timeline_future_steps():
    """11-28 (the 301 miss): comment deadlines, hearings and effective dates from the DATES text, future ones only."""
    from datetime import date
    from wsb.data import fed_register as FR
    doc = {"close": "2026-12-15", "effective": None,
           "dates": "November 9, 2026: suspended through 11:59 p.m. Eastern Time on January 9, 2027. The hearing will begin January 6, 2027."}
    t = FR.timeline(doc, date(2026, 11, 28))
    assert [x["date"] for x in t] == ["2026-12-15", "2027-01-06", "2027-01-09"], t
    assert t[0]["what"] == "意見徵詢截止" and "hearing" in t[1]["what"] and "pm Eastern" in t[2]["what"]


def test_public_inspection():
    """12-13 (12-12 gap): the real 12/11 filings — BIS chip rule and 232 battery notice kept, DOJ succession order and
    BIS paperwork dropped, ITA antidumping off-agency; printed ones leave the pending list; the card shows them first."""
    from wsb.data import fed_register as FR
    bis = [{"slug": "industry-and-security-bureau", "name": "Industry and Security Bureau"}]
    rows = [
        {"document_number": "2026-25447", "type": "Rule", "agencies": bis, "publication_date": "2026-12-15",
         "filed_at": "2026-12-11T14:00:00.000-05:00", "html_url": "https://www.federalregister.gov/public-inspection/2026-25447/x",
         "raw_text_url": "https://www.federalregister.gov/public-inspection/raw_text/x.txt",
         "title": "Implementation of Certain Controls on Critical Quantum and Semiconductor Technologies  "},
        {"document_number": "2026-25552", "type": "Notice", "agencies": bis, "publication_date": "2026-12-16",
         "filed_at": "2026-12-11T17:05:00.000-05:00", "html_url": "u2",
         "title": "Section 232 National Security Investigation of Imports of Batteries and their Derivatives"},
        {"document_number": "2026-25321", "type": "Notice", "agencies": bis, "publication_date": "2026-12-14",
         "title": "Agency Information Collection Activities; Proposals, Submissions, and Approvals: Rated Orders"},
        {"document_number": "2026-25444", "type": "Presidential Document", "publication_date": "2026-12-14",
         "agencies": [{"slug": "executive-office-of-the-president"}],
         "title": "Government Agencies and Employees: Department of Justice; Providing an Order of Succession"},
        {"document_number": "2026-25374", "type": "Notice", "publication_date": "2026-12-14",
         "agencies": [{"slug": "international-trade-administration"}],
         "title": "Antidumping or Countervailing Duty Investigations, Orders, or Reviews: Crystalline Silicon"},
    ]
    kept = [k for k in (FR.keep_pi(r) for r in rows) if k]
    assert [k["id"] for k in kept] == ["2026-25447", "2026-25552"], kept
    assert kept[0]["sym"] == "SMH" and kept[0]["title"].endswith("Technologies") and kept[1]["topic"] == "關稅與貿易"
    d = {"pi": kept, "docs": [{"id": "2026-25447"}]}
    assert [x["id"] for x in FR.pending(d, date(2026, 12, 13))] == ["2026-25552"]
    assert [x["id"] for x in FR.pending({"pi": kept}, date(2026, 12, 16))] == ["2026-25552"]

    import tools.site_fedreg as S
    S._today = lambda: date(2026, 12, 13)
    doc = {"id": "2026-1", "title": "Adjusting Imports of Wind Turbines", "date": "2026-12-10", "type": "Proclamation",
           "url": "u", "agency": "", **FR.topic("Adjusting Imports of Wind Turbines")}
    FR.load, real = (lambda: {"docs": [doc], "pi": kept}), FR.load

    class E:
        class market:
            @staticmethod
            def series(sym):
                return pd.Series(dtype=float)
    try:
        html = S.sec_fed_register(E())
    finally:
        FR.load = real
    assert html.index("預先公開") < html.index("最近的政策文件"), html[:300]
    assert "有 2 份文件已送聯邦公報" in html and "2026-12-15 刊登" in html and "美東 2026-12-11 14:00" in html, html[:800]
    assert "raw_text" in html
    for w in ("買進", "賣出", "目標價", "低估", "高估"):
        assert w not in html


if __name__ == "__main__":
    test_timeline_future_steps()
    test_public_inspection()
    print("ok timeline, public inspection")
