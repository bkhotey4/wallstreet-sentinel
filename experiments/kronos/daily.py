"""Refresh only completed candles, append one immutable forecast per market and update the local report."""
from datetime import datetime, timezone
from time import monotonic

import numpy as np
import pandas as pd
import yfinance as yf

from lab import BASE, CACHE, FIELDS, NAMES, completed_date, future_dates, read_prices, run


def refresh(symbol, now):
    CACHE.mkdir(exist_ok=True, parents=True)
    file = CACHE / (symbol + ".csv")
    old = read_prices(file) if file.exists() else None
    if old is not None:
        try:
            future_dates(symbol, old, now)
            return
        except ValueError:
            pass  # A new session may have ended since the previous run.
    start = str(old.index[-10].date()) if old is not None else "2016-12-26"
    end = str((completed_date(symbol, now) + pd.Timedelta(days=1)).date())
    frame = yf.Ticker("^" + symbol).history(start=start, end=end, interval="1d",
                                           auto_adjust=False, raise_errors=True, timeout=30)
    data = frame.rename(columns=str.lower)[FIELDS].copy()
    data.index = data.index.tz_localize(None).normalize()
    data.index.name = "Date"
    data = data.loc[data.index < pd.Timestamp(end)]
    if old is not None:
        common = old.index.intersection(data.index)
        if len(common) < 3 or old.index[-1] not in common or not np.allclose(
                old.loc[common], data.loc[common], rtol=1e-6, atol=0.01):
            raise ValueError("Overlapping history inconsistent, check source before updating")
        data = pd.concat([old, data.loc[data.index > old.index[-1]]])
    tmp = file.with_suffix(".new")
    data.to_csv(tmp, date_format="%Y-%m-%d")
    verified = read_prices(tmp)
    future_dates(symbol, verified, now)
    tmp.replace(file)


def main(*, publish=False):
    from report import build
    BASE.mkdir(parents=True, exist_ok=True)
    failed = []
    for symbol in NAMES:
        start = monotonic()
        now = datetime.now(timezone.utc)
        status = "ok"
        try:
            refresh(symbol, now)
            run("daily", [symbol])
        except Exception as exc:
            status = f"{type(exc).__name__} {str(exc)[:250]}"
            failed.append(f"{symbol} {status}")
        with (BASE / "runs.log").open("a", encoding="utf-8") as log:
            print(now.isoformat(), symbol, f"{monotonic()-start:.2f}s", status, file=log)
    build(failed)
    if failed:
        raise RuntimeError(" | ".join(failed))
    if publish:
        from publish import release
        release()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true", help="Publish only a validated, changed shadow report")
    main(publish=parser.parse_args().publish)
