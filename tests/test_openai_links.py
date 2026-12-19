"""OpenAI 依賴地圖（12-05）。Run: python -m tests.test_openai_links"""
import json
import tempfile
from pathlib import Path

from tools import site_openai_links as O

REAL = Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed" / "openai_links.json"
BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區")


def _d():
    return {"updated": "2026-12-05 00:37 台北", "news": {"date": "2026-12-04", "text": "報導。", "verified": False},
            "items": [{"sym": s, "cik": c, "zh": s, "role": "r", "depth": dp, "what": "w", "if": "i", "form": "10-Q",
                       "filed": f, "period": "2026-09-30" if dp else "", "url": "https://www.sec.gov/x"}
                      for s, c, dp, f in (("A", 1, 1, "2026-11-12"), ("B", 2, 2, "2026-10-28"), ("C", 3, 0, "2026-12-05"))]}


def test_stale_and_lead():
    d = _d()
    st = O.stale(d["items"], {"1": "2026-11-12", "2": "2027-01-28", "3": "2027-02-01"})
    assert st == {"B": "2027-01-28", "C": "2027-02-01"}, st   # same filing → fresh; 12-19: a no-period row is flagged too (AVGO)
    ld = O.lead(d)
    assert "至少 2 家" in ld and "A" in ld


def test_checked_ts():
    """12-19: a clean daily check counts as a check; an unread newer report, or a company never checked, does not."""
    real = O._cache_file
    f = Path(tempfile.mkdtemp()) / "c.json"
    O._cache_file = lambda: f
    try:
        d = _d()
        assert O.checked_ts(d) is None                                           # no cache yet
        clean = {"1": "2026-11-12", "2": "2026-10-28", "3": "2026-09-11"}
        f.write_text(json.dumps({"d": clean, "ok": {"1": 300, "2": 200, "3": 250}}), encoding="utf-8")
        assert O.checked_ts(d) == 200                                            # the oldest company check
        assert O.checked_ts(d, {9: "2026-12-09"}) is None                        # the extra company was never checked
        f.write_text(json.dumps({"d": clean, "ok": {"1": 300, "2": 200}}), encoding="utf-8")
        assert O.checked_ts(d) is None                                           # one fetch failed
        f.write_text(json.dumps({"d": {**clean, "3": "2026-12-16"}, "ok": {"1": 300, "2": 200, "3": 250}}), encoding="utf-8")
        assert O.checked_ts(d) is None                                           # a newer report is waiting to be read
    finally:
        O._cache_file = real


def test_shared_cache_per_company():
    """12-19: a cache filled for one map must not stand in for companies it never asked about."""
    import os
    import requests
    real, real_get, off = O._cache_file, requests.get, os.environ.pop("WSB_OFFLINE", None)
    f, asked = Path(tempfile.mkdtemp()) / "c.json", []
    O._cache_file = lambda: f

    class R:
        def raise_for_status(self): pass
        def json(self): return {"filings": {"recent": {"form": ["10-Q", "8-K"], "filingDate": ["2026-11-10", "2026-12-01"]}}}
    requests.get = lambda url, **k: (asked.append(url[-15:-5]), R())[1]
    try:
        O.latest_periodic([1, 2])
        d = O.latest_periodic([2, 3])
        assert asked == ["0000000001", "0000000002", "0000000003"], asked        # 2 is fresh, 3 was never asked
        assert d["3"] == "2026-11-10"
    finally:
        O._cache_file, requests.get = real, real_get
        if off is not None:
            os.environ["WSB_OFFLINE"] = off


def test_card_offline():
    real, real_lp = O.FILE, O.latest_periodic
    try:
        O.FILE = Path(tempfile.mkdtemp()) / "o.json"
        O.FILE.write_text(json.dumps(_d()), encoding="utf-8")
        O.latest_periodic = lambda ciks, get=None: {"2": "2027-01-28"}
        h = O.sec_openai_links()
        assert "OpenAI 依賴地圖" in h and "待重讀" in h and "未證實" in h and "整理時間" in h
        assert not any(b in h for b in BANNED)
    finally:
        O.FILE, O.latest_periodic = real, real_lp


def test_real_file_shape():
    if not REAL.exists():
        return
    d = O.load(REAL)
    assert len(d["items"]) >= 6
    for x in d["items"]:
        assert x["url"].startswith("https://") and "sec.gov" in x["url"] and x["what"] and x["if"], x["sym"]
        assert not any(b in x["what"] + x["if"] for b in BANNED), x["sym"]


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("openai links tests passed")
