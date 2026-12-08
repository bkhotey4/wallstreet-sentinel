"""Unit tests for IPO Radar & Ripple Impact Assessment Engine."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import json
import tempfile

from wsb import store
from wsb.analytics import ipo_radar as IR
from wsb.analytics import rulebook as RB

HELD = {"GOOGL", "NVDA", "TSM", "ORCL", "KLAC", "NU", "OKLO", "SMR"}


class TestIpoRadar(unittest.TestCase):

    def setUp(self):
        # no real holdings file and no real rule state in tests
        self._held, self._sf = IR._held, RB.state_file
        IR._held = lambda: set(HELD)
        f = Path(tempfile.mkdtemp()) / "rb.json"
        f.write_text(json.dumps({"rows": [{"sym": "NU", "name": "Nu", "state": "exit1", "zh": "出場檢查：1 項觸發", "asof": "2026-11-13"},
                                          {"sym": "GOOGL", "name": "Alphabet", "state": "hold", "zh": "沒有規則觸發", "asof": "2026-11-13"}]}),
                     encoding="utf-8")
        RB.state_file = lambda: f

    def tearDown(self):
        IR._held, RB.state_file = self._held, self._sf

    def test_private_alert_prefix(self):
        """Verify ipo_pf is recognized as private for owner DM."""
        self.assertTrue(store.is_private_alert("ipo_pf:2130357:STAGE_1_PRICE_RANGE:2026-11-09"))
        self.assertFalse(store.is_private_alert("ipo:2130357:STAGE_1_PRICE_RANGE:2026-11-09"))

    def test_anthropic_ripple_mapping(self):
        """Anthropic maps to the AI names you hold (GOOGL counts for GOOG); each carries your own rule state, no typed prices."""
        filer = {
            "name": "Anthropic, PBC",
            "kind": "ipo",
            "tickers": ["ANT"],
            "last": "2026-11-02",
            "doc": {"acc": "0001628280-26-068676", "form": "S-1/A"},
            "cover": {
                "exchange": "Nasdaq Global Select Market",
                "symbol": "ANT",
                "lo": 28.0,
                "hi": 32.0,
                "shares": 100_000_000
            }
        }
        ev = IR.analyze_filer("2130357", filer)
        self.assertIsNotNone(ev)
        self.assertEqual(ev.stage, "STAGE_1_PRICE_RANGE")
        self.assertIn("GOOGL", ev.affected_holdings)
        self.assertIn("NVDA", ev.affected_holdings)
        self.assertIn("TSM", ev.affected_holdings)
        self.assertIn("ORCL", ev.affected_holdings)
        self.assertIn("KLAC", ev.affected_holdings)
        self.assertEqual(ev.price_lo, 28.0)
        self.assertEqual(ev.price_hi, 32.0)
        self.assertIsNotNone(ev.estimated_pricing_date)
        self.assertIsNotNone(ev.estimated_listing_date)
        self.assertFalse(hasattr(IR, "FLEET_PLAYBOOK"))
        self.assertEqual(ev.holding_playbooks["GOOGL"], "你的規則：⚪ 沒有規則觸發（價格資料 2026-11-13）")
        self.assertIn("還沒有檢查結果", ev.holding_playbooks["NVDA"])
        for v in ev.holding_playbooks.values():
            for w in ("$", "出清", "目標", "掛單", "買", "賣"):
                self.assertNotIn(w, v)
        IR._held = lambda: {"AAPL"}                                   # holds none of them: nothing is "yours"
        self.assertEqual(IR.analyze_filer("2130357", filer).affected_holdings, [])

    def test_signal_2_pricing(self):
        """Verify 424B4 confirmed pricing sets STAGE_2_PRICED."""
        filer = {
            "name": "Anthropic, PBC",
            "kind": "ipo",
            "tickers": ["ANT"],
            "priced": "2026-11-18",
            "offer": 32.0,
            "offer_shares": 120_000_000,
            "doc": {"acc": "0001628280-26-069000", "form": "424B4"},
            "cover": {"symbol": "ANT", "exchange": "Nasdaq Global Select Market"}
        }
        ev = IR.analyze_filer("2130357", filer)
        self.assertIsNotNone(ev)
        self.assertEqual(ev.stage, "STAGE_2_PRICED")
        self.assertEqual(ev.offer_price, 32.0)
        self.assertEqual(ev.estimated_listing_date, "2026-11-19")

    def test_fintech_ripple_nu(self):
        """Verify FinTech IPO (e.g. Klarna) maps to NU."""
        filer = {
            "name": "Klarna Group plc",
            "kind": "ipo",
            "last": "2026-10-01",
            "doc": {"acc": "0001193125-26-000001", "form": "S-1"},
            "cover": {
                "symbol": "KLAR",
                "excerpt": "Klarna is a global buy now pay later and digital bank fintech company."
            }
        }
        ev = IR.analyze_filer("2003292", filer)
        self.assertIsNotNone(ev)
        self.assertIn("NU", ev.affected_holdings)
        self.assertEqual(ev.holding_playbooks.get("NU"), "你的規則：🟠 出場檢查：1 項觸發（價格資料 2026-11-13）")

    def test_nuclear_ripple_smr_oklo(self):
        """Verify SMR / advanced reactor IPO maps to OKLO and SMR."""
        filer = {
            "name": "X-Energy, Inc.",
            "kind": "ipo",
            "last": "2026-09-01",
            "doc": {"acc": "0001193125-26-000002", "form": "S-1"},
            "cover": {
                "symbol": "XE",
                "excerpt": "Developer of high-temperature gas-cooled small modular reactor nuclear energy technology."
            }
        }
        ev = IR.analyze_filer("2088896", filer)
        self.assertIsNotNone(ev)
        self.assertIn("OKLO", ev.affected_holdings)
        self.assertIn("SMR", ev.affected_holdings)

    def test_report_formatting(self):
        """Verify report formats cleanly into markdown."""
        rep = IR.format_full_radar_report()
        self.assertIn("美股 IPO 全域預知預警與持股外溢效應戰情雷達", rep)
        self.assertIn("信號 1（倒數 5～7 天）", rep)
        self.assertIn("信號 2（倒數 1 天）", rep)
        self.assertIn("你的持股規則現況", rep)
        self.assertIn("| **NU** | Nu | 🟠 出場檢查：1 項觸發 | 2026-11-13 |", rep)
        for w in ("出清", "目標區", "掛單", "止損"):
            self.assertNotIn(w, rep)


    def test_ticker_is_not_a_keyword(self):
        """12-08: Ategrity Specialty Insurance trades as ASIC and was matched to AI chips (TSM/KLAC/NVDA)."""
        f = {"kind": "ipo", "name": "Ategrity Specialty Insurance Co Holdings", "sicd": "Fire, Marine & Casualty Insurance",
             "cover": {"symbol": "ASIC"}, "doc": {"form": "S-1"}, "last": "2026-12-01"}
        ev = IR.analyze_filer("1", f)
        self.assertEqual(ev.matched_sectors, [])
        self.assertEqual(ev.affected_holdings, [])

    def test_old_stages_are_not_countdowns(self):
        """12-08: an IPO priced months ago is a listed stock, not 「信號 2：倒數 1 天」; no alert on first sight either."""
        from datetime import date, timedelta
        old = (date.today() - timedelta(days=200)).isoformat()
        new = date.today().isoformat()
        filers = {"9": {"kind": "ipo", "name": "Old Priced Co", "priced": old, "offer": 20.0, "cover": {"symbol": "OLD"}, "doc": {}},
                  "8": {"kind": "ipo", "name": "Fresh Priced Co", "priced": new, "offer": 15.0, "cover": {"symbol": "NEW"}, "doc": {}}}
        evs = {e.symbol: e for e in IR.scan_all_ipos({"us": {"filers": filers}})}
        self.assertFalse(IR.is_live(evs["OLD"]))
        self.assertTrue(IR.is_live(evs["NEW"]))
        rep = IR.format_full_radar_report(list(evs.values()))
        self.assertIn("Fresh Priced Co", rep)
        self.assertNotIn("Old Priced Co", rep)
        self.assertIn("Old Priced Co", IR.format_full_radar_report(list(evs.values()), live_only=False))
        sf = IR.STATE_FILE
        IR.STATE_FILE = Path(tempfile.mkdtemp()) / "st.json"
        try:
            keys = [a.key for a in IR.check_new_alerts({"us": {"filers": filers}})]
            self.assertEqual(len(keys), 1)
            self.assertIn(":8:", keys[0])
            self.assertIn("9", json.loads(IR.STATE_FILE.read_text(encoding="utf-8")))   # recorded, so it stays quiet
        finally:
            IR.STATE_FILE = sf

    def test_listing_day_skips_holidays(self):
        from datetime import date
        self.assertEqual(IR._next_us_session(date(2026, 11, 25)), date(2026, 11, 27))   # Thanksgiving
        self.assertEqual(IR._next_us_session(date(2026, 12, 24)), date(2026, 12, 28))   # Christmas + weekend


if __name__ == "__main__":
    unittest.main()
