"""Gemini CODE batch 19 (12-02): the calibration lead's words follow the sign of the skill score, and US option/ETF
date math defaults to the US-Eastern date, not the UTC build clock.
Run: python -m tests.test_gemini_code19"""
from __future__ import annotations

import inspect
import os
import sys
import tempfile

os.environ.setdefault("WSB_DATA_DIR", tempfile.mkdtemp(prefix="wsb_g19_"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import site_twdesk as T  # noqa: E402
from wsb.analytics import etf_flows as A  # noqa: E402
from wsb.data import stockinfo as S  # noqa: E402


def lead(skill, hit):
    return T.calib_lead({"earn": {"n": 40, "top_hit": hit, "skill": skill, "bias": []}})


def test_calib_words():
    neg = lead(-0.15, 0.35)
    assert "還差" in neg and "只對了" in neg, neg
    pos = lead(0.15, 0.6)
    assert "還差" not in pos and "好" in pos and "只對了" not in pos and "+0.15" in pos, pos
    tie = lead(0.01, 0.5)
    assert "差不多" in tie and "還差" not in tie, tie
    none = lead(None, None)
    assert "還算不出來" in none, none


def test_us_dates():
    src = inspect.getsource(S.parse_cboe) + inspect.getsource(S.live_rows)
    assert "date.today()" not in src and "_us_today()" in src
    assert "us_today" in inspect.getsource(A.build) and "date.today()" not in inspect.getsource(A.build)
    assert S._us_today().year >= 2026


def test_jp_so_what():
    from tools import site_bonds as B
    assert "少一個買盤" in B.jp_so_what(-1.0, -5) and "方向相反" in B.jp_so_what(0.5, -11)
    assert "多一個買盤" in B.jp_so_what(0.5, 3) and B.jp_so_what(None, None) == ""
    assert "少一個買盤" in B.jp_so_what(None, -11)


if __name__ == "__main__":
    test_jp_so_what()
    test_calib_words()
    test_us_dates()
    print("ok test_gemini_code19")
