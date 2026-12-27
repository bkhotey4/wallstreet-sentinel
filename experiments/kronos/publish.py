"""Publish the three generated Kronos files in one commit, outside both working trees."""
import csv
import os
import shutil
import subprocess
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from shadow_panel import KS

REMOTE = "https://github.com/bkhotey4/wallstreet-sentinel.git"
DIR = Path("experiments/kronos/published")
FILES = ("report.html", "scores.csv", "shadow.json")


def scored(folder):
    with (folder / "scores.csv").open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != "mode asof symbol h due actual predicted hit5 method mae lo hi risk coverage width interval brier".split():
            raise ValueError("Unexpected score columns")
        keys = set()
        for row in reader:
            if (row["mode"] not in ("backtest", "daily") or row["symbol"] not in KS.MARKETS
                    or row["method"] not in ("kronos", "flat", "hist", "vol") or row["h"] not in ("5", "12")
                    or date.fromisoformat(row["asof"]) >= date.fromisoformat(row["due"])):
                raise ValueError("Invalid score")
            for k in "actual predicted hit5 mae lo hi risk coverage width interval brier".split():
                if row[k]:
                    float(row[k])
            key = tuple(row[k] for k in ("mode", "symbol", "asof", "h", "method"))
            if key in keys:
                raise ValueError("Duplicate score")
            keys.add(key)
    if not keys:
        raise ValueError("No scores")
    return keys


def validate(folder):
    data = KS.load(folder)
    if not data:
        raise ValueError("No complete shadow snapshot")
    page = (folder / "report.html").read_text(encoding="utf-8")
    if (any(word in page.lower() for word in ("data-private", "使用者持倉", "持倉總值", "未實現損益", "file://",
                                             "api_key", "discord_token", "data_cache", "webhooks/", "c:\\users"))
            or "正式權重 0%" not in page or not page.endswith("</html>")
            or any(f'預測起點 {m["asof"]}' not in page for m in data["markets"].values())):
        raise ValueError("Unsafe or incomplete report")
    return data["markets"], scored(folder)


def git(repo, *args):
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=180,
                            env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never"))
    if result.returncode:
        raise RuntimeError(f"Git {args[0]} failed ({result.returncode})")
    return result.stdout.decode("utf-8").strip()


def publish(folder, remote=REMOTE):
    markets, keys = validate(folder)
    with TemporaryDirectory(prefix="kronos-release-") as tmp:
        repo = Path(tmp)
        git(repo, "clone", "--quiet", "--depth=1", "--filter=blob:none", "--no-checkout", "--single-branch",
            "--branch", "main", "--no-tags", remote, ".")
        # Materialise only the published directory. No application code runs from this checkout.
        git(repo, "read-tree", "HEAD")
        # On Git for Windows a path checkout can skip lazy downloads in a partial clone.
        # Request the three blobs explicitly before checking out the public files.
        for name in FILES:
            git(repo, "cat-file", "-s", "HEAD:" + (DIR / name).as_posix())
        git(repo, "checkout", "HEAD", "--", DIR.as_posix())
        dest = repo / DIR
        if dest.is_symlink() or not dest.resolve().is_relative_to(repo.resolve()) or any((dest / f).is_symlink() for f in FILES):
            raise ValueError("Unexpected publish paths")
        old, old_keys = validate(dest)
        if not old_keys <= keys:
            raise ValueError("Refusing to drop previous scores")
        for symbol, row in markets.items():
            previous = old[symbol]
            if row["asof"] < previous["asof"]:
                raise ValueError("Refusing to roll back " + symbol)
            if row["asof"] == previous["asof"] and row != previous:
                raise ValueError("Frozen forecast changed for " + symbol)
        if old == markets:
            print("Kronos unchanged, no push")
            return False
        for name in FILES:
            shutil.copyfile(folder / name, dest / name)
        paths = [(DIR / name).as_posix() for name in FILES]
        git(repo, "add", "--", *paths)
        changed = set(git(repo, "diff", "--cached", "--name-only").splitlines())
        if not changed <= set(paths) or not set(paths[::2]) <= changed:
            raise ValueError("Unexpected export diff")
        dates = " ".join(f'{k} {m["asof"]}' for k, m in markets.items())
        git(repo, "commit", "--quiet", "-m", "Kronos 影子預測 " + dates)
        git(repo, "push", "--quiet", "origin", "HEAD:main")
        print("Kronos published", git(repo, "rev-parse", "HEAD"), dates)
        return True


def release():
    from report import build
    with TemporaryDirectory(prefix="kronos-export-") as tmp:
        folder = Path(tmp)
        build(export=folder)
        publish(folder)
