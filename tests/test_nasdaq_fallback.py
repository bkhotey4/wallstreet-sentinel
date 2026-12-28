"""Nasdaq failure and recovery tests, offline. Run with python -m tests.test_nasdaq_fallback."""
from __future__ import annotations

import asyncio
import os
import tempfile
import time
import unittest
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ["WSB_DATA_DIR"] = tempfile.mkdtemp(prefix="wsb_nasdaq_")

from wsb.analytics import event_react as events
from wsb.data import earn_finnhub as fh, earnings_data as earnings, econcal, econ_official, est_revisions as estimates, http, street

URL = "https://api.nasdaq.com/api/calendar/earnings"
DAY = date(2026, 12, 28)


class NasdaqTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.original = (earnings.CAL_BLOCKED, econcal.BLOCKED)
        http._dead.clear()
        street._cache.clear()

    def tearDown(self):
        earnings.CAL_BLOCKED, econcal.BLOCKED = self.original
        http._dead.clear()
        street._cache.clear()

    def pause(self, age=0):
        http._dead[http.NASDAQ] = (http.BREAK_N, time.time() - age)

    async def test_one_request_for_concurrent_feeds_and_recovery(self):
        requests = []

        @asynccontextmanager
        async def get(url, **kwargs):
            requests.append((url, kwargs["timeout"].total))
            await asyncio.sleep(0)
            if len(requests) == 1:
                raise asyncio.TimeoutError
            yield SimpleNamespace(status=200, raise_for_status=lambda: None, json=AsyncMock(return_value={"ok": 1}))

        with patch.object(http, "session", return_value=SimpleNamespace(get=get)), patch.dict(os.environ, WSB_OFFLINE=""):
            result = await asyncio.gather(*(http.get(URL + str(i), retries=3) for i in range(20)), return_exceptions=True)
            self.assertEqual(requests, [(URL + "0", http.NQ_TIMEOUT)])
            self.assertIsInstance(result[0], TimeoutError)
            self.assertTrue(all(isinstance(x, ConnectionError) for x in result[1:]))
            self.assertTrue(http.nasdaq_paused())
            self.assertEqual(await http.get("https://example.org/x"), {"ok": 1})
            self.assertTrue(http.nasdaq_paused())
            self.pause(http.BREAK_S + 1)
            self.assertEqual(await http.get(URL, timeout=2), {"ok": 1})
            self.assertFalse(http.nasdaq_paused())
            self.assertEqual(await http.get(URL, timeout=25), {"ok": 1})
            self.assertEqual([t for _, t in requests], [http.NQ_TIMEOUT, 25, 2, 25])

    async def test_rate_limit_skips_retries_and_bulk_work(self):
        requests = []

        @asynccontextmanager
        async def get(url, **kwargs):
            requests.append(url)
            await asyncio.sleep(0)
            yield SimpleNamespace(status=429, request_info=SimpleNamespace(real_url=url))

        with patch.object(http, "session", return_value=SimpleNamespace(get=get)), patch.dict(os.environ, WSB_OFFLINE=""), \
             patch.object(estimates, "load", return_value={"syms": {}, "hist": {}, "cov": [4, 5]}), \
             patch.object(estimates, "av_key", return_value=""), patch.object(estimates, "_save") as save:
            result = await estimates.refresh([f"SYM{i}" for i in range(400)])
            self.assertTrue(http.nasdaq_paused())
            self.assertEqual(len(requests), 1)
            self.assertEqual(result["syms"], {})
            self.assertEqual(result["cov"], [4, 5])
            save.assert_not_called()

    async def test_cancelled_probe_releases_waiter(self):
        started = asyncio.Event()

        async def request(*args):
            if not started.is_set():
                started.set()
                await asyncio.Event().wait()
            return {"ok": 1}

        with patch.object(http, "_request", side_effect=request):
            first = asyncio.create_task(http.get(URL))
            await started.wait()
            second = asyncio.create_task(http.get(URL))
            first.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await first
            self.assertEqual(await asyncio.wait_for(second, 1), {"ok": 1})
            self.assertFalse(http.nasdaq_paused())

    async def test_paused_skips_network_and_delays_preserves_cache(self):
        self.pause()
        data = {"ABC": {"ts": 1, "rows": [{"date": "2026-01-01"}], "y": [{"end": "2025"}]}}
        old = {"syms": {"ABC": {"eps": 2, "try": 1}}, "hist": {}, "asof": "2026-01-01"}
        with patch.object(earnings, "_load", return_value=data), patch.object(earnings, "_save") as save, \
             patch.object(http, "get") as get, patch.object(asyncio, "sleep") as sleep, \
             patch.object(estimates, "av_key", return_value=""), patch.object(estimates, "load", return_value=old):
            self.assertEqual(await earnings.refresh_nq_annual(["ABC"]), data)
            self.assertEqual(await earnings.refresh_surprises(["ABC"], {}), data)
            self.assertEqual(await estimates.refresh(["ABC", "XYZ"]), old)
            self.assertEqual(old["syms"], {"ABC": {"eps": 2, "try": 1}})
            get.assert_not_awaited()
            sleep.assert_not_awaited()
            save.assert_not_called()

    async def test_empty_financials_preserve_valid_records(self):
        data = {"ABC": {"ts": 1, "rows": [{"date": "2026-01-01"}], "y": [{"end": "2025"}]}}
        with patch.object(earnings, "_load", return_value=data), patch.object(earnings, "_save") as save, \
             patch.object(http, "get", return_value={"data": None}), patch.object(asyncio, "sleep"):
            await earnings.refresh_nq_annual(["ABC"])
            await earnings.refresh_surprises(["ABC"], {})
            save.assert_not_called()
            self.assertEqual(data["ABC"]["ts"], 1)

    async def test_estimates_use_configured_alternative_while_paused(self):
        self.pause()
        with patch.object(estimates, "av_key", return_value="test"), patch.object(estimates, "load", return_value={}), \
             patch.object(estimates, "av_pass", return_value=(0, 0, False)) as alt, patch.object(estimates, "_finish_av"), \
             patch.object(estimates, "_get") as get:
            result = await estimates.refresh(["ABC"])
            alt.assert_awaited_once()
            get.assert_not_awaited()
            self.assertNotIn("nq_probe", result)

    async def test_fallbacks_run_without_false_freshness(self):
        self.pause()
        ed, ec = earnings.EarningsData(), econcal.EconCalendar()
        ed.ts = ec.ts = 123
        with patch.object(earnings, "cfg", return_value={}), patch.object(econcal, "cfg", return_value={}), \
             patch.object(ed, "finnhub", return_value=0) as fh, patch.object(ed, "official", return_value=0) as sec, \
             patch.object(earnings, "refresh_facts", return_value={}), patch.object(earnings, "refresh_twrev", return_value={}), \
             patch.object(earnings, "refresh_twpe", return_value={}), patch.object(econcal, "ff_week", return_value=[]), \
             patch.object(econcal, "fomc_meetings", return_value=[]), patch.object(econ_official, "fill", return_value=0) as fred:
            await asyncio.gather(ed.refresh([], force=True, frames=False), ec.refresh(force=True))
            self.assertTrue(earnings.CAL_BLOCKED and econcal.BLOCKED)
            for source in (fh, sec, fred):
                source.assert_awaited_once()
            self.assertEqual((ed.ts, ec.ts), (123, 123))

    async def test_clean_official_check_without_changes_updates_the_stamp(self):
        """12-28: seven calendar cards read 偏舊 because a check that found nothing new did not count."""
        ec = econcal.EconCalendar()
        ec.days, ec.ts = {}, 123
        with patch.object(econ_official, "FRED_API_KEY", "k"), patch.object(econ_official, "schedule", return_value={}), \
             patch.object(econ_official, "minutes_days", return_value={}), patch.object(econ_official, "add_ism", return_value=0):
            self.assertEqual(await ec.official(), 0)
            self.assertGreater(ec.ts, 123)
        ec.ts = 123
        with patch.object(econ_official, "FRED_API_KEY", "k"), patch.object(econ_official, "schedule", side_effect=TimeoutError()):
            await ec.official()
        with patch.object(econ_official, "FRED_API_KEY", ""):
            await ec.official()
        self.assertEqual(ec.ts, 123)                        # no answer, no key: still the old stamp

    async def test_failed_official_value_keeps_the_old_stamp(self):
        ec = econcal.EconCalendar()
        ec.days, ec.ts = {}, 123
        rid = next(iter(econ_official.SPECS))
        day = econcal.us_today().fromordinal(econcal.us_today().toordinal() - 2).isoformat()
        with patch.object(econ_official, "FRED_API_KEY", "k"), patch.object(econ_official, "schedule", return_value={day: [rid]}), \
             patch.object(econ_official, "values", side_effect=TimeoutError()), \
             patch.object(econ_official, "minutes_days", return_value={}), patch.object(econ_official, "add_ism", return_value=0):
            await ec.official()
        self.assertEqual(ec.ts, 123)

    async def test_brief_rereads_updates_and_uses_cache_on_empty(self):
        key = DAY.isoformat()
        record = {"sym": "ABC", "src": "finnhub", "eps_f": 2}
        with patch.object(earnings, "_load", return_value={key: {"rows": [record]}}), \
             patch.object(http, "get", side_effect=[TimeoutError(), ConnectionError(), {"data": {"rows": []}}]):
            for value in (2, 3, 4):
                record["eps_f"] = value
                row, = await street.earnings_on(DAY)
                self.assertEqual((row["eps_fc"], row["src"]), (value, "finnhub"))

    async def test_discord_poll_fills_eps_once_preserves_metadata_and_zero(self):
        d = DAY.isoformat()
        ed = earnings.EarningsData()
        ed.days = {d: {"ts": 1, "rows": [{"sym": "ABC", "name": "A Co", "n_est": 3, "eps_f": 2},
                                         {"sym": "XYZ", "eps": 4}, {"sym": "DEF", "eps_f": 0}]}}
        reply = {"earningsCalendar": [{"symbol": "ABC", "date": d, "epsActual": 0, "epsEstimate": 3},
                                      {"symbol": "XYZ", "date": d, "epsActual": 7},
                                      {"symbol": "DEF", "date": "2026-12-29", "epsActual": 5}]}
        with patch.object(earnings, "_cal_day", side_effect=[TimeoutError(), []]), patch.object(fh, "key", return_value="test"), \
             patch.object(http, "get", return_value=reply) as get, patch.object(earnings, "_save") as save, \
             patch.object(ed, "official") as sec:
            for _ in range(2):
                a, b, c = await ed.poll_day(DAY)
                self.assertEqual((a["eps"], a["eps_f"], a["surprise"], a["n_est"], a["src"]), (0, 2, -100, 3, "finnhub"))
                self.assertEqual(b["eps"], 4)
                self.assertNotIn("eps", c)
            self.assertEqual(get.await_args.kwargs["params"], {"from": d, "to": d})
            self.assertEqual(get.await_args.kwargs["retries"], 0)
            save.assert_called_once()
            sec.assert_not_awaited()

    async def test_empty_poll_keeps_day_and_sec_fallback(self):
        d = DAY.isoformat()
        ed = earnings.EarningsData()
        ed.days = {d: {"ts": 1, "rows": [{"sym": "ABC", "eps_f": 2}]}}
        with patch.object(earnings, "_cal_day", side_effect=ConnectionError()), patch.object(fh, "key", return_value="test"), \
             patch.object(http, "get", side_effect=[{"earningsCalendar": []}, TimeoutError()]), \
             patch.object(earnings, "_save") as save, patch.object(ed, "official") as sec:
            for _ in range(2):
                self.assertEqual(await ed.poll_day(DAY), [{"sym": "ABC", "eps_f": 2}])
                self.assertEqual(ed.days[d]["ts"], 1)
            save.assert_not_called()
            self.assertEqual(sec.await_count, 2)

    def test_calendar_refresh_cannot_erase_reported_actuals(self):
        d = DAY.isoformat()
        days = {d: {"rows": [{"sym": "ABC", "eps": 0, "eps_f": 2}, {"sym": "XYZ", "rev": 200}, {"sym": "DEF"}]}}
        got = fh.parse({"earningsCalendar": [{"symbol": "ABC", "date": d}]}, {})
        fh.merge(days, got, [d], DAY, 100)
        a, b = days[d]["rows"]
        self.assertEqual((a["eps"], a["surprise"], b["rev"]), (0, -100, 200))

    async def test_event_history_keeps_processing_cached_dates(self):
        self.pause()
        cache = {"2026-01-01": {"rows": [{"actual": "2.1"}]}}
        with patch.object(events, "load", return_value={"ts": 1}), patch.object(events, "_save"), \
             patch.object(events, "_todo", return_value=[("2026-01-02", "test"), ("2026-01-01", "test")]), \
             patch.object(events, "_pick", side_effect=lambda k, rows: rows[0]), patch.object(econcal, "load", return_value=cache), \
             patch.object(events, "_fetch") as fetch:
            result = await events.refresh()
            fetch.assert_not_awaited()
            self.assertEqual(result["ts"], 1)
            self.assertEqual(result["days"]["test"]["2026-01-01"]["a"], "2.1")


if __name__ == "__main__":
    unittest.main()
