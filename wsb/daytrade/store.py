"""工作資料夾與設定：倉庫根目錄的 trader/global/（.gitignore 已排除，裡面是交易計畫、委託、成交，屬於私人資料）。
可用環境變數 WSB_TRADER_DIR 改位置（測試用）。"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict

from . import markets as M

REPO = Path(__file__).resolve().parents[3]

DEFAULTS: Dict[str, Any] = {
    "paper": True,                 # 模擬單；改成 false 也還要每筆親口確認（第三步的券商橋接）
    "kgi_env": "test",             # 凱基：test＝測試主機（不會成交真錢）；live＝正式。只有 paper 為 false 才會用到
    "kgi": {"broker_id": "", "account": ""},   # 分公司代號、帳號（也可放在 kgi_config.json）
    "allow_short": False,
    "or_minutes": 15,              # 開盤區間幾分鐘
    "markets": {
        "tw": {"budget": 300000, "max_loss_per_trade": 3000, "max_daily_loss": 9000, "max_trades_per_day": 3,
               "max_position_pct": 80, "min_reward_risk": 1.0, "odd_lot": False, "commission_discount": 1.0, "min_fee": 20},
        "hk": {"budget": 80000, "max_loss_per_trade": 800, "max_daily_loss": 2400, "max_trades_per_day": 3,
               "max_position_pct": 80, "min_reward_risk": 1.0, "commission_pct": 0.03, "min_commission": 3, "lots": {}},
        "jp": {"budget": 1500000, "max_loss_per_trade": 15000, "max_daily_loss": 45000, "max_trades_per_day": 3,
               "max_position_pct": 80, "min_reward_risk": 1.0, "commission_pct": 0.0, "min_commission": 0},
        "us": {"budget": 5000, "max_loss_per_trade": 50, "max_daily_loss": 150, "max_trades_per_day": 3,
               "max_position_pct": 75, "min_reward_risk": 1.0, "commission_per_order": 0.0},
    },
}


def root() -> Path:
    p = Path(os.environ.get("WSB_TRADER_DIR") or REPO / "trader" / "global")
    p.mkdir(parents=True, exist_ok=True)
    return p


def path(name: str) -> Path:
    return root() / name


def read(name: str, default: Any = None) -> Any:
    try:
        return json.loads(path(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def write(name: str, obj: Any) -> Path:
    p = path(name)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)
    return p


def _merge(a: Dict, b: Dict) -> Dict:
    out = copy.deepcopy(a)
    for k, v in (b or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def config() -> Dict:
    return _merge(DEFAULTS, read("config.json", {}) or {})


def mcfg(mk: str, cfg: Dict = None) -> Dict:
    c = cfg or config()
    return {**{k: v for k, v in c.items() if k != "markets"}, **(c.get("markets") or {}).get(M.get(mk).key, {})}


def init_config() -> Path:
    p = path("config.json")
    if not p.exists():
        write("config.json", DEFAULTS)
    return p


def hk_lots() -> Dict[str, int]:
    """Board lots from the site's HKEX list cache (wsb/data/fullmarket.py keeps 'lot' since 2026-12-13)."""
    try:
        from ..config import DATA_DIR
        d = json.loads((DATA_DIR / "fullmarket_lists.json").read_text(encoding="utf-8"))
        return {r["sym"]: int(r["lot"]) for r in (d.get("markets") or {}).get("hk") or [] if r.get("lot")}
    except Exception:  # noqa: BLE001
        return {}
