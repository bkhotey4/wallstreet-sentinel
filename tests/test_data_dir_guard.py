"""12-21: a test run must not write into the real data_cache (fake 2026-10-07 rows reached the home PC's prediction ledgers).
Deliberately sets no WSB_DATA_DIR.  Run: python -m tests.test_data_dir_guard"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REAL = ROOT / "data_cache"


def main():
    if os.environ.get("WSB_DATA_DIR") or os.environ.get("WSB_TEST_REAL_DATA"):
        print("test_data_dir_guard skipped (WSB_DATA_DIR / WSB_TEST_REAL_DATA set by the caller)")
        return
    from wsb import config
    assert config._test_run()
    assert config.DATA_DIR != REAL and "wsb_test_" in str(config.DATA_DIR), config.DATA_DIR
    assert os.environ["WSB_DATA_DIR"] == str(config.DATA_DIR)            # child processes inherit it
    env = {k: v for k, v in os.environ.items() if k not in ("WSB_DATA_DIR", "WSB_TEST_REAL_DATA")}
    probe = "from wsb import config; print(config.DATA_DIR)"
    out = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120).stdout.strip()
    assert Path(out) == REAL, out                                         # the bot and tools still use the real folder
    out = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, env={**env, "WSB_TEST_REAL_DATA": "1"}, capture_output=True,
                         text=True, timeout=120).stdout.strip()
    assert Path(out) == REAL, out
    print("test_data_dir_guard ok")


if __name__ == "__main__":
    main()
