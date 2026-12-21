"""Configuration: .env secrets + settings.yaml (all tunables live in YAML)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _test_run() -> bool:
    """True when the process was started as a test (`python -m tests.x` or `python tests/x.py`)."""
    import sys
    main = sys.modules.get("__main__")
    name = str(getattr(getattr(main, "__spec__", None), "name", "") or "")
    path = os.path.abspath(str(getattr(main, "__file__", "") or ""))
    return name.startswith("tests.") or os.path.dirname(path) == str(ROOT / "tests")


# 12-21: ~150 test files never set WSB_DATA_DIR, so a synthetic engine (2026-10-07, ^GSPC 173.6) logged fake rows into the real
# prediction ledgers on the home PC.  A test run now gets its own empty folder unless it sets WSB_DATA_DIR itself, or opts in
# to the real cache with WSB_TEST_REAL_DATA=1 (test_site renders from it).  Child processes inherit the folder.
if not os.environ.get("WSB_DATA_DIR") and not os.environ.get("WSB_TEST_REAL_DATA") and _test_run():
    import tempfile
    os.environ["WSB_DATA_DIR"] = tempfile.mkdtemp(prefix="wsb_test_")
DATA_DIR = Path(os.environ.get("WSB_DATA_DIR") or ROOT / "data_cache")
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    load_dotenv(ROOT / ".env", override=False)


_load_env()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class Settings:
    raw: Dict[str, Any] = field(default_factory=dict)

    def __getitem__(self, key: str) -> Any:
        return self.raw[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.raw.get(key, default)

    # ---- universe helpers ----
    @property
    def universe(self) -> Dict[str, Dict[str, str]]:
        return self.raw.get("universe", {})

    def names(self) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for grp in self.universe.values():
            out.update(grp)
        return out

    def group(self, name: str) -> List[str]:
        return list(self.universe.get(name, {}).keys())

    def all_tickers(self) -> List[str]:
        """Universe + every ticker referenced by stress components / portfolio benchmark."""
        tickers = set(self.names().keys())
        for comp in self.raw.get("stress_components", []):
            if comp.get("src") != "px":
                continue
            if comp["series"] != "sectors":
                tickers.add(comp["series"])
            kind = str(comp.get("kind", ""))
            m = re.match(r"(rel:\d+:|ratio:|pcorr:\d+:)(.+)$", kind)
            if m:
                tickers.add(m.group(2))
        tickers.add(self.raw.get("crash_odds", {}).get("benchmark", "^GSPC"))
        tickers.add(self.raw.get("portfolio", {}).get("benchmark", "SPY"))
        tickers.update(["SPY", "IEF"])
        tickers.update(self.raw.get("valuation", {}).get("tickers", []))
        return sorted(tickers)


def _deep_merge(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_settings(path: Path | None = None, local: Path | None = None) -> Settings:
    """settings.yaml (public, committed) + settings.local.yaml (private, git-ignored, never copied to the site repo):
    the local file is where personal things live, e.g. portfolio.enabled / the holdings file path."""
    p = path or ROOT / "settings.yaml"
    with open(p, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    lp = local or (p.parent / "settings.local.yaml")
    if lp.exists():
        with open(lp, encoding="utf-8") as fh:
            raw = _deep_merge(raw, yaml.safe_load(fh) or {})
    return Settings(raw)


SETTINGS = load_settings()


def history_start():
    """Fixed sample start (settings.history_start) so crises such as 2008 never roll out of the backtests;
    falls back to a rolling `history_years` window only when no start date is configured."""
    from datetime import date, timedelta
    v = SETTINGS.get("history_start")
    if v:
        return v if isinstance(v, date) else date.fromisoformat(str(v))
    return date.today() - timedelta(days=365 * int(SETTINGS.get("history_years", 20)))

# ---- secrets / runtime env ----
DISCORD_TOKEN = env("DISCORD_BOT_TOKEN")
DISCORD_GUILD_ID = env("DISCORD_GUILD_ID")          # optional: instant slash-command sync
ALERT_CHANNEL_ID = env("ALERT_CHANNEL_ID")
BRIEFING_CHANNEL_ID = env("BRIEFING_CHANNEL_ID")
OWNER_USER_ID = env("OWNER_USER_ID")                # DM copies of critical alerts

ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = env("ANTHROPIC_MODEL", "claude-sonnet-4-5")
# 12-16 SK: Gemini is used only through the hourly Antigravity second opinion (his login), not through an API key.
# The key in the cloud build and the PC .env was invalid (401 on every call); with gemini_api: false it is ignored, so the
# AI features use Claude / OpenAI when those keys exist and otherwise fall back to their keyword versions.
GEMINI_API_KEY = env("GEMINI_API_KEY") if SETTINGS.get("gemini_api", False) else ""
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-3.1-pro-preview")
LLM_PRIMARY = env("LLM_PRIMARY", "claude").lower()
AI_OFF = env("WSB_AI_OFF") == "1"                  # the local bot makes no AI calls; site builds on Actions keep theirs

FRED_API_KEY = env("FRED_API_KEY")
# SEC asks for "Company contact@domain"; tested: user agents mentioning github.com are refused (403), this form is accepted
SEC_USER_AGENT = env("SEC_USER_AGENT") or "WallStreetSentinel research contact@example.com"   # empty secret → default
