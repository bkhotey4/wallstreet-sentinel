"""Shared test setup (2026-11-26): the unattended routines ran tests as `PYTHONIOENCODING=utf-8 WSB_AI_OFF=0 python -m tests.x`,
and the env prefix is not on the allow-list, so every run stopped at a permission prompt.  The same setup lives here, so a
bare `.venv/Scripts/python -m tests.x` works: AI code paths on (the local .env turns them off for the bot; load_dotenv does
not override a value set here), and UTF-8 output on a cp950 console."""
import os
import sys

os.environ.setdefault("WSB_AI_OFF", "0")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _offline_guard():
    """11-30 backlog (test_econ / test_expansion hung ~5 min on live network): WSB_OFFLINE already makes wsb.data.http fail fast,
    but yfinance and plain `requests` calls ignored it (test_econ's full B.build sat in stock_check._weekly → yf history).
    Under WSB_OFFLINE both now raise ConnectionError at once, so every refresh falls back to its cache like a dead network."""
    if not os.environ.get("WSB_OFFLINE"):
        return

    def _no(*a, **k):
        raise ConnectionError("offline (WSB_OFFLINE)")
    try:
        import requests
        requests.Session.request = _no
    except Exception:  # noqa: BLE001
        pass
    try:
        import yfinance as yf
        yf.Ticker.history = _no
        yf.download = _no
    except Exception:  # noqa: BLE001
        pass


_offline_guard()
