"""HEALTH errors and source warnings must never carry API keys (12-03 FRED 429 leak)."""
from wsb.health import Health, redact

u = "429, message='rate limited', url='https://api.stlouisfed.org/fred/series/observations?series_id=X&api_key=abc123def&file_type=json'"
r = redact(u)
assert "abc123def" not in r and "api_key=***" in r and "series_id=X" in r, r
assert redact("https://x.io/q?token=zz9&a=1") == "https://x.io/q?token=***&a=1"
assert redact("") == ""
h = Health()
h.fail("src", Exception(u))
assert "abc123def" not in h.sources["src"].error

import wsb.data.forced_flows  # noqa: F401,E402  import check
import tools.sec_push  # noqa: F401,E402
print("ok")
