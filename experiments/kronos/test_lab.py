"""Synthetic checks. Never read a real forecast or call a price service."""
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

import lab
import prepare
from hashlib import sha256
from report import realized, score, uncertainty


class LabChecks(unittest.TestCase):
    def setUp(self):
        self.index = pd.bdate_range("2025-01-02", periods=900)
        p = 100 + np.arange(900) * 0.2
        self.data = pd.DataFrame(dict(open=p, high=p+1, low=p-1, close=p), index=self.index)
        self.data.index.name = "Date"

    def test_stock_download_without_index_cache(self):
        raw = b"{}"
        with tempfile.TemporaryDirectory() as tmp, patch.object(prepare, "CACHE", Path(tmp) / "data" / "lab"), \
                patch.object(prepare.requests, "get") as get:
            get.return_value.status_code = 200
            get.return_value.content = raw
            get.return_value.json.return_value = {}
            models = {"Kronos-mini": ("test", sha256(raw).hexdigest())}
            prepare.download(models)
            prepare.download(models)
            self.assertEqual(get.call_count, 2)
            self.assertEqual((prepare.CACHE / "Kronos-mini" / "model.safetensors").read_bytes(), raw)

    def test_bad_quote_and_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "price.csv"
            self.data.to_csv(path)
            self.assertEqual(900, len(lab.read_prices(path)))
            pd.concat([self.data, self.data.tail(1)]).to_csv(path)
            with self.assertRaises(ValueError):
                lab.read_prices(path)
            self.data.iloc[-1, 1] = 5
            self.data.to_csv(path)
            with self.assertRaises(ValueError):
                lab.read_prices(path)

    def test_baselines_end_at_origin(self):
        history = self.data.iloc[:500]
        views = lab.baselines(history)
        self.assertEqual(views["vol"].shape, (252, 12))
        self.assertAlmostEqual(views["hist"][-1, -1], history.close.iloc[-1]/history.close.iloc[-13]-1)
        self.assertTrue(all(any(np.array_equal(v, row) for row in views["hist"]) for v in views["vol"]))

    def test_pending_and_event(self):
        paths = np.repeat([[-.01, .00, .01]], 12, axis=0).T
        view = lab.summary(paths)
        record = {"symbol": "TWII", "asof": str(self.index[0].date()), "close": 100,
                  "future": self.index[1:13].strftime("%Y-%m-%d").tolist(),
                  "views": {k: view for k in ("kronos", "hist", "vol")}}
        prices = self.data.iloc[:6].copy()
        prices["close"] = [100, 96, 95, 101, 99, 102]
        actual = realized(record, prices)
        self.assertFalse(score(record, actual, 12))
        row = score(record, actual, 5)[0]
        self.assertEqual(row["hit5"], 1)
        self.assertEqual(row["brier"], 1)
        self.assertAlmostEqual(row["mae"], 2)
        self.assertAlmostEqual(row["interval"], 13.6)
        self.assertEqual(row["coverage"], 0)
        with self.assertRaises(ValueError):
            realized(record, prices.drop(prices.index[2]))
        self.assertEqual(uncertainty(np.ones(9)), "+1.00 ～ +1.00")

    def test_separate_paths_and_frozen_file(self):
        def fake_sample(model, history, future, seed, *, candles):
            self.assertLess(history.index[-1], future[0])
            return np.tile(np.arange(100, 164)[:, None], (1, 12)), [[131, 134, 130, 131.5]] * 12

        cutoff = 500
        future = self.index[cutoff:cutoff+lab.STEPS]
        with patch.object(lab, "sample", fake_sample):
            record = lab.make_record(None, "TWII", self.data.iloc[:cutoff], future)
        self.assertEqual(len(record["input"].splitlines()), 41)
        self.assertEqual(len(record["paths"]), 64)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "frozen.json"
            lab.freeze(record, path)
            content = path.read_bytes()
            with self.assertRaises(FileExistsError):
                lab.freeze({"changed": True}, path)
            self.assertEqual(path.read_bytes(), content)

    def test_unfinished_and_stale(self):
        now = datetime(2026, 12, 28, 4, 30, tzinfo=timezone.utc)
        self.assertEqual(str(lab.completed_date("TWII", now).date()), "2026-12-27")
        days = lab.sessions("GSPC", pd.date_range("2026-09-01", "2026-12-24"))
        data = pd.DataFrame(index=days)
        self.assertEqual(str(lab.future_dates("GSPC", data, now)[0].date()), "2026-12-28")
        with self.assertRaises(ValueError):
            lab.future_dates("GSPC", data.iloc[:-1], now)
        with self.assertRaises(ValueError):
            lab.future_dates("GSPC", data.drop(days[-15]), now)


if __name__ == "__main__":
    unittest.main()
