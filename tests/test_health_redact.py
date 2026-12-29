"""HEALTH errors, source warnings and every log line must never carry API keys (12-03 FRED 429 leak; 12-29 GovInfo 429)."""
import io
import logging

from wsb.health import Health, mask_logs, redact

u = "429, message='rate limited', url='https://api.stlouisfed.org/fred/series/observations?series_id=X&api_key=abc123def&file_type=json'"
r = redact(u)
assert "abc123def" not in r and "api_key=***" in r and "series_id=X" in r, r
assert redact("https://x.io/q?token=zz9&a=1") == "https://x.io/q?token=***&a=1"
assert redact("") == ""
h = Health()
h.fail("src", Exception(u))
assert "abc123def" not in h.sources["src"].error

# a module that forgets redact() is still masked: message, arguments and traceback (12-29)
buf, root = io.StringIO(), logging.getLogger()
hd = logging.StreamHandler(buf)
hd.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
root.addHandler(hd)
try:
    mask_logs()
    mask_logs()                                              # twice must not stack
    logging.getLogger("wsb.x").warning("US fiscal: %s", u)
    try:
        raise ValueError(u)
    except ValueError:
        logging.getLogger("wsb.x").exception("boom")
finally:
    root.removeHandler(hd)
out = buf.getvalue()
assert "abc123def" not in out and out.count("api_key=***") == 2 and out.startswith("WARNING US fiscal: 429") and "Traceback" in out, out

import wsb.data.forced_flows  # noqa: F401,E402  import check
import tools.sec_push  # noqa: F401,E402
print("ok")
