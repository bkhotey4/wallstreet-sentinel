"""Build the static 情報站 (intel station) site from live public market data.

    python -m tools.build_site [--out site] [--no-ai]

Headless: no Discord, no portfolio. Designed to run inside GitHub Actions on a schedule.
Outputs  <out>/index.html  (self-contained: inline CSS/JS/SVG, no external requests)  and  <out>/data.json.
Layout: trading-desk war room (dark first), bilingual 中/EN toggle, hoverable charts.
"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import logging
import math
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import pandas as pd

from wsb.config import SETTINGS
from tools import feedcheck as FCK
from tools import site_sections as S2
from tools import site_econ as S3
from tools import site_intel as S4
from tools import site_quant as SQ
from tools import site_legal as SL_
from tools import site_industry as SIN
from tools import site_energy as SE
from tools import site_regime as SRG
from tools import site_rates as SR
from tools import site_alerts as SA
from tools import site_ai as SAI
from tools import site_stability as SST
from tools import site_events as SEV
from tools import site_calc as SCA
from tools import site_live as SLV
from tools import site_tracker as SPTK
from tools import site_event_board as SEB
from tools import site_stockcheck as SSC
from tools import site_drop as SDC
from tools import site_ipo as SIPO
from tools import site_dual as SDU
from tools import site_glossary as SGL
from tools import site_entry as SEN
from tools import site_cooldown as SCD
from tools import site_marks as SMK
from tools import site_bonds as SBD
from tools import site_bondread as SBR
from tools import site_etf_flows as SEF
from tools import site_twmacro as STW
from tools import site_twbank as STB
from tools import site_twbubble as STBB
from tools import site_twregime as STRG
from tools import site_tw_rebound as STRB
from tools import site_bankchain as SBC
from tools import site_openai_links as SOL
from tools import site_nvda_links as SNV
from tools import site_tenq as STQ                  # 追蹤池 10-Q／10-K 深度體檢（2026-12-10）
from tools import site_daytrade as SDTR              # 當沖情報：開盤區間突破、回測、眾議員交易（2026-12-13）
from tools import site_radar as SRD                  # 全市場申報雷達（2026-12-10）
from tools import site_twq as STWQ                 # 台股季報深度體檢：全部上市櫃附註掃描＋AI 深讀（2026-12-10）
from tools import site_tw_filings as STWF          # 台股申報雷達：重大訊息分類、大股東、董監、私募、股東會、資金貸與（2026-12-10）
from tools import site_stablecoins as SSB
from tools import site_tw_cashflow as STCF
from tools import site_twdesk as STD
from tools import site_twpaper as STPP
from tools import site_twpreopen as STPO
from tools import site_twforecast as STF
from tools import site_tw_etf as STE
from tools import site_tw_etf_perf as STEP
from tools import site_intraday as SID
from tools import site_twlive as STL
from tools import site_extgap as SXG
from tools import site_indnote as SIN2
from tools import site_preview as SPV
from tools import site_learn as SLN
from tools import site_deep as SDP
from tools import site_human as SHM
from tools import site_dots as SDT
from tools import site_threads as STHR
from tools import site_tw_earn as STE2
from tools import site_tw_coverage as STCOV
from tools import site_tw_chips as STCHP
from tools import site_tw_nsf as STNSF
from tools import site_tw_msci as STMSCI
from tools import site_tw_macro2 as STM2
from tools import site_gemini as SGM
from tools import site_longhist as SLH
from tools import site_sessions as SSN
from tools import site_estrev as SER
from tools import site_event_react as SEVR
from tools import site_changes as SCG
from tools import site_track as STK
from tools import site_routines as SRT
from tools import site_chokepoints as SCP
from tools import site_fedspeech as SFS
from tools import site_respress as SRP
from tools import site_memspot as SMS
from tools import site_freight as SFRT
from tools import site_tw_qall as STQA
from tools import site_ai_projects as SAIP
from tools import site_hkjp as SHKJ            # 12-16: 港股・日股 page (南向資金、JPX 投資部門別、日銀與美日利差)
from tools import site_short_interest as SSHI   # 12-16: FINRA short interest
from tools import site_implied as SIMP           # 12-17: option-implied odds (Cboe whole curve)
from tools import site_scenarios as SSCN         # 12-17: bull / base / bear scenarios (SK 選 B)
from tools import site_fchub as SFH              # 12-21: 預測中心 (ensemble, analogs, Taylor rules, 10-year fair value)
from tools import site_earn_odds as SEO          # 12-17: pre-earnings odds (SK 選 D)
from tools import site_event_odds as SEVO        # 12-18: event-day implied moves (FOMC / CPI / jobs)
from tools import site_txo as STXO                # 12-19: TAIEX option-implied odds (TAIFEX TXO settlement prices)
from tools import site_vix_signal as SVS          # 12-19: VIX term-structure shape → next-month odds, OOS check, ledger
from tools import site_votes as SVOT           # 12-16: House roll-call votes
from tools import site_macro_map as SMM
from tools import site_policy_cal as SPCL
from tools import site_fiscal as SFI
from tools import site_forced as SFO
from tools import site_korea as SKO
from tools import site_china as SCN
from tools import site_rulings as SRU
from tools import site_events as SEVT
from tools import site_corpfund as SCF
from tools import site_fedreg as SFR
from tools import site_after as SAF
from tools import site_forecast as SFC
from tools import site_macro_intel as SMI
from tools import site_transmission as STR
from tools import site_observer as SOB
from tools import site_watch2 as SW2
from tools import site_chain as SCH
from tools import site_capex as SCX
from tools import site_euro_asia as SEA
from tools import site_newslive as SNL
from tools import site_people as SPP
from tools import site_stamp as STP
from tools import site_layout as SLY
from tools import site_bottom as SBT
from tools import site_crisis_track as SCT
from tools import site_credit as SCR
from tools import site_research as SRS
from tools import site_slow as SSL
from wsb.data import fred as FR
CFG_BY_ID = {c.get("id"): c for c in SETTINGS.get("stress_components", []) or []}
from tools import site_outlook as SO
from tools import site_portfolio as SP
from tools import viz as VZ                          # 共用小圖表（12-22 卡片圖表化）
from tools import site_kronos
from tools.sitekit import (WORD_EN, T, _CHARTS, card, cls, esc, line_chart, nice_ticks, num, spark,  # noqa: F401
                           tick_label)

# Intel-station mode is enforced here, whatever settings.yaml says: this site must never carry holdings.
SETTINGS.raw.setdefault("portfolio", {})["enabled"] = False

log = logging.getLogger("build_site")

# ----------------------------------------------------------------- vocabulary (中 → EN)
GROUP_EN = {"us_equity": ("美股指數", "US equities"), "volatility": ("波動率", "Volatility"), "europe": ("歐洲", "Europe"),
            "asia": ("亞洲", "Asia"), "emerging": ("新興市場", "Emerging"), "rates": ("利率／債券", "Rates"),
            "credit": ("信用", "Credit"), "fx": ("外匯", "FX"), "commodities": ("大宗商品", "Commodities"),
            "crypto": ("加密貨幣", "Crypto"), "sectors": ("美股類股", "Sectors"), "factors": ("風格因子 ETF", "Factor ETFs"),
            "rates_watch": ("利率衝擊觀察", "Rates-shock watch"), "private_credit": ("私募信貸", "Private credit")}
BLOCK_EN = {"信用": "Credit", "私募信貸": "Private credit", "全球新興": "Global EM", "匯率套息": "FX carry",
            "利率": "Rates", "波動率": "Volatility", "股市結構": "Equity structure", "流動性": "Liquidity",
            "商品加密": "Commodities & crypto", "景氣就業": "Growth & jobs"}
ASSET_EN = {"^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^DJI": "Dow Jones", "^RUT": "Russell 2000", "ES=F": "S&P futures",
            "NQ=F": "Nasdaq futures", "QQQ": "Nasdaq 100 ETF", "RSP": "S&P equal weight", "SMH": "Semiconductor ETF",
            "^SOX": "PHLX Semiconductor", "^VIX": "VIX", "^VIX1D": "VIX 1-day", "^VIX9D": "VIX 9-day", "^VXN": "Nasdaq-100 vol (VXN)", "^OVX": "Oil vol (OVX)", "^VIX3M": "VIX 3-month", "^VVIX": "VVIX",
            "^MOVE": "MOVE (bond vol)", "^SKEW": "SKEW", "^STOXX50E": "Euro Stoxx 50", "^GDAXI": "DAX", "^FTSE": "FTSE 100",
            "^FCHI": "CAC 40", "EUFN": "Europe financials", "^N225": "Nikkei 225", "^HSI": "Hang Seng",
            "000001.SS": "Shanghai Composite", "^KS11": "KOSPI", "^TWII": "TAIEX", "^BSESN": "Sensex", "^AXJO": "ASX 200",
            "KWEB": "China internet", "EWT": "Taiwan ETF (US)", "2330.TW": "TSMC (TW)", "EEM": "Emerging markets",
            "EMB": "EM USD bonds", "^BVSP": "Bovespa", "^IRX": "US 3M yield", "^FVX": "US 5Y yield", "^TNX": "US 10Y yield",
            "^TYX": "US 30Y yield", "TLT": "Long Treasuries", "IEF": "7-10Y Treasuries", "SHY": "1-3Y Treasuries",
            "HYG": "High yield", "JNK": "Junk bonds", "LQD": "Investment grade", "BKLN": "Leveraged loans",
            "BIZD": "Private credit BDC", "KRE": "Regional banks", "XLF": "Financials", "BX": "Blackstone", "APO": "Apollo",
            "ARES": "Ares", "DX-Y.NYB": "US Dollar Index", "EURUSD=X": "EUR/USD", "JPY=X": "USD/JPY", "CNY=X": "USD/CNY",
            "KRW=X": "USD/KRW", "TWD=X": "USD/TWD", "AUDJPY=X": "AUD/JPY", "CHF=X": "USD/CHF", "MXN=X": "USD/MXN",
            "CL=F": "WTI crude", "BZ=F": "Brent crude", "NG=F": "Natural gas", "GC=F": "Gold", "SI=F": "Silver",
            "HG=F": "Copper", "DBC": "Commodity index", "BTC-USD": "Bitcoin", "ETH-USD": "Ether", "SOL-USD": "Solana",
            "XLK": "Technology", "XLC": "Communication", "XLY": "Discretionary", "XLP": "Staples", "XLE": "Energy",
            "XLV": "Health care", "XLI": "Industrials", "XLU": "Utilities", "XLB": "Materials", "XLRE": "Real estate",
            "IGV": "Software", "IWM": "Small caps", "MTUM": "Momentum factor", "USMV": "Min-vol factor",
            "VTV": "Value factor", "VUG": "Growth factor", "QUAL": "Quality factor"}
STRIP = [("^GSPC", "標普500", 0), ("^NDX", "那指100", 0), ("^TWII", "台股加權", 0), ("^N225", "日經225", 0),
         ("^VIX", "VIX", 2), ("^TNX", "美債10年", 3), ("DX-Y.NYB", "美元指數", 2), ("TWD=X", "美元/台幣", 3),
         ("GC=F", "黃金", 0), ("BZ=F", "布蘭特", 2), ("BTC-USD", "比特幣", 0), ("HYG", "高收益債", 2)]
TRENDS = [("^GSPC", "標普500", 0), ("^TWII", "台股加權", 0), ("^VIX", "VIX 恐慌指數", 2), ("^TNX", "美債10年殖利率", 3)]

COMP_LABELS = {
    "sofr_iorb": ("SOFR − IORB（資金市場）", "SOFR − IORB"), "sofr99_iorb": ("SOFR99 − IORB（資金市場尾端）", "SOFR99 − IORB"), "vxn_vix": ("VXN ÷ VIX（科技股恐慌溢價）", "VXN ÷ VIX"), "ovx": ("原油波動率 OVX", "Oil vol (OVX)"), "eu_hy_oas": ("歐洲高收益債利差", "Euro HY spread"), "infl_5y5y": ("5y5y 通膨預期", "5y5y inflation"), "discount_window": ("聯準會貼現窗口借款", "Discount window"),
    "cp_tbill": ("商業本票 − 國庫券", "CP − T-bill"), "ccc_bb": ("CCC − BB 利差", "CCC − BB"),
    "bank_deposits": ("銀行存款 4 週變化", "Bank deposits 4w"), "stock_bond_corr": ("股債 60 日相關性", "Stock–bond corr 60d"),
    "transports": ("運輸股 vs 大盤", "Transports vs SPY"), "discretionary_staples": ("非必需 vs 必需消費", "XLY vs XLP"),
    "homebuilders": ("房屋建商 vs 大盤", "Homebuilders vs SPY"),
    "hy_oas": ("高收益債利差 OAS", "HY OAS"), "baa_spread": ("Baa 公司債利差（長歷史）", "Baa − 10Y spread"), "ccc_oas": ("CCC 級利差", "CCC OAS"), "ig_oas": ("投資級利差 OAS", "IG OAS"),
    "hyg_ief": ("高收益債 vs 公債（20日）", "HYG vs IEF 20d"), "kre": ("區域銀行 vs 大盤（20日）", "Regional banks vs SPY"),
    "bizd": ("私募信貸 BDC vs 大盤", "BDCs vs SPY"), "loans": ("槓桿貸款 vs 公債", "Leveraged loans vs IEF"),
    "alt_bx": ("黑石 vs 大盤", "Blackstone vs SPY"), "alt_apo": ("阿波羅 vs 大盤", "Apollo vs SPY"), "alt_ares": ("Ares vs 大盤", "Ares vs SPY"),
    "vix_term": ("VIX 期限結構（VIX/VIX3M）", "VIX term structure"), "vix_level": ("VIX 水準", "VIX level"),
    "vvix": ("VVIX 波動率的波動率", "VVIX"), "move": ("MOVE 美債波動率", "MOVE index"), "vix_short": ("短天期恐慌（VIX9D/VIX）", "VIX9D / VIX"),
    "spx_rvol": ("標普 20日實現波動", "S&P 20d realized vol"), "nfci": ("芝加哥金融狀況指數", "Chicago NFCI"),
    "stlfsi": ("聖路易金融壓力指數", "St. Louis FSI"), "net_liq": ("聯準會淨流動性（63日）", "Fed net liquidity 63d"),
    "reserves": ("銀行準備金（63日）", "Bank reserves 63d"), "us2y_drop": ("2年殖利率急跌（20日）", "2Y yield drop 20d"),
    "curve_steep": ("10年-3月利差變化（63日）", "10Y-3M curve change 63d"), "real_yield": ("10年實質利率變化（63日）", "10Y real yield 63d"),
    "long_bond": ("30年殖利率變化（20日）", "30Y yield change 20d"), "dxy": ("美元指數（20日）", "DXY 20d"),
    "yen_carry": ("美元/日圓（10日）", "USD/JPY 10d"), "audjpy": ("澳幣/日圓（10日）", "AUD/JPY 10d"), "cnh": ("美元/人民幣（20日）", "USD/CNY 20d"),
    "spx_trend": ("標普距 200日線", "S&P vs 200d MA"), "breadth": ("等權重 vs 市值加權（60日）", "Equal vs cap weight 60d"),
    "correlation": ("類股同漲同跌程度（20日）", "Sector correlation 20d"), "ai_leaders": ("半導體 vs 大盤（20日）", "Semis vs SPY 20d"),
    "em_debt": ("新興市場債 vs 公債", "EM debt vs IEF"), "eu_banks": ("歐洲金融股 vs 大盤", "EU financials vs SPY"),
    "copper_gold": ("銅金比（60日）", "Copper/gold 60d"), "krw": ("美元/韓元（20日）", "USD/KRW 20d"),
    "oil_shock": ("布蘭特原油（20日）", "Brent 20d"), "btc": ("比特幣（20日）", "Bitcoin 20d"), "gold_bid": ("黃金 vs 標普（20日）", "Gold vs S&P 20d"),
    "claims": ("初領失業金（63日）", "Jobless claims 63d"), "sahm": ("薩姆衰退指標", "Sahm rule"), "small_caps": ("小型股 vs 大盤（60日）", "Small caps vs SPY 60d"),
}

# status palette (fixed, never themed) — always shown next to a text label, never colour alone
LEVEL_COLORS = ["#0ca30c", "#fab219", "#ec835a", "#d03b3b", "#a3142f"]
STAGE_COLORS = ["#0ca30c", "#fab219", "#ec835a", "#d03b3b"]


# ----------------------------------------------------------------- number helpers
def level_idx(score) -> int:
    for i, lv in enumerate(SETTINGS.get("stress_levels", [])):
        if score < lv["max"]:
            return min(i, len(LEVEL_COLORS) - 1)
    return len(LEVEL_COLORS) - 1


CORE_US = ("^GSPC", "^NDX", "^VIX", "HYG")


def _asof(eng, t: str) -> Optional[str]:
    return (eng.market.q(t) or {}).get("asof")


def data_asof(eng) -> Tuple[Optional[str], bool]:
    """Newest quote date among the headline tickers (shown in the header), and whether the data is stale.
    Stale looks at the OLDEST date among the core US tickers (> 4 calendar days, i.e. older than a long weekend), so one
    fresh foreign quote can't hide a stuck US feed — the page must say when its numbers are from, not only when it was built."""
    ds = [_asof(eng, t) for t, _, _ in STRIP if not t.endswith("-USD")]
    ds = [d for d in ds if d]
    if not ds:
        return None, True
    last = max(ds)
    core = [d for d in (_asof(eng, t) for t in CORE_US) if d]
    ref = min(core) if core else last
    ny = datetime.now(ZoneInfo("America/New_York")).date()
    return last, (ny - datetime.fromisoformat(ref).date()).days > 4


def ret_since(s, days: int) -> Optional[float]:
    s = s.dropna()
    if s.empty:
        return None
    past = s[s.index <= s.index[-1] - pd.Timedelta(days=days)]
    return (float(s.iloc[-1]) / float(past.iloc[-1]) - 1) * 100 if len(past) and past.iloc[-1] else None


# ----------------------------------------------------------------- charts (inline SVG + JSON for the hover layer)
def radar(cid: str, blocks: Dict[str, float], size: int = 320) -> str:
    order = list(BLOCK_EN)
    items = sorted(blocks.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)
    if len(items) < 3:
        return ""
    cx = cy = size / 2
    R = size / 2 - 62
    n = len(items)
    ang = [-math.pi / 2 + 2 * math.pi * i / n for i in range(n)]
    parts = []
    for ring in (25, 50, 75, 100):
        rr = R * ring / 100
        poly = " ".join(f"{cx + rr * math.cos(a):.1f},{cy + rr * math.sin(a):.1f}" for a in ang)
        parts.append(f'<polygon points="{poly}" class="{"ring hi" if ring == 50 else "ring"}"/>')
    for a in ang:
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{cx + R * math.cos(a):.1f}" y2="{cy + R * math.sin(a):.1f}" class="grid"/>')
    pts = [(cx + R * min(v, 100) / 100 * math.cos(a), cy + R * min(v, 100) / 100 * math.sin(a)) for (_, v), a in zip(items, ang)]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    parts.append(f'<polygon points="{poly}" class="rfill"/>')
    for (k, v), (x, y), a in zip(items, pts, ang):
        lx, ly = cx + (R + 14) * math.cos(a), cy + (R + 14) * math.sin(a)
        anchor = "middle" if abs(math.cos(a)) < 0.3 else ("start" if math.cos(a) > 0 else "end")
        en = BLOCK_EN.get(k, k)
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" class="dot"/>'
                     f'<text x="{lx:.1f}" y="{ly + 4:.1f}" class="rlbl" text-anchor="{anchor}" data-en="{esc(en)}">{esc(k)}</text>'
                     f'<circle cx="{x:.1f}" cy="{y:.1f}" r="13" class="rhit" fill="transparent" tabindex="0" '
                     f'data-tip="{esc(k)}|{esc(en)}|{v:.0f}"/>')
    parts.append(f'<text x="{cx + 3:.1f}" y="{cy - R * 0.5 - 3:.1f}" class="axis">50</text>')
    return f'<svg id="{cid}" class="chart radar" viewBox="0 0 {size} {size}" role="img" aria-label="risk radar">{"".join(parts)}</svg>'


# ----------------------------------------------------------------- sections
def sec_strip(eng) -> str:
    tiles = []
    for t, zh, dg in STRIP:
        q = eng.market.q(t)
        s = eng.market.series(t)
        if not q and s.empty:
            continue
        price = q["price"] if q else float(s.iloc[-1])
        chg = q.get("chg_pct") if q else None
        asof = q.get("asof") if q else s.dropna().index[-1].strftime("%Y-%m-%d")
        bc = q.get("bond_closed") if q else None            # SIFMA holiday: the last real close, change "—"
        tip = f"{asof}（{bc}債市休市，沿用前一天收盤）" if bc else asof
        sl = q.get("src_label") if q else None              # USD/TWD: 台北外匯收盤, or live against it (wsb.data.twd_official)
        if sl:
            tip = f"{asof}（{sl}）"
        tiles.append(f'<div class="tile" data-lq="{esc(t)}" data-dg="{dg}" title="{esc(tip)}"><div class="tl">{T(zh, ASSET_EN.get(t, t))}<span class="asof">{esc(asof[5:])}</span></div>'
                     f'<div class="tv">{num(price, dg)}</div><div class="tc {cls(chg)}">{num(chg, 2, sign=True, pct=True)}</div>'
                     + (f'<div class="small muted">{T("債市休市", "Bond mkt closed")}</div>' if bc else "")
                     + (f'<div class="small muted">{T("台北收盤" if q.get("src") == "official" else "對台北收盤", "Taipei close" if q.get("src") == "official" else "vs Taipei close")}</div>' if sl else "")
                     + f'{spark(s)}</div>')
    return f'<div class="strip" aria-label="market strip">{"".join(tiles)}</div>' + SDU.foi_badge(eng) + SLV.bar_html(eng)


def sec_ssi(eng) -> str:
    st = eng.stress
    if not st:
        return card("系統性壓力指數 SSI", "Systemic Stress Index", '<p class="muted">—</p>', "ssi")
    col = LEVEL_COLORS[level_idx(st.score)]
    pb = eng.playbook or {}
    stg = pb.get("stage")
    sc = STAGE_COLORS[min(int(stg), 3)] if stg is not None else "#6b7280"
    miss = pb.get("missing") or ([] if pb else ["風險劇本"])
    warn = (f'<div class="miss">⚠ {T("資料不足：" + "、".join(miss), "Incomplete inputs: " + ", ".join(miss))}</div>') if miss else ""
    lv = SETTINGS.get("stress_levels", [])
    segs = "".join('<i style="background:%s;flex:%s"></i>' % (LEVEL_COLORS[min(i, 4)], min(l["max"], 100) - (lv[i - 1]["max"] if i else 0))
                   for i, l in enumerate(lv))
    chips = "".join(f'<span class="chip"><b class="{cls(-v if v is not None else None)}">{num(v, 1, sign=True)}</b> {T(lbl, en)}</span>'
                    for lbl, en, v in (("1日", "1D", st.chg_1d), ("5日", "5D", st.chg_5d), ("20日", "20D", st.chg_20d)))
    bands, prev = [], 0.0
    for i, l in enumerate(lv):
        bands.append((prev, min(l["max"], 100), LEVEL_COLORS[min(i, 4)]))
        prev = min(l["max"], 100)
    chart = line_chart("c_ssi", st.history.tail(504), "SSI", 1, w=640, h=200, bands=bands, fixed=(0, 100))
    note = T("0–100，越高代表越多市場同時出現壓力；色帶為各等級區間，滑鼠移到圖上可看每日數值。",
             "0–100: higher means stress across more markets at once. Bands mark the levels; hover for daily values.")
    return f'''<section class="card ssi">
<h2>{T("系統性壓力指數 SSI", "Systemic Stress Index")}</h2>
<div class="hero"><div class="big" style="--lv:{col}">{st.score:.0f}</div>
<div><div class="lvl"><i class="sw" style="background:{col}"></i>{T(str(st.label))}</div>
<div class="muted">{T("歷史百分位", "Historical pct")} {num(st.pctile_all, 0)}% · {T("資料涵蓋", "Coverage")} {st.coverage * 100:.0f}%{(" · <b>⚠ " + T("涵蓋偏低，讀數僅供參考", "low coverage, read with care") + "</b>") if st.coverage < 0.7 else ""}</div>
<div class="chips">{chips}</div></div>
<div class="stage" style="--sc:{sc}"><div class="sl">{T("風險階段", "Risk stage")}</div>
<div class="sv">{esc(pb.get("emoji", ""))} {T(str(pb.get("name", "—")))}</div><div class="muted">{T("風險分", "Score")} {pb.get("points", "—")}</div>{warn}</div></div>
<div class="gauge"><div class="track">{segs}<b style="left:{min(st.score, 100):.1f}%"></b></div></div>
{chart}<p class="note">{note}</p></section>'''


def sec_radar(eng) -> str:
    st = eng.stress
    if not st or not st.blocks:
        return ""
    nb = len(st.blocks)
    note = T(f"{nb} 個風險區塊的壓力分數（0–100）；越往外越緊張，粗線圈為 50。",
             f"Stress score of {nb} risk blocks (0–100); further out = tighter, bold ring = 50.")
    return card("風險雷達", "Risk radar", f'<div class="rwrap">{radar("c_radar", st.blocks)}</div><p class="note">{note}</p>', "span3")


def _drift_pill(h: Dict) -> str:
    d = h.get("drift") or {}
    if d.get("status") not in ("drift", "watch"):
        return ""
    zh, en = ("⚠️ 近期失準，參考性降低", "⚠️ drifting lately") if d["status"] == "drift" else ("🟡 近期準度下滑", "🟡 weaker lately")
    return f' <span class="pill warn" title="{esc(d.get("why") or "")}">{T(zh, en)}</span>'


def sec_model_health(eng) -> str:
    """模型健康度 — each model's recent record against its own long-run record (model_health.py)."""
    mh = getattr(eng, "model_health", None) or {}
    if not mh.get("models"):
        return ""
    lab = {"ok": ("✅ 正常", "✅ OK"), "watch": ("🟡 留意", "🟡 Watch"), "drift": ("⚠️ 近期失準", "⚠️ Drifting"),
           "insufficient": ("⏳ 樣本不足", "⏳ Too few cases")}
    rows = "".join(f'<tr><td>{T(m["zh"], m["en"])}</td><td class="mh-{esc(m["status"])}"><b>{T(*lab.get(m["status"], (m["status"], m["status"])))}</b></td>'
                   f'<td class="small">{esc(m.get("why") or "—")}</td></tr>' for m in mh["models"])
    note = T("每個模型拿「最近」的表現和它自己「長期」的表現比較：崩跌模型看近 3 年的 AUC 與 Brier 技能，警報看近 90 天命中率，"
             "財報跳空看實際跳空是選擇權預估的幾倍。近期失準的模型不會被關掉，但它的數字旁會標註「參考性降低」。"
             "「樣本不足」＝事件太少無法判斷，不代表正常。",
             "Each model's recent record vs its own long-run record. A drifting model stays on, but its numbers are flagged. "
             "'Too few cases' means it cannot be judged yet — not that it is fine.")
    return card("模型健康度：近期是否失準", "Model health: drifting lately?",
                f'<table class="mh"><thead><tr><th>{T("模型", "Model")}</th><th>{T("狀態", "Status")}</th><th>{T("依據", "Evidence")}</th></tr></thead>'
                f'<tbody>{rows}</tbody></table><p class="note">{note}</p>', "wide")


def sec_odds(eng) -> str:
    o = eng.odds or {}
    if not o.get("horizons"):
        return ""
    hs = o["horizons"]
    mx = max([h.get("adjusted") or 0 for h in hs] + [h.get("base_rate") or 0 for h in hs] + [10])
    rows = []
    for h in hs:
        adj, base, lift = h.get("adjusted"), h.get("base_rate"), h.get("lift_adj")
        lc = "dn" if (lift or 1) > 1.15 else ("up" if (lift or 1) < 0.85 else "")
        d, dd = h["days"], h["drawdown_pct"]
        lbl = T(f"{d} 日內跌 ≥ {dd:.0f}%", f"Fall ≥{dd:.0f}% within {d}d")
        rows.append(f'<div class="odd"><div class="ol">{lbl}</div>'
                    f'<div class="ob"><div class="obar" style="width:{(adj or 0) / mx * 100:.1f}%"></div><i class="obase" style="left:{(base or 0) / mx * 100:.1f}%"></i></div>'
                    f'<div class="ov"><b>{num(adj, 1)}%</b> <span class="muted">{T("基準", "base")} {num(base, 1)}%</span> <span class="{lc}">{num(lift, 2)}×</span>'
                    + _drift_pill(h)
                    + (f' <span class="muted small">{T("（舊分區間法", "(old bucket method")} {num(h.get("bucket_adjusted"), 1)}%）</span>' if h.get("method") == "logit" else "")
                    + '</div></div>')
    mom = o.get("momentum") or {}
    bucket, since, state = o.get("bucket"), o.get("sample_start"), mom.get("state") or "—"
    logit = any(h.get("method") == "logit" for h in hs)
    legend = (f'<div class="legend"><span><i class="lk bar"></i>{T("目前機率", "Current odds")}</span>'
              f'<span><i class="lk tick"></i>{T("歷史平常基準", "Historical base rate")}</span></div>')
    aucs = "／".join(num(h.get("model_auc_oos"), 2) for h in hs if h.get("model_auc_oos") is not None)
    bk_auc = "／".join(num(w.get("auc_oos"), 2) for w in ((getattr(eng, "shock", None) or {}).get("quality") or {}).get("walk_forward", [])
                      if w.get("auc_oos") is not None) or "—"
    note = (T(f"機率來自邏輯迴歸：用壓力指數預測之後是否大跌，逐年只用當時已有的資料估計，再依樣本外結果校準（樣本自 {since}）。"
              f"逐年樣本外 AUC {aucs}（0.5＝隨機）。原本的「分區間頻率」法樣本外 AUC {bk_auc}，僅列作參考。倍數 > 1 代表比平常危險；這是統計估計，不是預測。",
              f"Logistic model on the stress index, walk-forward fitted and calibrated (OOS AUC {aucs}). The old bucket frequency is shown for reference. Not a forecast.")
            if logit else
            T(f"SSI 落在「{bucket}」區間時標普 500 之後大跌的歷史頻率（樣本自 {since}），升溫狀態：{state}。倍數 > 1 代表比平常危險；這是歷史頻率，不是預測。",
              f"Historical frequency of S&P 500 drawdowns when SSI sat in the {bucket} zone (since {since}). Not a forecast."))
    # 12-22: one sentence on top, so the bars are read as "against usual" at a glance
    lf = [(h.get("lift_adj"), h) for h in hs if h.get("lift_adj") is not None and h.get("adjusted") is not None]
    lead = ""
    if lf:
        hi_n, lo_n = sum(x > 1.15 for x, _h in lf), sum(x < 0.85 for x, _h in lf)
        top = max(lf, key=lambda t: t[0])[1]
        tz, te = f'{top["days"]} 日內跌 {top["drawdown_pct"]:.0f}% 以上', f'≥{top["drawdown_pct"]:.0f}% within {top["days"]}d'
        if hi_n == len(lf):
            lz, le = f'{len(lf)} 種跌幅的機率都比平常高，{tz}高得最多（{num(top["lift_adj"], 2)} 倍）。', f'All {len(lf)} odds are above usual; {te} the most ({num(top["lift_adj"], 2)}×).'
        elif lo_n == len(lf):
            lz, le = f'{len(lf)} 種跌幅的機率都比平常低。', f'All {len(lf)} odds are below usual.'
        elif hi_n:
            lz, le = f'{len(lf)} 種跌幅裡有 {hi_n} 種的機率明顯比平常高，{tz}是平常的 {num(top["lift_adj"], 2)} 倍。', f'{hi_n} of {len(lf)} odds are clearly above usual.'
        else:
            lz, le = '大跌機率和平常差不多。', 'Crash odds are close to usual.'
        lead = f'<p class="small"><b>{T(lz, le)}</b></p>'
    return card("崩跌機率", "Crash odds", lead + legend + "".join(rows) + f'<p class="note">{note}</p>', "span3")


def sec_trends(eng) -> str:
    cells = []
    for i, (t, zh, dg) in enumerate(TRENDS):
        s = eng.market.series(t)
        if s.empty:
            continue
        q = eng.market.q(t)
        chg = q.get("chg_pct") if q else None
        r1 = ret_since(s, 365)
        cells.append(f'<div class="trend"><div class="th"><b>{T(zh, ASSET_EN.get(t, t))}</b>'
                     f'<span class="muted">{T("今日", "1D")} <span class="{cls(chg)}">{num(chg, 2, sign=True, pct=True)}</span> · '
                     f'{T("一年", "1Y")} <span class="{cls(r1)}">{num(r1, 1, sign=True, pct=True)}</span></span></div>'
                     f'{line_chart(f"c_t{i}", s.tail(260), ASSET_EN.get(t, t), dg)}</div>')
    return card("一年走勢", "One-year trends", f'<div class="g2">{"".join(cells)}</div>', "wide") if cells else ""


def sec_shock(eng) -> str:
    sk = eng.shock or {}
    if not sk.get("radar"):
        return ""
    paths = ""
    for p in sk.get("paths", [])[:4]:
        stt = str(p.get("state"))
        c = "#d03b3b" if ("警戒" in stt or "點火" in stt) else ("#fab219" if ("留意" in stt or "升溫" in stt) else "#6b7280")
        paths += (f'<div class="path"><div class="ph"><b>{T(p["name"])}</b><span class="pill"><i class="sw" style="background:{c}"></i>{T(stt)} · {p["ignition"]:.0f}</span></div>'
                  f'<div class="meter"><i style="width:{min(p["ignition"], 100):.0f}%;background:{c}"></i></div>'
                  f'<p class="muted small">{esc(p.get("story", ""))}</p></div>')
    rows = "".join(
        f'<tr><td>{T(r["block"], BLOCK_EN.get(r["block"]))}</td><td class="r">{r["level"]:.0f}</td>'
        f'<td><div class="meter"><i style="width:{min(r["level"], 100):.0f}%;background:{LEVEL_COLORS[level_idx(r["level"])]}"></i></div></td>'
        f'<td class="r {cls(-(r["chg20"] or 0))}">{num(r["chg20"], 1, sign=True)}</td><td>{T(str(r["state"]))}</td>'
        f'<td class="r muted">{num(r.get("auc"), 2)}</td></tr>' for r in sk["radar"])
    dv = sk.get("divergence") or {}
    dvh = ""
    if dv.get("available"):
        flag = f' <span class="pill"><i class="sw" style="background:#d03b3b"></i>{T("背離警示", "Divergence")}</span>' if dv.get("flag") else ""
        dvh = (f'<p>{T("股債背離：信用／利率／流動性／新興壓力", "Divergence: credit / rates / liquidity / EM stress")} <b>{dv["credit"]:.0f}</b> '
               f'vs {T("股市隱含恐慌", "equity-implied fear")} <b>{dv["equity"]:.0f}</b>（{dv["gap"]:+.0f}）{flag}</p>')
        hs = dv.get("hist") or {}
        pw, base = hs.get("prob_when_flagged"), hs.get("base_rate")
        if pw is not None and base:
            weak = pw < 1.2 * base
            bt = (f"回測：背離時 63 個交易日內跌 ≥10% 的機率 {pw:.1f}%，平常 {base:.1f}%"
                  + ("——歷史上預警力很弱，只當參考（詳見「美債」頁的「信用與利率」）。" if weak else "。"))
            dvh += f'<p class="note">{T(bt, bt)}</p>'
    body = (f'<div class="g2"><div>{paths}</div><div class="scroll"><table><thead><tr><th>{T("區塊", "Block")}</th>'
            f'<th class="r">{T("水準", "Level")}</th><th></th><th class="r">{T("20日", "20D")}</th><th>{T("狀態", "State")}</th>'
            f'<th class="r">AUC</th></tr></thead><tbody>{rows}</tbody></table></div></div>{dvh}')
    return card("衝擊雷達：下一次衝擊可能從哪裡點火", "Shock radar: where the next shock may ignite", body, "wide")


def sec_playbook_breaks(eng) -> str:
    pb = eng.playbook or {}
    why = "".join(f'<li><span class="pts">{("+%s" % w[0]) if isinstance(w, (list, tuple)) and w[0] else "0"}</span> '
                  f'{esc(str(w[1] if isinstance(w, (list, tuple)) else w))}</li>' for w in pb.get("why", []))
    br = eng.breaks or {}
    items = []
    if br.get("available"):
        m = br["metrics"]
        sb = m.get("stock_bond_corr")
        if sb:
            win = sb["window"]
            items.append(f'{T(f"股債 {win} 日相關", f"Stock-bond {win}d corr")} <b>{sb["value"]:+.2f}</b> '
                         f'<span class="muted">（{T("歷史", "pct")} {sb["pctile"]:.0f}%）</span>')
        if m.get("double_kill_20d"):
            items.append(f'{T("近 20 日股債雙殺日", "Stock & bond down days (20d)")} <b>{m["double_kill_20d"]["value"]}</b>')
        if m.get("haven_fail"):
            items.append(f'{T("股跌時長債與黃金同跌比例", "Haven failure rate on down days")} <b>{m["haven_fail"]["value"]:.0f}%</b>')
        for fl in br.get("flags", []):
            items.append(f'<span class="warn">⚠ {esc(fl.get("title") or str(fl.get("detail", "")).split("：")[0])}</span>')
    empty = '<li class="muted">—</li>'
    lis = "".join(f"<li>{i}</li>" for i in items) or empty
    body = (f'<p class="stagebig">{esc(pb.get("emoji", ""))} <b>{T(str(pb.get("name", "—")))}</b> · {T("風險分", "Score")} {pb.get("points", "—")}</p>'
            f'<ul class="why">{why or empty}</ul>'
            f'<h3>{T("避險有效性", "Do hedges still work?")}</h3><ul>{lis}</ul>')
    return card("風險劇本", "Risk playbook", body, "span4", sub=T("規則式計分，每一分都可追溯", "Rule-based score; every point is traceable"))


def sec_markets(eng) -> str:
    names = SETTINGS.names()
    tabs, panels = [], []
    from datetime import timedelta
    from wsb.data.econcal import us_today
    cut = (us_today() - timedelta(days=4)).isoformat()

    def old(r):                                    # a ticker that failed for days keeps its last price — say so
        a = str(r.get("asof") or "")[:10]
        return f' <span class="small dn" title="{T("資料日期", "data date")}">⚠{esc(a[5:])}</span>' if a and a < cut else ""
    def hc(v, full, dg):                           # 12-22: a return cell tinted by its size (full = the move that gets the deepest tint)
        if v is None:
            return '<td class="r muted">—</td>'
        k = max(-1.0, min(1.0, float(v) / full))
        return (f'<td class="r vz-h {"v-up" if k > 0 else "v-dn" if k < 0 else ""}" style="--h:{abs(k) * 0.5 + (0.06 if k else 0):.2f}">'
                f'{num(v, dg, sign=True, pct=True)}</td>')
    breadth = []
    for i, g in enumerate(SETTINGS.universe.keys()):
        rows = eng.market.returns_table(SETTINGS.group(g))
        if not rows:
            continue
        d1s = [r["d1"] for r in rows if r.get("d1") is not None]
        if d1s:
            up_, dn_ = sum(1 for v in d1s if v > 0), sum(1 for v in d1s if v < 0)
            best, worst = max(rows, key=lambda r: r.get("d1") if r.get("d1") is not None else -9e9), min(rows, key=lambda r: r.get("d1") if r.get("d1") is not None else 9e9)
            gz, ge = GROUP_EN.get(g, (g, g))
            nm = lambda r: names.get(r["ticker"], r["ticker"])  # noqa: E731
            breadth.append((T(gz, ge), VZ.seg([(dn_ / len(d1s), "dn", "下跌", f"▼ {dn_}"), ((len(d1s) - up_ - dn_) / len(d1s), "mid", "持平", ""),
                                                (up_ / len(d1s), "up", "上漲", f"▲ {up_}")],
                                               f"{gz}：上漲 {up_} 檔、下跌 {dn_} 檔，最強 {nm(best)} {best['d1']:+.2f}%，最弱 {nm(worst)} {worst['d1']:+.2f}%")))
        body = "".join(
            f'<tr><td>{T(names.get(r["ticker"], r["ticker"]), ASSET_EN.get(r["ticker"], r["ticker"]))}<span class="tk">{esc(r["ticker"])}</span></td>'
            f'<td class="r">{num(r["price"], 2)}{old(r)}</td>{hc(r["d1"], 3.0, 2)}{hc(r.get("w1"), 6.0, 1)}{hc(r.get("m1"), 12.0, 1)}{hc(r.get("ytd"), 30.0, 1)}'
            + (f'<td class="r"><div class="pos" title="{num(r.get("pct_52w"), 0)}%"><i style="left:{min(max(r["pct_52w"], 0), 100):.0f}%"></i></div></td></tr>'
               if r.get("pct_52w") is not None else '<td class="r muted">—</td></tr>')
            for r in rows)
        zh, en = GROUP_EN.get(g, (g, g))
        tabs.append(f'<button class="tab{" on" if not tabs else ""}" data-t="g{i}" data-en="{esc(en)}" type="button">{esc(zh)}</button>')
        panels.append(f'<div class="panel{" on" if not panels else ""}" id="g{i}"><div class="scroll"><table class="vz-heat"><thead><tr><th>{T("標的", "Asset")}</th>'
                      f'<th class="r">{T("價格", "Price")}</th><th class="r">{T("今日", "1D")}</th><th class="r">{T("1週", "1W")}</th>'
                      f'<th class="r">{T("1月", "1M")}</th><th class="r">{T("年初至今", "YTD")}</th><th class="r">{T("52週區間位置", "52W range")}</th>'
                      f'</tr></thead><tbody>{body}</tbody></table></div></div>')
    note = T("Yahoo Finance 報價，可能延遲約 15 分鐘；最右欄是現價在一年高低區間的位置；⚠日期＝這檔已超過 4 天沒抓到新資料，顯示的是那天的價格。",
             "Yahoo Finance quotes, may be ~15 min delayed; the last column shows where price sits in its 52-week range; ⚠date = no fresh data for over 4 days.")
    top = ""
    if breadth:
        top = (f'<p class="small"><b>{T("今天各類資產漲跌家數", "Today: how many rose and fell in each group")}</b></p>'
               + VZ.legend([("dn", "box", "▼ 下跌"), ("mid", "box", "持平"), ("up", "box", "▲ 上漲")]) + VZ.rows(breadth, "v-nar v-2c")
               + f'<p class="small muted">{T("下面表格的顏色越深，漲跌幅越大。", "In the table below, a deeper tint is a bigger move.")}</p>')
    return card("全球跨資產行情", "Global cross-asset board", f'{top}<div class="tabs">{"".join(tabs)}</div>{"".join(panels)}<p class="note">{note}</p>', "span8")


def sec_macro(eng) -> str:
    rg = eng.regime or {}
    rows = ""
    ext = []                                 # 12-22 chart: (name, sid, 3-year percentile, 1-month direction)
    pc = lambda v: (f'<div class="vz-pc">{VZ.pos(v)}<span>{num(v, 0)}</span></div>' if v is not None else num(v, 0))  # noqa: E731
    for sid, name in SETTINGS.get("fred_series", {}).items():
        x = eng.fred.latest(sid)
        if x and str(x.get("date") or "9999") < (pd.Timestamp.today() - pd.Timedelta(days=400)).strftime("%Y-%m-%d"):
            continue                         # discontinued series kept only to extend history (e.g. IOER before IORB)
        if x and FR.restricted(sid):         # licensed index (ICE BofA / Moody's): no raw values on the public page
            rows += (f'<tr><td>{T(name, sid)} <span class="muted small">{T("（版權資料，只列方向與百分位）", "(licensed: direction & percentile only)")}</span></td>'
                     f'<td class="r muted">—</td><td class="r">{FR.direction(x.get("chg_1m"))}</td>'
                     f'<td class="r muted">{pc(x.get("pctile_3y"))}</td><td class="r muted small">{esc(str(x.get("date") or "—"))}</td></tr>')
            ext.append((name, sid, x.get("pctile_3y"), x.get("chg_1m")))
        elif x:
            dg = 0 if abs(x["value"]) >= 1000 else 3
            rows += (f'<tr><td>{T(name, sid)}</td><td class="r">{num(x["value"], dg)}</td><td class="r {cls(x.get("chg_1m"))}">{num(x.get("chg_1m"), dg, sign=True)}</td>'
                     f'<td class="r muted">{pc(x.get("pctile_3y"))}</td><td class="r muted small">{esc(str(x.get("date") or "—"))}</td></tr>')
            ext.append((name, sid, x.get("pctile_3y"), x.get("chg_1m")))
    reg = ""
    if rg:
        reg = (f'<div class="kv"><div><span class="muted">{T("總經象限", "Macro quadrant")}</span><b>{esc(str(rg.get("quadrant", "—")))}</b></div>'
               f'<div><span class="muted">{T("風險偏好", "Risk appetite")}</span><b>{esc(str(rg.get("risk_mode", "—")))}</b></div>'
               f'<div><span class="muted">{T("淨流動性 13 週", "Net liquidity 13w")}</span><b class="{cls(rg.get("net_liquidity_chg_13w_bn"))}">{num(rg.get("net_liquidity_chg_13w_bn"), 0, sign=True)} bn</b></div></div>')
    if not rows and not reg:
        return ""
    tbl = (f'<div class="scroll"><table><thead><tr><th>{T("指標", "Series")}</th><th class="r">{T("最新", "Last")}</th><th class="r">{T("1月", "1M")}</th>'
           f'<th class="r">{T("3年百分位", "3Y pct")}</th><th class="r">{T("資料日", "As of")}</th></tr></thead><tbody>{rows}</tbody></table></div>') if rows else ""
    # 12-22 (SK: 改成圖表、少一點文字): what sits at the edge of its own 3-year range comes first; the whole table is in the fold
    have = [e for e in ext if e[2] is not None]
    chart = ""
    if have and tbl:
        hi = sorted([e for e in have if e[2] >= 90], key=lambda e: -e[2])
        lo = sorted([e for e in have if e[2] <= 10], key=lambda e: e[2])
        arrow = lambda c: "" if not c else (" ▲" if c > 0 else " ▼")  # noqa: E731

        def bars(es):
            return VZ.hbars([{"label": T(n_, sid_), "v": float(p_), "kind": "ac", "text": f"{p_:.0f}{arrow(c_)}",
                              "tip": f"{n_}|近 3 年第 {p_:.0f} 百分位" + ("" if not c_ else "|一個月來" + ("上升" if c_ > 0 else "下降"))} for n_, sid_, p_, c_ in es[:6]],
                            mx=100.0, cls_="v-nar")
        chart = (f'<p class="small"><b>{T(f"{len(have)} 項指標裡，{len(hi)} 項在自己近 3 年最高的一成，{len(lo)} 項在最低的一成。", f"{len(hi)} of {len(have)} series sit in the top tenth of their own 3-year range, {len(lo)} in the bottom tenth.")}</b></p>'
                 + (f'<p class="small muted">{T("接近 3 年高點（條越長越高；▲▼＝一個月來的方向）", "Near 3-year highs")}</p>' + bars(hi) if hi else "")
                 + (f'<p class="small muted">{T("接近 3 年低點", "Near 3-year lows")}</p>' + bars(lo) if lo else ""))
        more = len(hi[6:]) + len(lo[6:])
        tbl = VZ.fold(f"看全部 {len(ext)} 項的數字" + (f"（另有 {more} 項也在高低點，列在表裡）" if more else ""), tbl)
    return card("總經與流動性", "Macro & liquidity", reg + chart + tbl, "span4")


SENTIMENT = [("cnn_fng", "CNN 恐懼與貪婪", "CNN Fear & Greed", "{:.0f}", "cnn_fng_label"),
             ("crypto_fng", "加密恐懼與貪婪", "Crypto Fear & Greed", "{:.0f}", "crypto_fng_label"),
             ("total_mcap_usd", "加密總市值", "Crypto market cap", "money", None),
             ("btc_dominance", "比特幣市占", "BTC dominance", "{:.1f}%", None),
             ("BTC_funding_ann_pct", "BTC 永續資金費率（年化）", "BTC perp funding (ann.)", "{:+.1f}%", None),
             ("stablecoin_chg_30d_pct", "穩定幣供給 30 日變化", "Stablecoin supply 30d", "{:+.2f}%", None)]


def _money(v) -> str:
    a = abs(v)
    return f"${v / 1e12:.2f}T" if a >= 1e12 else f"${v / 1e9:.0f}B" if a >= 1e9 else f"${v / 1e6:.0f}M"


def sec_positioning(eng) -> str:
    cd = eng.crypto.data or {}
    cells = []
    for key, zh, en, fmt, lab in SENTIMENT:
        v = cd.get(key)
        if not isinstance(v, (int, float)) or v != v:
            continue
        txt = _money(v) if fmt == "money" else fmt.format(v)
        extra = f' <span class="muted small">{esc(str(cd.get(lab)))}</span>' if lab and cd.get(lab) else ""
        cells.append(f'<div><span class="muted">{T(zh, en)}</span><b>{esc(txt)}</b>{extra}</div>')
    if not cells:
        return ""
    return card("市場情緒", "Sentiment", f'<div class="kv">{"".join(cells)}</div>', "wide")   # 11-29: span4 sat alone between wide cards


def sec_gamma(eng) -> str:
    op = eng.options.spx or {}
    if not op:
        return card("Gamma 雷達（SPX 選擇權）", "Gamma radar (SPX options)", f'<p class="muted">{T("CBOE 資料暫時取不到", "CBOE data unavailable")}</p>', "wide")
    gex, flip, spot = op.get("gex_usd_bn_per_1pct"), op.get("zero_gamma"), op.get("spot")
    regime = (T("正 Gamma：造市商傾向「逢高賣、逢低買」，波動被壓抑", "Positive gamma: dealers sell rallies / buy dips — volatility dampened")
              if (gex or 0) > 0 else T("負 Gamma：造市商傾向「追漲殺跌」，波動容易被放大", "Negative gamma: dealers chase moves — volatility amplified"))
    kv = (f'<div class="kv"><div><span class="muted">GEX（十億美元／每 1%）</span><b class="{cls(gex)}">{num(gex, 2, sign=True)}</b></div>'
          f'<div><span class="muted">{T("零 Gamma 翻轉點", "Zero-gamma flip")}</span><b>{num(flip, 0)}</b> <span class="small {cls(op.get("spot_vs_flip_pct"))}">{num(op.get("spot_vs_flip_pct"), 1, sign=True, pct=True)}</span></div>'
          f'<div><span class="muted">SPX</span><b>{num(spot, 0)}</b></div>'
          f'<div><span class="muted">{T("Call 牆（壓力）", "Call wall")}</span><b>{num(op.get("call_wall"), 0)}</b></div>'
          f'<div><span class="muted">{T("Put 牆（支撐）", "Put wall")}</span><b>{num(op.get("put_wall"), 0)}</b></div>'
          f'<div><span class="muted">P/C（OI／量）</span><b>{num(op.get("put_call_oi"), 2)} / {num(op.get("put_call_volume"), 2)}</b></div></div>'
          f'<p><b>{regime}</b></p>')
    # profile: GEX if SPX moved to x
    prof = op.get("profile") or []
    chart1 = ""
    if len(prof) > 10:
        ps = pd.Series([y for _, y in prof], index=pd.Index([x for x, _ in prof]))
        chart1 = gex_profile_svg("c_gexp", ps, spot, flip)
    bars = strike_bars_svg("c_gexs", op.get("by_strike") or [], spot, op.get("call_wall"), op.get("put_wall"))
    note = T("資料：CBOE 延遲報價（約 15 分鐘），60 天內到期合約；慣例假設造市商持有客戶賣掉的 Call、買入的 Put（業界常用但不一定準確）。"
             "零 Gamma 翻轉點以下，市場對壞消息的反應通常更劇烈。" + (" 更新 " + str(op.get("asof")) if op.get("asof") else ""),
             "CBOE delayed quotes (~15 min), expiries within 60 days; assumes dealers are long calls / short puts (a common convention, not certain). "
             "Below the zero-gamma flip, markets tend to react more violently.")
    body = (kv + f'<div class="g2"><div><h3>{T("如果 SPX 移動到這個價位，造市商 Gamma 會是多少", "Dealer gamma if SPX moved to this level")}</h3>{chart1}</div>'
            f'<div><h3>{T("各履約價的造市商淨 Gamma（現價 ±8%）", "Net dealer gamma by strike (±8%)")}</h3>{bars}</div></div><p class="note">{note}</p>')
    return card("Gamma 雷達（SPX 選擇權）", "Gamma radar (SPX options)", body, "wide")


def gex_profile_svg(cid, ps, spot, flip, w=560, h=220) -> str:
    pl, pr, pt, pb = 52, 16, 12, 26
    W, H = w - pl - pr, h - pt - pb
    xs, ys = list(ps.index.astype(float)), list(ps.values.astype(float))
    x0, x1 = min(xs), max(xs)
    lo, hi = min(min(ys), 0), max(max(ys), 0)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    X = lambda v: pl + (v - x0) / (x1 - x0) * W           # noqa: E731
    Y = lambda v: pt + (1 - (v - lo) / (hi - lo)) * H      # noqa: E731
    pts = " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in zip(xs, ys))
    parts = [f'<line x1="{pl}" x2="{pl + W}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" class="zero"/>']
    for t in nice_ticks(lo, hi, 4):
        if lo <= t <= hi:
            parts.append(f'<text x="{pl - 6}" y="{Y(t) + 4:.1f}" class="axis" text-anchor="end">{tick_label(t)}</text>')
    for v, lab, c in ((spot, "SPX", "var(--tx)"), (flip, "Flip", "var(--warn)")):
        if v and x0 <= v <= x1:
            parts.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{pt}" y2="{pt + H}" style="stroke:{c};stroke-dasharray:0" class="mk"/>'
                         f'<text x="{X(v) + 4:.1f}" y="{pt + 11}" class="spanlbl">{lab} {v:,.0f}</text>')
    parts.append(f'<polyline points="{pts}" class="gln"/>')
    for t in (x0, (x0 + x1) / 2, x1):
        parts.append(f'<text x="{X(t):.1f}" y="{h - 6}" class="axis" text-anchor="middle">{t:,.0f}</text>')
    _CHARTS[cid] = {"label": "GEX", "d": [f"SPX {a:,.0f}" for a in xs], "v": [round(b, 3) for b in ys],
                    "x": [round(X(a), 1) for a in xs], "y": [round(Y(b), 1) for b in ys], "dg": 2}
    parts.append(f'<g class="hover" visibility="hidden"><line class="xh" y1="{pt}" y2="{pt + H}"/><circle r="4" class="dot"/></g>'
                 f'<rect class="hit" x="{pl}" y="{pt}" width="{W}" height="{H}" fill="transparent"/>')
    return f'<svg id="{cid}" class="chart lc" viewBox="0 0 {w} {h}" role="img" aria-label="GEX profile">{"".join(parts)}</svg>'


def strike_bars_svg(cid, rows, spot, cw, pw, w=560, h=220) -> str:
    if not rows:
        return '<p class="muted">—</p>'
    pl, pr, pt, pb = 52, 10, 12, 26
    W, H = w - pl - pr, h - pt - pb
    vals = [v for _, v in rows]
    m = max(abs(min(vals)), abs(max(vals))) or 1
    Y = lambda v: pt + (1 - (v + m) / (2 * m)) * H         # noqa: E731
    bw = max(1.5, W / len(rows) - 1)
    parts = [f'<line x1="{pl}" x2="{pl + W}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" class="zero"/>',
             f'<text x="{pl - 6}" y="{Y(m) + 8:.1f}" class="axis" text-anchor="end">{tick_label(m)}</text>',
             f'<text x="{pl - 6}" y="{Y(-m):.1f}" class="axis" text-anchor="end">{tick_label(-m)}</text>']
    for i, (k, v) in enumerate(rows):
        x = pl + i * W / len(rows)
        y0, y1 = sorted((Y(0), Y(v)))
        col = "var(--ac)" if v >= 0 else "var(--dn)"
        parts.append(f'<rect x="{x:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(y1 - y0, 0.5):.1f}" fill="{col}" rx="1"/>'
                     f'<rect x="{x:.1f}" y="{pt}" width="{max(bw, 4):.1f}" height="{H}" fill="transparent" class="thit" '
                     f'data-tip="{v:+.2f} bn|{k:,.0f}"/>')
    for k, lab in ((spot, "SPX"), (cw, "Call"), (pw, "Put")):
        if k and rows[0][0] <= k <= rows[-1][0]:
            i = min(range(len(rows)), key=lambda j: abs(rows[j][0] - k))
            x = pl + (i + 0.5) * W / len(rows)
            parts.append(f'<text x="{x:.1f}" y="{h - 6}" class="axis" text-anchor="middle">{lab} {k:,.0f}</text>')
    return f'<svg id="{cid}" class="chart" viewBox="0 0 {w} {h}" role="img" aria-label="gamma by strike">{"".join(parts)}</svg>'


DP_EN = {"偏買（場外放空比例高）": "Buy-side pressure (high off-exchange short share)",
         "偏賣（場外放空比例低）": "Sell-side pressure (low off-exchange short share)", "中性": "Neutral"}


def sec_darkpool(eng) -> str:
    dp = (getattr(eng, "darkpool", None) and eng.darkpool.result) or {}
    if not dp.get("available"):
        return card("暗池指數（場外放空量）", "Dark-pool index (off-exchange short volume)",
                    f'<p class="muted">{T("FINRA 資料暫時取不到或累積天數不足", "FINRA data unavailable or not enough history yet")}</p>', "wide")
    etf = dp.get("etf") or {}
    n_dp = len((SETTINGS.get("darkpool", {}) or {}).get("index_symbols") or [])
    kv = (f'<div class="kv"><div><span class="muted">{T(f"暗池指數（{n_dp} 檔大型股）", f"Dark-pool index ({n_dp} large caps)")}</span><b>{dp["dpi"]:.1f}%</b></div>'
          f'<div><span class="muted">{T("5 日平均", "5-day avg")}</span><b>{dp["dpi_5d"]:.1f}%</b></div>'
          f'<div><span class="muted">{T("5 日平均的歷史百分位", "5d avg percentile")}（{dp["n_days"]} {T("天", "d")}）</span><b>{num(dp.get("pctile"), 0)}</b></div>'
          + "".join(f'<div><span class="muted">{esc(e)}</span><b>{num(v, 1)}%</b></div>' for e, v in etf.items() if v is not None)
          + f'</div><p><b>{T(str(dp.get("state") or "累積天數不足，暫不判斷"), DP_EN.get(dp.get("state"), "Not enough history yet"))}</b></p>')
    hist = dp.get("history")
    chart = line_chart("c_dpi", hist, "DPI %", 1, w=1100, h=210) if hist is not None and len(hist) >= 10 else ""
    note = T(f"資料：FINRA 每日 Reg SHO 場外成交（含暗池、券商內部撮合）的放空量比例，T+1 公布，資料日 {dp['asof']}。"
             "做法類似 SqueezeMetrics 的 DIX：買家在場外成交時，造市商通常以放空方式供貨，所以「放空比例偏高」反而代表買盤偏強、偏低代表賣壓。"
             "這是代理指標，不是真正的暗池委託單；歷史只涵蓋本站已累積的天數，會逐日變長。",
             f"Source: FINRA daily Reg SHO off-exchange short volume (T+1), as of {dp['asof']}. Same idea as SqueezeMetrics' DIX: a HIGH short "
             "share off-exchange usually reflects dealers filling buyers. A proxy, not actual dark-pool orders; history grows daily.")
    return card("暗池指數（場外放空量）", "Dark-pool index (off-exchange short volume)", kv + chart + f'<p class="note">{note}</p>', "wide")


def sec_taiwan_trends(eng) -> str:
    cells = []
    for i, (t, zh, dg) in enumerate((("^TWII", "台股加權", 0), ("2330.TW", "台積電", 0), ("TWD=X", "美元/台幣", 3), ("EWT", "台灣 ETF（美股盤）", 2))):
        s = eng.market.series(t)
        if s.empty:
            continue
        q = eng.market.q(t)
        chg = q.get("chg_pct") if q else None
        cells.append(f'<div class="trend"><div class="th"><b>{T(zh, ASSET_EN.get(t, t))}</b><span class="muted">{T("今日", "1D")} '
                     f'<span class="{cls(chg)}">{num(chg, 2, sign=True, pct=True)}</span></span></div>{line_chart(f"c_tw{i}", s.tail(260), ASSET_EN.get(t, t), dg)}</div>')
    return card("台股走勢", "Taiwan trends", f'<div class="g2">{"".join(cells)}</div>', "wide") if cells else ""


def sec_taiwan(eng) -> str:
    tw = eng.taiwan
    if not (tw.flows or tw.futures):
        return ""
    fu = tw.futures or {}
    mg = tw.margin or {}
    fl = tw.flows or []
    _iso = lambda x: f"{x[:4]}-{x[4:6]}-{x[6:]}" if len(x) == 8 and x.isdigit() else x.replace("/", "-")   # noqa: E731  TAIFEX sends 20261106
    _d = lambda x: f" · {T('資料日', 'as of')} {esc(_iso(str(x)))}" if x else ""   # noqa: E731  a holiday shows the last session, so say which

    # KPI 1: Foreign Futures Net OI
    oi = fu.get("oi_foreign")
    oi_box = ""
    if oi is not None:
        oi_chg = fu.get("oi_foreign_chg")
        chg_txt = f" (日變化 {oi_chg:+,.0f})" if oi_chg is not None else ""
        # 11-29 backlog: the light was typed contract counts (4 萬／2 萬／1 萬口); now the position against its own history
        # since 2018 (wsb/data/tw_futures percentile bands, the same ones the 外資台指期 card and 總覽 line use)
        try:                                                   # the shown number itself against the daily history
            from wsb.data import tw_futures as TFU
            hist = {k: float(v) for k, v in (TFU.load().get("net") or {}).items() if k < _iso(str(fu.get("inst_date") or "9999"))}
        except Exception:  # noqa: BLE001
            hist = {}
        if len(hist) >= 250:
            p_ = sum(1 for v in hist.values() if v < oi) / len(hist) * 100
            band = next(z for lo, hi, z in TFU.BANDS if lo <= p_ < hi)
            emo = "🔴" if p_ < 5 else "🟡" if p_ < 20 else "🟢"
            since = min(hist)[:4]
            try:                                               # 11-30: the 投信 long that offsets most of it, same day only
                from tools import site_tw_chips as STC
                off = STC.offset_short(STC._d().get("inst") or {}, oi, fu.get("inst_date"))
            except Exception:  # noqa: BLE001
                off = ""
            badge = T(f'{emo} {band}（{since} 年以來第 {p_:.0f} 百分位）{esc(off)}', f'{emo} {p_:.0f}th pctile since {since}')
            cls_oi = "dn" if p_ < 5 else "warn" if p_ < 20 else "up" if p_ >= 80 else ""
        else:
            badge = T("⚪ 歷史資料不足，不亮燈", "⚪ No history, no light")
            cls_oi = ""
        oi_box = (f'<div><span>{T("外資台指期未平倉", "Foreign Net Futures OI")}</span>'
                  f'<b class="{cls_oi}">{oi:+,.0f} 口</b>'
                  f'<span class="muted small">{badge}{chg_txt}{_d(fu.get("inst_date"))}</span></div>')

    # KPI 2: Margin Balance & Washout Temp
    mg_box = ""
    if mg and mg.get("bal_bn") is not None:
        bal = mg["bal_bn"]
        c1 = mg.get("chg_pct")
        c1_str = f"{c1:+.2f}%" if c1 is not None else "—"
        # 11-30 backlog: the typed −2% / +1.5% lines are gone; the day's change is ranked against every earlier day since 2018
        # (wsb/data/tw_mg_daily, TWSE MI_MARGN one day at a time; the 1 % / 5 % tails are this site's own lines).
        try:
            from wsb.data import tw_mg_daily as TMD
            mb = TMD.badge(c1, str(mg.get("date") or "9999"))
        except Exception:  # noqa: BLE001
            mb = None
        if c1 is None:                                      # no day change: say so, never a green light on missing data
            m_badge = T("⚪ 日變化資料缺", "⚪ Daily change missing")
            cls_m = ""
        elif mb:
            m_badge = T(f'{mb["emo"]} {mb["zh"]}', f'{mb["emo"]} {mb["p"]:.0f}th pctile since {mb["since"]}')
            cls_m = mb["cls"]
        else:
            m_badge = T("⚪ 歷史資料不足，不亮燈", "⚪ No history, no light")
            cls_m = ""
        mg_box = (f'<div><span>{T("散戶融資餘額與清洗計", "Margin Balance & Liquidation")}</span>'
                  f'<b class="{cls_m}">{bal:,.0f} 億 ({c1_str})</b>'
                  f'<span class="muted small">{m_badge}{_d(mg.get("date"))}</span></div>')

    # KPI 3: Options Put/Call Ratio
    pcr_box = ""
    pcr_list = fu.get("pcr") or []
    if pcr_list and pcr_list[0].get("oi") is not None:
        pcr_val = pcr_list[0]["oi"]
        # 11-30 backlog: the light was typed (80／100／120%); now the ratio against its own daily history since 2018
        # (wsb/data/tw_pcr, TAIFEX pcRatio; the cloud reads the PC relay seed).  No bull/bear verdict: Taiwan puts are often
        # hedges or premium selling, so the badge only says where the ratio sits.
        try:
            from wsb.data import tw_pcr as TPC
            pp = TPC.pctile(pcr_val, _iso(str(pcr_list[0].get("date") or "9999")))
        except Exception:  # noqa: BLE001
            pp = None
        if pp:
            lo, hi = pp["p"] < 10, pp["p"] >= 90
            p_badge = T(("🟡 賣權相對少（歷史最低 10%）" if lo else "🟡 賣權相對多（歷史最高 10%）" if hi else "🟢 常態範圍")
                        + f'（{pp["since"]} 年以來第 {pp["p"]:.0f} 百分位，中位數 {pp["med"]:.0f}%）',
                        f'{pp["p"]:.0f}th pctile since {pp["since"]}')
            cls_p = "warn" if lo or hi else ""
            try:                                               # which side moved it (put vs call open interest, ~1 month)
                dv = TPC.driver(_iso(str(pcr_list[0].get("date") or "")))
            except Exception:  # noqa: BLE001
                dv = None
            if dv and (lo or hi):
                p_badge += T(f'；和 {dv["from"][5:]} 比，買權未平倉 {dv["dc"]:+.0f}%（{dv["c1"] / 1e4:.1f} 萬口）、賣權 {dv["dp"]:+.0f}%（{dv["p1"] / 1e4:.1f} 萬口）'
                             '，未平倉是買方和賣方合計，看得出哪一邊變多，看不出是誰在押哪個方向', "")
        else:
            p_badge = T("⚪ 歷史資料不足，不亮燈", "⚪ No history, no light")
            cls_p = ""
        pcr_box = (f'<div><span>{T("選擇權 Put/Call 未平倉比", "Options Put/Call OI Ratio")}</span>'
                   f'<b class="{cls_p}">{pcr_val:.1f}%</b>'
                   f'<span class="muted small">{p_badge}{_d(pcr_list[0].get("date"))}</span></div>')

    # KPI 4: Foreign Cash Buying
    fl_box = ""
    if fl:
        f0 = fl[0]
        fg = f0.get("foreign")
        tot_5d = sum(x.get("foreign", 0) for x in fl)
        fd = f0.get("date") or "—"
        cls_fg = "up" if (fg or 0) > 0 else "dn"
        fl_box = (f'<div><span>{T("外資現貨單日買賣超", "Foreign Cash Net Buying")}</span>'
                  f'<b class="{cls_fg}">{fg:+,.1f} 億</b>'
                  f'<span class="muted small">{T(f"近 {len(fl)} 日合計 {tot_5d:+.1f} 億（至 {fd}）", f"{len(fl)}D sum: {tot_5d:+.1f}B (to {fd})")}</span></div>')

    kvs = f'<div class="kv">{oi_box}{mg_box}{pcr_box}{fl_box}</div>' if (oi_box or mg_box) else ''
    lis = "".join(f"<li>{esc(x)}</li>" for x in tw.summary_lines())
    return card("台股籌碼風向計與斷頭警戒", "Taiwan sentiment & liquidation radar",
                f'{kvs}<ul class="lines">{lis}</ul>', "span8",
                sub=T("證交所／期交所官方資料與警戒儀表板", "TWSE / TAIFEX official data & sentiment gauges"))


def sec_calendar(eng) -> str:
    ev = eng.calendar.upcoming(14)
    if not ev:
        return ""
    lis = "".join(f'<li><span class="dt">{esc(e["date"][5:])}</span>{esc(e["event"])}</li>' for e in ev[:18])
    gap = f'<p class="small muted">有 {len(eng.calendar.failed)} 個來源這次沒抓到，清單可能不完整。</p>' if getattr(eng.calendar, "failed", None) else ""
    return card("未來 14 天事件", "Next 14 days", f'<ul class="cal">{lis}</ul>{gap}', "span4")


def sec_news(eng) -> str:
    items = eng.news.top(16)
    if not items:
        return ""
    tz = ZoneInfo(SETTINGS.get("timezone", "Asia/Taipei"))
    rows = ""
    for n in items:
        link = esc(n.link) if str(n.link).startswith(("http://", "https://")) else "#"
        t = datetime.fromtimestamp(n.ts, tz).strftime("%m/%d %H:%M") if n.ts else ""
        rows += (f'<li><span class="sc">{n.score}</span><div><a href="{link}" target="_blank" rel="noopener noreferrer">{esc(n.title)}</a>'
                 f'<div class="muted small">{esc(n.source)} · {t}</div></div></li>')
    return card("風險新聞", "Risk news", f'<ul class="news">{rows}</ul>', "span8",
                sub=T("依關鍵字風險分數排序", "Ranked by keyword risk score"))


# ----------------------------------------------------------------- 42 indicators / crises / valuation
def fmt_raw(x) -> str:
    if x is None or x != x:
        return "—"
    a = abs(x)
    if a >= 1000:
        return f"{x:,.0f}"
    if a >= 1:
        return f"{x:,.2f}"
    return f"{x:.4f}"


def sec_indicators(eng) -> str:
    st = eng.stress
    if not st or not st.components:
        return ""
    order = sorted(st.blocks, key=lambda b: -(st.blocks.get(b) or 0))
    by: Dict[str, list] = {}
    for c in st.components:
        by.setdefault(c.block, []).append(c)
    cells = []
    for b in order + [k for k in by if k not in order]:
        comps = sorted(by.get(b, []), key=lambda c: -(c.score if c.score is not None else -1))
        if not comps:
            continue
        rows = ""
        for c in comps:
            zh, en = COMP_LABELS.get(c.id, (c.id, c.id))
            if c.score is None:
                stt = str(c.status).split(":")[0]
                rows += (f'<tr class="off"><td>{T(zh, en)}</td><td class="r muted">—</td><td class="r muted">—</td>'
                         f'<td colspan="2" class="muted small">{T("未納入：" + stt, "excluded: " + stt)}</td></tr>')
                continue
            col = LEVEL_COLORS[level_idx(c.score)]
            lic = FR.restricted_component(CFG_BY_ID.get(c.id) or {})          # licensed ICE / Moody's: score, not the raw spread
            rows += (f'<tr><td>{T(zh, en)}</td><td class="r">{"<span class=muted title=版權資料>—</span>" if lic else fmt_raw(c.raw)}</td><td class="r {cls(c.z)}">{num(c.z, 1, sign=True)}</td>'
                     f'<td class="r"><b>{c.score:.0f}</b></td><td><div class="meter"><i style="width:{min(c.score, 100):.0f}%;background:{col}"></i></div></td></tr>')
        bs = st.blocks.get(b)
        head = f'{T(b, BLOCK_EN.get(b))} <span class="muted">{"—" if bs is None else f"{bs:.0f}"}</span>'
        cells.append(f'<div class="blk"><h3>{head}</h3><div class="scroll"><table><thead><tr><th>{T("指標", "Indicator")}</th><th class="r">{T("數值", "Raw")}</th>'
                     f'<th class="r">z</th><th class="r">{T("分數", "Score")}</th><th></th></tr></thead><tbody>{rows}</tbody></table></div></div>')
    live = sum(1 for c in st.components if c.score is not None)
    note = T(f"共 {len(st.components)} 項指標，本次納入 {live} 項。z ＝ 與自身近 3 年常態相比偏離幾個標準差（已依「越高越危險」的方向調整），分數 0–100、50 為常態；"
             f"「未納入」代表資料缺或過期，不會被當成 50 分。",
             f"{len(st.components)} indicators, {live} live. z = standard deviations from the indicator's own 3-year norm (signed so higher = riskier); "
             f"score 0–100 with 50 = normal. Excluded inputs are never treated as 50.")
    from tools import viz as VZ
    scored = [(b_, st.blocks.get(b_)) for b_ in order if st.blocks.get(b_) is not None]
    over = ""
    if len(scored) >= 2:
        over = (f'<h4>{T("哪一類壓力最高（每一類的分數，50 是平常）", "Which block is under the most stress (50 = normal)")}</h4>'
                + VZ.hbars([{"label": T(b_, BLOCK_EN.get(b_)), "v": v, "base": 50, "kind": "dn" if v >= 70 else "warn" if v >= 60 else "ac",
                             "text": f"{v:.0f} 分", "tip": f"{b_}|{v:.0f} 分（50 是平常，越高壓力越大）"} for b_, v in scored], mx=100, cls_="v-nar")
                + VZ.legend([("ac", "box", "60 分以下"), ("warn", "box", "60 到 70 分"), ("dn", "box", "70 分以上"), ("mid", "tick", "50 分＝平常")]))
    return card("壓力指數的全部指標", "Every indicator behind the SSI", over + f'<div class="g2">{"".join(cells)}</div><p class="note">{note}</p>', "wide")


CRISIS_ASSETS = [("^GSPC", "標普", "S&P", "pct"), ("^TNX", "美債10年", "US 10Y", "bp"), ("DX-Y.NYB", "美元", "USD", "pct"),
                 ("GC=F", "黃金", "Gold", "pct"), ("^HSI", "恆生", "Hang Seng", "pct"), ("^N225", "日經", "Nikkei", "pct"),
                 ("^KS11", "韓國", "KOSPI", "pct"), ("^TWII", "台股", "TAIEX", "pct")]


def _window_move(s, a, b, kind):
    s = s.dropna()
    if s.empty:
        return None
    a, b = pd.Timestamp(a), pd.Timestamp(b)
    s0, s1 = s[s.index <= a], s[s.index <= b]
    if not len(s0) or not len(s1) or (a - s0.index[-1]).days > 7:
        return None
    v0, v1 = float(s0.iloc[-1]), float(s1.iloc[-1])
    return (v1 - v0) * 100 if kind == "bp" else ((v1 / v0 - 1) * 100 if v0 else None)


def _mv_cell(v, kind):
    if v is None:
        return '<td class="r muted">—</td>'
    txt = f"{v:+.0f}bp" if kind == "bp" else f"{v:+.1f}%"
    return f'<td class="r {cls(v)}">{txt}</td>'


def sec_crisis(eng) -> str:
    st = eng.stress
    scen = list(SETTINGS.get("stress_scenarios", []))
    try:                                   # plus every ≥15% drawdown found in the S&P 500 itself, so new crises appear without edits
        from wsb.analytics import crisis_track as CT
        ct = getattr(eng, "_crisis_track", None) or CT.build(eng)
        eng._crisis_track = ct
        for r in ct.get("rows") or []:
            a, b = r["peak"], r["trough"]
            if not any(str(s["start"]) <= b and a <= str(s["end"]) for s in scen):
                scen.append({"name": f"{r['name']}（自動偵測：標普 {r['dd']:.0f}%" + ("，進行中" if r.get("ongoing") else "") + "）", "start": a, "end": b})
    except Exception:  # noqa: BLE001
        log.exception("auto crisis episodes failed")
    scen = sorted(scen, key=lambda x: str(x["start"]))
    if not scen:
        return ""
    ssi = st.history.dropna() if st else pd.Series(dtype=float)
    bh = st.block_history if st is not None else pd.DataFrame()
    marks = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮"
    rows, spans = [], []
    for k, sc in enumerate(scen):
        a, b = sc["start"], sc["end"]
        mk = marks[k] if k < len(marks) else str(k + 1)
        cells = "".join(_mv_cell(_window_move(eng.market.series(t), a, b, kind), kind) for t, _, _, kind in CRISIS_ASSETS)
        win = ssi[(ssi.index >= pd.Timestamp(a)) & (ssi.index <= pd.Timestamp(b))]
        if len(win):
            pk = win.idxmax()
            before = ssi[ssi.index <= pd.Timestamp(a)]
            pre = f"{before.iloc[-21]:.0f}" if len(before) > 21 else "—"
            tops = bh.loc[:pk].iloc[-1].dropna().sort_values(ascending=False).head(3) if len(bh) else pd.Series(dtype=float)
            topb = "、".join(f"{x}" for x in tops.index)
            ssi_cells = f'<td class="r">{pre}</td><td class="r"><b>{win.max():.0f}</b></td><td class="small">{esc(topb)}</td>'
            spans.append((a, b, mk))
        else:
            ssi_cells = f'<td class="r muted" colspan="3">{T("壓力指數尚未涵蓋（資料不足）", "SSI not available for this period")}</td>'
        rows.append(f'<tr><td class="nw">{mk} {esc(sc["name"])}</td><td class="small muted nw">{esc(a)} → {esc(b)}</td>{cells}{ssi_cells}</tr>')
    # today: last 20 trading days, for scale
    today_cells = ""
    for t, _, _, kind in CRISIS_ASSETS:
        s = eng.market.series(t).dropna()
        v = None
        if len(s) > 21:
            v = (float(s.iloc[-1]) - float(s.iloc[-21])) * 100 if kind == "bp" else (float(s.iloc[-1]) / float(s.iloc[-21]) - 1) * 100
        today_cells += _mv_cell(v, kind)
    if st:
        tops = sorted(st.blocks.items(), key=lambda kv: -kv[1])[:3]
        today_cells += (f'<td class="r">{ssi.iloc[-21]:.0f}</td>' if len(ssi) > 21 else '<td class="r">—</td>') + \
            f'<td class="r"><b>{st.score:.0f}</b></td><td class="small">{esc("、".join(k for k, _ in tops))}</td>'
    rows.append(f'<tr class="today"><td class="nw"><b>{T("今天（近 20 日）", "Today (last 20d)")}</b></td><td></td>{today_cells}</tr>')
    head = "".join(f'<th class="r">{T(zh, en)}</th>' for _, zh, en, _ in CRISIS_ASSETS)
    table = (f'<div class="scroll"><table class="crisis"><thead><tr><th>{T("危機", "Crisis")}</th><th>{T("期間", "Window")}</th>{head}'
             f'<th class="r">{T("事前 SSI", "SSI before")}</th><th class="r">{T("期間最高 SSI", "Peak SSI")}</th><th>{T("當時最緊張區塊", "Hottest blocks")}</th>'
             f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')
    chart = ""
    if len(ssi) > 50:
        wk = ssi.resample("W-FRI").last().dropna()
        lv = SETTINGS.get("stress_levels", [])
        bands, prev = [], 0.0
        for i, l in enumerate(lv):
            bands.append((prev, min(l["max"], 100), LEVEL_COLORS[min(i, 4)]))
            prev = min(l["max"], 100)
        chart = line_chart("c_ssi_all", wk, "SSI", 1, w=1100, h=230, bands=bands, fixed=(0, 100), spans=spans)
    # every ≥10% S&P drawdown the SSI covers: did it warn before the peak?
    ql = ((eng.shock or {}).get("quality") or {})
    eps = ql.get("episodes") or []
    ep_rows = "".join(
        f'<tr><td class="nw">{esc(e["peak"])} → {esc(e["trough"])}</td><td class="r dn">{e["depth_pct"]:.1f}%</td>'
        f'<td class="r">{e["ssi_at_peak"]:.0f}</td><td class="r">{num(e.get("ssi_max_pre"), 0)}</td>'
        f'<td class="nw">{esc(e["first_warn"] or "—")}</td>'
        f'<td class="r">{"—" if e.get("lead_days") is None else (str(e["lead_days"]) + T(" 天", " d"))}</td>'
        f'<td>{T("✓ 高點前已預警", "✓ before the peak") if e.get("warned_before_peak") else (T("期間才預警", "during the fall") if e.get("first_warn") else T("✗ 未預警", "✗ missed"))}</td></tr>'
        for e in eps)
    es = ql.get("episode_summary") or {}
    ep = ""
    if ep_rows:
        summ = T(f"共 {es.get('n', len(eps))} 次，高點前已預警 {es.get('warned_before_peak', 0)} 次"
                 + (f"，領先中位數 {es['median_lead_days']:.0f} 個交易日" if es.get("median_lead_days") is not None else ""),
                 f"{es.get('n', len(eps))} episodes, warned before the peak {es.get('warned_before_peak', 0)} times")
        ep = (f'<h3>{T("壓力指數有沒有提前預警？（標普每次回檔 ≥10%）", "Did the SSI warn ahead of each ≥10% S&P drawdown?")}</h3><p class="small">{summ}</p>'
              f'<div class="scroll"><table><thead><tr><th>{T("高點 → 低點", "Peak → trough")}</th><th class="r">{T("跌幅", "Fall")}</th>'
              f'<th class="r">{T("高點時 SSI", "SSI at peak")}</th><th class="r">{T("高點前最高 SSI", "Max SSI before")}</th><th>{T("首次警示", "First warning")}</th>'
              f'<th class="r">{T("領先", "Lead")}</th><th>{T("結果", "Result")}</th></tr></thead><tbody>{ep_rows}</tbody></table></div>')
    note = T("各資產欄位是危機期間的漲跌（美債 10 年為殖利率變化，bp）；「—」代表當時還沒有該資料。壓力指數需要足夠多的指標才計算，"
             f"大約自 {_ssi_start(eng)} 年起才有數值，更早的危機只能看資產表現。今天那一列是近 20 個交易日，方便和歷次危機比較強度。",
             "Asset columns show the move during each crisis (US 10Y = yield change in bp); '—' = no data then. The SSI needs enough inputs "
             "and starts around 2003, so 1997/2000 show asset moves only. The 'today' row is the last 20 trading days for scale.")
    return card("歷史危機對照：金融海嘯、亞洲金融風暴與歷次崩盤", "Past crises: GFC, Asian crisis and other crashes",
                chart + table + f'<p class="note">{note}</p>' + ep, "wide")


VAL_COLORS = {"極端": "#d03b3b", "偏熱": "#ec835a", "正常": "#6b7280", "偏冷": "#3987e5", "資料缺": "#6b7280",
              "恐慌": "#d03b3b", "緊張": "#ec835a", "自滿": "#fab219", "極度自滿": "#fab219"}
VAL_EN = {"極端": "Extreme", "偏熱": "Hot", "正常": "Normal", "偏冷": "Cool", "資料缺": "n/a",
          "恐慌": "Panic", "緊張": "Stressed", "自滿": "Complacent", "極度自滿": "Very complacent"}


def sec_valuation(eng) -> str:
    val = getattr(eng, "valuation", None) or {}
    if not val.get("available"):
        return ""
    cols = []
    for g in val["groups"]:
        if not g["items"]:
            continue
        rows = ""
        for i in g["items"]:
            v = "—" if i["value"] is None else (f'{i["value"]:.2f}{i["unit"]}' if i["unit"] != "%" or abs(i["value"]) < 1000 else f'{i["value"]:,.0f}%')
            p = i["pctile"]
            mark = f'<i style="left:{p:.0f}%"></i>' if p is not None else ""
            c = VAL_COLORS.get(i["grade"], "#6b7280")
            extra = ""
            if i.get("estimate") is not None:
                extra = T(f"（{i['quarter'][:7]} 季資料 {i['reported']:.2f}，依標普漲跌推估至今）",
                          f"(Q data {i['quarter'][:7]}: {i['reported']:.2f}, rolled forward with the S&P)")
            elif i.get("asof"):
                extra = f'<span class="muted">（{esc(i["asof"])}）</span>'
            rows += (f'<div class="vrow"><div class="vh"><b>{T(i["label"], i["label_en"])}</b>'
                     f'<span class="pill"><i class="sw" style="background:{c}"></i>{T(i["grade"], VAL_EN.get(i["grade"]))}</span></div>'
                     f'<div class="vv"><span class="vnum">{v}</span><span class="small muted">{T("歷史百分位", "Hist. pct")} '
                     f'{"—" if p is None else f"{p:.0f}"}（{T("自", "since")} {esc(str(i["hist_start"]))}）</span></div>'
                     f'<div class="pct">{mark}</div><p class="small muted">{esc(i["what"])} {extra}</p></div>')
        cols.append(f'<div><h3>{T(g["title"], g["title_en"])}</h3>{rows}</div>')
    note = T("這些是「慢變數」：告訴你市場貴不貴、底層信用是否在惡化，但無法告訴你何時反轉——2000 年與 2021 年的估值高點都撐了很久。"
             "百分位是和各指標自己的歷史相比；季資料約晚 10 週公布。",
             "Slow variables: they say how stretched things are and whether credit is deteriorating, not when it turns. "
             "Percentiles are versus each series' own history; quarterly data lag about 10 weeks.")
    return card("估值與泡沫觀察", "Valuation & bubble watch", f'<div class="g3">{"".join(cols)}</div><p class="note">{note}</p>', "wide",
                sub=T("巴菲特指標、信用週期與投機熱度", "Buffett indicator, credit cycle and speculation"))



def _ssi_start(eng) -> str:
    try:
        return str(eng.stress.history.dropna().index[0].year)
    except Exception:  # noqa: BLE001
        return "—"


def sec_quality(eng) -> str:
    from wsb.health import HEALTH
    sk = eng.shock or {}
    ql = sk.get("quality") or {}
    rows = ""
    for w in ql.get("walk_forward", []):
        if w.get("n_test"):
            d, dd = w["days"], w["drawdown_pct"]
            lg = next((hz.get("base_model") for hz in (eng.lab or {}).get("horizons", []) if int(hz.get("days", 0)) == int(d) and hz.get("base_model")), None)
            from wsb.analytics.shock import _verdict
            rows += (f'<tr><td>{T(f"{d} 日跌 ≥ {dd:.0f}%", f"{d}d fall ≥{dd:.0f}%")}</td>'
                     f'<td class="r">{num(lg.get("auc_oos") if lg else None, 2)}</td><td>{esc(_verdict(lg.get("auc_oos")) if lg and lg.get("auc_oos") is not None else "—")}</td>'
                     f'<td class="r muted">{num(w.get("auc_oos"), 2)}</td><td class="muted">{esc(str(w.get("verdict")))}</td></tr>')
    lines = []
    for hz in (eng.lab or {}).get("horizons", []):
        if not hz.get("baseline"):
            continue
        e = hz.get("ensemble")
        if e and e.get("accepted"):
            lines.append(f'{hz["days"]}d：{esc(", ".join(hz["adopted"]))}（AUC {e["auc"]:.2f}）')
        else:
            lines.append(f'{hz["days"]}d：{T("沒有候選指標通過檢驗，沿用原模型", "no candidate passed; baseline kept")}（AUC {hz["baseline"]["auc"]:.2f}）')
    ok = sum(1 for s in HEALTH.sources.values() if s.state == "ok")
    bad = [s.name for s in HEALTH.sources.values() if s.state != "ok"]
    badh = f'<span class="muted">（{T("異常", "issues")}：{esc(", ".join(bad[:6]))}）</span>' if bad else ""
    lis = "".join(f"<li>{x}</li>" for x in lines)
    note = T("AUC 0.5 ＝ 隨機、1.0 ＝ 完美；≥0.65 有鑑別力、0.55–0.65 偏弱、0.45–0.55 接近隨機、<0.45 反向（比隨機差）。請把本站當風險溫度計，而不是預測器。",
             "AUC 0.5 = random, 1.0 = perfect; ≥0.65 useful, 0.55–0.65 weak, <0.55 near random. Treat this as a risk thermometer, not a forecaster.")
    body = (f'<div class="scroll"><table><thead><tr><th>{T("情境", "Horizon")}</th><th class="r">{T("現用模型 AUC", "Model AUC")}</th>'
            f'<th>{T("鑑別力", "Verdict")}</th><th class="r">{T("舊分區間法", "Old bucket")}</th><th>{T("鑑別力", "Verdict")}</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div><ul class="lines">{lis}</ul>'
            f'<p>{T("資料源", "Data sources")} <b>{ok}/{len(HEALTH.sources)}</b> {T("正常", "OK")}{badh}</p><p class="note">{note}</p>')
    return card("模型可信度與資料健康", "Model credibility & data health", body, "wide")


def sec_ai(text: str, engine_name: str, written: Optional[float] = None) -> str:
    if not text:
        return ""
    w = datetime.fromtimestamp(written, ZoneInfo("Asia/Taipei")).strftime("%m-%d %H:%M") if written else None
    when_zh = f"🕒 最後更新 {w} 台北・" if w else ""                  # the commentary is rewritten at most every ~55 min, so it can be older than the page
    when_en = f"Last written {w} Taipei · " if w else ""
    sub = T(f"{when_zh}由 {engine_name} 依本頁公開數據自動撰寫；只描述市場、不構成投資建議，可能有誤（僅中文）",
            f"{when_en}Auto-written by {engine_name} from this page's public data; market description only, not advice (Chinese only)")
    from tools.sitekit import guard_safe              # AI wording must never trip the deploy's holdings guard
    return card("AI 市場評論", "AI market commentary", f'<div class="ai">{md_to_html(guard_safe(text))}</div>', "wide", sub=sub)


# ----------------------------------------------------------------- AI: public market commentary (no position advice)
PUBLIC_SYSTEM = """你是華爾街跨資產策略分析師，正在為一個「公開」的市場情報網頁撰寫評論，讀者是不特定的一般大眾。
【鐵律】
1. 只能使用 DATA PACK 中的數字；沒有的寫「資料缺」，絕不編造。每個結論附上支撐數據。
2. 這是市場描述，不是投資建議：不得提出任何買進、賣出、加碼、減碼、停損、避險比例、目標 β、部位調整幅度等操作建議，也不得針對個股給出價位或操作；不得假設讀者持有任何部位。
3. 可以描述市場正在發生什麼、哪些風險訊號在升溫、歷史上類似情況如何（只能引用 DATA PACK 的歷史統計，不得憑記憶寫歷史數字）、接下來值得觀察的數據與事件。
4. 機率要誠實；引用崩跌機率時說明那是歷史頻率、不是預測。
5. 一律使用台灣繁體中文與台灣用語，語氣冷靜精準；金融術語可保留英文。
6. 個股評分、大師 13F 持倉、內部人申報只能當作「市場正在發生什麼」來描述（哪些族群強、誰上季新建倉或出清），不得暗示讀者跟進或據此操作。
7. 引用百分位或變化時，照抄 DATA PACK 寫的期間（「3年百分位 98」不可寫成「歷史百分位 98」）。
8. 門檻、價位只能用 DATA PACK 裡已有的數字；程式會刪掉找不到資料來源的數字。"""

PUBLIC_BRIEF = """根據 DATA PACK 撰寫今日的公開市場評論（Markdown，總長 ≤ 1800 字），結構如下：

**一句話結論**（今天市場最重要的一件事＋整體風險溫度）

**風險儀表**（SSI 與最主要的 3 個推升因子，附數據；崩跌機率相對基準的意義）

**跨資產掃描**（只挑有訊號的市場：美股與類股輪動、美債曲線與標售、信用、匯率、商品、加密、亞洲與台股）

**背離與暗流**（最多 3 點：哪裡的數據跟主流敘事不一致）

**情境推演（未來 1–4 週）**（基準／偏空／偏多三種情境，各附觸發條件；只描述市場可能走向，不給操作建議）

**本週觀察清單**（接下來要盯的數據、事件與關鍵水準）"""

ADVICE_RX = re.compile(r"(減碼|加碼|停損|停利|買進|賣出|建議(?:買|賣|持有|布局|配置)|避險.{0,8}\d+\s*[%％]|曝險.{0,8}\d+\s*[%％]"
                       r"|目標\s*[βB]|部位.{0,6}(?:調整|降低|提高))")


def scrub_advice(text: str) -> str:
    """Belt and braces: drop any line that still reads like position advice."""
    return "\n".join(ln for ln in (text or "").splitlines() if not ADVICE_RX.search(ln)).strip()


def md_to_html(text: str) -> str:
    """Tiny, safe markdown subset (headers, bold, bullets, paragraphs)."""
    out, in_ul = [], False
    for raw in (text or "").splitlines():
        line = esc(raw.rstrip())
        line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
        m = re.match(r"^\s*[-*•]\s+(.*)$", line)
        if m:
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{m.group(1)}</li>")
            continue
        if in_ul:
            out.append("</ul>")
            in_ul = False
        h = re.match(r"^#{1,4}\s*(.*)$", line)
        if h:
            out.append(f"<h4>{h.group(1)}</h4>")
        elif re.match(r"^<b>[^<]{1,40}</b>\s*[:：]?$", line.strip()):
            out.append(f"<h4>{line.strip()}</h4>")
        elif line.strip():
            out.append(f"<p>{line}</p>")
    if in_ul:
        out.append("</ul>")
    return "\n".join(out)


# ----------------------------------------------------------------- page
CSS = """
:root{color-scheme:dark;--page:#0a0b0d;--card:#141518;--card2:#1c1d21;--bd:rgba(255,255,255,.08);--tx:#f2f2f0;--tx2:#c3c2b7;--mu:#8f8d86;
--grid:#2c2c2a;--axis:#4a4945;--up:#2fbf71;--dn:#e5484d;--ac:#3987e5;--wash:rgba(57,135,229,.13);--warn:#fab219}
:root[data-theme="light"]{color-scheme:light;--page:#f4f4f1;--card:#fcfcfb;--card2:#f1f0ec;--bd:rgba(11,11,11,.10);--tx:#0b0b0b;--tx2:#52514e;--mu:#6f6d67;
--grid:#e1e0d9;--axis:#c3c2b7;--up:#127a3e;--dn:#c9302c;--ac:#2a78d6;--wash:rgba(42,120,214,.10);--warn:#9a6200}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--page);color:var(--tx);font:14px/1.55 system-ui,-apple-system,"Segoe UI","Noto Sans TC","Microsoft JhengHei",sans-serif}
.top{position:sticky;top:0;z-index:5;background:var(--page);border-bottom:1px solid var(--bd)}
.bar{max-width:1320px;margin:0 auto;padding:10px 16px;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.brand{font-weight:800;letter-spacing:.08em;font-size:13px}.brand small{display:block;font-weight:500;letter-spacing:0;color:var(--mu);font-size:12px}
.live{display:inline-flex;align-items:center;gap:6px;color:var(--mu);font-size:12px;margin-left:auto}.live i{width:8px;height:8px;border-radius:50%;background:var(--up)}
.tbtns{display:flex;align-items:center;gap:6px;flex-wrap:wrap;justify-content:flex-end}
.fsg{display:inline-flex}.fsg .fsb{min-width:30px;padding:5px 7px;font-weight:700}.fsg .fsb:first-child{border-radius:8px 0 0 8px}.fsg .fsb:last-child{border-radius:0 8px 8px 0;border-left:0}
.fsb:disabled{opacity:.4;cursor:default}
.tmore{display:none}a.deckbtn{text-decoration:none;color:inherit;display:inline-block;font-weight:700}
@media(max-width:620px){.bar{padding:6px 12px;gap:4px 8px;flex-wrap:wrap}.brand{font-size:12px;letter-spacing:.04em}.brand small{display:none}.live{order:3;flex:1 1 100%;margin:0;font-size:11.5px}
.tbtns{flex:1;gap:4px}.tbtns .btn{padding:4px 7px;min-width:32px}.omni-btn,#reloadBtn{font-size:0!important;padding-inline:8px!important}.omni-btn::before{content:"🔍";font-size:13px}#reloadBtn::before{content:"↻";font-size:14px}
.tbtns .install,#kwBtn,#dietBtn,#langBtn,#themeBtn,.fsg{display:none}.top.more .tbtns .install.show,.top.more #kwBtn,.top.more #dietBtn,.top.more #langBtn,.top.more #themeBtn{display:inline-block}.top.more .fsg{display:inline-flex}.tmore{display:inline-block}
.top{transition:transform .2s ease}.top.hid{transform:translateY(-100%)}}
@media(min-width:901px){.bar{flex-wrap:nowrap}.live{flex:1 1 auto;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;justify-content:flex-end}}
.btn{background:var(--card);border:1px solid var(--bd);color:var(--tx);border-radius:8px;padding:5px 10px;font:inherit;font-size:12px;cursor:pointer;min-width:40px}
.wrap{max-width:1320px;margin:0 auto;padding:12px 16px 40px}
.strip{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(148px,1fr);gap:8px;overflow-x:auto;padding-bottom:4px;scrollbar-width:thin}
.tile{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:9px 11px;position:relative;min-height:86px}
.tl{color:var(--mu);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:flex;justify-content:space-between;gap:6px}.tv{font-size:18px;font-weight:700;margin-top:2px}.tc{font-size:12px;font-variant-numeric:tabular-nums}
.spark{display:block;width:120px;max-width:100%;height:28px;margin-top:4px}.tile .spark{position:absolute;right:8px;bottom:8px;width:80px;height:24px;margin:0}.spark polyline{fill:none;stroke:var(--mu);stroke-width:1.5}.spark circle{fill:var(--ac)}
.grid12{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));grid-auto-flow:row dense;gap:12px;margin-top:12px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:16px;grid-column:span 4;min-width:0}
.card.ssi{grid-column:span 6}.card.span3{grid-column:span 3}.card.span4{grid-column:span 4}.card.span8{grid-column:span 8}.card.wide{grid-column:span 12}
h2{margin:0 0 8px;font-size:12.5px;font-weight:700;letter-spacing:.06em;color:var(--tx2)}h3{font-size:13px;color:var(--tx2);margin:14px 0 6px}h4{margin:12px 0 4px;font-size:14px}
.sub{color:var(--mu);font-size:12px;margin:-4px 0 10px}.muted{color:var(--mu)}.small{font-size:12px}.note{color:var(--mu);font-size:12px;margin:10px 0 0}
.hero{display:flex;gap:18px;align-items:center;flex-wrap:wrap}.big{font-size:64px;font-weight:800;line-height:1;border-left:6px solid var(--lv);padding-left:12px}
.lvl{font-size:20px;font-weight:700;display:flex;align-items:center;gap:6px}.sw{display:inline-block;width:10px;height:10px;border-radius:3px;flex:none}
.blk{font-size:11px;font-weight:400;color:var(--tx2);border:1px solid var(--bd);border-radius:6px;padding:0 5px;margin-left:6px;vertical-align:middle;white-space:nowrap}
.chips{display:flex;gap:6px;margin-top:6px;flex-wrap:wrap}.chip{background:var(--card2);border:1px solid var(--bd);border-radius:99px;padding:1px 9px;font-size:12px;color:var(--tx2)}
.stage{margin-left:auto;border:1px solid var(--bd);border-left:4px solid var(--sc);border-radius:10px;padding:8px 12px;background:var(--card2)}.sl{font-size:11px;color:var(--mu)}.sv{font-size:18px;font-weight:700}
.gauge{margin:14px 0 4px}.track{position:relative;display:flex;height:8px;gap:2px}.track i{display:block;border-radius:2px}.track b{position:absolute;top:-4px;width:3px;height:16px;background:var(--tx);border-radius:2px;transform:translateX(-1px)}
.chart{width:100%;height:auto;display:block;margin-top:6px;overflow:visible}.chart .grid{stroke:var(--grid);stroke-width:1}.chart .axis{fill:var(--mu);font-size:11px}
.lc .ln{fill:none;stroke:var(--ac);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}.lc .wash{fill:var(--wash)}
.dot{fill:var(--ac);stroke:var(--card);stroke-width:2}.endlbl{fill:var(--tx);font-size:12px;font-weight:600}.xh{stroke:var(--mu);stroke-width:1}
.radar .ring{fill:none;stroke:var(--grid)}.radar .ring.hi{stroke:var(--axis)}.rfill{fill:var(--wash);stroke:var(--ac);stroke-width:2;stroke-linejoin:round}
.rlbl{fill:var(--tx2);font-size:11.5px}.rhit{cursor:pointer;outline:none}.rwrap{max-width:320px;margin:0 auto}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--tx2);margin-bottom:6px}.lk{display:inline-block;vertical-align:middle;margin-right:6px}
.lk.bar{width:16px;height:8px;border-radius:0 3px 3px 0;background:var(--ac)}.lk.tick{width:2px;height:12px;background:var(--tx)}
.odd{margin:12px 0}.ol{font-size:13px;margin-bottom:4px}.ob{position:relative;height:12px;background:var(--card2);border-radius:0 4px 4px 0}
.obar{height:12px;background:var(--ac);border-radius:0 4px 4px 0}.obase{position:absolute;top:-3px;width:2px;height:18px;background:var(--tx)}.ov{font-size:13px;margin-top:3px}
.g2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}.trend .th{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;align-items:baseline}
.path{margin-bottom:12px}.ph{display:flex;justify-content:space-between;gap:8px;align-items:center}
.pill.warn{border-color:var(--warn);color:var(--warn)}.mh{width:100%;border-collapse:collapse}.mh td,.mh th{padding:6px 8px;border-bottom:1px solid var(--bd);text-align:left;vertical-align:top}.mh-drift{color:var(--dn)}.mh-watch{color:var(--warn)}.mh-ok{color:var(--up)}.mh-insufficient{color:var(--mu)}
.brief{margin:4px 0 10px;padding-left:20px;line-height:1.7}.sbd details{margin:6px 0}.sbd summary{cursor:pointer}.sbd h4{margin:10px 0 4px;font-size:14px}.co td{vertical-align:top;min-width:150px}.pill.up{border-color:var(--up);color:var(--up)}.pill.dn{border-color:var(--dn);color:var(--dn)}
.pill{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--bd);border-radius:99px;padding:1px 9px;font-size:12px;white-space:nowrap;color:var(--tx2)}
.meter{height:6px;border-radius:99px;background:var(--card2);overflow:hidden;min-width:60px;margin-top:4px}.meter i{display:block;height:100%;border-radius:99px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:6px 7px;border-bottom:1px solid var(--bd);text-align:left;vertical-align:middle}
th{color:var(--mu);font-weight:500;font-size:12px;white-space:nowrap}.r{text-align:right;font-variant-numeric:tabular-nums}.scroll{overflow-x:auto}
.up{color:var(--up)}.dn{color:var(--dn)}.tk{color:var(--mu);font-size:11px;margin-left:6px}
.pos{position:relative;height:6px;width:70px;margin-left:auto;background:var(--card2);border-radius:99px}.pos i{position:absolute;top:-3px;width:3px;height:12px;background:var(--tx2);border-radius:2px;transform:translateX(-1px)}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px}.tab{background:none;border:1px solid var(--bd);color:var(--tx2);border-radius:99px;padding:3px 11px;cursor:pointer;font:inherit;font-size:12px}
.tab.on{background:var(--ac);border-color:var(--ac);color:#fff}.panel{display:none}.panel.on{display:block}
ul{padding-left:18px;margin:6px 0}.why li,.lines li{margin:4px 0}.pts{display:inline-block;min-width:24px;color:var(--ac);font-weight:700}.warn{color:var(--warn)}
.stagebig{font-size:16px;margin:4px 0 8px}.kv{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;margin-bottom:10px}
.kv div{background:var(--card2);border:1px solid var(--bd);border-radius:8px;padding:7px 9px}.kv span{display:block;font-size:11.5px}.kv b{font-size:15px}
.cal{list-style:none;padding:0;margin:0}.cal li{padding:6px 0;border-bottom:1px solid var(--bd);display:flex;gap:10px}.dt{color:var(--ac);font-variant-numeric:tabular-nums;min-width:42px;flex:none}
.news{list-style:none;padding:0;margin:0}.news li{break-inside:avoid;display:flex;gap:10px;padding:7px 0;border-bottom:1px solid var(--bd)}
.sc{flex:none;width:26px;height:22px;text-align:center;line-height:22px;background:var(--card2);border:1px solid var(--bd);border-radius:6px;font-size:12px;color:var(--tx2)}
a{color:var(--tx);text-decoration:none}a:hover{color:var(--ac);text-decoration:underline}
.ai{columns:2;column-gap:28px}.ai p{margin:6px 0}.ai h4{break-after:avoid;color:var(--tx)}.ai ul{margin:4px 0}
details.card summary{cursor:pointer;list-style:none}details.card summary::-webkit-details-marker{display:none}
details.card summary h2{display:inline;margin:0}details.card summary h2::before{content:"▸ ";color:var(--mu)}details.card[open] summary h2::before{content:"▾ "}details.card[open] summary{margin-bottom:10px}
details.card{margin-top:12px}
.lc .span{fill:var(--warn);opacity:.13}.spanlbl{fill:var(--tx2);font-size:11px}
.pmcard{padding:10px 16px}.pm>summary{cursor:pointer;list-style:none;font-size:15px}.pm>summary::-webkit-details-marker{display:none}
.pm>summary::before{content:'▸ ';color:var(--mu)}.pm[open]>summary::before{content:'▾ '}
.pmtk{background:var(--card2);border-radius:10px;padding:8px 12px;margin:8px 0}.pmtk h4{margin:2px 0 6px;font-size:14px}.pmtk ul{margin:0;padding-left:4px;list-style:none}.pmtk li{margin:4px 0;line-height:1.55;font-size:14px}.pmtk .tk-alert{font-weight:600}
.pmp{margin-top:10px}.pmp h3{margin:6px 0;font-size:15px}.pmg{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:6px;margin:6px 0}
.pmi{display:flex;flex-direction:column;background:var(--card2);border-radius:8px;padding:6px 8px;font-size:13px}.pmi b{font-size:15px}
.pm2{display:grid;grid-template-columns:1fr 1fr;gap:12px}.pm2 h4{margin:6px 0 2px;font-size:13px}.pm2 ul{margin:0;padding-left:18px}
@media(max-width:620px){.pm2{grid-template-columns:1fr}}
.stalebar{background:var(--warn);color:#fff;font-size:13px;padding:8px 16px;text-align:center;line-height:1.5}
.live.stale i{background:var(--mu)}.live.stale{color:var(--warn)}.asof{color:var(--mu);font-size:11px;margin-left:4px}
.miss{margin-top:6px;font-size:11.5px;color:var(--warn);max-width:220px}
.blk h3{margin:6px 0 4px;color:var(--tx)}.blk table{font-size:12.5px}.blk td,.blk th{padding:4px 6px}.blk tr.off td{opacity:.7}
table.crisis td,table.crisis th{padding:6px 6px;font-size:12.5px}.scroll table.crisis{min-width:1000px}.nw{white-space:nowrap}tr.today td{background:var(--card2)}
.g3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}.vrow{padding:8px 0;border-bottom:1px solid var(--bd)}
.vh{display:flex;justify-content:space-between;gap:8px;align-items:center}.vv{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;margin:2px 0 4px}
.vnum{font-size:18px;font-weight:700}.pct{position:relative;height:6px;border-radius:99px;margin:4px 0;
background:var(--card2)}
.pct i{position:absolute;top:-4px;width:3px;height:14px;background:var(--tx);border-radius:2px;transform:translateX(-1px)}
.pnav{border-top:1px solid var(--bd)}
.pbar{max-width:1320px;margin:0 auto;padding:0 16px;display:flex;gap:4px;overflow-x:auto;scrollbar-width:none}.pbar::-webkit-scrollbar{display:none}
.ptab{white-space:nowrap;padding:10px 12px;color:var(--tx2);text-decoration:none;border-bottom:2px solid transparent;font-size:13.5px}
.ptab:hover{color:var(--tx);text-decoration:none}.ptab.on{color:var(--tx);border-bottom-color:var(--ac);font-weight:700}
.page{display:none}.page.on{display:block}
.chart .zero{stroke:var(--axis);stroke-width:1}.chart .mk{stroke-width:1}.gln{fill:none;stroke:var(--ac);stroke-width:2}.thit{cursor:crosshair}
#tip{position:fixed;z-index:9;pointer-events:none;background:var(--card2);border:1px solid var(--bd);border-radius:8px;padding:6px 9px;font-size:12px;box-shadow:0 6px 18px rgba(0,0,0,.35);display:none}
#tip b{display:block;font-size:14px;color:var(--tx)}#tip span{color:var(--mu)}
footer{color:var(--mu);font-size:12px;padding:16px 0 0;border-top:1px solid var(--bd);margin-top:16px}
@media(max-width:1100px){.card.ssi{grid-column:span 12}.card.span3{grid-column:span 6}.card.span4{grid-column:span 6}.card.span8{grid-column:span 12}}
@media(max-width:1100px){.g3{grid-template-columns:1fr 1fr}}
@media(max-width:760px){.g3{grid-template-columns:1fr}.card,.card.ssi,.card.span3,.card.span4,.card.span8{grid-column:span 12}.g2{grid-template-columns:minmax(0,1fr)}.ai{columns:1}
 .big{font-size:52px}.stage{margin-left:0}.live{margin-left:0;width:100%;order:3}}
"""

JS = r"""
(function(){
var D=JSON.parse(document.getElementById('chart-data').textContent);
var tip=document.getElementById('tip');
function show(x,y,rows){tip.textContent='';rows.forEach(function(r,i){var e=document.createElement(i?'span':'b');e.textContent=r;tip.appendChild(e);});
 tip.style.display='block';var w=tip.offsetWidth,h=tip.offsetHeight;tip.style.left=Math.max(8,Math.min(window.innerWidth-w-8,x+14))+'px';tip.style.top=Math.max(8,y-h-12)+'px';}
function hide(){tip.style.display='none';}
document.querySelectorAll('svg.lc').forEach(function(svg){var c=D[svg.id];if(!c)return;var g=svg.querySelector('.hover'),ln=g.querySelector('line'),dt=g.querySelector('circle'),hit=svg.querySelector('.hit');
 function mv(ev){var r=svg.getBoundingClientRect(),vb=svg.viewBox.baseVal,px=(ev.clientX-r.left)*vb.width/r.width,n=c.x.length,lo=0,hi=n-1;
  while(hi-lo>1){var m=(lo+hi)>>1;if(c.x[m]<px)lo=m;else hi=m;}var i=(px-c.x[lo]<c.x[hi]-px)?lo:hi;
  g.setAttribute('visibility','visible');ln.setAttribute('x1',c.x[i]);ln.setAttribute('x2',c.x[i]);dt.setAttribute('cx',c.x[i]);dt.setAttribute('cy',c.y[i]);
  show(ev.clientX,ev.clientY,[c.v[i].toLocaleString(undefined,{minimumFractionDigits:c.dg,maximumFractionDigits:c.dg}),c.label+' · '+c.d[i]]);}
 hit.addEventListener('pointermove',mv);hit.addEventListener('pointerdown',mv);hit.addEventListener('pointerleave',function(){g.setAttribute('visibility','hidden');hide();});});
document.querySelectorAll('.rhit').forEach(function(el){function sh(ev){var p=el.dataset.tip.split('|'),en=document.documentElement.lang==='en',r=el.getBoundingClientRect();
  show(ev.clientX||r.left+r.width/2,ev.clientY||r.top,[p[2]+' / 100',en?p[1]:p[0]]);}
 el.addEventListener('pointermove',sh);el.addEventListener('focus',sh);el.addEventListener('pointerleave',hide);el.addEventListener('blur',hide);});
function page(k){var ok=document.getElementById('p-'+k);if(!ok){k='overview';}
 document.querySelectorAll('.page').forEach(function(e){e.classList.toggle('on',e.id==='p-'+k);});
 document.querySelectorAll('.ptab').forEach(function(e){e.classList.toggle('on',e.dataset.p===k);});hide();
 try{document.dispatchEvent(new CustomEvent('wss:page',{detail:k}));}catch(e){}}
document.querySelectorAll('.ptab').forEach(function(a){a.addEventListener('click',function(ev){ev.preventDefault();page(a.dataset.p);
 try{history.replaceState(null,'','#'+a.dataset.p);}catch(e){location.hash=a.dataset.p;}window.scrollTo(0,0);});});
window.addEventListener('hashchange',function(){page(location.hash.slice(1));});if(location.hash)page(location.hash.slice(1));
document.querySelectorAll('.thit').forEach(function(el){function sh(ev){var p=el.dataset.tip.split('|');show(ev.clientX,ev.clientY,p);}
 el.addEventListener('pointermove',sh);el.addEventListener('pointerleave',hide);});
document.querySelectorAll('.tab[data-t]').forEach(function(b){b.addEventListener('click',function(){var box=b.closest('.tabset')||b.closest('.card')||document;
 box.querySelectorAll('.tab[data-t],.panel').forEach(function(e){e.classList.remove('on');});b.classList.add('on');document.getElementById(b.dataset.t).classList.add('on');});});
document.querySelectorAll('a.golink').forEach(function(a){a.addEventListener('click',function(ev){ev.preventDefault();page(a.dataset.p);
 try{history.replaceState(null,'','#'+a.dataset.p);}catch(e){location.hash=a.dataset.p;}window.scrollTo(0,0);});});
if('serviceWorker' in navigator&&location.protocol==='https:'){navigator.serviceWorker.register('sw.js').catch(function(){});}
// auto-update: an open page checks version.json every 5 min and reloads itself when a newer build is live;
// when the site has stopped updating it says so, and names a GitHub Actions/Pages outage when there is one
(function(){var lb=document.getElementById('liveb');if(!lb||!window.fetch)return;var B=+lb.dataset.b||0;
 try{var sy=sessionStorage.getItem('wss_sy');if(sy!==null){sessionStorage.removeItem('wss_sy');setTimeout(function(){window.scrollTo(0,+sy);},80);}}catch(e){}
 function zh(){return document.documentElement.lang!=='en';}
 function busy(){var a=document.activeElement;return !!(a&&/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)&&a.value);}
 function bar(t){var b=document.getElementById('stalebar');if(!t){if(b)b.remove();return;}
  if(!b){b=document.createElement('div');b.id='stalebar';b.className='stalebar';document.body.insertBefore(b,document.body.firstChild);}b.textContent=t;}
 function stale(){var m=Math.round((Date.now()/1000-B)/60);if(m<75){bar('');return;}
  var age=m<120?m+(zh()?' 分鐘':' min'):Math.round(m/60)+(zh()?' 小時':' h');
  fetch('https://www.githubstatus.com/api/v2/incidents/unresolved.json',{cache:'no-store',credentials:'omit'}).then(function(r){return r.json();})
   .then(function(d){var inc=(d.incidents||[]).filter(function(i){return /Actions|Pages/.test(i.name+' '+(i.components||[]).map(function(c){return c.name;}).join(' '));})[0];
    bar(inc?(zh()?'⚠️ 網站已 '+age+' 沒有更新：GitHub 服務異常（'+inc.name+'）。恢復後會自動重建，這個頁面也會自動載入新版，不用手動重新整理。'
                 :'⚠️ Not updated for '+age+': GitHub outage ('+inc.name+'). The site rebuilds itself once GitHub recovers and this page reloads on its own.')
           :(zh()?'⚠️ 網站已 '+age+' 沒有更新（GitHub 狀態正常，建置可能在排隊）。系統會自動重試，新版完成後這個頁面會自動載入。'
                 :'⚠️ Not updated for '+age+' (GitHub reports no outage; the build may be queued). It retries automatically and this page reloads when it is done.'));})
   .catch(function(){bar(zh()?'⚠️ 網站已 '+age+' 沒有更新，新版完成後這個頁面會自動載入。':'⚠️ Not updated for '+age+'; this page reloads when a new build is live.');});}
 function check(){if(document.hidden)return;
  fetch('version.json?t='+Date.now(),{cache:'no-store'}).then(function(r){if(!r.ok)throw 0;return r.json();}).then(function(v){
   if(v&&+v.b>B){if(busy())return;
    // one try per new version: if the reload still served the old page (CDN cache), don't loop — the next check retries later
    var tried=null;try{tried=sessionStorage.getItem('wss_rl');}catch(e){}if(tried===String(v.b))return;
    try{sessionStorage.setItem('wss_rl',String(v.b));sessionStorage.setItem('wss_sy',String(window.scrollY));}catch(e){}
    location.replace(location.pathname+'?v='+v.b+location.hash);return;}
   stale();}).catch(stale);}
 setInterval(check,300000);document.addEventListener('visibilitychange',function(){if(!document.hidden)check();});setTimeout(check,20000);})();
// 新聞整理: pin news about the holdings stored in THIS browser (nothing is sent anywhere)
(function(){var box=document.getElementById('nddigest');if(!box)return;var hs=[];
 try{var d=JSON.parse(localStorage.getItem('wss_portfolio_v1')||'{}');hs=(d.h||[]).map(function(h){return String(h.s||'').toUpperCase().replace(/\.(TW|TWO)$/,'');});}catch(e){}
 if(!hs.length)return;var alias={GOOG:'GOOGL',GOOGL:'GOOG'},seen={},mine=[];
 box.querySelectorAll('li[data-syms]').forEach(function(li){var ss=(li.dataset.syms||'').split(',').filter(Boolean),k=li.textContent;
  if(!seen[k]&&ss.some(function(s){return hs.indexOf(s)>=0||hs.indexOf(alias[s])>=0;})){seen[k]=1;mine.push(li.cloneNode(true));}});
 if(!mine.length)return;var sec=document.getElementById('ndmine'),ul=sec.querySelector('ul');mine.forEach(function(li){ul.appendChild(li);});sec.style.display='';})();
// 開盤前 30 秒: open by itself from 90 min before the US / Taiwan open; otherwise a countdown to the next open
(function(){var b=document.getElementById('pmbox');if(!b)return;var us=+b.dataset.us*1000,tw=+b.dataset.tw*1000,auto=false,touched=false,
  LEAD=(+b.dataset.lead||90)*6e4,AFT=(+b.dataset.after||30)*6e4;
 function zh(){return document.documentElement.lang!=='en';}
 function fmt(ms){var m=Math.max(0,Math.round(ms/60000)),h=Math.floor(m/60);return (h?h+(zh()?' 小時 ':'h '):'')+(m%60)+(zh()?' 分':'m');}
 function hm(t){try{return new Date(t).toLocaleTimeString('zh-TW',{hour:'2-digit',minute:'2-digit',hour12:false,timeZone:'Asia/Taipei'});}catch(e){return '';}}
 b.addEventListener('toggle',function(){if(!auto)touched=true;auto=false;});
 function tick(){var now=Date.now(),inUS=now>=us-LEAD&&now<=us+AFT,inTW=now>=tw-LEAD&&now<=tw+AFT,on=inUS||inTW;
  b.querySelectorAll('.pmp[data-pm]').forEach(function(p){p.style.display=on?(p.dataset.pm===(inUS?'us':'tw')?'':'none'):'';});
  if(on&&!b.open&&!touched){auto=true;b.open=true;}
  var cand=[[us,zh()?'美股':'US'],[tw,zh()?'台股':'Taiwan']].filter(function(a){return a[0]>now;}).sort(function(a,c){return a[0]-c[0];})[0];
  var c=document.getElementById('pmcount');if(!c)return;
  if(on)c.textContent=zh()?'— '+(inUS?'美股':'台股')+'開盤前重點':'— '+(inUS?'US':'Taiwan')+' pre-open';
  else if(cand)c.textContent=zh()?'— 下一個開盤：'+cand[1]+' '+hm(cand[0])+'（還有 '+fmt(cand[0]-now)+'）':'— next open: '+cand[1]+' in '+fmt(cand[0]-now);}
 tick();setInterval(tick,60000);})();
var dp=null,ib=document.getElementById('installBtn');window.addEventListener('beforeinstallprompt',function(e){e.preventDefault();dp=e;if(ib)ib.classList.add('show');});
if(ib)ib.addEventListener('click',function(){if(dp){dp.prompt();dp=null;ib.classList.remove('show');}});
function store(k,v){try{localStorage.setItem(k,v);}catch(e){}}function load(k){try{return localStorage.getItem(k);}catch(e){return null;}}
function setLang(l){document.documentElement.lang=l==='en'?'en':'zh-Hant';document.querySelectorAll('[data-en]').forEach(function(e){if(e.dataset.zh===undefined)e.dataset.zh=e.textContent;e.textContent=(l==='en'&&e.dataset.en)?e.dataset.en:e.dataset.zh;});
 document.getElementById('langBtn').textContent=l==='en'?'中文':'EN';store('lang',l);}
function setTheme(t){if(t==='light')document.documentElement.setAttribute('data-theme','light');else document.documentElement.removeAttribute('data-theme');
 document.getElementById('themeBtn').textContent=t==='light'?'☾':'☀';store('theme',t);}
document.getElementById('reloadBtn').addEventListener('click',function(){this.disabled=true;this.textContent='…';location.reload();});
document.getElementById('langBtn').addEventListener('click',function(){setLang(document.documentElement.lang==='en'?'zh':'en');});
document.getElementById('themeBtn').addEventListener('click',function(){setTheme(document.documentElement.getAttribute('data-theme')==='light'?'dark':'light');});
if(load('theme')==='light')setTheme('light');if(load('lang')==='en')setLang('en');
// text size: the page is laid out in px, so scale the content area (the header buttons stay put); remembered per browser
var FS=[0.9,1,1.15,1.3],FSN=['小','標準','大','特大'];
function setFs(i){i=Math.max(0,Math.min(FS.length-1,i));var mw=document.querySelector('main.wrap');if(mw){mw.style.zoom=FS[i]===1?'':String(FS[i]);mw.style.setProperty('--z',String(FS[i]));}
 document.documentElement.dataset.fs=i;store('fs',String(i));var a=document.getElementById('fsDn'),b=document.getElementById('fsUp');
 if(a){a.disabled=i===0;a.title='字體縮小（目前：'+FSN[i]+'）';}if(b){b.disabled=i===FS.length-1;b.title='字體放大（目前：'+FSN[i]+'）';}}
var fs0=parseInt(load('fs'),10);setFs(isNaN(fs0)?1:fs0);
document.getElementById('fsDn').addEventListener('click',function(){setFs((+document.documentElement.dataset.fs||0)-1);});
document.getElementById('fsUp').addEventListener('click',function(){setFs((+document.documentElement.dataset.fs||0)+1);});
})();
"""


FAILED_SECTIONS: List[str] = []          # cards that raised in this build, by function name


def _safe_section(f, eng) -> str:
    """One broken section must not abort the whole build / deploy: log it and render nothing in its place."""
    try:
        return f(eng) or ""
    except Exception:  # noqa: BLE001
        log.exception("section %s failed", getattr(f, "__name__", f))
        FAILED_SECTIONS.append(getattr(f, "__name__", str(f)))
        return ""


def _failed_note(name: str) -> str:
    """Shown where a broken card would be (12-31: 台股開盤前預估 was gone for hours and neither the page nor the bot said so);
    tools/sys_health.failed_card_issues reads the data-f mark from the live page and tells the owner."""
    return (f'<div class="card wide secfail" data-f="{esc(name)}"><p class="muted">'
            + T("這裡有一張卡片這次沒有產生成功，其他卡片不受影響，下次更新會再試一次。",
                "One card here could not be built this time; it will be tried again at the next update.") + '</p></div>')


# 研究工具宣告：每次首訪都看得到，按「我知道了」後 30 天內不再顯示（只記在這台瀏覽器）
COMPLY_ZH = ("本站為個人開源的量化演算法與金融數據研究工具，不是經主管機關核准的證券投資顧問，不提供任何個別有價證券的投資推介、"
             "買賣建議或個人理財諮詢。所有指標、分數、型態與歷史機率都由程式依公開數據自動計算，過去表現不保證未來結果；"
             "投資人應獨立判斷，自負投資盈虧。")
COMPLY_EN = ("A personal open-source quantitative research tool built on public data. Not a licensed investment adviser; no "
             "recommendation to buy or sell any security and no personal advice. Past results do not guarantee future results.")


def comply_bar() -> str:
    return (f'<div class="comply" id="comply" role="note"><span>⚠️ <b>{T("免責聲明與研究工具宣告", "Disclaimer")}</b><span class="cfull">：{T(COMPLY_ZH, COMPLY_EN)}</span> '
            f'<button type="button" class="cmore" id="complyMore" aria-expanded="false">{T("看全文", "Read")}</button> '
            f'<a href="#about" data-p="about" class="golink">{T("條款與隱私", "Terms")}</a></span>'
            f'<button type="button" class="btn" id="complyX">{T("我知道了", "Got it")}</button></div>')


COMPLY_CSS = (".comply{display:flex;gap:10px;align-items:flex-start;padding:8px max(16px,env(safe-area-inset-left,0px));font-size:12.5px;"
              "line-height:1.55;background:var(--wash);border-bottom:1px solid var(--bd);color:var(--tx)}.comply span{flex:1;min-width:0}"
              ".comply .btn{flex:none;font-size:12px;padding:3px 10px}.comply.hide{display:none}"
              ".cmore{display:none;background:none;border:0;padding:0;color:var(--ac);font:inherit;cursor:pointer}"
              "@media(max-width:620px){.comply{padding-block:6px}.comply .cfull{display:none}.comply.open .cfull{display:inline}.cmore{display:inline}.comply.open .cmore{display:none}.comply .golink{display:none}.comply.open .golink{display:inline}}")
TOP_JS = r"""
(function(){var t=document.querySelector('header.top'),mb=document.getElementById('tmoreBtn');if(!t)return;
 if(mb)mb.addEventListener('click',function(){var o=t.classList.toggle('more');mb.setAttribute('aria-expanded',String(o));});
 var mq=window.matchMedia('(max-width:620px)'),y0=window.scrollY;
 function upd(){var y=window.scrollY;if(!mq.matches||y<120||t.classList.contains('more')){t.classList.remove('hid');}
  else if(y>y0+8){t.classList.add('hid');}else if(y<y0-8){t.classList.remove('hid');}
  if(Math.abs(y-y0)>8)y0=y;}
 window.addEventListener('scroll',upd,{passive:true});})();
"""
COMPLY_JS = r"""
(function(){var b=document.getElementById('comply');if(!b)return;var k='disclaimer_closed';
 try{var v=+localStorage.getItem(k)||0;if(v&&Date.now()-v<30*864e5)b.classList.add('hide');}catch(e){}
 var m=document.getElementById('complyMore');if(m)m.addEventListener('click',function(){b.classList.add('open');m.setAttribute('aria-expanded','true');});
 var x=document.getElementById('complyX');if(x)x.addEventListener('click',function(){b.classList.add('hide');try{localStorage.setItem(k,String(Date.now()));}catch(e){}});})();
"""


BLOCKS: Dict = {}                                          # 積木編號表 of the last render → site/blocks.json


def render(eng, ai_text: str = "", ai_engine: str = "") -> str:
    _CHARTS.clear()
    FCK.prime(eng)
    tz = ZoneInfo(SETTINGS.get("timezone", "Asia/Taipei"))
    now = datetime.now(tz)
    tabs = [("overview", "總覽", "Overview", [SFC.sec_macro_voice, SEB.sec_event_board, SNL.sec_news_live, SLY.sec_today_slot, SSN.sec_sessions, SFC.sec_forecast, SMI.sec_forecast_trust, SLN.sec_learn, SDP.sec_deep, SLY.sec_more_slot, SDU.sec_dual, SCG.sec_changes, SEV.sec_event_clock, S2.sec_focus, SA.sec_vix_hot, sec_ssi, sec_radar, sec_odds, SO.sec_outlook_mini, None, S3.sec_econ_mini, S4.sec_fg_mini,
                                               S2.sec_scores_mini, sec_trends]),
            ("forecast", "預測中心", "Forecast desk", [SFH.sec_fc_ensemble, SFH.sec_fc_analog, SFH.sec_fc_taylor, SFH.sec_fc_ust_fair,
                                                    SFH.sec_fc_leadlag, SFH.sec_fc_sentiment, SFH.sec_fc_labour, SFH.sec_fc_inflation,
                                                    SFH.sec_fc_funding, SFH.sec_fc_fallen,
                                                    SFH.sec_fc_merger, SFH.sec_fc_spx_add, SFH.sec_fc_quality, SFH.sec_fc_insider, SFH.sec_fc_whatif,
                                                    SFH.sec_fc_weekly, SFH.sec_fc_disagree, SFH.sec_fc_season, SFH.sec_fc_china]),
            ("premarket", "開盤前 30 秒與即時情勢", "Pre-open & live session", [SSN.sec_sessions, SQ.sec_premarket, SXG.sec_ext_gaps, SID.sec_intraday, SID.sec_why_days]),
            ("outlook", "全方位風險", "Risk outlook", [SMM.sec_macro_map, SIMP.sec_implied, SSCN.sec_scenarios, SO.sec_outlook_hero, SO.sec_outlook_dims, SSL.sec_vulnerability, SSL.sec_mpd, SO.sec_intel, SO.sec_exposure]),
            ("portfolio", "我的持股", "My holdings", [SP.sec_portfolio]),
            ("entry", "AI 視角看進場", "AI view of entry", [SEN.sec_ai_entry, SMK.sec_marks, SCD.sec_cool_check, SCD.sec_cool_history, SEN.sec_bull_env,
                                                       SEN.sec_cheap, SEN.sec_phased, SEN.sec_entry_links]),
            ("scores", "個股評分", "Stock scores", [S2.sec_scores, lambda e: S2.sec_fullmarket(e, "score")]),
            ("signals", "技術型態觀察", "Pattern watch", [S2.sec_signals, SQ.sec_signal_scorecard, SQ.sec_rule_sim, S4.sec_exhaust, lambda e: S2.sec_fullmarket(e, "signal")]),
            ("intel", "個股情報", "Stock intel", [SQ.sec_rev_exposure, SCF.sec_share_supply, S4.sec_earn_moves, S4.sec_analyst, S4.sec_dividends, S4.sec_filings]),
            ("econ", "財經日曆", "Econ calendar", [SAF.sec_earn_after, S3.sec_econ_week, SEVO.sec_event_odds, SFO.sec_exchange_cal, SEVR.sec_event_react, S3.sec_nowcast, SMI.sec_nowcast_plus, SMI.sec_surprise, SMI.sec_highfreq, SMI.sec_predmkt, S3.sec_fomc, SA.sec_fomc_drift, S3.sec_econ_list, S3.sec_latest_reports, S3.sec_earn_cal, SIPO.sec_ipo]),
            ("tech", "美股財報", "US earnings", [SPV.sec_earn_preview, SEO.sec_earn_odds, S3.sec_earn_verdict, SER.sec_est_rev, SAF.sec_earn_after_us, STQ.sec_tenq, SRD.sec_radar, SAF.sec_earn_all, S3.sec_tech_season, S3.sec_tech_board, S3.sec_tw_rev, S3.sec_us_tech, S3.sec_us_read]),
            ("growth", "成長估值", "Growth value", [SSC.sec_stock_check, SSC.sec_fund_trend, S3.sec_growth, S4.sec_debate]),
            ("themes", "族群", "Themes", [S2.sec_themes, S4.sec_explainer]),
            ("industry", "產業體檢", "Sector health", [SIN2.sec_industry_note, SRP.sec_research_press, SMS.sec_mem_spot, SFRT.sec_freight, SIN.sec_sector_brief, SIN.sec_sector_table, SCR.sec_credit_health, SIN.sec_transmission, SIN.sec_real_economy, SIN.sec_ai_ledger, SIN.sec_themes_health, SIN.sec_company_health]),
            ("mood", "情緒與警報", "Mood & alarms", [SA.sec_vix_explain, SW2.sec_vix_term, SVS.sec_vix_signal, S4.sec_fg, SBT.sec_bottom, SDC.sec_drop_check, SQ.sec_street, S4.sec_em, S4.sec_rules, S4.sec_geo]),
            ("risk", "風險模型", "Risk model", [S2.sec_canary, S2.sec_distress, sec_shock, sec_playbook_breaks, sec_macro, SMI.sec_quad_trans, sec_quality, SRG.sec_regime_split, sec_model_health, STK.sec_track_record, SRT.sec_routine_health]),
            ("flows", "Gamma／暗池", "Gamma & flows", [sec_gamma, sec_darkpool, SSHI.sec_short_interest, S2.sec_smart_retail_divergence, sec_positioning]),
            ("forced", "被迫進出的錢", "Forced flows", [SFO.sec_index_events, SFO.sec_mech_funds, SFO.sec_rebalance]),
            ("gurus", "大師持倉", "Gurus & insiders", [S2.sec_gurus, S2.sec_insiders]),
            ("daytrade", "當沖情報", "Day-trade desk", [SDTR.sec_dt_orb, SDTR.sec_dt_backtest, SDTR.sec_dt_congress, SDTR.sec_dt_private]),
            ("gbonds", "AI 視角看債券", "AI view of bonds", [SBR.sec_bond_read, SBD.sec_gb_brief, SBD.sec_gb_rotation, SEF.sec_etf_flows, SBD.sec_gb_flows]),
            ("bonds", "美債", "Treasuries", [SR.sec_rates_radar, SR.sec_rate_pressure, SFS.sec_fed_speeches, SMI.sec_fed_text, SFI.sec_fiscal, S2.sec_bonds, SBD.sec_gb_tic]),
            ("jgb", "日債", "Japanese bonds", [SBD.sec_gb_jgb, SBD.sec_gb_mof]),
            ("ebonds", "歐債", "European bonds", [SBD.sec_gb_europe, SEA.sec_europe]),
            ("wbonds", "各國債券", "Bonds by country", [SBD.sec_gb_sovereign]),
            ("cbonds", "AI 視角看公司債", "AI view of corporate bonds", [SBD.sec_cb_brief, SBD.sec_gb_corp]),
            ("cb_us", "美國公司債", "US corporate bonds", [SBD.sec_cb_us, SCF.sec_maturity_wall, SCR.sec_credit_rates, SSL.sec_ebp]),
            ("cb_eu", "歐洲公司債", "European corporate bonds", [SBD.sec_cb_eu]),
            ("cb_em", "新興與亞洲公司債", "EM & Asian corporate bonds", [SBD.sec_cb_em]),
            ("human", "人類溫度計", "Human thermometer", [SHM.sec_human, SPP.sec_migration_polls]),
            ("energy", "能源通膨", "Energy & inflation", [SE.sec_energy_chain, SCP.sec_chokepoints]),
            ("rotation", "類股寬度", "Sectors & breadth", [SW2.sec_nh_nl, SQ.sec_index_vs_stocks, SQ.sec_factor_returns, S2.sec_rotation, S2.sec_breadth_polarization]),
            ("longhist", "人類與市場長歷史", "People and markets", [SLH.sec_longhist]),
            ("crisis", "歷史危機", "Past crises", [SCT.sec_crisis_track, sec_crisis, SRG.sec_analogs]),
            ("valuation", "估值泡沫", "Valuation", [sec_valuation]),
            ("markets", "全球行情", "Markets", [SEA.sec_country, SEA.sec_asia, SCN.sec_china, sec_markets]),
            ("hkjp", "港股・日股", "Hong Kong & Japan", [SHKJ.sec_hk_southbound, SHKJ.sec_jp_investors, SHKJ.sec_boj]),
            ("tw_ai", "AI 視角看台灣", "AI view of Taiwan", [STW.sec_tw_brief, STF.sec_tw_forecast, SMI.sec_tw_exports, STW.sec_tw_note, STW.sec_tw_calendar]),
            ("taiwan", "台股", "Taiwan", [STL.sec_tw_live, STPO.sec_tw_preopen, STRG.sec_tw_regime, STBB.sec_tw_bubble, STRB.sec_tw_rebound, STPP.sec_tw_paper, STL.sec_tw_days, S4.sec_link, SW2.sec_tw_foi, sec_taiwan_trends, sec_taiwan]),
            ("tw_desk", "台股專業判讀", "Taiwan desk", [STD.sec_tw_flowcal, STD.sec_tw_valband, STD.sec_tw_revheat, STD.sec_calib, STCHP.sec_tw_chips, STXO.sec_txo, STCHP.sec_tw_squeeze, STNSF.sec_tw_nsf, STMSCI.sec_tw_msci]),   # 11-22: 台股覆蓋清單 is my own checklist (research_feed/tw_coverage.json), not shown to the user
            ("tw_earn", "台股財報", "Taiwan earnings", [STE2.sec_tw_earn_preview, STE2.sec_tw_earn_verdict, STE2.sec_tw_earn_after, STCHP.sec_tw_quarter, STQA.sec_tw_qall, STWQ.sec_twq, STWF.sec_tw_filings, STCF.sec_tw_cashflow, STCHP.sec_tw_forecast, STE2.sec_tw_corp, STCHP.sec_tw_pledge]),
            ("tw_bonds", "台灣債市", "Taiwan bonds", [STW.sec_tw_gov]),
            ("tw_credit", "台灣公司債", "Taiwan corporate bonds", [STW.sec_tw_corp]),
            ("tw_econ", "台灣經濟", "Taiwan economy", [STW.sec_tw_econ, STM2.sec_tw_pulse, SKO.sec_korea_exports]),
            ("tw_money", "央行與資金", "Central bank & money", [STW.sec_tw_money, STB.sec_tw_bank]),
            ("tw_life", "壽險・房市・外資", "Insurers, housing & foreign money", [STW.sec_tw_life]),
            ("tw_etf", "台灣 ETF", "Taiwan ETFs", [STE.sec_etf_flow, STE.sec_etf_table, STEP.sec_etf_rank, STE.sec_etf_div, STEP.sec_etf_payout, STEP.sec_etf_rate, STEP.sec_etf_lev, STEP.sec_etf_active, STE.sec_etf_all, STE.sec_etf_tool]),
            ("news", "新聞日曆", "News & calendar", [SEB.sec_event_board, SDT.sec_dots, STHR.sec_threads, SGM.sec_gemini, SQ.sec_news_digest, SFR.sec_fed_register, SPCL.sec_policy_calendar, SVOT.sec_votes, SRU.sec_rulings, sec_calendar, sec_news]),
            ("history", "時光機", "Time machine", [S2.sec_timemachine]),
            ("research", "學術研究", "Research", [SRS.sec_research_now, SRS.sec_research_feed, SRS.sec_research_points, SRS.sec_research_bonds]),
            ("ai", "AI 視角看風險", "AI view of risk", [SAI.sec_ai_brief, SOB.sec_ai_observer, SAI.sec_ai_score, SAI.sec_ai_bubble, SCH.sec_ai_chain, SAIP.sec_ai_projects, SOL.sec_openai_links, SNV.sec_nvda_links, SCX.sec_ai_capex, SAI.sec_ai_elephant, SAI.sec_ai_heat, SAI.sec_ai_turb, SAI.sec_ai_flock, SAI.sec_ai_quake, SAI.sec_ai_analog, SAI.sec_ai_cross, SAI.sec_ai_intro]),
            ("stability", "金融穩定監測", "Financial stability", [SST.sec_st_brief, SST.sec_st_refunding, SST.sec_st_funding, SST.sec_st_basis, SST.sec_st_ldi, SST.sec_st_fsr, SBC.sec_bank_chain, SSB.sec_stablecoins, SST.sec_st_sloos, SST.sec_st_ai, STR.sec_tr_fsi, STR.sec_tr_custody, STR.sec_tr_dollar, STR.sec_tr_yen, SST.sec_st_coverage]),
            ("tools", "工具", "Tools", [SLV.sec_lookup, SPTK.sec_tracker, SLV.sec_watch, SCA.sec_sizing, S4.sec_fees]),
            ("inputs", "指標明細", "All inputs", [sec_indicators]),
            ("about", "條款與隱私", "Terms & privacy", [SL_.sec_terms, SL_.sec_privacy])]
    tabs = SLY.order(tabs)                                 # sidebar order: 7 groups (layout only)
    names, bodies = {}, {}
    for i, (key, zh, en, fs) in enumerate(tabs):
        def _one(f):
            if f is None:
                return sec_ai(ai_text, ai_engine, getattr(eng, "ai_written", None))
            n_bad = len(FAILED_SECTIONS)
            h = _safe_section(f, eng)
            if len(FAILED_SECTIONS) > n_bad:
                return _failed_note(FAILED_SECTIONS[-1])
            if h and "<section" in h:                                 # every card says when its own numbers were fetched
                try:
                    h = STP.inject(h, STP.stamp(eng, getattr(f, "__name__", ""), key))
                except Exception:  # noqa: BLE001
                    log.exception("stamp failed for %s", getattr(f, "__name__", f))
            return h
        html_ = "".join(_one(f) for f in fs)
        if key == "forecast":
            html_ = site_kronos.banner(eng) + html_
        if key in ("overview", "scores", "forecast"):
            html_ = ('<div class="card wide"><a href="./intel/"><b>四市場個股情報中心 ↗</b></a>　'
                     '台、美、港、日股　<a href="./intel/#events">重大事件時間線</a>　'
                     '<a href="./intel/#quality">資料缺漏地圖</a></div>') + html_
        if not html_.strip():
            html_ = f'<section class="card wide"><p class="muted">{T("這一頁的資料暫時取不到", "No data for this page right now")}</p></section>'
        names[key], bodies[key] = (zh, en), html_
    try:                                                   # 總覽大表: figures copied from the cards just rendered
        idx = STP.inject(SLY.index_card(bodies, names), STP.stamp(eng, "sec_index", "overview"))
        today = STP.inject(SLY.today_card(bodies), STP.stamp(eng, "sec_ssi", "overview"))
        head, _m, tail = bodies.get("overview", "").partition(SLY.MORE_MARK)
        bodies["overview"] = head.replace(SLY.TODAY_MARK, today) + SLY.more_wrap(idx + tail)
    except Exception:  # noqa: BLE001
        log.exception("index card failed")
    bodies, cards = SLY.card_index(bodies)                 # 左側目錄：每頁的卡片清單（可展開／收合）
    try:                                                   # 積木編號（11-21）：每張卡片標題旁的 #頁-卡，工具頁有完整清單
        from tools import site_blocks as SBK
        reg, new_b = SBK.assign(SBK.load(), [k for k, *_x in tabs], cards, SBK.discord_inventory())
        bodies = SBK.badge(bodies, cards, reg)
        if "tools" in bodies:
            bodies["tools"] += SBK.inventory_card(reg, names, cards)
        BLOCKS.update(reg=reg, new=new_b)
    except Exception:  # noqa: BLE001
        log.exception("block numbers failed")
    first = tabs[0][0]
    panels = [f'<div class="page{" on" if k == first else ""}" id="p-{k}"><div class="grid12">{bodies[k]}</div></div>' for k, *_x in tabs]
    strip = sec_strip(eng)
    asof, stale = data_asof(eng)
    eng.web_alerts = SA.alerts_payload(eng)                 # 網頁警示 (also written to alerts.json)
    try:                                                    # 網站自己的警報紀錄（全站預測成績單用）
        STK.log_site_alerts(eng)
    except Exception:  # noqa: BLE001
        log.exception("site alert log failed")
    data = json.dumps(_CHARTS, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    foot = T("資料來源：Yahoo Finance、FRED、CBOE、FINRA、SEC EDGAR、TreasuryDirect、證交所／期交所、公開新聞 RSS 與 Google 新聞。平日約每 20 分鐘（由本站電腦觸發；電腦關機時改為每小時一次）、週末每 4 小時自動更新；市場轉差時立即重建。"
             "所有數字由程式自動計算；崩跌機率是歷史頻率而非預測，個股評分是量化篩選而非推薦。本站僅提供市場資訊，不構成任何投資建議。"
             "手機：Android 按「加到主畫面」；iPhone 用 Safari 開啟 → 分享 → 加入主畫面，就能像 App 一樣使用。",
             "Sources: Yahoo Finance, FRED, CBOE, FINRA, SEC EDGAR, TreasuryDirect, TWSE/TAIFEX, public news RSS and Google News. Updated about every "
             "20 minutes on weekdays (triggered by the site's PC; hourly when it is off), every 4 hours on weekends. Crash odds are historical frequencies, stock scores are a rules-based screen — "
             "market information only, not investment advice. On iPhone: Safari → Share → Add to Home Screen.")
    return f'''<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><meta name="color-scheme" content="dark light"><title>WallStreet Sentinel｜全球金融風險情報站</title>
<link rel="manifest" href="manifest.webmanifest"><meta name="theme-color" content="#0a0b0d"><link rel="icon" href="favicon-64.png" type="image/png">
<link rel="apple-touch-icon" href="apple-touch-icon.png"><meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="情報站">
<style>{CSS}{SA.CSS}{STP.CSS}{SLY.CSS}{SLY.KW_CSS}{SAI.CSS}{SST.CSS}{SEV.CSS}{SCA.CSS}{SW2.CSS}{SBT.CSS}{SCR.CSS}{SRS.CSS}{S2.SECTION_CSS}{S3.CSS}{S4.CSS}{SO.CSS}{SP.CSS}{SLV.CSS}{SPTK.CSS}{SEB.CSS}{SDU.CSS}{SNL.CSS}{SE.OIL_CSS}{SSN.CSS}{SGL.CSS}{SEN.CSS}{SCD.CSS}{SMK.CSS}{SCF.CSS}{VZ.CSS}{COMPLY_CSS}</style></head><body>
{comply_bar()}<header class="top"><div class="bar"><div class="brand">WALLSTREET SENTINEL<small>{T("全球金融風險情報站", "Global financial risk intelligence")}</small></div>
<span id="liveb" data-b="{int(now.timestamp())}" class="live{" stale" if stale else ""}"><i></i>{T("行情資料日", "Market data")} {esc(asof or "—")} · {T("頁面產生", "Built")} {now:%m-%d %H:%M} {T("台北", "Taipei")}</span>
<div class="tbtns">{SA.bell_html(eng.web_alerts)}<a class="btn deckbtn" href="deck" title="給朋友看的一週重點簡報（即時數字＋這週的故事）" data-en="📊 Weekly">📊 一週簡報</a><button class="btn omni-btn" id="omniBtn" type="button" aria-label="search" data-en="🔍 Search ⌘K">🔍 搜尋 (Ctrl+K)</button><button class="btn install" id="installBtn" type="button" data-en="Install app">加到主畫面</button><button class="btn" id="reloadBtn" type="button" aria-label="refresh page" title="重新載入最新資料" data-en="↻ Refresh">↻ 更新</button><button class="btn" id="langBtn" type="button" aria-label="language">EN</button><button class="btn" id="kwBtn" type="button" aria-label="highlight key words" data-en="Key">重點</button><button class="btn" id="dietBtn" type="button" aria-label="brief or full text" title="精簡顯示：長段落、長表格先收起來，點一下展開">精簡</button><button class="btn" id="themeBtn" type="button" aria-label="theme">☀</button><button class="btn tmore" id="tmoreBtn" type="button" aria-label="more buttons" aria-expanded="false">⋯</button><span class="fsg"><button class="btn fsb" id="fsDn" type="button" aria-label="smaller text" title="字體縮小">A−</button><button class="btn fsb" id="fsUp" type="button" aria-label="larger text" title="字體放大">A+</button></span></div></div>
{SLY.topnav()}{SA.RIBBON_HTML}</header>
<main class="wrap">{strip}<div class="layout">{SLY.sidebar(names, first, cards)}<div class="lmain">{"".join(panels)}</div></div><footer>{foot} <a class="golink" href="#about" data-p="about">{T("資料來源、使用條款與隱私權政策", "Sources, terms & privacy")}</a></footer></main>
<div id="tip" role="status"></div>{SA.MODAL_HTML}
<script type="application/json" id="chart-data">{data}</script><script>{JS}{S2.TM_JS}{S2.FM_JS}{S3.JS}{S4.JS}{SP.JS}{SA.JS}{STP.JS}{SLY.js(names)}{SGL.JS}{SLY.KW_JS}{SAI.JS}{SCR.JS}{SEV.JS}{SCA.JS}{SLV.JS}{SPTK.JS}{SEB.JS}{SID.JS}{STL.JS}{SXG.JS}{SMK.JS}{STE.JS}{SNL.JS}{SE.OIL_JS}{SSN.SPLIT_JS}{COMPLY_JS}{TOP_JS}{VZ.JS}</script></body></html>'''


def snapshot(eng) -> dict:
    st = eng.stress
    return {
        "generated": datetime.now(ZoneInfo("UTC")).isoformat(timespec="seconds"),
        "ssi": None if not st else {"score": round(st.score, 2), "label": st.label, "chg_1d": st.chg_1d, "chg_5d": st.chg_5d,
                                    "chg_20d": st.chg_20d, "coverage": st.coverage, "blocks": st.blocks},
        "playbook": {k: (eng.playbook or {}).get(k) for k in ("stage", "name", "points")},
        "odds": (eng.odds or {}).get("horizons"),
        "outlook": None if not (getattr(eng, "outlook", None) or {}).get("available") else {
            "score": eng.outlook["score"], "label": eng.outlook["label"],
            "dims": {d["key"]: d["score"] for d in eng.outlook["dims"]},
            "horizons": [[h["months"], round(h["prob"], 2)] for h in eng.outlook["horizons"]]},
        "scores": {k: [[r["code"], r["name"], r["score"]] for r in m["rows"][:10]]
                   for k, m in ((getattr(eng, "scores", None) or {}).get("markets") or {}).items()},
    }


def daily_snapshot(eng, ai_text: str = "") -> dict:
    """Compact record of what the page said today (time machine)."""
    st, op = eng.stress, (eng.options.spx or {})
    dp = (getattr(eng, "darkpool", None) and eng.darkpool.result) or {}
    spx = eng.market.series("^GSPC")
    asof = _asof(eng, "^GSPC") or data_asof(eng)[0]      # "data moved on" = a new S&P 500 session, not any foreign quote
    val = [{"label": i["label"], "value": i["value"], "pctile": i["pctile"], "grade": i["grade"]}
           for g in (eng.valuation or {}).get("groups", []) for i in g["items"]]
    sc = {k: {"label": m["label"], "top": [[r["code"], r["name"], r["score"]] for r in m["rows"][:10]]}
          for k, m in ((getattr(eng, "scores", None) or {}).get("markets") or {}).items()}
    return {"date": datetime.now(ZoneInfo(SETTINGS.get("timezone", "Asia/Taipei"))).date().isoformat(), "asof": asof,
            "ssi": None if not st else {"score": round(st.score, 2), "label": st.label, "blocks": {k: round(v, 1) for k, v in st.blocks.items()}},
            "stage": {k: (eng.playbook or {}).get(k) for k in ("stage", "name", "points")},
            "gamma": {"gex": op.get("gex_usd_bn_per_1pct"), "flip": op.get("zero_gamma"), "spot": op.get("spot")} if op else None,
            "darkpool": {"dpi": dp.get("dpi_5d"), "pctile": dp.get("pctile"), "state": dp.get("state")} if dp.get("available") else None,
            "spx": float(spx.iloc[-1]) if len(spx) else None, "valuation": val, "scores": sc, "ai": (ai_text or "")[:6000],
            "signals": {k: {"label": m["label"], "rows": [{"sym": r["sym"], "code": r["code"], "name": r["name"], "pattern": r["patterns"][0]["label"],
                                                           "strength": r["strength"], "price": r["price"], "inv": r["inv"]} for r in m["rows"][:10]]}
                        for k, m in ((getattr(eng, "signals", None) or {}).get("markets") or {}).items()}}


def update_snapshots(eng, snapdir: Path, out: Path, ai_text: str = "") -> Optional[Path]:
    """Write today's snapshot once (after `snapshots.min_hour` Taipei, only when market data moved on since the last one),
    then publish every snapshot + an index (with the S&P 500 move since each date) under <out>/snap/."""
    snapdir.mkdir(parents=True, exist_ok=True)
    tz = ZoneInfo(SETTINGS.get("timezone", "Asia/Taipei"))
    now = datetime.now(tz)
    files = sorted(snapdir.glob("20??-??-??.json"))
    written = None
    snap = daily_snapshot(eng, ai_text)
    target = snapdir / f"{snap['date']}.json"
    last_asof = None
    if files:
        try:
            last_asof = json.loads(files[-1].read_text(encoding="utf-8")).get("asof")
        except Exception:  # noqa: BLE001
            last_asof = None
    min_hour = int((SETTINGS.get("snapshots", {}) or {}).get("min_hour", 6))
    if (now.hour >= min_hour and not target.exists() and snap.get("asof") and snap["asof"] != last_asof
            and snap.get("ssi") is not None):
        target.write_text(json.dumps(snap, ensure_ascii=False, default=str, separators=(",", ":")), encoding="utf-8")
        written = target
        files = sorted(snapdir.glob("20??-??-??.json"))
    spx_now = snap.get("spx")
    idx = []
    dest = out / "snap"
    dest.mkdir(parents=True, exist_ok=True)
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        sp = getattr(eng, "stockprices", None)
        for m in (d.get("signals") or {}).values():          # how did each signal of that day do since? (filled at publish time)
            for r in m.get("rows", []):
                s_ = sp.series(r["sym"]) if sp is not None else None
                if s_ is not None and len(s_) and r.get("price"):
                    r["now"] = float(s_.iloc[-1])
                    r["since_pct"] = (r["now"] / r["price"] - 1) * 100
                    r["failed"] = bool(r.get("inv") and s_[s_.index > pd.Timestamp(d.get("asof") or d["date"])].lt(r["inv"]).any())
        (dest / f.name).write_text(json.dumps(d, ensure_ascii=False, default=str, separators=(",", ":")), encoding="utf-8")
        after = (spx_now / d["spx"] - 1) * 100 if spx_now and d.get("spx") else None
        idx.append({"date": d.get("date"), "asof": d.get("asof"), "ssi": (d.get("ssi") or {}).get("score"),
                    "stage": (d.get("stage") or {}).get("name"), "spx": d.get("spx"),
                    "after": None if after is None else round(after, 2)})
    (dest / "index.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return written


MANIFEST = {"name": "WallStreet Sentinel 全球金融風險情報站", "short_name": "情報站", "start_url": "./", "scope": "./",
            "display": "standalone", "background_color": "#0a0b0d", "theme_color": "#0a0b0d", "lang": "zh-Hant",
            "description": "全球金融風險、個股評分、Gamma、暗池、美債與大師持倉的公開情報站",
            "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"},
                      {"src": "icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}

# network-first: always try for fresh numbers, fall back to the last copy when offline
SW_JS = """const C='wss-v1';
self.addEventListener('install',e=>{self.skipWaiting();e.waitUntil(caches.open(C).then(c=>c.addAll(['./','index.html','manifest.webmanifest','icon-192.png'])).catch(()=>{}));});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k.startsWith('wss-v')&&k!==C).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));});
self.addEventListener('fetch',e=>{const r=e.request;if(r.method!=='GET'||new URL(r.url).origin!==location.origin||new URL(r.url).pathname==='/api/kronos')return;
e.respondWith(fetch(r).then(res=>{if(res.ok){const cp=res.clone();caches.open(C).then(c=>c.put(r,cp));}return res;}).catch(()=>caches.match(r).then(m=>m||caches.match('index.html'))));});
"""


def write_pwa(out: Path) -> None:
    import shutil
    static = Path(__file__).resolve().parent / "static"
    for f in static.glob("*.png"):
        shutil.copyfile(f, out / f.name)
    (out / "manifest.webmanifest").write_text(json.dumps(MANIFEST, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "sw.js").write_text(SW_JS, encoding="utf-8")
    # keep search engines out (the page also carries <meta name="robots" content="noindex">); _headers is read by Cloudflare Pages
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    (out / "_headers").write_text("/*\n  X-Robots-Tag: noindex, nofollow, noarchive\n", encoding="utf-8")


# ----------------------------------------------------------------- main
async def ai_commentary(eng) -> Tuple[str, str]:
    from wsb.ai import context, llm
    try:
        pack = context.build(eng, "full", private=False)
    except TypeError:                                            # older context.build without the public switch
        pack = context.build(eng, "full")
    text, name = await llm.complete(PUBLIC_SYSTEM, pack + "\n\n" + PUBLIC_BRIEF, 4000)
    if name == "none" or text.startswith("⚠️"):
        return "", ""
    text = text.replace("（輸出達長度上限，內容可能不完整）", "").strip()
    return scrub_advice(text), name


def _commentary_cache():
    from wsb.config import DATA_DIR
    return DATA_DIR / "econ_commentary.json"           # econ_* is kept by the site workflow's cache


async def ai_commentary_cached(eng, now: Optional[float] = None) -> Tuple[str, str]:
    """The page rebuilds every 20 minutes; the AI market note is rewritten at most every `ai_commentary_minutes`
    (default 55) — sooner when the stress index has moved ≥ `ai_commentary_ssi_jump` points since it was written."""
    cfg = SETTINGS.get("site", {}) or {}
    ttl = float(cfg.get("ai_commentary_minutes", 55)) * 60
    jump = float(cfg.get("ai_commentary_ssi_jump", 3))
    ssi = getattr(getattr(eng, "stress", None), "score", None)
    now = now or time.time()
    p = _commentary_cache()
    try:
        c = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    fresh = c.get("text") and now - float(c.get("ts", 0)) < ttl
    moved = ssi is not None and c.get("ssi") is not None and abs(float(ssi) - float(c["ssi"])) >= jump
    if fresh and not moved:
        log.info("AI commentary reused (%.0f min old)", (now - float(c["ts"])) / 60)
        eng.ai_written = float(c["ts"])
        return c["text"], c.get("engine", "")
    text, name = await ai_commentary(eng)
    if text:
        try:
            p.write_text(json.dumps({"ts": now, "text": text, "engine": name, "ssi": ssi}, ensure_ascii=False), encoding="utf-8")
            eng.ai_written = now
        except OSError as e:
            log.warning("AI commentary cache not saved: %s", e)
        return text, name
    if c.get("text") and now - float(c.get("ts", 0)) < 3 * ttl:          # the new write failed: an older one, with its own time
        eng.ai_written = float(c.get("ts", 0))
        return c.get("text", ""), c.get("engine", "")
    return "", ""


SOFT_BUDGET_S = 30 * 60      # Actions job times out at 40 min: past this, skip the (slow, optional) AI steps so the site still ships


def ipo_fin_public(view) -> dict:
    """Pending US IPOs with the numbers read from their own prospectus (no AI): price range, quarterly revenue with QoQ / YoY,
    and the latest annual / interim period.  Public filings only."""
    out = []
    for r in ((view or {}).get("us") or {}).get("pending") or []:
        fin = r.get("fin") or {}
        q = fin.get("q") or {}
        qs = [{k: x.get(k) for k in ("end", "rev", "qoq", "yoy", "add", "gp_m", "op_m")} for x in (q.get("quarters") or [])[-6:]]
        sm = fin.get("summary") or {}
        out.append({"name": r.get("name"), "symbol": r.get("symbol"), "exchange": r.get("exchange"), "lo": r.get("lo"), "hi": r.get("hi"),
                    "first_filing": r.get("s1"), "last_amendment": r.get("last"), "quarters": qs,
                    "qoq_last": q.get("qoq_last"), "qoq_prev": q.get("qoq_prev"), "slowing": q.get("slowing"),
                    "annual": {k: v for k, v in (sm.get("annual") or {}).items() if k != "periods"},
                    "interim": {k: v for k, v in (sm.get("interim") or {}).items() if k != "periods"}})
    return {"asof": ((view or {}).get("asof")), "note": "數字由程式從招股書的摘要財務表與季度營運表讀出（不是 AI）；季增＝和上一季比，年增＝和去年同一季比",
            "pending": out}


async def build(out: Path, use_ai: bool = True, engine=None, snapdir: Optional[Path] = None, fullmarket: bool = False) -> Path:
    from wsb.engine import Engine
    t_start = time.time()
    # Only the publishing job contacts these sources. Overlap its bounded refresh with bootstrap.
    asia_task = None
    if snapdir is not None and engine is None and not os.getenv("WSB_OFFLINE"):
        try:
            from tools import asia_update, site_stock_calendar
            from wsb.config import DATA_DIR
            asia_task = asyncio.create_task(asyncio.to_thread(
                asia_update.refresh, DATA_DIR, site_stock_calendar.active_calendar(), datetime.now().astimezone()))
        except Exception:
            log.exception("HK/JP update unavailable, retaining last snapshot")
    SMI.LAST.clear()                         # per-build results of the macro-intel cards (the bot builds in one process)
    eng = engine or Engine()
    if engine is None:
        eng.site_mode = True          # headless build: engine skips work build() does itself (earnings, duplicate lab runs)
        await eng.bootstrap()
    assert not eng.holdings and not eng.portfolio.get("positions"), "intel-station build must not contain holdings"
    if fullmarket:
        try:
            from wsb.analytics import fullscan as FS
            log.info("full-market scan: %s", await FS.run(eng))
        except Exception:  # noqa: BLE001
            log.exception("full-market scan failed")
    from wsb.analytics import techearn as TE
    if fullmarket:
        try:
            await eng.refresh_earnings(force=True, frames=True)
            eng.techearn = TE.build(eng)
            r = await TE.write_ustech(eng.earnings)
            log.info("US tech (SEC frames): %s rows", r.get("n"))
        except Exception:  # noqa: BLE001
            log.exception("US tech table failed")
    elif getattr(eng, "site_mode", False):         # bootstrap skipped earnings for the site build → plain refresh here
        try:
            await asyncio.wait_for(eng.refresh_earnings(), 240)
        except Exception as e:  # noqa: BLE001
            log.warning("earnings refresh failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 新聞整理（背景）: Business Insider feeds, cached 30 min
        from wsb.data import news_digest as ND
        eng.news_digest = await asyncio.wait_for(ND.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("news digest failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 產業體檢: SEC companyfacts, a time-boxed slice per build (weekly per company)
        await asyncio.wait_for(eng.refresh_fundamentals(100), 150)
        log.info("sector health: %s companies", (eng.sector_health or {}).get("n"))
    except Exception as e:  # noqa: BLE001
        log.warning("fundamentals refresh failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 預測中心第 3 批：併購套利（SEC 併購委託書／公開收購＋目標公司股價）
        from wsb.analytics import merger_arb as MRG
        from wsb.data import filings_radar as FRD0
        await asyncio.wait_for(MRG.refresh(FRD0.load(), budget_s=40), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("merger arb failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 內部人集體買進：記帳＋到期對標普打分數
        from wsb.analytics import insider_bb as INB
        from wsb.data import filings_radar as FRD1
        from tools.sitekit import tpe_today as _tpe
        await asyncio.wait_for(INB.refresh(FRD1.load(), _tpe(), budget_s=20), 40)
    except Exception as e:  # noqa: BLE001
        log.warning("insider clusters failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 產業簡報: SPDR sector holdings (daily) × earnings season × FRED drivers
        await asyncio.wait_for(eng.refresh_sector_brief(), 120)
        log.info("sector brief: %s sectors", len((eng.sector_brief or {}).get("sectors") or []))
    except Exception as e:  # noqa: BLE001
        log.warning("sector brief failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 聯準會 EBP + 明尼亞波利斯 Fed 選擇權機率（每天一次）
        from wsb.data import fed_research as FRS
        await asyncio.wait_for(FRS.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("fed research data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 金融穩定缺口：財政部再融資、SOFR／常設回購、CFTC 基差交易
        from wsb.data import stability as STBD
        await asyncio.wait_for(STBD.refresh(), 150)
    except Exception as e:  # noqa: BLE001
        log.warning("stability data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 歐洲與亞洲：歐洲央行 CISS、各國公債利差（12 小時一次）
        from wsb.data import euro_asia as EAD
        await asyncio.wait_for(EAD.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("euro/asia data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 各國危機雷達：14 個新興市場的匯率、國家 ETF、外匯存底、IMF／世界銀行（每一段抓完就存）
        from wsb.data import country_risk as CRD
        await asyncio.wait_for(CRD.refresh(), 200)
    except Exception as e:  # noqa: BLE001
        log.warning("country risk data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 移民與民意：VoteHub 總統支持度民調（12 小時一次）
        from wsb.data import migration_polls as MGP
        await asyncio.wait_for(MGP.refresh(), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("polls data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 金融穩定報告點名的壓力點：OFR 避險基金、紐約聯準會家庭貸款、FDIC 銀行（每天一次）
        from wsb.data import fsr_watch as FSW
        await asyncio.wait_for(FSW.refresh(), 240)
    except Exception as e:  # noqa: BLE001
        log.warning("FSR watch data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 聯邦公報：總統文件、出口管制、301 關稅（6 小時一次）
        from wsb.data import fed_register as FRG
        await asyncio.wait_for(FRG.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("federal register failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 美債標售日曆（11-28，TreasuryDirect 官方 API）
        from wsb.data import ust_auctions as UAU
        await asyncio.wait_for(UAU.refresh(), 45)
    except Exception as e:  # noqa: BLE001
        log.warning("treasury auctions failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 集保戶股權分散表（11-28，每週大戶／散戶）
        from wsb.data import tw_holders as TWH
        await asyncio.wait_for(TWH.refresh(), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("tw holders failed: %s", e if str(e) else type(e).__name__)
    try:                                           # CFTC 期貨部位（11-29，標普／那斯達克／日圓／比特幣）
        from wsb.data import cot_pos as COTP
        await asyncio.wait_for(COTP.refresh(), 75)
    except Exception as e:  # noqa: BLE001
        log.warning("cftc positioning failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 預測中心第 2 批：Zillow 租金、AAII 散戶情緒（12-21，一天一次）
        from wsb.data import fc_extra as FCX
        await asyncio.wait_for(FCX.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("forecast extras failed: %s", e if str(e) else type(e).__name__)
    try:                                           # SCFI 貨櫃運價（11-26）
        from wsb.data import freight as FRT
        await asyncio.wait_for(FRT.refresh(), 45)
    except Exception as e:  # noqa: BLE001
        log.warning("freight failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 洛杉磯港每月貨櫃量（11-30，航道監測卡「美國這一端」）
        from wsb.data import port_la as PLA
        await asyncio.wait_for(PLA.refresh(), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("port of LA failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 上市融資每日歷史（11-30，融資燈號和自己的歷史比；2018 起由電腦端一次補齊）
        from wsb.data import tw_mg_daily as TMD
        await asyncio.wait_for(asyncio.to_thread(TMD.refresh), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("TW margin daily failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 台積電權重與外資持股市值比（12-04，每月底一筆；2018 起由電腦端補齊）
        from wsb.data import tw_mktcap as TMC
        await asyncio.wait_for(asyncio.to_thread(TMC.refresh), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("TW market cap failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 上櫃熱度（12-04，櫃買中心；歷史由電腦端補齊）
        from wsb.data import tw_bubble_otc as BO
        await asyncio.wait_for(asyncio.to_thread(BO.refresh), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("TPEx heat failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 散戶開戶人數（12-04，證交所月表）
        from wsb.data import tw_accounts as TAC
        await asyncio.wait_for(asyncio.to_thread(TAC.refresh), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("TW accounts failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 證券劃撥存款（12-28，央行月表）
        from wsb.data import tw_broker_cash as TBC
        await asyncio.wait_for(asyncio.to_thread(TBC.refresh), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("CBC brokerage deposits failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 反彈體檢用的三大法人每日買賣超（12-04，只抓每波反彈 5 天＋最近 10 天）
        from tools import site_tw_rebound as STRB2
        await asyncio.wait_for(asyncio.to_thread(STRB2.refresh_inst, 12), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("TW inst daily failed: %s", e if str(e) else type(e).__name__)
    try:                                           # FDIC 倒閉銀行名單（12-04，銀行連鎖倒閉鏈）
        from wsb.data import fdic_failures as FDF
        await asyncio.wait_for(asyncio.to_thread(FDF.refresh), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("FDIC failures failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 穩定幣流通量與價格（12-06，DefiLlama）
        from wsb.data import stablecoins as _STBC
        await asyncio.wait_for(asyncio.to_thread(_STBC.refresh), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("stablecoins failed: %s", e if str(e) else type(e).__name__)
    try:                                           # DRAMeXchange 記憶體現貨價（11-26）
        from wsb.data import mem_spot as MSP
        await asyncio.wait_for(MSP.refresh(), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("memory spot failed: %s", e if str(e) else type(e).__name__)
    try:                                           # TrendForce 新聞稿（11-26：中國減單／北美加單的報告本站沒寫到）
        from wsb.data import research_press as RPR
        await asyncio.wait_for(RPR.refresh(), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("research press failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 商務部 BIS 新聞稿：出口管制「宣布」的當下（11-17）
        from wsb.data import bis_news as BNS
        await asyncio.wait_for(BNS.refresh(), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("BIS news failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 當沖情報：眾議員交易申報（網站自己的狀態，讀最近 30 天每一份），2026-12-13
        from wsb.daytrade import public as DTP
        await asyncio.wait_for(DTP.congress_refresh(80), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("congress trades failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 當沖情報：四個市場開盤區間突破掃描＋時光機＋歷史回測帳本，2026-12-13
        from wsb.daytrade import public as DTP
        await asyncio.wait_for(asyncio.to_thread(DTP.refresh, None, budget_s=150), 200)
    except Exception as e:  # noqa: BLE001
        log.warning("daytrade scan failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 聯準會理事演講 RSS＋官方行事曆（6 小時一次）
        from wsb.data import fed_speeches as FSP
        await asyncio.wait_for(FSP.refresh(), 150)
    except Exception as e:  # noqa: BLE001
        log.warning("fed speeches failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 休市日曆：證交所官方開休市日期（一週一次）；被迫進出的錢要用它
        from wsb.data import exchange_cal as XCL
        await asyncio.wait_for(XCL.refresh(), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("exchange calendar failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 法院與監管：最高法院、SEC、CFTC、司法部反壟斷（6 小時一次）
        from wsb.data import rulings as RUL
        await asyncio.wait_for(RUL.refresh(), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("rulings failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 12-17: 選擇權隱含機率（Cboe 整條曲線，25 分鐘一次；每天記一筆供到期對答案）
        from wsb.analytics import implied_dist as IDS
        await asyncio.wait_for(asyncio.to_thread(IDS.refresh, False, 100), 130)
    except Exception as e:  # noqa: BLE001
        log.warning("implied odds failed: %s", e if str(e) else type(e).__name__)
    for _nm, _mod, _sec in (("hkjp", "hkjp", 150), ("short interest", "short_interest", 150), ("house votes", "house_votes", 120), ("bill status", "bill_watch", 60), ("china PMI", "cn_pmi", 70)):
        try:                                       # 12-16: 南向資金／JPX／日銀（3 小時）、FINRA 空單（6 小時）、眾院表決（1 小時）；PC relay seeds back them up
            import importlib
            _m = importlib.import_module(f"wsb.data.{_mod}")
            await asyncio.wait_for(asyncio.to_thread(_m.refresh), _sec)
        except Exception as e:  # noqa: BLE001
            log.warning("%s failed: %s", _nm, e if str(e) else type(e).__name__)
    try:                                           # 中國經濟：FRED（OECD 貿易）、IMF 世界經濟展望、Yahoo（12 小時一次）
        from wsb.data import china_watch as CWT
        await asyncio.wait_for(CWT.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("china watch failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 韓國出口快報：韓國關稅廳報導資料（3 小時一次；每月 1、11、21 日更新）
        from wsb.data import korea_exports as KEX
        await asyncio.wait_for(KEX.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("korea exports failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 被迫進出的錢：指數成交量、趨勢、退休金（4 小時一次）
        from wsb.data import forced_flows as FFL
        await asyncio.wait_for(FFL.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("forced flows failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 債務到期牆用的公司債殖利率（FRED，12 小時一次）
        from wsb.analytics import corp_funding as CFD
        await asyncio.wait_for(CFD.refresh(), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("corp funding yields failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 政府停擺與債務上限：GovInfo 法律原文＋財政部每日報表（12 小時一次）
        from wsb.data import us_fiscal as USF
        await asyncio.wait_for(USF.refresh(), 150)
    except Exception as e:  # noqa: BLE001
        log.warning("US fiscal data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 航道監測：IMF PortWatch 每日船隻通過數（12 小時一次）
        from wsb.data import chokepoints as CKP
        await asyncio.wait_for(CKP.refresh(), 180)
    except Exception as e:  # noqa: BLE001
        log.warning("chokepoints data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 退休金與長債：英國央行 20 年公債、歐洲央行 30 年（12 小時一次）
        from wsb.data import pension_ldi as PLD
        await asyncio.wait_for(PLD.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("pension/LDI data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # AI 資本支出依賴度：SEC 季資料（7 天一次）
        from wsb.analytics import capex_link as CXL
        await asyncio.wait_for(CXL.refresh(), 150)
    except Exception as e:  # noqa: BLE001
        log.warning("capex link failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 個股估值體檢：SEC 季資料（7 天）＋每週股價（20 小時）
        from wsb.analytics import stock_check as SCK
        await asyncio.wait_for(SCK.refresh(), 240)
    except Exception as e:  # noqa: BLE001
        log.warning("stock check failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 外資台指期淨未平倉歷史（FinMind，2018 年起）
        from wsb.data import tw_futures as TWF
        await asyncio.wait_for(TWF.refresh(), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("TW foreign OI failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 財報走向判斷：美股 SEC／台股 FinMind／港股 Yahoo 年報（7～14 天）＋每週股價
        from wsb.data import fund_global as FG
        await asyncio.wait_for(FG.refresh(budget_s=float(FG.cfg().get("budget_s", 150))), float(FG.cfg().get("budget_s", 150)) + 60)
    except Exception as e:  # noqa: BLE001
        log.warning("fund trend data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # IPO 觀察：SEC S-1／F-1／424B4、證交所公開申購、櫃買興櫃、FinMind
        from wsb.data import ipo_data as IPD
        await asyncio.wait_for(IPD.refresh(budget_s=120), 200)
    except Exception as e:  # noqa: BLE001
        log.warning("IPO data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 第二意見與傳導管道：OFR 壓力指數、外國央行託管美債、日圓套利
        from wsb.data import transmission as TRM
        await asyncio.wait_for(TRM.refresh(), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("transmission data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 總經情蒐補強：WEI、TSA、預測市場、褐皮書、ALFRED 首次公布值（1～24 小時）
        from wsb.data import macro_intel as MID
        await asyncio.wait_for(MID.refresh(), 180)
    except Exception as e:  # noqa: BLE001
        log.warning("macro intel data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 公布前估算：GDP／PCE／非農（FRED，12 小時一次）
        from wsb.data import nowcast as NCD
        d = await asyncio.wait_for(NCD.refresh(), 150)
        from wsb.analytics import nowcast as NC     # the calendar was built in bootstrap, before this refresh
        NC.attach((getattr(eng, "econ_view", None) or {}).get("events") or [], d.get("log") or {})
    except Exception as e:  # noqa: BLE001
        log.warning("nowcast data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 重大事件倒數：FRED 的 CPI／非農發布日（7 天一次）
        from wsb.analytics import event_clock as EVC
        await asyncio.wait_for(EVC.refresh(), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("release dates failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 數據公布後的市場反應：Nasdaq 歷史公布值／預期值（補齊一次後只抓新的）
        from wsb.analytics import event_react as EVRA
        await asyncio.wait_for(EVRA.refresh(eng, budget_s=90), 120)
    except Exception as e:  # noqa: BLE001
        log.warning("event reaction data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 分析師預期修正：每天一份下一季 EPS 共識快照（Nasdaq）
        from wsb.data import est_revisions as ERV
        await asyncio.wait_for(ERV.refresh(ERV.symbols(eng.earnings.days), budget_s=120, days=eng.earnings.days), 150)
    except Exception as e:  # noqa: BLE001
        log.warning("estimate revisions failed: %s", e if str(e) else type(e).__name__)
    try:                                           # AI 泡沫計時器：Ken French 49 產業（月）＋ CFTC 股指期貨部位
        from wsb.analytics import bubble as BUB
        await asyncio.wait_for(BUB.refresh(), 150)
    except Exception as e:  # noqa: BLE001
        log.warning("bubble data failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 外資每月買賣超（證交所 BFI82U 月報）：只補這個月和上個月，歷史在 research_feed 種子檔
        from wsb.data import tw_foreign_month as TFMO
        await asyncio.wait_for(TFMO.refresh(), 60)
    except Exception as e:  # noqa: BLE001
        log.warning("foreign month refresh failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 台股專業判讀：除權息、處置股（證交所／櫃買 OpenAPI）
        from wsb.data import tw_desk as TWDK
        log.info("tw desk: %s", {k: v for k, v in (await asyncio.wait_for(TWDK.refresh(), 150)).items() if k in ("errs", "rev", "vh")})
    except Exception as e:  # noqa: BLE001
        log.warning("tw desk refresh failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 華爾街機構觀點（背景）: public titles + CFTC positioning, cached 6 h
        await asyncio.wait_for(eng.refresh_street(), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("street views refresh failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 指數 vs 個股 (needs stock prices; Cboe files cached 6 h)
        await asyncio.wait_for(eng.refresh_dispersion(), 90)
    except Exception as e:  # noqa: BLE001
        log.warning("dispersion refresh failed: %s", e if str(e) else type(e).__name__)
    try:                                           # 營收曝險: a few new SEC annual reports per build, the rest cached
        await asyncio.wait_for(eng.refresh_segments(150), 200)
        log.info("revenue exposure: %s companies", len(eng.segments or {}))
    except Exception as e:  # noqa: BLE001
        log.warning("revenue exposure refresh failed: %s", e if str(e) else type(e).__name__)
    from wsb.analytics import growth as GR
    if fullmarket:
        try:
            r = await GR.write_us(eng.earnings)
            log.info("growth screen US: %s rows, %s ranked", r.get("n"), r.get("ranked"))
        except Exception:  # noqa: BLE001
            log.exception("US growth screen failed")
    try:
        TE.write_tw(eng.earnings)
        r = GR.write_tw(eng.earnings)
        log.info("growth screen TW: %s rows, %s ranked", r.get("n"), r.get("ranked"))
    except Exception:  # noqa: BLE001
        log.exception("TW revenue / growth table failed")
    from wsb.analytics import siteextra as SX
    try:
        log.info("site extras refreshed: %s", await SX.refresh(eng))
    except Exception:  # noqa: BLE001
        log.exception("site extras refresh failed")
    ai_text, ai_engine = "", ""
    if use_ai and time.time() - t_start > SOFT_BUDGET_S:
        log.warning("build already took %.0f min (> %.0f min soft budget): skipping AI steps this run",
                    (time.time() - t_start) / 60, SOFT_BUDGET_S / 60)
        use_ai = False
    try:                                   # 金絲雀 (the split-market light needs the whole-market prices only the site has)
        from wsb.analytics import canary as CN
        from wsb.data import fullmarket as FMK
        eng.canary = CN.build(eng, FMK.load_prices("us")[0])
        from wsb.analytics import focus as FC
        eng.focus = FC.build(eng)                  # after the site's canary pass (the red-light item reads it)
    except Exception:  # noqa: BLE001
        log.exception("canary lights failed")
    try:                                   # company filings (8-K / 6-K) for this week's + each curated name's latest report
        from wsb.analytics import earn_verdict as EVD
        from wsb.data import earn_release as ER
        log.info("SEC earnings releases parsed: %d", await ER.refresh(eng, EVD.release_targets(eng), budget_s=150))
    except Exception:  # noqa: BLE001
        log.exception("SEC earnings releases failed")
    if use_ai:
        try:
            log.info("AI bull/bear notes written: %d", await SX.generate_debates())
        except Exception as e:  # noqa: BLE001
            log.warning("AI bull/bear notes skipped: %s", e)
        try:
            ai_text, ai_engine = await ai_commentary_cached(eng)
        except Exception as e:  # noqa: BLE001
            log.warning("AI commentary skipped: %s", e)
        try:                                       # 招股書重點：each pending IPO's newest filing, once
            from wsb.analytics import ipo as IPA
            from wsb.ai import ipo_ai
            from wsb.data import ipo_data as IPD
            b0 = IPA.build(eng)
            if b0:
                log.info("IPO prospectus notes written: %d", await ipo_ai.generate(b0["us"]["pending"], IPD.load(IPD.DOCS), limit=3, deadline_s=150))
        except Exception as e:  # noqa: BLE001
            log.warning("IPO prospectus notes skipped: %s", e)
        try:
            from wsb.ai import econ_ai
            log.info("econ / earnings AI notes written: %d", await econ_ai.generate(eng, limit=12, deadline_s=200))
        except Exception as e:  # noqa: BLE001
            log.warning("econ AI notes skipped: %s", e)
    try:
        from wsb.ai import econ_ai
        eng.techearn = TE.build(eng) if getattr(eng, "earnings", None) is not None else eng.techearn
        econ_ai.attach(eng)
    except Exception:  # noqa: BLE001
        log.exception("econ AI attach failed")
    try:
        from wsb.analytics import ipo as IPA
        eng.ipo = IPA.build(eng)
    except Exception:  # noqa: BLE001
        log.exception("IPO view failed")
        eng.ipo = None
    try:
        eng.sx = SX.build(eng)
    except Exception:  # noqa: BLE001
        log.exception("site extras build failed")
    try:                                   # after sx: saves the options-implied move of today's / upcoming reports
        from wsb.analytics import earn_verdict as EVD
        eng.earn_verdict = EVD.build(eng)
        eng.latest_reports = EVD.latest_reports(eng)
        from wsb.ai import econ_ai
        econ_ai.attach(eng)                # AI 重點整理 onto the verdict / latest-report rows
    except Exception:  # noqa: BLE001
        log.exception("earnings verdicts failed")
    out.mkdir(parents=True, exist_ok=True)
    FCK.prime(eng)                           # the AI write-ups' quotes of the headline closes are checked against these
    SFC.make_audio(out / "market")          # before render: the card only shows a player when the file exists
    try:                                                   # 主線追蹤（11-21 盲點檢討）：存下即時新聞，串成長期主線
        from wsb.analytics import threads as THR
        from tools import site_threads as STH
        from wsb.data import http as WHTTP
        try:
            nj = await asyncio.wait_for(WHTTP.get("https://wallstreet-sentinel.pages.dev/api/news", timeout=30, retries=1), 45)
        except Exception as e:  # noqa: BLE001
            log.warning("live news for threads unavailable: %s", e)
            nj = {}
        STH.VIEW.clear()
        try:                                               # 12-16: market-topic House roll calls join the threads as official items
            from wsb.data import house_votes as HVT
            votes_items = HVT.thread_items(HVT.load())
        except Exception:  # noqa: BLE001
            votes_items = []
        STH.VIEW.update(THR.view(THR.archive(((nj or {}).get("items") or []) + votes_items)))
    except Exception:  # noqa: BLE001
        log.exception("story threads failed")
    page_html = render(eng, ai_text, ai_engine)
    try:                                                   # 台股三種通知的資料（11-22）
        (out / "tw_alerts.json").write_text(json.dumps(STE2.alerts_public(), ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("tw_alerts.json failed")
    try:                                                   # 庫藏股清單給 Discord 推播（11-22）
        (out / "tw_corp.json").write_text(json.dumps(STE2.corp_public(), ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("tw_corp.json failed")
    try:
        from tools import site_threads as STH
        if STH.VIEW.get("threads"):
            (out / "threads.json").write_text(json.dumps(STH.VIEW, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("threads.json failed")
    if BLOCKS.get("reg"):                                  # copy back to tools/blocks.json to make new numbers permanent
        try:
            (out / "blocks.json").write_text(json.dumps({**BLOCKS["reg"], "new": BLOCKS.get("new") or []}, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:  # noqa: BLE001
            log.exception("blocks.json failed")
    from tools.sitekit import tidy_zero
    page_html = tidy_zero(page_html)        # no '+0.0%' / '-0.0%' anywhere in the shown text (11-17 full check)
    (out / "index.html").write_text(page_html, encoding="utf-8")
    site_kronos.publish(out)
    try:                                           # 給朋友的一週重點簡報（11-29）：即時頁每次重算，故事頁讀 research_feed/deck.json
        from tools import site_deck as SDK
        dk = SDK.build(eng, page_html)
        if dk:
            (out / "deck.html").write_text(dk, encoding="utf-8")
            SDK.og_png(SDK.Px(eng), SDK.load_deck().get("week") or "", out / "deck-og.png")      # LINE / Facebook preview
    except Exception:  # noqa: BLE001
        log.exception("deck.html failed")
    vb = re.search(r'id="liveb" data-b="(\d+)"', page_html)                 # same stamp as the page → open pages reload once
    (out / "version.json").write_text(json.dumps({"b": int(vb.group(1)) if vb else int(time.time())}), encoding="utf-8")
    try:                                           # SEC 人事申報警報：/api/news 用這份名單比對最新 8-K 第 5.02 項
        from tools import site_secwatch as SSW
        sw = SSW.build(eng)
        (out / "sec_watch.json").write_text(json.dumps(sw, ensure_ascii=False), encoding="utf-8")
        from wsb.data import sec_officers as SOF
        try:
            st = await asyncio.wait_for(SOF.refresh(sw["ciks"]), 90)
        except Exception:  # noqa: BLE001
            log.exception("SEC 5.02 refresh failed")
            st = SOF.load()
        (out / "sec_alerts.json").write_text(json.dumps(SOF.public(st), ensure_ascii=False), encoding="utf-8")
        try:                                       # 財報新聞稿原文（SEC 8-K 2.02／6-K 附件 99.1）：雲端分析任務連不到 SEC，改讀這份（2026-11-16）
            from wsb.data import earn_releases as ERL
            try:
                await asyncio.wait_for(ERL.refresh(), 100)
            except Exception as e:  # noqa: BLE001
                log.warning("earn releases refresh failed: %s", e if str(e) else type(e).__name__)
            (out / "earn_releases.json").write_text(json.dumps(ERL.public(), ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            log.exception("earn_releases.json failed")
        try:                                       # 全市場申報雷達：8-K、Form 4、13D/G、增資、6-K、委託書、NT（2026-12-10）
            from wsb.data import filings_radar as FRD
            try:
                await asyncio.wait_for(FRD.refresh(budget_s=60), 80)
            except Exception as e:  # noqa: BLE001
                log.warning("filings radar refresh failed: %s", e if str(e) else type(e).__name__)
            from wsb.data import tenq as _TQ
            FRD.write_out(out, done=_TQ.done_accs(_TQ.feed()))
        except Exception:  # noqa: BLE001
            log.exception("filings_radar.json failed")
        try:                                       # 追蹤池 10-Q／10-K 深度體檢：掃描＋抽重點，雲端排程讀 tenq_queue.json（2026-12-10）
            from wsb.data import tenq as TQ
            try:
                await asyncio.wait_for(TQ.refresh(budget_s=100), 130)   # 追蹤池 ~25%、全市場每日索引與本文其餘
            except Exception as e:  # noqa: BLE001
                log.warning("tenq refresh failed: %s", e if str(e) else type(e).__name__)
            TQ.write_out(out)
        except Exception:  # noqa: BLE001
            log.exception("tenq_queue.json failed")
        try:                                       # 台股季報深度體檢：電腦端掃描的 seed → twq_queue.json，雲端排程讀（2026-12-10）
            from wsb.data import twq as TWQ
            TWQ.write_out(out)
        except Exception:  # noqa: BLE001
            log.exception("twq_queue.json failed")
        try:                                       # 接下來 7 天的大公司財報與總經事件（給口播用，2026-11-16）
            (out / "upcoming.json").write_text(json.dumps(SEVT.upcoming(eng), ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            log.exception("upcoming.json failed")
        try:                                       # 美股財報日曆給雲端排程（Nasdaq 擋程式後改從本站讀，2026-12-21）
            from tools import site_earn_cal as SEC_CAL
            SEC_CAL.write(out, eng)
        except Exception:  # noqa: BLE001
            log.exception("earn_cal.json failed")
        try:                                       # 總經儀表數字（美國、美債、亞洲）給口播引用，2026-11-21
            from tools import site_macro_dash as SMD
            (out / "macro_dash.json").write_text(json.dumps(SMD.public(eng), ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            log.exception("macro_dash.json failed")
        SMI.write_json(out, eng)                   # 一個月預判的成績與偏差（routine 下判斷前先讀），2026-12-08
        try:                                       # 總經全貌（九個面向、階段、矛盾）給口播與預判引用，2026-11-28
            from tools import site_macro_map as SMMJ
            if not SMMJ.LAST:                      # 11-28: this step runs before the pages are rendered
                from wsb.analytics import macro_map as MMJ
                SMMJ.LAST.update(MMJ.build(eng.fred, eng.market, extras=SMMJ.extras(eng)))
            (out / "macro_map.json").write_text(json.dumps(SMMJ.LAST, ensure_ascii=False,   # numpy scalars (11-28: numpy bool)
                                                         default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
        except Exception:  # noqa: BLE001
            log.exception("macro_map.json failed")
        try:                                       # 各國危機雷達：燈號、原因與警報清單（給推播程式和口播用）
            from wsb.data import country_risk as CRD
            cv = getattr(eng, "_country_risk", None) or CRD.view(eng)
            (out / "country_risk.json").write_text(json.dumps(CRD.public(cv), ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            log.exception("country_risk.json failed")
        from wsb.analytics import news_impact as NI           # 影響估算：大盤權重、最常一起動的美股、台股隔天連動
        try:
            spy = await asyncio.wait_for(NI.spy_weights(), 70)
        except Exception:  # noqa: BLE001
            log.exception("SPY weights failed")
            spy = {}
        (out / "impact_map.json").write_text(json.dumps(NI.build(eng, sw["ciks"], spy), ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("sec watch list failed")
    try:                                           # 緊急加班車：市場異常大動 → workflow 叫醒加班口播
        from wsb.analytics import breaking as BRK
        (out / "breaking.json").write_text(json.dumps(BRK.build(eng), ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("breaking check failed")
    try:                                           # 當沖情報的公開資料（掃描、時光機機率、回測、眾議員交易），2026-12-13
        from wsb.daytrade import public as DTP
        DTP.write_out(out, DTP.load(), SDTR._congress())
    except Exception:  # noqa: BLE001
        log.exception("daytrade.json failed")
    try:                                           # 台股規則 v1 紙上交易：每筆紙上成交（給推播程式 tools/sec_push.py）
        from tools import tw_paper as TWP
        (out / "tw_paper.json").write_text(json.dumps(TWP.public(), ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("tw_paper.json failed")
    try:                                           # 招股書財務（給雲端口播與讀者）：申請中的美股 IPO 與程式讀出的季增／年增
        (out / "ipo_fin.json").write_text(json.dumps(ipo_fin_public(getattr(eng, "ipo", None)), ensure_ascii=False, default=str), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("ipo_fin.json failed")
    (out / "alerts.json").write_text(json.dumps(getattr(eng, "web_alerts", None) or {"ts": 0, "items": []}, ensure_ascii=False), encoding="utf-8")
    (out / "data.json").write_text(json.dumps(snapshot(eng), ensure_ascii=False, default=str, indent=1), encoding="utf-8")
    (out / ".nojekyll").write_text("")
    write_pwa(out)
    from wsb.analytics import fullscan as FS
    (out / "market").mkdir(exist_ok=True)
    try:                                   # 我的持股「重新整理行情」: the newest quotes + FX without reloading the page
        from tools import site_portfolio as SPF
        (out / "market" / "quotes.json").write_text(json.dumps(
            {"q": SPF._quotes(eng), "fx": SPF._fx(eng),
             "built": datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M")}, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("quotes.json failed")
    try:                                   # 台灣每月筆記排程讀這份（它的雲端環境連不到央行／國發會／櫃買／北市）
        from wsb.data import twmacro as TWMD
        us = None
        try:
            ser = eng.fred.get("DGS10")
            if ser is not None and len(ser):
                m = ser.dropna().resample("ME").mean()
                us = [[i.strftime("%Y-%m"), round(float(v), 3)] for i, v in m.items()]
        except Exception:  # noqa: BLE001
            us = None
        (out / "market" / "tw_inputs.json").write_text(json.dumps(TWMD.public_inputs(us10y=us), ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        log.exception("tw_inputs.json failed")
    for mk in ("us", "tw", "hk", "jp"):
        published = FS.published(mk)
        if published:
            (out / "market" / f"{mk}.json").write_text(json.dumps(published, ensure_ascii=False), encoding="utf-8")
    try:                                   # 財報走向判斷：全部名單（美股／台股／港股）
        SSC.publish(out / "market")
    except Exception:  # noqa: BLE001
        log.exception("fund trend lists failed")
    try:                                   # 財報解讀總表: loaded only when opened
        SAF.publish(out / "market")
        try:
            STQA.publish(out / "market")                # 11-27: every listed company's quarter, loaded when opened
        except Exception as e:  # noqa: BLE001
            log.warning("tw quarter list failed: %s", e)
    except Exception:  # noqa: BLE001
        log.exception("earnings reads list failed")
    for src, name in ((TE.OUT_US, "ustech.json"), (TE.OUT_TW, "twrev.json"), (GR.OUT_US, "growth_us.json"), (GR.OUT_TW, "growth_tw.json")):
        if src.exists():
            (out / "market" / name).write_text(GR.clean_text(src.read_text(encoding="utf-8")), encoding="utf-8")
    if asia_task is not None:
        try:
            await asia_task
        except Exception:
            log.exception("HK/JP update failed, retaining last snapshot")
    from tools import site_company
    from wsb.config import DATA_DIR as public_cache
    site_company.publish(out, getattr(eng, "scores", None), getattr(getattr(eng, "stocknews", None), "items", {}),
                         cache=public_cache if snapdir is not None else None)
    if snapdir is not None:
        try:
            w = update_snapshots(eng, snapdir, out, ai_text)
            log.info("time machine: %s", f"new snapshot {w.name}" if w else "no new snapshot this run")
        except Exception:  # noqa: BLE001
            log.exception("snapshot update failed")
        try:                               # 今天 vs 昨天: only the published build writes the row (a test build must not)
            SCG.record(eng)
        except Exception:  # noqa: BLE001
            log.exception("daily change row failed")
    return out / "index.html"


def _run(coro):
    """asyncio.run(), except that a stuck executor thread (a hung yfinance / HTTP call) can't block the shutdown forever:
    the default executor gets 30 s to drain, then we move on (main() exits with os._exit, so no thread is joined)."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        try:
            pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
            for t in pending:
                t.cancel()
            if pending:
                loop.run_until_complete(asyncio.wait(pending, timeout=10))
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.run_until_complete(asyncio.wait_for(loop.shutdown_default_executor(), 30))
        except Exception as e:  # noqa: BLE001
            log.warning("event-loop shutdown incomplete (%s): leftover threads are abandoned", type(e).__name__)
        finally:
            asyncio.set_event_loop(None)
            loop.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--no-ai", action="store_true")
    ap.add_argument("--snapdir", default="", help="folder holding the daily time-machine snapshots (data branch checkout)")
    ap.add_argument("--fullmarket", action="store_true", help="refresh + scan the whole-market lists (US/TW/HK) within a time budget")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from wsb.health import mask_logs
    mask_logs()                                    # the build log is public
    t0 = time.time()
    p = _run(build(Path(a.out), use_ai=not a.no_ai, snapdir=Path(a.snapdir) if a.snapdir else None, fullmarket=a.fullmarket))
    print(f"wrote {p} ({p.stat().st_size / 1024:.0f} KB) in {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    try:
        rc = main()
    except SystemExit as e:                                      # argparse --help / usage errors
        rc = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except BaseException:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        rc = 1
    # Leftover executor threads (yfinance / HTTP pools) can keep the interpreter from exiting after the site is written,
    # which would let the Actions job run into its timeout and skip the deploy: flush and leave right away.
    sys.stdout.flush()
    sys.stderr.flush()
    logging.shutdown()
    os._exit(rc)
