"""2026-12-02: wsb.data.http must not reuse an aiohttp session across asyncio.run() calls (relay_push runs one loop per source).
Also: every requests-based mopsov fetcher goes through mops_rt.mops_session (TLS 1.2 + RSA hosts)."""
import asyncio
import re
from pathlib import Path

from wsb.data import http, mops_rt


async def _sess():
    return await http.session()


def test_new_session_per_loop():
    a = asyncio.run(_sess())
    b = asyncio.run(_sess())
    assert a is not b, "session from a closed loop was reused"


def test_same_loop_reuses():
    async def two():
        return await http.session(), await http.session()
    x, y = asyncio.run(two())
    assert x is y


def test_mops_session_has_rsa_ciphers():
    s = mops_rt.mops_session()
    ad = s.get_adapter("https://mopsov.twse.com.tw/x")
    assert ad.__class__.__name__ == "_A"
    assert "RSA+AESGCM" in mops_rt.CIPHERS


def test_no_plain_requests_to_mopsov():
    """Class guard: a module that fetches mopsov with bare requests.get/post reintroduces the 11-30 handshake failure."""
    root = Path(__file__).resolve().parents[1] / "wsb" / "data"
    bad = []
    for f in root.glob("*.py"):
        t = f.read_text(encoding="utf-8")
        names = re.findall(r"^(\w+)\s*=\s*[\"']https?://mopsov\.twse\.com\.tw", t, re.M)
        for m in re.finditer(r"\brequests\.(?:get|post)\(\s*([^,\)]+)", t):
            arg = m.group(1).strip()
            if "mopsov" in arg or any(re.match(rf"{n}\b", arg) for n in names):
                bad.append(f"{f.name}:{arg}")
    assert not bad, f"use mops_rt.mops_session() in: {bad}"


if __name__ == "__main__":
    for n, fn in list(globals().items()):
        if n.startswith("test_"):
            fn()
            print("ok", n)
