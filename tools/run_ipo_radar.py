"""美股 IPO 全域預知預警與外溢效應雷達執行器 (Global IPO Early Warning & Ripple Impact CLI)

使用方式：
  python tools/run_ipo_radar.py                   # 掃描當前市場所有 IPO，產出戰報
  python tools/run_ipo_radar.py --alerts          # 檢查是否有新進入 Signal 1 / Signal 2 的警報
  python tools/run_ipo_radar.py --sim-anthropic-1 # 模擬 Anthropic 觸發信號 1 (填入價格區間 $28~$32)
  python tools/run_ipo_radar.py --sim-anthropic-2 # 模擬 Anthropic 觸發信號 2 (定價 $32 敲鐘前夕)
  python tools/run_ipo_radar.py --query ANT       # 搜尋指定標的
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# 加入 wallstreet_bot 到 sys.path
BOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BOT_DIR))

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from wsb.analytics import ipo_radar as IR
from wsb.data import ipo_data as IPD


def main():
    parser = argparse.ArgumentParser(description="美股全域 IPO 預知預警與外溢效應評估雷達")
    parser.add_argument("--alerts", action="store_true", help="檢查是否有新產生的 Signal 1 / Signal 2 警報")
    parser.add_argument("--query", "-q", type=str, default="", help="搜尋公司名稱或代號，如 ANT、Anthropic、CoreWeave")
    parser.add_argument("--sim-anthropic-1", action="store_true", help="模擬測試：Anthropic 填寫 S-1/A 價格區間 ($28~$32，信號 1)")
    parser.add_argument("--sim-anthropic-2", action="store_true", help="模擬測試：Anthropic 官方定價確認 ($32.00，信號 2)")
    parser.add_argument("--save-report", type=str, default="", help="將戰報儲存至指定檔案路徑")
    args = parser.parse_args()

    print("=" * 80)
    print("🚀 全域美股 IPO 預知預警與外溢效應評估系統 (Global IPO Ripple Radar)")
    print("=" * 80)

    raw_data = IPD.load()
    if not raw_data:
        print("❌ 未能載入 earn_ipo.json 資料快取")
        return

    # 模擬測試模式
    if args.sim_anthropic_1 or args.sim_anthropic_2:
        print("\n🧪 【啟動模擬測試模式】...")
        raw_data = copy.deepcopy(raw_data)
        filers = raw_data.setdefault("us", {}).setdefault("filers", {})
        ant = filers.get("2130357")
        if not ant:
            print("❌ 找不到 Anthropic CIK 2130357")
            return

        today_str = date.today().isoformat()
        if args.sim_anthropic_1:
            print("👉 模擬事件：Anthropic 今日於 EDGAR 提交最新 S-1/A 修正案，正式公布預估每股發行價 $28.00 ～ $32.00 美元！")
            ant["cover"]["lo"] = 28.0
            ant["cover"]["hi"] = 32.0
            ant["cover"]["shares"] = 120_000_000
            ant["last"] = today_str
            ant["doc"]["form"] = "S-1/A"
            ant["doc"]["date"] = today_str
        elif args.sim_anthropic_2:
            print("👉 模擬事件：Anthropic 今日美東傍晚提交 424B4 最終招股書，官方發行價定案為 $32.00 美元（上限開出）！")
            ant["priced"] = today_str
            ant["offer"] = 32.0
            ant["offer_shares"] = 120_000_000
            ant["cover"]["lo"] = 28.0
            ant["cover"]["hi"] = 32.0
            ant["doc"]["form"] = "424B4"
            ant["doc"]["date"] = today_str

    # 執行全域掃描
    events = IR.scan_all_ipos(raw_data)
    print(f"📊 掃描完成：共監控 {len(events)} 檔美股申請中／近期上市標的\n")

    if args.query:
        q = args.query.strip().lower()
        events = [e for e in events if q in e.company_name.lower() or (e.symbol and q in e.symbol.lower()) or (e.cik and q in e.cik)]
        print(f"🔍 符合關鍵字 '{args.query}' 的案件共 {len(events)} 筆：\n")

    # 檢查並產出警報
    if args.alerts or args.sim_anthropic_1 or args.sim_anthropic_2:
        print("🔔 正在檢查雙信號狀態機 (Signal 1 / Signal 2)...")
        sim = args.sim_anthropic_1 or args.sim_anthropic_2
        alerts = IR.check_new_alerts(raw_data, force_all=sim, save=not sim)
        print(f"⚡ 共產生 {len(alerts)} 則即時預知警報：\n")
        for a in alerts[:5]:
            print(f"[{a.severity}] {a.title}")
            print(f"警報代碼 (Key): {a.key}")
            print("-" * 60)
            print(a.detail)
            print("=" * 60)

    # 產生全域戰報
    report_text = IR.format_full_radar_report(events, live_only=not args.query)
    print("\n" + report_text)

    # 儲存報表至指定檔案
    if args.save_report:
        p = Path(args.save_report)
        p.write_text(report_text, encoding="utf-8")
        print(f"\n💾 戰情報告已成功儲存至: {p}")


if __name__ == "__main__":
    main()
