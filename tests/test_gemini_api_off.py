"""12-16 SK: Gemini only through the Antigravity hourly second opinion; no API key path (the keys were 401 everywhere)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["GEMINI_API_KEY"] = "AQ.some-invalid-key"

from wsb import config as C  # noqa: E402
from wsb.ai import llm as L  # noqa: E402


def test_key_ignored_by_default():
    assert C.SETTINGS.get("gemini_api") is False
    assert C.GEMINI_API_KEY == "" and L.GEMINI_API_KEY == ""
    assert not any(name.startswith("gemini:") for name, _ in L._engines())


if __name__ == "__main__":
    test_key_ignored_by_default()
    print("ok test_key_ignored_by_default")
