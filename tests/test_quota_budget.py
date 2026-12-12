"""Claude 額度預算＋自動降級（tools/quota_budget.py）：cron 次數、校準、分層暫停、只恢復自己暫停的、額度失敗觸發緊急、網站區塊。"""
from __future__ import annotations

from datetime import datetime, timezone


def T(i, name, cron, mins, enabled=True, created="2026-11-01T00:00:00Z", updated="2026-11-01T00:00:00Z", status="ROUTINE_RUN_STATUS_SUCCEEDED",
      fired="2026-12-07T10:00:00Z", reason="ROUTINE_RUN_FAILURE_REASON_UNSPECIFIED"):
    end = datetime.fromisoformat(fired.replace("Z", "+00:00")).timestamp() + mins * 60
    return {"id": f"trig_{i}", "name": name, "cron_expression": cron, "enabled": enabled, "created_at": created, "updated_at": updated,
            "last_run": {"status": status, "fired_at": fired, "failure_reason": reason,
                         "finished_at": datetime.fromtimestamp(end, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}}


def main() -> None:
    from tools import quota_budget as Q
    from tools import site_routines as SR

    f = Q.fires_per_week
    assert abs(f("0 12 * * 1-5") - 5) < 0.05 and abs(f("30 2-23/3 * * *") - 56) < 0.1 and abs(f("0 13,15,17,19,21,22 * * 1-5") - 30) < 0.2
    assert abs(f("CRON_TZ=Asia/Taipei 20 16 * * 1-5") - 5) < 0.05 and abs(f("0 1 3 * *") - 12 / (365 / 7)) < 1e-6
    assert 0 < f("30 13 29,30 10 *") < 0.05 and f(None) == 0 and f("bad") == 0
    assert abs(f("54 */3 * * *") - 56) < 0.1 and abs(f("0 2 * * 6") - 1) < 0.05 and abs(f("0 4 * * 0,7") - 1) < 0.05

    now = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)
    snap = [T(1, "WallStreet Sentinel 美股時段快報", "0 13,15,17,19,21,22 * * 1-5", 2.0),                    # core 60/wk
            T(2, "每日覆蓋盤點", "30 2-23/3 * * *", 1.0),                                          # pausable 56
            T(3, "每週產業分析筆記", "0 2 * * 6", 1.0),                                                         # pausable 1
            T(4, "WallStreet Sentinel 每日學習筆記", "40 23 * * *", 3.0),                                       # normal 21
            T(5, "WordWar 軍事新聞深度分析", "30 11,23 * * *", 5.0),                                           # other 70
            T(6, "財報判讀補寫（台港）", "30 1-23/6 * * *", 1.0, enabled=False, updated="2026-11-16T14:38:30Z"),   # off before → not wanted
            T(7, "總經口播稿（晚班）", "0 12 * * 1-5", 3.0, enabled=False, updated="2026-12-07T17:19:04Z"),        # off after the week: counted in calib
            T(8, "一次性提醒", None, 1.0)]
    cfg = {"budget_min_week": None}
    # 校準：11/24 那週開著的 = 1,2,3,4,5,7（6 在 11/16 已關）；一週 60+56+1+21+70+15 = 223，6.46 天用完 → 223 × 6.4583 / 7
    b = Q.calibrate(snap, {**Q.DEFAULT, **cfg})
    assert abs(b - 223 * (6 * 24 + 11) / 24 / 7) < 0.5, b

    p = Q.plan(snap, cfg, {}, now)
    assert p["budget_src"] == "11/24 那週推估" and abs(p["est_min_week"] - 208) < 0.6, p["est_min_week"]     # 1,2,3,4,5 wanted
    assert p["level"] == "tight" and {a["id"] for a in p["actions"]} == {"trig_2", "trig_3", "trig_4"}       # 208/205.8 ≥ 90%
    assert all(a["enable"] is False for a in p["actions"]) and "trig_1" not in p["paused"] and "trig_5" not in p["paused"]

    # 設定預算 → 省電：只停可暫停層
    p = Q.plan(snap, {"budget_min_week": 250}, {}, now)
    assert p["level"] == "save" and {a["id"] for a in p["actions"]} == {"trig_2", "trig_3"}, p["actions"]
    # 套用之後：估算仍算「想開著的」，不會一暫停就恢復
    snap2 = [dict(t, enabled=False) if t["id"] in ("trig_2", "trig_3") else t for t in snap]
    p2 = Q.plan(snap2, {"budget_min_week": 250}, {"paused": p["paused"]}, now)
    assert p2["level"] == "save" and p2["actions"] == [] and set(p2["paused"]) == {"trig_2", "trig_3"}
    # 預算放寬 → 恢復自己暫停的；使用者自己關掉的（7）不會被打開
    p3 = Q.plan(snap2, {"budget_min_week": 1000}, {"paused": p2["paused"]}, now)
    assert p3["level"] == "normal" and {(a["id"], a["enable"]) for a in p3["actions"]} == {("trig_2", True), ("trig_3", True)}
    assert p3["paused"] == []

    # 額度失敗 ≥ 2 → 緊急到下次每週重置（週三 01:00Z），即使估算很低
    bad = snap + [T(9, "每日深度研判", "10 22 * * 1-5", 1.0, status="ROUTINE_RUN_STATUS_FAILED", fired="2026-12-08T01:30:00Z",
                    reason="ROUTINE_RUN_FAILURE_REASON_RATE_LIMITED"),
                  T(10, "財報前瞻", "0 12 * * *", 1.0, status="ROUTINE_RUN_STATUS_FAILED", fired="2026-12-08T02:00:00Z",
                    reason="ROUTINE_RUN_FAILURE_REASON_USAGE_LIMIT")]
    p4 = Q.plan(bad, {"budget_min_week": 5000}, {}, now)
    assert p4["level"] == "tight" and p4["tight_until"] == "2026-12-09T01:00:00Z" and p4["quota_fails_24h"] == 2
    assert not any(a["id"] in ("trig_1", "trig_5", "trig_9", "trig_10") for a in p4["actions"])
    p5 = Q.plan(snap, {"budget_min_week": 5000}, {"tight_until": p4["tight_until"], "paused": p4["paused"]},
                datetime(2026, 12, 9, 2, 0, tzinfo=timezone.utc))
    assert p5["level"] == "normal" and all(a["enable"] for a in p5["actions"]) and p5["paused"] == []

    # 12-11: the condensed routines are core — never paused, and one paused earlier is switched back on
    names = ("總經口播早班＋每日深度研判＋美股時段快報盤後", "每日總經口播稿（午班）", "債市深度判讀", "WallStreet Sentinel 獨立 AI 觀察員（每交易日一次）",
             "財報後白話解讀（美股／台股／港股）", "每日總經口播稿（掃描班，平日盤前與盤中，沒有變動不寫）")
    core = [T(20 + i, n, "0 1 * * *", 9.0, enabled=i != 5) for i, n in enumerate(names)]
    for c in (Q.DEFAULT, Q.load_cfg()):
        p6 = Q.plan(core, {**c, "budget_min_week": 10}, {"paused": ["trig_25"]}, now)
        assert p6["level"] == "tight" and [(a["id"], a["enable"]) for a in p6["actions"]] == [("trig_25", True)] and p6["paused"] == [], p6["actions"]

    # 網站區塊
    h = SR.quota_block(p)
    assert "Claude 額度（估算）" in h and "省電" in h and "覆蓋盤點" in h and "其他專案" in h
    assert SR.quota_block(None) == "" and SR.quota_block({"rows": []}) == ""
    print("test_quota_budget ok")


if __name__ == "__main__":
    main()
