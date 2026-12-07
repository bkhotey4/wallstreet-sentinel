"""12-07 Gemini CODE/CAL items: 00929 semiannual review, event-board earnings date vs calendar, None-safe score row."""
from tools import site_event_board as EB
from wsb.data import tw_desk


def test_00929_semiannual():
    row = [r for r in tw_desk.ETF_RULES if r.get("code") == "00929"]
    assert row and tuple(row[0]["months"]) == (6, 12), row


def test_reconcile_earnings_date():
    hand = [{"name": "甲骨文（ORCL）財報", "when_tpe": "2026-12-16 05:00", "symbols": [{"s": "ORCL"}], "one": "x"},
            {"name": "FOMC", "when_tpe": "2026-12-10 03:00"}]
    cal = [{"kind": "earnings", "sym": "ORCL", "tpe": "2026-12-15 05:00"}]
    out = EB.reconcile(hand, cal)
    assert out[0]["when_tpe"] == "2026-12-15 05:00" and "手寫原為 12/16" in out[0]["one"]
    assert out[1] == hand[1] and hand[0]["when_tpe"] == "2026-12-16 05:00"   # input untouched
    same = EB.reconcile([dict(hand[0], when_tpe="2026-12-15 06:00")], cal)  # within 12 h: hand-written stays
    assert same[0]["when_tpe"] == "2026-12-15 06:00"


if __name__ == "__main__":
    test_00929_semiannual()
    test_reconcile_earnings_date()
    print("ok")
