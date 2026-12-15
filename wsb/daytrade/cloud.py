"""私人當沖頁上傳到登入保護的網頁（2026-12-13）。

使用者 12-13：個人的模擬單、交易計畫、預算和績效放在有登入保護的分頁，只有他能看；個人資料絕不能出現在公開頁或公開 repo。
做法：這台電腦把 dashboard.html 直接 POST 到 Cloudflare Pages Function（wallstreet-sentinel 倉庫的 functions/api/trader_push.js），
存進 Cloudflare KV；手機或電腦打開 https://wallstreet-sentinel.pages.dev/me/trader，先過 Cloudflare Access 登入（只允許站長的
信箱），Function 再驗一次登入憑證才把頁面給出去。資料不經過 GitHub，也不經過公開網站的建置。

需要 wallstreet_bot/.env 裡的 TRADER_PUSH_KEY（和 Cloudflare 專案設定的同一串）；沒設定就什麼都不送。雲端備援（WSB_CLOUD=1）
永遠不送，那裡也沒有 trader/ 的檔案。內容沒變就不送；最快兩分鐘送一次（KV 免費額度每天 1,000 次寫入）。"""
from __future__ import annotations

import hashlib
import os
import re
import time
import urllib.error
import urllib.request
from typing import Dict

from . import store as S

URL = "https://wallstreet-sentinel.pages.dev/api/trader_push"
MIN_GAP = 120
_STAMP = re.compile(r"更新於 [^（]*（台北）")


def _key() -> str:
    try:
        from .. import config  # noqa: F401  # pyflakes: ignore  (loads wallstreet_bot/.env)
    except Exception:  # noqa: BLE001
        pass
    return os.environ.get("TRADER_PUSH_KEY", "").strip()


def push(html_text: str = None, force: bool = False, now: float = None, send=None) -> Dict:
    """Upload the private page.  Returns {'ok': bool, 'msg': str}.  send(url, body, key) is for tests."""
    if os.environ.get("WSB_CLOUD") == "1":
        return {"ok": False, "msg": "雲端備援不上傳私人頁"}
    key = _key()
    if not key:
        return {"ok": False, "msg": "沒有設定 TRADER_PUSH_KEY，私人網頁不上傳（電腦上的 dashboard.html 照常可看）"}
    if html_text is None:
        from . import page as PG
        html_text = PG.render(web=True)
    now = now or time.time()
    h = hashlib.sha256(_STAMP.sub("", html_text).encode("utf-8")).hexdigest()[:16]
    st = S.read("push_state.json", {}) or {}
    if not force and (st.get("hash") == h or now - float(st.get("ts") or 0) < MIN_GAP):
        return {"ok": True, "msg": "沒有變動或剛送過，略過"}
    url = os.environ.get("TRADER_PUSH_URL") or URL
    body = html_text.encode("utf-8")
    try:
        code = (send or _send)(url, body, key)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "msg": f"上傳失敗：{e}"}
    if code // 100 != 2:
        why = {401: "金鑰不對（TRADER_PUSH_KEY 要和 Cloudflare 設定的一樣）", 503: "Cloudflare 那邊還沒設定好（KV 或金鑰）"}.get(code, "")
        return {"ok": False, "msg": f"上傳失敗：HTTP {code} {why}".strip()}
    S.write("push_state.json", {"hash": h, "ts": now})
    return {"ok": True, "msg": f"已上傳私人頁（{len(body):,} bytes）：{url.replace('/api/trader_push', '/me/trader')}"}


def _send(url: str, body: bytes, key: str) -> int:
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "text/html; charset=utf-8", "X-Push-Key": key,
                                          "User-Agent": "WallStreetSentinel-trader/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def tick(now: float = None) -> Dict:
    """Called by tools/sec_push.py every run on the home PC: keep the web copy fresh, and the Saturday review text."""
    out: Dict = {}
    if os.environ.get("WSB_CLOUD") == "1":
        return out
    try:
        out["push"] = push(now=now)
    except Exception as e:  # noqa: BLE001
        out["push"] = {"ok": False, "msg": str(e)}
    try:
        from . import review as RV
        out["weekly"] = RV.weekly()
    except Exception:  # noqa: BLE001
        out["weekly"] = None
    return out
