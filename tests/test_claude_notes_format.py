"""research_feed/claude_notes.md: the newest round must carry its question list, or /api/gemini_ask loses it and the
Cloudflare publish step stops (12-24: a correction without 「### 想問你的」 kept pages.dev on the old version).
tests_js/gemini_ask.test.mjs checks the same on the build server; this one runs with the local Python tests.
Run: python -m tests.test_claude_notes_format"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = [p for p in (ROOT / "research_feed" / "claude_notes.md", ROOT.parent / "wallstreet-sentinel" / "research_feed" / "claude_notes.md") if p.exists()]


def newest_round(md: str):
    """(round number, [question numbers]) of the first 「## 第 N 輪」 block; None when there is no such block."""
    parts = re.split(r"(?m)^## ", md)
    top = next((p for p in parts if re.match(r"第 ?\d+ ?輪", p)), None)
    if top is None:
        return None
    ask = re.split(r"(?m)^### 想問你的", top)
    return int(re.match(r"第 ?(\d+)", top).group(1)), [int(x) for x in re.findall(r"(?m)^\s*- Q(\d+)", ask[1] if len(ask) > 1 else "")]


def test_pure():
    assert newest_round("# t\n## 第 26 輪（x）\n### 想問你的（y）\n- Q131：a\n- Q132：b\n## 第 25 輪\n### 想問你的\n- Q1：c") == (26, [131, 132])
    assert newest_round("## 第 25 輪更正\n文字\n## 第 25 輪\n### 想問你的\n- Q1：c") == (25, [])          # the 12-24 shape: no list
    assert newest_round("nothing") is None


def test_real_file():
    for p in FILES:
        r = newest_round(p.read_text(encoding="utf-8"))
        assert r and r[1], f"{p}: 最新一輪沒有「### 想問你的」與「- Qn：」題目"


if __name__ == "__main__":
    test_pure()
    test_real_file()
    print("ok test_claude_notes_format")
