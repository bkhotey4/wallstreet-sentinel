"""Publish the reviewed research snapshot. The main site never imports the model."""
from pathlib import Path

from tools.sitekit import T

PUBLISHED = Path(__file__).resolve().parents[1] / "experiments" / "kronos" / "published"


def available():
    return all((PUBLISHED / name).is_file() for name in ("report.html", "scores.csv"))


def banner():
    if not available():
        return ""
    return ('<aside class="card wide" id="kronos-lab">'
            '<a href="./kronos/"><b>' + T("Kronos 獨立實驗 ↗", "Kronos research ↗") + '</b></a>　'
            + T("台灣加權、標普 500 的 5 日與 12 日預測區間、回測及逐日核對。未納入總預測或警報。",
                "TAIEX and S&P 500, 5 and 12 sessions. Separate from the house forecast and alerts.")
            + '</aside>')


def publish(out: Path):
    if not available():
        return
    dest = out / "kronos"
    dest.mkdir(exist_ok=True, parents=True)
    for name, output in (("report.html", "index.html"), ("scores.csv", "scores.csv")):
        data = (PUBLISHED / name).read_bytes()
        (dest / output).write_bytes(data)
