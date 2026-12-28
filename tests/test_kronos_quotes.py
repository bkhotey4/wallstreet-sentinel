"""The full-market scan keeps adjusted closes and exports only raw, finished candles."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from wsb.data import stocks


class QuoteCacheTest(unittest.TestCase):
    def test_windows_device_name(self):
        from wsb.data.kronos_quotes import store
        frame = pd.DataFrame({"CON": [10]}, index=pd.to_datetime(["2026-12-23"]))
        with tempfile.TemporaryDirectory() as tmp:
            stamp = pd.Timestamp("2026-12-24", tz="America/New_York").timestamp()
            store(tmp, "us", ["CON"], [frame] * 5, stamp)
            self.assertEqual(json.loads((Path(tmp) / "_CON.json").read_text())["symbol"], "CON")

    def test_asian_session_cutoffs(self):
        from wsb.data.kronos_quotes import store
        for market, sym, time in [("hk", "0700.HK", "08:30"), ("jp", "285A.T", "07:00")]:
            frame = pd.DataFrame({sym: [10]}, index=pd.to_datetime(["2026-12-28"]))
            with tempfile.TemporaryDirectory() as tmp:
                stamp = pd.Timestamp("2026-12-28 " + time, tz="UTC").timestamp()
                target = Path(tmp) / (sym + ".json")
                store(tmp, market, [sym], [frame] * 5, stamp - 1)
                self.assertFalse(target.exists())
                store(tmp, market, [sym], [frame] * 5, stamp)
                self.assertEqual(json.loads(target.read_text())["market"], market)

    def test_split_and_partial(self):
        d = pd.to_datetime(["2026-12-23", "2026-12-24"])
        frame = pd.DataFrame({"Open": [99, 100], "High": [103, 110], "Low": [95, 99],
                              "Close": [100, 108], "Adj Close": [98, 107], "Volume": [10, 20]}, index=d)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"KRONOS_OHLC_DIR": tmp}), \
                patch("yfinance.download", return_value=frame), patch.object(stocks.time, "sleep"):
            stamp = pd.Timestamp("2026-12-24 13:10:00", tz="Asia/Taipei").timestamp()
            with patch.object(stocks.time, "time", return_value=stamp):
                cl, vo = stocks._download(["2330.TW"], "1mo", capture="tw")
            self.assertEqual(cl.iloc[:, 0].tolist(), [98, 107])
            self.assertEqual(vo.iloc[:, 0].tolist(), [10, 20])
            file = Path(tmp) / "2330.TW.json"
            obj = json.loads(file.read_text())
            self.assertEqual(set(obj), {"symbol", "market", "at", "rows"})
            self.assertEqual(obj["rows"], [["2026-12-23", 99, 103, 95, 100]])
            with patch.object(stocks.time, "time", return_value=stamp + 7200):
                stocks._download(["2330.TW"], "1mo", capture="tw")
            self.assertEqual(json.loads(file.read_text())["rows"][1][-1], 108)


if __name__ == "__main__":
    unittest.main()
