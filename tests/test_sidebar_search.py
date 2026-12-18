"""目錄搜尋：多打「分頁」「卡片」、或把整個分頁名打在一句話裡，也要找得到（12-18 SK 打「全方位風險分頁」找不到）。
Run: PYTHONPATH=. python tests/test_sidebar_search.py  (skips the behaviour part when node is not installed)"""
from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import tools.site_layout as S  # noqa: E402


def test_search_tolerates_extra_words():
    j = S.js({"overview": ("今日總覽", "Overview"), "outlook": ("全方位風險", "Risk outlook")})
    norm = re.search(r"function norm\(t\)\{.*?\}", j).group(0)
    has = re.search(r"function has\(t,q\)\{.*?\}", j).group(0)
    if not shutil.which("node"):
        print("node not installed: matching rules not run")
        return
    cases = [["全方位風險", "全方位風險分頁", True], ["全方位風險", "全方位 風險", True], ["今日總覽", "風險", False],
             ["多空情境劇本：標普與台股 3 個月、12 個月後的三種可能", "情境劇本卡片", True], ["AI", "taiwan", False],
             ["Risk outlook", "risk", True], ["美股財報", "去美股財報分頁看", True]]
    src = norm + has + "var C=" + json.dumps(cases, ensure_ascii=False) + \
        ";console.log(JSON.stringify(C.map(function(c){return has(c[0],norm(c[1]));})));"
    out = json.loads(subprocess.run(["node", "-e", src], capture_output=True, text=True, encoding="utf-8",
                                    check=True, timeout=60).stdout)
    assert out == [c[2] for c in cases], list(zip(cases, out))


if __name__ == "__main__":
    test_search_tolerates_extra_words()
    print("ok test_search_tolerates_extra_words")
