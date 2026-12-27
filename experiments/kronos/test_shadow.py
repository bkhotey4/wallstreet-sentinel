"""Daily shadow export and git relay tests. All pushes target a disposable local repository."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import daily
import publish as pub
from shadow_panel import candle_chart
from report import table


class ShadowPublishTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.fixture = self.root / "fixture"
        self.fixture.mkdir()
        for f in pub.FILES:
            shutil.copyfile(pub.KS.PUBLISHED / f, self.fixture / f)

    def test_commit_only_allowlisted_files_skip_unchanged_and_refuse_rollback(self):
        repo = self.root / "remote.git"
        repo.mkdir()
        pub.git(repo, "init", "--quiet", "--bare", "--initial-branch=main")
        pub.git(repo, "config", "uploadpack.allowFilter", "true")
        remote = repo.resolve().as_uri()  # use real Git transport and partial clone, even for a local fixture
        seed = self.root / "seed"
        seed.mkdir()
        pub.git(seed, "init", "--quiet", "--initial-branch=main")
        shutil.copytree(self.fixture, seed / pub.DIR)
        (seed / "keep.txt").write_text("unrelated data")
        pub.git(seed, "add", "--", pub.DIR.as_posix(), "keep.txt")
        with patch.dict(os.environ, GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.invalid",
                        GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.invalid"):
            pub.git(seed, "commit", "--quiet", "-m", "initial fixture")
            pub.git(seed, "push", "--quiet", str(repo), "HEAD:main")
            before = pub.git(repo, "rev-parse", "HEAD")
            self.assertFalse(pub.publish(self.fixture, remote))
            self.assertEqual(before, pub.git(repo, "rev-parse", "HEAD"))
            (self.fixture / "local.json").write_text("private")
            data = pub.KS.load(self.fixture)
            row = data["markets"]["TWII"]
            old = row["asof"]
            row["asof"] = row["next"]
            # A later synthetic origin, still strictly before the five-session endpoint.
            from datetime import date, timedelta
            row["next"] = (date.fromisoformat(row["asof"]) + timedelta(days=1)).isoformat()
            (self.fixture / "shadow.json").write_text(json.dumps(data), encoding="utf-8")
            page = self.fixture / "report.html"
            page.write_text(page.read_text("utf-8").replace("預測起點 " + old, "預測起點 " + row["asof"], 1), encoding="utf-8")
            self.assertTrue(pub.publish(self.fixture, remote))
            self.assertFalse(pub.publish(self.fixture, remote))
            self.assertEqual(set(pub.git(repo, "diff", "--name-only", before, "HEAD").splitlines()),
                             {(pub.DIR / f).as_posix() for f in ("report.html", "shadow.json")})
            self.assertEqual(pub.git(repo, "show", "HEAD:keep.txt"), "unrelated data")
            with self.assertRaises(ValueError):
                pub.publish(pub.KS.PUBLISHED, remote)

    def test_bad_data_never_reaches_git(self):
        for mode in ("private", "extra", "missing", "empty"):
            with self.subTest(mode=mode), patch("publish.git") as git:
                for f in pub.FILES:
                    shutil.copyfile(pub.KS.PUBLISHED / f, self.fixture / f)
                if mode == "private":
                    p = self.fixture / "report.html"
                    p.write_text("data-private" + p.read_text("utf8"), encoding="utf8")
                elif mode == "empty":
                    (self.fixture / "scores.csv").write_text("")
                else:
                    data = pub.KS.load(self.fixture)
                    if mode == "extra":
                        data["markets"]["GSPC"]["paths"] = []
                    else:
                        del data["markets"]["TWII"]
                    (self.fixture / "shadow.json").write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    pub.publish(self.fixture)
                git.assert_not_called()

    def test_incomplete_market_aborts_publication(self):
        with patch.object(daily, "BASE", self.root), patch.object(daily, "refresh", side_effect=[ValueError("stale"), None]), \
             patch.object(daily, "run") as run, patch("report.build") as build, patch("publish.release") as release:
            with self.assertRaises(RuntimeError):
                daily.main(publish=True)
            run.assert_called_once()
            build.assert_called_once()
            release.assert_not_called()

    def test_candles_have_realistic_order_and_no_fabricated_wicks(self):
        rec = {"symbol": "TWII", "close": 100, "future": [f"2026-12-{n:02d}" for n in range(1, 13)],
               "views": {"kronos": {"med": [.01] * 12}},
               "candles": [[100, 102, 99, 101]] * 11 + [None]}
        chart = candle_chart(rec, table)
        self.assertEqual(chart.count("<g><title>"), 11)
        self.assertIn("2026-12-12</td><td>—", chart)
        rec["candles"][-1] = [100, 100, 99, 101]
        with self.assertRaises(ValueError):
            candle_chart(rec, table)


if __name__ == "__main__":
    unittest.main()
