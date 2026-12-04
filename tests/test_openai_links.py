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
    assert st == {"B": "2027-01-28"}, st                    # same filing → fresh; no-period row never flagged
    ld = O.lead(d)
    assert "至少 2 家" in ld and "A" in ld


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
