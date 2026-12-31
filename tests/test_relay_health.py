"""sys_health.relay_issues: the PC relay's failure or stop reaches the owner (11-30: a rebase conflict was silent)."""
from tools import relay_push as RP
from tools import sys_health as S

NOW = 1_800_000_000.0


def test_error_flagged():
    st = {"running": False, "last": {"ts": NOW - 600, "error": "git rebase -q origin/main: error: could not apply"}}
    out = S.relay_issues(st, NOW)
    assert len(out) == 1 and out[0]["key"] == "relay_err" and "接力上傳失敗" in out[0]["text"]


def test_ok_quiet():
    assert S.relay_issues({"running": False, "last": {"ts": NOW - 3600, "pushed": 3}}, NOW) == []
    assert S.relay_issues({}, NOW) == []


def test_overnight_gap_quiet_but_long_stop_flagged():
    assert S.relay_issues({"running": False, "last": {"ts": NOW - 8 * 3600}}, NOW) == []
    out = S.relay_issues({"running": False, "last": {"ts": NOW - 13 * 3600}}, NOW)
    assert out and out[0]["key"] == "relay_stale"
    assert S.relay_issues({"running": True, "last": {"ts": NOW - 13 * 3600}}, NOW) == []


def test_single_source_failure_flagged():
    """12-02: memspot_err / corp.error inside an otherwise good run."""
    last = {"ts": NOW - 600, "seeds": {"rev": {"fetched": "x"}, "corp": {"error": "SSLError handshake"},
                                       "memspot": 5, "memspot_err": "2026-12-02 09:05 RuntimeError: Event loop is closed"}}
    out = S.relay_issues({"running": False, "last": last}, NOW)
    assert sorted(x["key"] for x in out) == ["relay_src_corp", "relay_src_memspot"]
    assert S.relay_issues({"running": False, "last": {"ts": NOW - 600, "seeds": {"rev": {"fetched": "x"}, "etf": 5}}}, NOW) == []


def test_old_seed_flagged(tmp=None):
    """12-31: port_la_seed.json kept its 12-05 read time for 25 days while the log only counted its months."""
    import json
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / "port_la_seed.json").write_text(json.dumps({"ts": NOW - 25 * 86400, "m": {}}), encoding="utf-8")
        (Path(t) / "freight_seed.json").write_text(json.dumps({"ts": NOW - 3600}), encoding="utf-8")
        got = RP.old_seeds(Path(t), NOW)
    assert list(got) == ["port_la"] and "25 天前" in got["port_la"], got
    out = S.relay_source_issues({"seeds": {"port_la": 94, "port_la_err": got["port_la"]}})
    assert out[0]["key"] == "relay_src_port_la"


def test_prepare_aborts_leftover_rebase():
    import inspect
    src = inspect.getsource(RP.prepare)
    assert src.index('"rebase", "--abort"') < src.index('"reset"')
    assert '"-X", "theirs"' in inspect.getsource(RP.run)


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
    print("ok")
