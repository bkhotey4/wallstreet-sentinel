"""Class guard (2026-12-02, from Gemini READ #09-03): the site builds on UTC runners, so date.today() in a card is
yesterday from 00:00 to 07:59 Taipei — countdowns ("還有 N 天") and "today" splits were off by one.  Cards use
sitekit.tpe_today().  ALLOW lists files where UTC/US-local today is intended (staleness lags, NYSE calendar, US docs, private)."""
import re
from pathlib import Path

ALLOW = {"site_stamp.py", "site_sections.py", "site_session.py", "site_fedreg.py", "site_portfolio.py"}


def test_cards_use_taipei_today():
    root = Path(__file__).resolve().parents[1] / "tools"
    bad = []
    for f in sorted(root.glob("site_*.py")):
        if f.name in ALLOW:
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"\b_?date\.today\(\)", line) and "# utc-ok" not in line:
                bad.append(f"{f.name}:{i}")
    assert not bad, "use tpe_today() (or mark '# utc-ok' with a reason): " + ", ".join(bad)


if __name__ == "__main__":
    test_cards_use_taipei_today()
    print("ok")
