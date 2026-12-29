"""到期的許可與暫停措施，結果出來就知道（2026-12-29）。

policy_dates.json 的結果原本靠每日排程手動核對：韓國兩家廠的許可去年是到期前一天才核准，中國稀土暫停措施 1/10 到期，
結果在晚上或週末出來時，最慢要等到隔天才會寫。中國商務部網站的 robots.txt 不允許一般程式讀取，所以不抓官網，
改成比對本站已經有的新聞標題：同一個結果有 MIN_OUTLETS 家以上不同媒體寫出來才算，而且寫明「媒體報導、不是官方文件」。

考慮、可能、呼籲、問句、還沒決定都不算結果。貿易休兵延長不等於稀土暫停延長（12/24 就是這樣），所以標題要直接寫到暫停措施。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

MIN_OUTLETS = 2
LOOK_S = 5 * 86400                       # headlines this recent can carry a result
ALERT_S = 48 * 3600                      # a result first reported longer ago than this is shown, not pushed
TPE = timezone(timedelta(hours=8))

OPEN = re.compile(r"[?？]|\b(?:if|may|might|could|should|would|consider\w*|weigh\w*|mull\w*|expect\w*|urges?|seeks?|wants?|hopes?|asks?|awaits?|pending|"
                  r"unclear|uncertain\w*|yet to|not yet|talks|negotiat\w*|likely|set to|plans?|before|until|ahead of|deadline)\b"
                  r"|若|如果|是否|能否|考慮|擬|可能|可望|有望|預計|預期|評估|呼籲|要求|爭取|盼|等待|尚未|還沒|仍未|未定|協商|談判|倒數|前夕|傳出", re.I)

_PAUSE = r"(?:pause|paused|suspen\w+|暫停|暫緩)"
_CN = r"(?:China|Chinese|Beijing|MOFCOM|中國|大陸|北京|商務部)"
_EXT = r"(?:extend\w*|prolong\w*|延長|延至|延到|繼續暫停|續停|再暫停)"
_BACK = r"(?:reinstat\w*|reimpos\w*|resum\w*|restor\w*|恢復|重啟|重新實施)"
_CTRL = r"(?:control|curb|restriction|ban|export|管制|限制|出口)"


def _all(*parts: str) -> re.Pattern:
    return re.compile("".join(f"(?=.*{p})" for p in parts), re.I | re.S)


def _cn(material: str) -> List[tuple]:
    return [("extend", "暫停期已延長，管制先不恢復", _all(_CN, material, _PAUSE, _EXT)),
            ("resume", "管制恢復或重新實施", _all(_CN, material, _BACK, _CTRL))]


_FAB = (r"(?:Samsung|hynix|TSMC|三星|海力士|台積電)", r"(?:China|Chinese|Xi.?an|Wuxi|Dalian|Nanjing|中國|大陸|西安|無錫|大連|南京)",
        r"(?:licen[cs]\w*|permit\w*|waiver\w*|authori[sz]ation\w*|許可|豁免)")
# watch name in policy_dates.json → [(outcome, plain Chinese, headline pattern)]; the first match wins, so "no" is tested before "ok"
WATCH: Dict[str, List[tuple]] = {
    "cn_rare_earth_pause": _cn(r"(?:rare.?earth|稀土|battery|鋰電池|石墨|graphite)"),
    "cn_gallium_pause": _cn(r"(?:gallium|germanium|antimony|鎵|鍺|銻)"),
    "fab_license": [("no", "許可沒有核准", _all(*_FAB, r"(?:den(?:y|ies|ied)|reject\w*|refus\w*|revok\w*|拒絕|駁回|不核准|未獲|未核准|撤銷)")),
                    ("ok", "許可已核准", _all(*_FAB, r"(?:approv\w*|grant\w*|renew(?:s|ed)\b|issu(?:es|ed)\b|clear(?:s|ed)\b|核准|批准|獲准|核發|續發|放行)"))],
}


def outcome(watch: str, title: str) -> str:
    """The result one headline states, or '' (nothing, or only a possibility)."""
    t = str(title or "")
    if OPEN.search(t):
        return ""
    return next((k for k, _, rx in WATCH.get(watch, ()) if rx.search(t)), "")


def found(row: Dict, news: List[Dict], now: float) -> Optional[Dict]:
    """The newest result for one policy_dates row carried by at least MIN_OUTLETS outlets → {out, zh, ts, n, url, src, day}."""
    w = str(row.get("watch") or "")
    if w not in WATCH or row.get("done"):
        return None
    hits = []
    for i in news or []:
        ts = float(i.get("ts") or 0)
        k = outcome(w, i.get("t")) if now - LOOK_S < ts <= now + 600 else ""
        if k:
            hits.append((ts, k, i))
    hits.sort(key=lambda h: -h[0])
    for k in dict.fromkeys(h[1] for h in hits):                          # the newest result first
        mine = [h for h in hits if h[1] == k]
        n = len({h[2].get("o") or h[2].get("s") for h in mine})
        if n < MIN_OUTLETS:
            continue
        ts, _, i = min(mine, key=lambda h: h[0])
        return {"out": k, "zh": next(z for o, z, _ in WATCH[w] if o == k), "ts": ts, "n": n, "url": i.get("u"), "src": str(i.get("s") or "媒體"),
                "day": datetime.fromtimestamp(ts, TPE).strftime("%m/%d"), "titles": list(dict.fromkeys(str(h[2].get("t")) for h in mine))[:3]}
    return None


def line_zh(f: Dict) -> str:
    return f"{f['n']} 家媒體 {f['day']} 起報導：{f['zh']}（媒體報導，不是官方文件，細節以官方公告為準）"


def alerts(rows: List[Dict], news: List[Dict], now: float) -> List[Dict]:
    """One message per row and result."""
    out = []
    for r in rows:
        f = found(r, news, now)
        if f and now - f["ts"] <= ALERT_S:
            out.append({"key": f"policydate:{r['key']}:{f['out']}", "row": r, "f": f})
    return out[:3]
