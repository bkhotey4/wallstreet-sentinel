"""Exchange-aware public symbols. Browser parity is checked with the same test vectors."""
import re
import unicodedata

MARKETS = {"tw": ("台股", "TWD"), "us": ("美股", "USD"), "hk": ("港股", "HKD"), "jp": ("日股", "JPY")}
SITE = "https://wallstreet-sentinel.pages.dev/"
HISTORY = "https://raw.githubusercontent.com/bkhotey4/wallstreet-sentinel/kronos-history/"


def identify(ticker, venue=""):
    """A short numeric code means HK. Longer numeric codes default to Taiwan unless qualified."""
    s = unicodedata.normalize("NFKC", str(ticker or "")).strip().upper()
    if venue not in ("", *MARKETS) or not 1 <= len(s) <= 16:
        raise ValueError("MARKET")
    if venue == "jp" and re.fullmatch(r"[0-9][A-Z0-9][0-9][A-Z0-9]", s):
        s += ".T"
    if re.fullmatch(r"[0-9]{1,5}", s) and (venue == "hk" or len(s) <= 3):
        s += ".HK"
    if re.fullmatch(r"[0-9]{1,5}\.HK", s) and int(s[:-3]):
        sym, mk = f"{int(s[:-3]):04d}.HK", "hk"
    elif re.fullmatch(r"[0-9][A-Z0-9][0-9][A-Z0-9]\.(T|JP)", s):
        sym, mk = s.split(".")[0] + ".T", "jp"
    elif re.fullmatch(r"[0-9]{4,6}[A-Z]?(\.TWO?)?", s):
        sym, mk = s if "." in s else s + ".TW", "tw"
    elif re.fullmatch(r"[A-Z]{1,6}([.-][A-Z])?", s):
        sym, mk = s.replace(".", "-"), "us"
    else:
        raise ValueError("SYMBOL")
    if venue and venue != mk:
        raise ValueError("MARKET")
    return sym, mk


def resolve(ticker, roster, venue=""):
    """Prefer a listed TW symbol and use TPEx only for an unqualified code with no TW match."""
    sym, mk = identify(ticker, venue)
    if mk == "tw" and "." not in unicodedata.normalize("NFKC", str(ticker)) and sym not in roster and sym+"O" in roster:
        sym += "O"
    return sym, mk
