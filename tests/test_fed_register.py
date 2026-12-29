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


def test_bis_rule_alert():
    """12-19: the 47-name Entity List rule of 12/18 12:30 ET (no press release) must alert; corrections, notices, other
    agencies and rules older than 30 hours must not.  The list is shown only when it adds up to the stated total."""
    from wsb.data import fed_register as FR
    from tools import sec_push as P
    base = {"id": "2026-26009", "title": "Additions and Revisions to the Entity List", "date": "2026-12-22", "filed": "2026-12-18T12:30",
            "type": "Rule", "agency": "Industry and Security Bureau", "url": "https://www.federalregister.gov/x", "raw": "r",
            **FR.topic("Additions and Revisions to the Entity List")}
    ts = FR.filed_ts(base)
    assert ts == 1797615000, ts                                                   # 17:30 UTC = 01:30 Taipei on 12/19
    rows = [base, {**base, "id": "C1-2026-1"}, {**base, "id": "2026-2", "type": "Notice"},
            {**base, "id": "2026-3", "agency": "Foreign Assets Control Office"}, {**base, "id": "2026-4", "filed": ""}]
    a = FR.pi_alerts({"pi": rows}, ts + 3600)
    assert [x["key"] for x in a] == ["bispi:2026-26009"], a
    assert FR.pi_alerts({"pi": rows}, ts + 31 * 3600) == [] and FR.pi_alerts({"pi": rows}, ts - 60) == []
    txt = ("(EAR) by adding 4 entities to the Entity List, under the destinations of Singapore and Taiwan.\n"
           "this final rule adds the following 4 entities, including\naliases where appropriate, to the Entity List:\n"
           "Singapore\n\u2022\n\nAolani Cloud Pte Ltd.; and\n\u2022\n\nICool Pte. Ltd.;\n\nTaiwan\n\u2022\n\nFlying Tiger Technology Co., Ltd.; and\n"
           "\u2022\n\nSome Person;\n\nModifications to the Entity List\nUnder Malaysia\nthe entry is revised.")
    e = FR.entity_list(txt)
    assert e == {"total": 4, "by": {"新加坡": 2, "台灣": 2}, "tw": ["Flying Tiger Technology Co., Ltd."]}, e
    two = FR.entity_list(txt.replace("Some Person", "ICool Pte. Ltd.").replace("adding 4", "adding 3"))      # one name, two places
    assert two["total"] == 3 and sum(two["by"].values()) == 4, two
    assert FR.entity_list(txt.replace("adding 4", "adding 5")) == {} and FR.entity_list("") == {}
    h = P.bispi_embed(a[0], e, ["台積電 ADR +1.0%"])
    assert "其中台灣 2 個" in h["description"] and "台北 12/19 01:30（美東 12/18 12:30）" in h["description"], h["description"]
    assert "Some Person" not in h["description"] and "台積電 ADR" in h["description"]
    g = P.bispi_embed(a[0], {}, [])
    assert "官方全文已經可以讀" in g["description"] and "黑名單" not in g["description"]
    for w in ("買進", "賣出", "目標價", "低估", "高估"):
        assert w not in h["description"] + g["description"]


def test_defense_list():
    """12-29: 2026-26493 as the API returned it (CXMT removed from the Section 1260H list), and the Pentagon's other notices."""
    from wsb.data import fed_register as FR
    r = {"agencies": [{"raw_name": "Defense Department", "name": "Defense Department", "slug": "defense-department"}], "document_number": "2026-26493",
         "filed_at": "2026-12-28T08:45:00.000-05:00", "html_url": "https://www.federalregister.gov/public-inspection/2026-26493/x",
         "publication_date": "2026-12-29", "title": "Removal of Designated Chinese Military Company  ", "type": "Notice"}
    row = FR.keep_pi(r)
    assert row and row["topic"] == "中國", row
    assert FR.keep_pi({**r, "title": "Arms Sales Notification: China Lake vessel logistics"}) is None
    assert FR.keep({**r, "title": "Notice of Availability of Designation of Chinese Military Companies"}) and FR.keep({**r, "title": "Vessel logistics notice"}) is None
    ts = FR.filed_ts(row)
    a = FR.pi_alerts({"pi": [row]}, ts + 3600)
    assert [x["key"] for x in a] == ["dodpi:2026-26493"] and FR.pi_alerts({"pi": [row]}, ts + 7 * 3600) == [], a
    from tools import sec_push as P
    e = P.bispi_embed(a[0], {}, [])
    assert "移出" in e["description"] and "台北 12/28 21:45" in e["description"] and "國防部" in e["title"], e


def test_energy_department_grid_only():
    """12-26: DOE's foreign grid-equipment proposal is kept (printed and on public inspection); its appliance rules, FERC's
    routine bulk-power filings and DOE notices are not."""
    from wsb.data import fed_register as FR
    doe = {"slug": "energy-department", "name": "Energy Department"}
    ferc = {"slug": "federal-energy-regulatory-commission", "name": "Federal Energy Regulatory Commission"}
    grid = {"document_number": "2026-9", "title": "Securing the United States Bulk-Power System", "type": "Proposed Rule",
            "publication_date": "2026-12-29", "html_url": "u", "agencies": [doe], "comments_close_on": "2027-02-27",
            "abstract": "Transactions of equipment from Russia and China; imports of transformers."}
    k = FR.keep(grid)
    assert k["topic"] == FR.GRID_TOPIC and k["sym"] == "XLU" and FR.keep_pi(grid)["topic"] == FR.GRID_TOPIC
    assert FR.timeline(k, date(2026, 12, 29))[0] == {"date": "2027-02-27", "what": "意見徵詢截止"}
    assert FR.keep({**grid, "agencies": [doe, ferc]}) is None and FR.keep_pi({**grid, "agencies": [doe, ferc]}) is None
    assert FR.keep_pi({**grid, "type": "Notice"}) is None
    lng = {**grid, "title": "Energy Conservation Standards for Oil and Natural Gas Furnaces", "abstract": ""}
    assert FR.keep(lng) is None and FR.keep_pi(lng) is None


if __name__ == "__main__":
    test_defense_list()
    test_energy_department_grid_only()
    test_timeline_future_steps()
    test_public_inspection()
    test_bis_rule_alert()
    print("ok timeline, public inspection")
