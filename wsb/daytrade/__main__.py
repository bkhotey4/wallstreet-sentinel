"""當沖工具包（美股、台股、港股、日股）的指令介面。在 wallstreet_bot 資料夾執行：

  python -m wsb.daytrade init                                  # 建立 trader/global/config.json（預算、每筆最大虧損…）
  python -m wsb.daytrade scan orb --mk tw                      # 盤中：開盤區間突破
  python -m wsb.daytrade scan daily --mk jp                    # 盤前：20 日新高帶量、超跌
  python -m wsb.daytrade entry 2330 --mk tw                    # 這檔現在：等待／觸發／過期
  python -m wsb.daytrade plan 0700 --mk hk --stop or-mid --target 1   # 出場計畫 → plan.json
  python -m wsb.daytrade tm                                    # 時光機：1 萬次重演＋歷史
  python -m wsb.daytrade size                                  # 算股數 → orders.json
  python -m wsb.daytrade risk                                  # 風控 PASS／BLOCK → risk.json
  python -m wsb.daytrade ticket show                           # 委託單白話版
  python -m wsb.daytrade ticket approve <編號> --reply "是"      # 你親口確認（模擬模式就記模擬成交）
  python -m wsb.daytrade watch                                 # 盯盤：停損、停利、收盤前平倉（模擬記帳；台股真單送凱基）
  python -m wsb.daytrade ticket close <編號> --price 1010      # 記平倉（算含成本的損益；也用來更正成交價）
  python -m wsb.daytrade ticket pnl                            # 今天各市場已實現損益
  python -m wsb.daytrade page --open                           # 私人當沖頁（trader/global/dashboard.html）
  python -m wsb.daytrade review [--since 2026-12-01]           # 績效檢討：依市場、策略、時段、方向、出場原因
  python -m wsb.daytrade push                                  # 立刻上傳私人頁到登入保護的 /me/trader（要 TRADER_PUSH_KEY）
加 --json 輸出原始資料。不是投資建議。"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from wsb.daytrade import markets as M  # noqa: E402
from wsb.daytrade import orders as O  # noqa: E402
from wsb.daytrade import plan as P  # noqa: E402
from wsb.daytrade import scan as SC  # noqa: E402
from wsb.daytrade import store as S  # noqa: E402
from wsb.daytrade import timemachine as TM  # noqa: E402


def out(obj, text: str, as_json: bool) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2) if as_json else text)


def _mk(a, sym=None) -> str:
    return M.get(a.mk).key if getattr(a, "mk", None) else M.market_of(sym or "")


def cmd_scan(a):
    mk = M.get(a.mk).key
    cfg = S.config()
    syms = {M.normalize(s, mk): s for s in a.symbols.split(",")} if a.symbols else SC.universe(mk, a.top)
    if a.kind == "orb":
        r = SC.orb(mk, syms, int(cfg.get("or_minutes", 15)), bool(cfg.get("allow_short")))
        S.write(f"scan_{mk}.json", r)
        lines = [f"{M.get(mk).zh}開盤區間突破（{r['at']}，掃了 {r['scanned']}/{r['of']} 檔）："]
        lines += [f"・{h['sym']} {h['name']}：{h['date'][5:].replace('-', '/')} {h['time']} {'站上' if h['side'] == 'buy' else '跌破'}區間 {h['or_lo']:g}–{h['or_hi']:g}，"
                  f"收 {h['entry']:g}（{h['edge_pct']:+.2f}%），量能 {h['rvol'] or '—'} 倍" for h in r["hits"][:30]]
        out(r, "\n".join(lines if r["hits"] else lines + ["・目前沒有"]), a.json)
    else:
        r = SC.daily(mk, syms if a.symbols else None)
        lines = [f"{M.get(mk).zh}日線型態（{r.get('date', '')}）：{r.get('why', '')}",
                 "創 20 日新高帶量：" + ("、".join(f"{x['sym']} {x['name']}（量 {x['vol_x']} 倍）" for x in r["breakout"][:20]) or "沒有"),
                 "200 日線上的超跌：" + ("、".join(f"{x['sym']} {x['name']}（RSI2 {x['rsi2']}）" for x in r["oversold"][:20]) or "沒有")]
        out(r, "\n".join(lines), a.json)


def cmd_entry(a):
    mk = _mk(a, a.sym)
    sym = M.normalize(a.sym, mk)
    cfg = S.config()
    r = P.check(sym, mk, int(cfg.get("or_minutes", 15)), bool(cfg.get("allow_short")))
    zh = {"triggered": "觸發", "waiting": "等待", "expired": "過期", "no-data": "沒有資料"}.get(r["status"], r["status"])
    t = f"{sym}（{r.get('date', '')}）：{zh}"
    if r["status"] == "triggered":
        t += f"，{r['time']} 收 {r['entry']:g} {'站上' if r['side'] == 'buy' else '跌破'}開盤區間 {r['range']['lo']:g}–{r['range']['hi']:g}"
    elif r.get("why"):
        t += f"，{r['why']}"
    out(r, t, a.json)


def cmd_plan(a):
    mk = _mk(a, a.sym)
    sym = M.normalize(a.sym, mk)
    cfg = S.config()
    chk = P.check(sym, mk, int(cfg.get("or_minutes", 15)), bool(cfg.get("allow_short")))
    pl = P.make_plan(chk, a.stop, a.target, a.stop_pct, a.flat_by, a.strategy)
    S.write("plan.json", pl)
    t = (f"{sym} 出場計畫：{'買進' if pl['side'] == 'buy' else '放空'} {pl['entry']:g}，停損 {pl['stop']:g}（每股風險 {pl['risk_per_share']:g}），"
         f"停利 {pl['target']:g}（{pl['target_r']}R），{pl['flat_by']} 前平倉" + "".join(f"\n・{n}" for n in pl["notes"]))
    out(pl, t, a.json)


def cmd_tm(a):
    pl = S.read("plan.json")
    if not pl:
        sys.exit("先跑 plan")
    r = TM.run(pl, a.replays, a.seed, cfg=S.mcfg(pl["mk"]))
    S.write("timemachine.json", r)
    s, h = r["sim"], r["history"]
    t = (f"時光機 {pl['sym']}（{s['replays']:,} 次、種子 {s['seed']}、用過去 {s['days']} 個完整交易日）：\n"
         f"・先到停利 {s['target']:.1%}、先到停損 {s['stop']:.1%}、平倉時都沒碰到 {s['neither']:.1%}；平均 {s['avg_r']:+.2f}R，"
         f"扣來回成本（約 {r['cost_r']:.2f}R）後 {s['avg_r_net']:+.2f}R\n"
         f"・平倉時價格：中位數 {s['p50']:g}，5%–95% 落在 {s['p5']:g}–{s['p95']:g}\n"
         f"・歷史：同規則過去觸發 {h['fired']} 次，停利 {h['target']}、停損 {h['stop']}、都沒碰到 {h['neither']}"
         + (f"，平均扣成本後 {h['avg_r_net']:+.2f}R" if h["avg_r_net"] is not None else "") +
         f"\n・結論：{TM.verdict(r)}。模擬，不是預測。")
    out(r, t, a.json)


def cmd_size(a):
    pl = S.read("plan.json")
    if not pl:
        sys.exit("先跑 plan")
    o = O.size(pl, S.config(), S.hk_lots())
    orders = [x for x in S.read("orders.json", []) or [] if x["fp"] != o["fp"]] + [o]
    S.write("orders.json", orders)
    out(o, f"[{o['fp']}]\n" + O.ticket_text(o), a.json)


def cmd_risk(a):
    orders = S.read("orders.json", []) or []
    risk = S.read("risk.json", {}) or {}
    cfg = S.config()
    lines, res = [], []
    for o in orders:
        if any(x["fp"] == o["fp"] for x in O.fills()):
            continue
        r = O.check(o, cfg)
        risk[o["fp"]] = r
        res.append(r)
        bad = [x for x in r["checks"] if not x["ok"]]
        lines.append(f"[{o['fp']}] {o['sym']}：{r['verdict']}" + ("" if not bad else "｜" + "；".join(f"{x['check']}：{x['why']}" for x in bad)))
    S.write("risk.json", risk)
    out(res, "\n".join(lines) or "沒有待檢查的委託單", a.json)


def cmd_ticket(a):
    orders = S.read("orders.json", []) or []
    risk = S.read("risk.json", {}) or {}
    cfg = S.config()
    if a.action == "show":
        txt = []
        done = {f["fp"] for f in O.fills() if f["kind"] == "open"}
        for o in orders:
            r = risk.get(o["fp"])
            state = "已進場" if o["fp"] in done else "READY（等你確認）" if r and r["verdict"] == "PASS" else "未通過風控／未檢查"
            txt.append(f"[{o['fp']}] {state}\n" + O.ticket_text(o, r))
        mode = "模擬模式：確認後只記模擬成交，不會送到券商。" if cfg.get("paper", True) else "真單模式：確認後送券商（第三步接上前，請自己在券商下單後用 fill 記錄）。"
        out(orders, "\n\n".join(txt + [mode]) if txt else "沒有委託單", a.json)
    elif a.action == "approve":
        r = O.approve(a.fp, a.reply, cfg)
        ap_ = r["approval"]
        tail = ("模擬成交已記錄。" if ap_["paper"] else
                f"已送到凱基（{'正式' if cfg.get('kgi_env') == 'live' else '測試'}主機），請到凱基 App 確認成交；接著執行 watch 盯停損停利。"
                if ap_.get("routed") else f"{ap_.get('manual')}。")
        out(r, f"已記下你的確認「{ap_['reply']}」（{ap_['at']}）。" + tail, a.json)
    elif a.action in ("close", "fill"):
        o = next((x for x in orders if x["fp"] == a.fp), None)
        if not o:
            sys.exit(f"找不到委託單 {a.fp}")
        at = datetime.now(ZoneInfo(M.get(o["mk"]).tz)).isoformat(timespec="seconds")
        f = O.record("close" if a.action == "close" else "open", o, a.price, a.qty or o["qty"], at, paper=bool(cfg.get("paper", True)), cfg=cfg,
                     why="manual" if a.action == "close" else None)
        out(f, f"已記錄：{f['kind']} {f['sym']} {f['qty']:,} 股 @ {f['price']:g}" + (f"，損益 {f['pnl']:+,.0f} {o['currency']}（含成本）" if "pnl" in f else ""), a.json)
    elif a.action == "pnl":
        rows = []
        for k, m in M.MARKETS.items():
            d = datetime.now(ZoneInfo(m.tz)).date().isoformat()
            z = O.realized(k, d)
            rows.append({"mk": k, "date": d, **z})
        out(rows, "\n".join(f"{M.get(r['mk']).zh} {r['date']}：進場 {r['trades']} 筆，已實現 {r['pnl']:+,.0f} {M.get(r['mk']).currency}" for r in rows), a.json)


def cmd_page(a):
    from wsb.daytrade import page as PG
    p = PG.build()
    print(f"私人當沖頁：{p}")
    if a.open:
        import webbrowser
        webbrowser.open(Path(p).as_uri())


def cmd_review(a):
    from wsb.daytrade import review as RV
    rv = RV.review(since=a.since)
    out(rv, RV.text(rv), a.json)


def cmd_push(a):
    from wsb.daytrade import cloud as CL
    r = CL.push(force=True)
    print(r.get("msg"))


def cmd_watch(a):
    from wsb.daytrade import watch as W
    if a.once:
        acts = W.step()
        out(acts, "\n".join(f"{x['sym']}：{x['why']}" for x in acts) or "沒有需要出場的部位", a.json)
    else:
        W.run(a.every)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m wsb.daytrade", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    s = sub.add_parser("scan")
    s.add_argument("kind", choices=["orb", "daily"])
    s.add_argument("--mk", required=True)
    s.add_argument("--symbols", default="")
    s.add_argument("--top", type=int, default=150)
    for name in ("entry", "plan"):
        p = sub.add_parser(name)
        p.add_argument("sym")
        p.add_argument("--mk")
        if name == "plan":
            p.add_argument("--stop", default="or-mid", choices=["or-mid", "or-low", "pct"])
            p.add_argument("--stop-pct", type=float, default=1.0)
            p.add_argument("--target", type=float, default=1.0)
            p.add_argument("--flat-by")
            p.add_argument("--strategy", default="orb", help="記在單上給績效檢討分組用（orb、daily-breakout、oversold…）")
    t = sub.add_parser("tm")
    t.add_argument("--replays", type=int, default=10000)
    t.add_argument("--seed", type=int, default=19)
    pg = sub.add_parser("page")
    pg.add_argument("--open", action="store_true")
    w = sub.add_parser("watch")
    w.add_argument("--every", type=int, default=20)
    w.add_argument("--once", action="store_true")
    rv = sub.add_parser("review")
    rv.add_argument("--since", help="只看這天以後（YYYY-MM-DD）")
    sub.add_parser("push")
    sub.add_parser("size")
    sub.add_parser("risk")
    k = sub.add_parser("ticket")
    k.add_argument("action", choices=["show", "approve", "close", "fill", "pnl"])
    k.add_argument("fp", nargs="?")
    k.add_argument("--reply", default="")
    k.add_argument("--price", type=float)
    k.add_argument("--qty", type=int)
    a = ap.parse_args(argv)
    for x in ("json",):
        setattr(a, x, getattr(a, x, False))
    try:
        if a.cmd == "init":
            print(f"設定檔：{S.init_config()}（預設模擬單；請改預算與每筆最大虧損）")
        else:
            {"scan": cmd_scan, "entry": cmd_entry, "plan": cmd_plan, "tm": cmd_tm, "size": cmd_size, "risk": cmd_risk,
             "ticket": cmd_ticket, "watch": cmd_watch, "page": cmd_page, "review": cmd_review, "push": cmd_push}[a.cmd](a)
            if a.cmd not in ("page", "watch", "review", "push"):
                try:
                    from wsb.daytrade import page as PG
                    PG.build()
                except Exception:  # noqa: BLE001   (the page never blocks a command)
                    pass
    except ValueError as e:
        sys.exit(f"✋ {e}")


if __name__ == "__main__":
    main()
