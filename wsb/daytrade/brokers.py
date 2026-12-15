"""真單橋接。現在只有台股（凱基 TradeCom API，Windows 上用 pythonnet 載入凱基的 DLL）；港股、日股、美股的真單請在券商自己下，
再用 `ticket fill` 記錄。

三道關卡，少一個都不送：
  1. 設定 `"paper": false`，而且 `"kgi_env": "live"`（預設 "test"＝凱基測試主機 itradetest.kgi.com.tw，不會成交真錢）。
  2. 這一筆委託今天通過風控（指紋相同）。
  3. 你在對話裡親口回覆「是／確認」（ticket approve 會記下原話）。
停損、停利、收盤前平倉的出場單由盯盤程式（watch）在條件成立時送出，算在你核准的那一組委託裡（和 day-trader-skill 的 bracket 同義）。

限制與保守設定：
  ・只送「整股」（數量以張計＝股數 ÷ 1,000）；零股的盤中／盤後時段在 API 裡的代碼沒有驗證過，真單一律不送零股。
  ・只做現股（CLASS_CASH）先買後賣；先賣後買（現股當沖賣出）預設關閉。
  ・進場送限價 ROD；出場送「可立即成交的限價」：賣出＝現價往下 3 個跳動單位（不低於跌停），ROD。
  ・凱基帳號密碼讀 kgi_config.json（倉庫根目錄，不進版控）或環境變數 KGI_UID／KGI_PWD；分公司代號與帳號讀
    kgi_config.json 的 broker_id／account 或 trader/global/config.json 的 kgi.broker_id／kgi.account。程式裡不寫任何帳號。
  ・所有回報原樣寫進 trader/global/kgi_log.jsonl，送單後請到凱基 App 對一次。
這段在雲端測不到（需要 Windows 與凱基 DLL），第一次請先用測試主機跑。"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from datetime import datetime
from typing import Dict, Optional

from . import markets as M
from . import store as S

HOSTS = {"test": ("itradetest.kgi.com.tw", 8000), "live": ("tradeapi.kgi.com.tw", 443)}


class BrokerError(Exception):
    pass


def live_ready(cfg: Dict, mk: str) -> Optional[str]:
    """None when this market can route a real order; otherwise the reason it cannot."""
    if cfg.get("paper", True):
        return "模擬模式（paper: true）"
    if M.get(mk).key != "tw":
        return f"{M.get(mk).zh}還沒有接券商，請在券商自己下單後用 ticket fill 記錄"
    return None


def _dll_dir() -> str:
    sub = os.path.join("TradeCom API", "TradeComExamplePy", "TradeComExamplePy")
    cands = [os.environ.get("KGI_TRADE_API_DIR", ""), os.path.join(os.path.expanduser("~"), "Desktop", "凱基證券_資料", sub),
             os.path.join(str(S.REPO.parent), "Google_Financial_AI_Analysis", sub)]
    for d in cands:
        try:
            if d and os.path.isdir(d) and any(f.lower().endswith(".dll") for f in os.listdir(d)):
                return d
        except OSError:
            continue
    raise BrokerError("找不到凱基 TradeCom API 的 DLL（設定 KGI_TRADE_API_DIR，或放在 桌面\\凱基證券_資料）")


def _creds(cfg: Dict) -> Dict:
    k: Dict = {}
    try:
        k = json.loads((S.REPO / "kgi_config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    kc = cfg.get("kgi") or {}
    out = {"uid": os.environ.get("KGI_UID") or k.get("uid", ""), "pwd": os.environ.get("KGI_PWD") or k.get("pwd", ""),
           "broker_id": str(kc.get("broker_id") or k.get("broker_id") or ""), "account": str(kc.get("account") or k.get("account") or "")}
    miss = [x for x in ("uid", "pwd", "broker_id", "account") if not out[x]]
    if miss:
        raise BrokerError("凱基登入資料不完整：" + "、".join(miss) + "（kgi_config.json 或 trader/global/config.json 的 kgi 欄位）")
    return out


def _log(rec: Dict) -> None:
    with open(S.path("kgi_log.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), **rec}, ensure_ascii=False, default=str) + "\n")


class KGI:
    """One login, then orders.  Use as a context manager."""

    def __init__(self, cfg: Dict):
        if sys.platform != "win32":
            raise BrokerError("凱基 API 只能在 Windows 上執行")
        self.env = "live" if cfg.get("kgi_env") == "live" else "test"
        self.c = _creds(cfg)
        self.ok = threading.Event()
        self.done = threading.Event()
        self.msgs = []
        d = _dll_dir()
        sys.path.insert(0, d)
        cwd = os.getcwd()
        os.chdir(d)
        try:
            import clr  # noqa: F401
            from System import UInt16
            clr.AddReference("Package")
            clr.AddReference("PushClient")
            clr.AddReference("TradeCom")
            from Intelligence import COM_STATUS
            from Smart import TaiFexCom
        finally:
            os.chdir(cwd)
        self.COM = COM_STATUS
        self.tc = TaiFexCom("", 8000, "API")
        self.tc.OnGetStatus += self._status
        self.tc.OnRcvMessage += self._msg
        self.tc.AutoSubReportSecurity = True
        host, port = HOSTS[self.env]
        self.tc.Connect(host, UInt16(port), 8000)
        time.sleep(2)
        self.tc.Login(self.c["uid"], self.c["pwd"], " ")
        self.done.wait(15)
        if not self.ok.is_set():
            self.close()
            raise BrokerError(f"凱基{('正式' if self.env == 'live' else '測試')}主機登入失敗（憑證、帳密或連線），沒有送任何單")
        _log({"event": "login", "env": self.env})

    def _status(self, sender, status, msg):
        if status == self.COM.LOGIN_READY:
            self.ok.set()
            self.done.set()
        elif status in (self.COM.LOGIN_FAIL, self.COM.CONNECT_FAIL, self.COM.NOVALIDCERT):
            self.done.set()
        _log({"event": "status", "status": str(status), "msg": str(msg)})

    def _msg(self, sender, pkg):
        rec = {"event": "msg", "dt": int(getattr(pkg, "DT", -1))}
        for k in ("Code", "ErrMsg", "OrderNo", "CNT", "Symbol", "Side", "Price", "Qty", "BrokerID", "Account", "Status"):
            if hasattr(pkg, k):
                rec[k] = str(getattr(pkg, k))
        self.msgs.append(rec)
        _log(rec)

    def order(self, code: str, side: str, shares: int, price: float, ioc: bool = False) -> Dict:
        if shares <= 0 or shares % 1000:
            raise BrokerError(f"真單只送整股：{shares} 股不是 1,000 的倍數")
        from Intelligence import SIDE_FLAG, TIME_IN_FORCE, Security_Class, Security_Lot, Security_OrdType, Security_PriceFlag
        n = len(self.msgs)
        rid = self.tc.SendOrder(self.c["broker_id"], self.c["account"], code, Security_OrdType.OT_NEW, Security_Lot.LOT_BOARD,
                                Security_Class.CLASS_CASH, Security_PriceFlag.PF_LIMIT,
                                SIDE_FLAG.SIDE_BUY if side == "buy" else SIDE_FLAG.SIDE_SELL, shares // 1000, float(price), "", "",
                                TIME_IN_FORCE.TIF_IOC if ioc else TIME_IN_FORCE.TIF_ROD)
        time.sleep(3)                                                  # let the order acknowledgement arrive
        rec = {"event": "order", "env": self.env, "code": code, "side": side, "lots": shares // 1000, "price": price,
               "request": str(rid), "replies": self.msgs[n:]}
        _log(rec)
        return rec

    def close(self):
        try:
            self.tc.Logout()
            self.tc.Dispose()
        except Exception:  # noqa: BLE001
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def send(o: Dict, side: str, shares: int, price: float, cfg: Dict) -> Dict:
    """Route one order for an approved ticket.  Raises BrokerError when it cannot."""
    why = live_ready(cfg, o["mk"])
    if why:
        raise BrokerError(why)
    if shares <= 0 or shares % 1000:
        raise BrokerError(f"真單只送整股：{shares} 股不是 1,000 的倍數（零股請自己在凱基 App 下）")
    code = o["sym"].split(".")[0]
    with KGI(cfg) as k:
        return k.order(code, side, shares, price)


def exit_price(mk: str, side_out: str, last: float, prev_close: Optional[float]) -> float:
    """A limit that should fill now: 3 ticks through the last price, kept inside the day's limit."""
    t = M.tick(mk, last)
    px = last - 3 * t if side_out == "sell" else last + 3 * t
    px = M.round_tick(mk, px, "down" if side_out == "sell" else "up")
    lim = M.limits(mk, prev_close)
    if lim:
        px = max(lim[0], min(lim[1], px))
    return px
