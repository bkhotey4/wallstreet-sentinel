"""AI 大買家名單，全站只寫這一份（12-02，backlog #156：原本 capex_link、focus、stability、sector_health、ai_chain 各打一份，成員不同）。

  * CORE：用自己營運現金流支撐 AI 資本支出的大型雲端與甲骨文（算「資本支出 ÷ 營運現金流」只用這組，
    因為新雲端靠借錢蓋機房，混進來會把比率拉成另一種意思）。
  * NEO：新雲端（借錢蓋機房，存活看資金成本與交機速度）。
  * GROUP = CORE + NEO：AI 支出帳本、金融穩定卡、泡沫觀察用的完整名單。
settings.yaml 的 sector_health.ai_ledger 可以覆寫 AI 帳本那張卡的名單，沒寫就用 GROUP。"""
from __future__ import annotations

CORE = ("MSFT", "GOOGL", "AMZN", "META", "ORCL")
NEO = ("CRWV",)
GROUP = CORE + NEO
HYPERSCALERS = tuple(s for s in CORE if s != "ORCL")      # 產業鏈卡把甲骨文和新雲端放同一層
NAMES = {"MSFT": "微軟", "GOOGL": "Alphabet", "AMZN": "亞馬遜", "META": "Meta", "ORCL": "甲骨文", "CRWV": "CoreWeave", "NBIS": "Nebius"}
