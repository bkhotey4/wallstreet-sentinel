"""外資金額防呆: routine-written text (每日深度研判 etc.) sometimes slips a digit on TWSE 三大法人 figures
(2026-11-18: official 外資賣超 765.6 億 was written as 76.5 億; Gemini caught it).
fix() compares every 「外資…買超/賣超 N 億」 against TWSE BFI82U flows (億元, eng.taiwan.flows) and only
rewrites a clear ×10 / ÷10 slip, tagging it so the correction is visible. Anything else is left alone."""
import re
from typing import Dict, Iterable

RX = re.compile(r"(外資[^，。；、\d]{0,14}?(?:買超|賣超)[^，。；\d]{0,3}?)(\d[\d,]*(?:\.\d+)?)(\s*億)")
TAG = "（依證交所資料更正）"


def _near(a: float, b: float, tol: float = 0.15) -> bool:
    return b > 0 and abs(a - b) / b <= tol


def fix(text: str, flows: Iterable[Dict]) -> str:
    vals = [abs(f["foreign"]) for f in (flows or []) if isinstance(f, dict) and f.get("foreign")]
    if not text or not vals:
        return text

    def sub(m):
        try:
            n = float(m.group(2).replace(",", ""))
        except ValueError:
            return m.group(0)
        if any(_near(n, v) for v in vals):
            return m.group(0)
        for v in vals:
            if _near(n * 10, v) or _near(n / 10, v):
                return f"{m.group(1)}{v:,.1f}{m.group(3)}{TAG}"
        return m.group(0)

    return RX.sub(sub, text)


# 追繳線防呆（11-25: a hand-written edition said 追繳線 130% a day after it dropped to 120%).  Only a bare statement of the
# line is rewritten; a sentence that tells the history (由／從 130% 降到 120%) is left alone.
RX_M = re.compile(r"(追繳線[^，。；\d%]{0,12}?)(1[0-9]{2})(\s*[%％])")
TAG_M = "（依證交所現行規定更正）"
_HIST_BEFORE = ("由", "從", "原本", "原來", "過去", "以前", "舊", "曾")
_HIST_AFTER = ("降", "升", "調", "改", "到", "→", "回")


def fix_margin(text: str, floor) -> str:
    if not text or not isinstance(floor, (int, float)):
        return text

    def sub(m):
        n = int(m.group(2))
        if n == int(floor) or n not in (120, 130, 140, 150):
            return m.group(0)
        if any(m.group(1).rstrip().endswith(w) for w in _HIST_BEFORE):
            return m.group(0)
        after = text[m.end():m.end() + 6]
        if any(w in after for w in _HIST_AFTER):
            return m.group(0)
        return f"{m.group(1)}{int(floor)}{m.group(3)}{TAG_M}"

    return RX_M.sub(sub, text)


# 三大法人初版數字防呆（12-27: the weekly deck and the voice script quoted 12/24 投信 -27.09 億、合計 +246.59 億, the exchange's
# afternoon print; the table was revised that night to -49.90 and +223.79).  Only a single dated day with the same direction is
# rewritten, and only against a table read after it became final (tw_preopen.settled); ranges and texts that explain the
# revision are left alone.
RX_D = re.compile(r"((三大法人(?:合計)?|投信)(買超|賣超)約?\s*)(\d[\d,]*(?:\.\d+)?)(\s*億元?)")
TAG_D = "（依證交所修正後資料更正）"
_DAY = re.compile(r"(?<!\d)(\d{1,2})[-/](\d{1,2})(?!\d)")
_SPAN = re.compile(r"[～~至到]|連|累計|[天日週月]合計|一週|全週|本週|本月")
_KNOWN = ("修正", "更正", "原先", "初版", "改為")
_END = "。；\n<>"


def fix_day(text: str, final: Dict[str, Dict]) -> str:
    """final: {YYYY-MM-DD: {trust, total}} in 億元, settled days only."""
    if not text or not final:
        return text
    by = {(int(k[5:7]), int(k[8:10])): v for k, v in sorted(final.items())}

    def sub(m):
        a = max(text.rfind(c, 0, m.start()) for c in _END) + 1
        b = min([i for i in (text.find(c, m.end()) for c in _END) if i >= 0] or [len(text)])
        before = text[a:m.start()]
        days = list(_DAY.finditer(before))
        if not days or any(w in text[a:b] for w in _KNOWN) or _SPAN.search(before[days[-1].end():]):
            return m.group(0)
        if len(days) > 1 and _SPAN.search(before[days[-2].end():days[-1].start()]):
            return m.group(0)                                     # 12/22～12/24: a range, not one day
        v = (by.get((int(days[-1].group(1)), int(days[-1].group(2)))) or {}).get("trust" if m.group(2) == "投信" else "total")
        n = float(m.group(4).replace(",", ""))
        if not v or (v > 0) != (m.group(3) == "買超") or abs(n - abs(v)) <= max(1.0, abs(v) * 0.01):
            return m.group(0)
        return f"{m.group(1)}{abs(v):,.1f}{m.group(5)}{TAG_D}"

    return RX_D.sub(sub, text)


def final_days() -> Dict[str, Dict]:
    """證交所 BFI82U rows this machine read after the evening revision."""
    from wsb.data import tw_preopen as P
    d = P.load()
    seen = d.get("seen") or {}
    return {k: v for k, v in (d.get("bfi") or {}).items() if P.settled(k, seen.get(f"bfi:{k}"))}
