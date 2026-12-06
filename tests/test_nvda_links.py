"""輝達依賴地圖（12-06）。Run: python -m tests.test_nvda_links"""
import json
import tempfile
from pathlib import Path

from tools import site_nvda_links as N

REAL = Path(__file__).resolve().parents[2] / "wallstreet-sentinel" / "research_feed" / "nvda_links.json"
BANNED = ("目標價", "上漲空間", "低估", "高估", "買進", "賣出", "買點", "何時買", "加碼參考區", "進場參考區")


def _d():
    return {"updated": "2026-12-06 10:20 台北", "self_filed": "2026-08-26",
            "now": {"date": "2026-12-04", "url": "https://www.sec.gov/nt", "text": "延遲申報。"},
            "self": [{"k": "擔保", "v": "1,180 億美元", "url": "https://www.sec.gov/c", "src": "財務長說明"}],
            "items": [{"sym": s, "cik": c, "zh": z, "role": "r", "depth": dp, "what": "w", "if": "i", "form": "10-Q",
                       "filed": "2026-11-12", "period": p, "url": "https://www.sec.gov/x"}
                      for s, c, z, dp, p in (("TW", 0, "台灣代工", 1, ""), ("CRWV", 2, "CoreWeave", 1, "2026-09-30"),
                                             ("MU", 3, "美光", 3, "2026-09-03"))]}


def _run(latest):
    real, real_lp = N.FILE, N.SOL.latest_periodic
    try:
        N.FILE = Path(tempfile.mkdtemp()) / "n.json"
        N.FILE.write_text(json.dumps(_d()), encoding="utf-8")
        N.SOL.latest_periodic = lambda ciks, get=None: latest
        return N.sec_nvda_links()
    finally:
        N.FILE, N.SOL.latest_periodic = real, real_lp


def test_lead_and_card():
    ld = N.lead(_d())
    assert "台灣代工、CoreWeave" in ld and "美光" not in ld, ld
    h = _run({"2": "2026-11-12", "1045810": "2026-08-26"})
    assert "輝達依賴地圖" in h and "延遲申報" in h and "交了新財報" not in h and "整理時間" in h
    assert not any(b in h for b in BANNED)


def test_stale_flags():
    h = _run({"2": "2027-02-20", "1045810": "2026-12-09"})
    assert "輝達 2026-12-09 交了新財報" in h and "CoreWeave 2027-02-20 交了新財報" in h, h
    assert h.count("交了新財報") == 2                                       # the cik-0 row never flags


def test_real_file_shape():
    if not REAL.exists():
        return
    d = N.SOL.load(REAL)
    assert len(d["items"]) >= 4 and len(d["self"]) >= 4 and d["self_filed"]
    for x in d["items"] + d["self"]:
        assert "sec.gov" in x["url"], x
    for x in d["items"]:
        assert x["what"] and x["if"] and not any(b in x["what"] + x["if"] for b in BANNED), x["sym"]


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("nvda links tests passed")
