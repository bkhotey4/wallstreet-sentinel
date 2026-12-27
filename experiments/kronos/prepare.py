"""One-time provisioning for the standalone Kronos lab. No bot imports, no credentials."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import subprocess

import requests

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data_cache" / "kronos_lab"
SOURCE = CACHE / "upstream"
REV = "67b630e67f6a18c9e9be918d9b4337c960db1e9a"
MODELS = {
    "Kronos-small": ("901c26c1332695a2a8f243eb2f37243a37bea320", "b082dfcbd8e8c142a725c8bbb99781802f38fec81210e13479effb32b3c3e020"),
    "Kronos-Tokenizer-base": ("0e0117387f39004a9016484a186a908917e22426", "59d85f6af76a2c3b8240ea06cb21db4213b4eeca053f246b23e29cf832fc6bee"),
}


def check_code():
    def git(*args):
        return subprocess.check_output(["git", "-C", str(SOURCE), *args], text=True).strip()
    if git("rev-parse", "HEAD") != REV or git("status", "--porcelain", "--", "model"):
        raise RuntimeError("Expected clean official Kronos model code at " + REV)


def provision():
    CACHE.mkdir(parents=True, exist_ok=True)
    if not SOURCE.exists():
        subprocess.run(["git", "clone", "--no-checkout", "https://github.com/shiyu-coder/Kronos.git", str(SOURCE)], check=True)
        subprocess.run(["git", "-C", str(SOURCE), "checkout", "--detach", REV], check=True)
    check_code()
    download(MODELS)


def download(models):
    for name, (revision, digest) in models.items():
        path = CACHE / name
        path.mkdir(parents=True, exist_ok=True)
        for filename in ("config.json", "model.safetensors"):
            dest = path / filename
            if dest.exists() and (filename == "config.json" or sha256(dest.read_bytes()).hexdigest() == digest):
                continue
            url = f"https://huggingface.co/NeoQuasar/{name}/resolve/{revision}/{filename}"
            resp = requests.get(url, timeout=(15, 120))
            if resp.status_code != 200:
                raise RuntimeError(f"{name} {filename}: HTTP {resp.status_code}")
            if filename == "model.safetensors" and sha256(resp.content).hexdigest() != digest:
                raise ValueError("Unexpected weights for " + name)
            if filename == "config.json" and not isinstance(resp.json(), dict):
                raise ValueError("Invalid model config")
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(resp.content)
            tmp.replace(dest)
            print(name, filename, dest.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stocks", action="store_true", help="Only provision the on-demand stock models")
    if parser.parse_args().stocks:
        manifest = json.loads((Path(__file__).parent / "stocks" / "manifest.json").read_text(encoding="utf8"))
        download({m["name"]: (m["revision"], m["sha256"]) for m in manifest["models"].values()})
    else:
        provision()
