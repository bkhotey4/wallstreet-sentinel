"""Local-only, close-to-close Kronos experiment. No imports from the bot or production writes."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

import holidays
import numpy as np
import pandas as pd

from prepare import CACHE, MODELS, REV, ROOT, SOURCE, check_code

NAMES = {"TWII": "台灣加權", "GSPC": "標普 500"}
HORIZONS = (5, 12)
STEPS = max(HORIZONS)
PATHS = 64
LOOKBACK = 40
START = "2024-07-01"
HOLDOUT = "2026-01-01"
BASE = CACHE / "v1"
FIELDS = ["open", "high", "low", "close"]


def read_prices(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["Date"], index_col="Date").rename(columns=str.lower)[FIELDS]
    if not isinstance(df.index, pd.DatetimeIndex) or not df.index.is_monotonic_increasing or not df.index.is_unique:
        raise ValueError("Dates must be unique and ordered")
    if not np.isfinite(df.to_numpy()).all() or (df <= 0).any().any() or (df.high != df.max(axis=1)).any() or (df.low != df.min(axis=1)).any():
        raise ValueError("Invalid daily OHLC")
    if (df.high == df.low).any() or (df.index.weekday > 4).any() or len(df) < 750:
        raise ValueError("Incomplete daily price history")
    return df


def sessions(symbol, dates):
    years = {str(d.year) for d in dates}
    if symbol == "TWII":
        calendar = json.loads((ROOT / "data_cache/econ_exchange_cal.json").read_text(encoding="utf-8"))["tw"]
        if not all(calendar.get(y) for y in years):
            raise ValueError("TWSE calendar is incomplete for " + str(years))
        closed = {r["date"] for y in years for r in calendar[y] if not r["open"]}
        # Weather closures omitted from the original annual calendar. Sources are in README.
        closed.update({"2026-07-10", "2026-10-23"})
    else:
        closed = {d.isoformat() for d in holidays.financial_holidays("NYSE", years=[int(y) for y in years])}
    return dates[(dates.weekday < 5) & ~dates.strftime("%Y-%m-%d").isin(closed)]


def completed_date(symbol, now):
    tz, end = (("Asia/Taipei", 14) if symbol == "TWII" else ("America/New_York", 17))
    local = now.astimezone(ZoneInfo(tz))
    return pd.Timestamp(local.date()) - pd.Timedelta(days=int(local.hour < end))


def future_dates(symbol, df, now):
    """Fail closed if the latest completed day or any recent trading day is missing."""
    last = completed_date(symbol, now)
    expected = sessions(symbol, pd.date_range(last - pd.Timedelta(days=85), last))
    if not df.index[-LOOKBACK:].equals(expected[-LOOKBACK:]):
        raise ValueError(f"{symbol}: incomplete, stale or unfinished window. Expected {expected[-1].date()}")
    # Stop at the last needed session, so a missing following year's calendar cannot block an earlier run.
    days = pd.bdate_range(last + pd.Timedelta(days=1), periods=40)
    future = []
    for year in days.year.unique():
        future.extend(sessions(symbol, days[days.year == year]))
        if len(future) >= STEPS:
            return pd.DatetimeIndex(future[:STEPS])
    raise ValueError("Insufficient forward trading days")


def init_model():
    check_code()
    sys.path.insert(0, str(SOURCE))
    import torch
    from model import Kronos, KronosPredictor, KronosTokenizer
    torch.set_num_threads(6)
    for name, (_, digest) in MODELS.items():
        if sha256((CACHE / name / "model.safetensors").read_bytes()).hexdigest() != digest:
            raise ValueError("Model checksum failed: " + name)
    model = Kronos.from_pretrained(str(CACHE / "Kronos-small")).eval()
    tokenizer = KronosTokenizer.from_pretrained(str(CACHE / "Kronos-Tokenizer-base")).eval()
    return KronosPredictor(model, tokenizer, device="cpu", max_context=512)


def sample(predictor, history, future, seed, *, candles=False):
    import torch
    frame = history.iloc[-LOOKBACK:].copy()
    if len(frame) != LOOKBACK or len(future) != STEPS or future[0] <= frame.index[-1]:
        raise ValueError("Invalid forecast window")
    torch.manual_seed(seed)
    # Independent batch members, one path each. sample_count > 1 averages paths inside Kronos.
    with torch.inference_mode():
        predictions = predictor.predict_batch(
            [frame] * PATHS, [frame.index.to_series()] * PATHS, [future.to_series()] * PATHS,
            pred_len=STEPS, sample_count=1, top_p=0.9, T=1.0, verbose=False)
    paths = np.stack([p.close.to_numpy(dtype=float) for p in predictions])
    if paths.shape != (PATHS, STEPS) or not np.isfinite(paths).all() or paths.min() <= 0 or np.unique(paths, axis=0).shape[0] < 2:
        raise ValueError("Unusable paths")
    if candles:
        ohlc = np.median(np.stack([p[FIELDS].to_numpy(dtype=float) for p in predictions]), axis=0)
        # Component medians need not form a valid candle. Never invent a wick or change a close.
        bars = [row.tolist() if np.isfinite(row).all() and min(row) > 0 and row[1] == max(row)
                and row[2] == min(row) else None for row in ohlc]
        return paths, bars
    return paths


def candles_for(record):
    """Reproduce only the chart data for an existing close-only record. Never rewrite the original."""
    if record.get("candles"):
        return record["candles"]
    from io import StringIO
    path = BASE / "chart" / record["symbol"] / (record["asof"] + ".json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))["candles"]
    history = pd.read_csv(StringIO(record["input"]), parse_dates=["Date"], index_col="Date")
    paths, bars = sample(init_model(), history, pd.DatetimeIndex(record["future"]), record["seed"], candles=True)
    if not np.array_equal(paths / record["close"] - 1, record["paths"]):
        raise ValueError("Replay does not match the frozen closes")
    freeze({"candles": bars}, path)
    return bars


def baselines(history):
    """Anchor each past path at its start. Only complete 12-day paths up to the cut are eligible."""
    close = history.close.to_numpy()
    windows = np.lib.stride_tricks.sliding_window_view(close, STEPS + 1)
    paths = windows[20:, 1:] / windows[20:, :1] - 1
    vol = np.std(np.lib.stride_tricks.sliding_window_view(np.diff(np.log(close)), 20), axis=1)
    dist = np.abs(vol[:-STEPS] - vol[-1])
    if len(paths) < 252 or len(dist) != len(paths):
        raise ValueError("Insufficient matching history")
    return {"hist": paths, "vol": paths[np.argsort(dist, kind="stable")[:252]]}


def summary(paths):
    lo, med, hi = np.quantile(paths, [0.1, 0.5, 0.9], axis=0)
    return {"lo": lo.tolist(), "med": med.tolist(), "hi": hi.tolist(),
            "risk": np.mean(np.minimum.accumulate(paths, axis=1) <= -0.05, axis=0).tolist()}


def make_record(model, symbol, history, future):
    day = str(history.index[-1].date())
    seed = int(day.replace("-", "")) + (100000000 if symbol == "TWII" else 0)
    close = float(history.close.iloc[-1])
    paths, bars = sample(model, history, future, seed, candles=True)
    preds = paths / close - 1
    return {"symbol": symbol, "asof": day, "close": close, "seed": seed,
            "created_utc": datetime.now(timezone.utc).isoformat(), "paths": preds.tolist(), "candles": bars,
            "model_revision": REV, "weights": {k: v[0] for k, v in MODELS.items()},
            "input": history.iloc[-LOOKBACK:].to_csv(date_format="%Y-%m-%d"),
            "future": future.strftime("%Y-%m-%d").tolist(),
            "views": {k: summary(v) for k, v in {"kronos": preds, **baselines(history)}.items()}}


def record_file(symbol, mode, day):
    return BASE / mode / symbol / f"{day}.json"


def freeze(record, path):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    if path.exists():
        raise FileExistsError(path)
    tmp.rename(path)


def run(mode, symbols=NAMES):
    model = None
    failures = []
    for symbol in symbols:
        try:
            df = read_prices(CACHE / (symbol + ".csv"))
            if mode == "daily":
                windows = [(len(df) - 1, future_dates(symbol, df, datetime.now(timezone.utc)))]
            else:
                # Fixed, non-overlapping test origins. Only timestamps, never future prices, enter inference.
                windows = [(i, df.index[i+1:i+STEPS+1]) for i in range(df.index.searchsorted(START), len(df)-STEPS, STEPS)]
            for j, (i, future) in enumerate(windows):
                day = str(df.index[i].date())
                path = record_file(symbol, mode, day)
                if path.exists():
                    continue
                if model is None:
                    model = init_model()
                freeze(make_record(model, symbol, df.iloc[:i+1], future), path)
                if j % 5 == 0 or j == len(windows)-1:
                    print(symbol, mode, day, j+1, "/", len(windows), flush=True)
        except Exception as exc:
            failures.append(f"{symbol}: {exc}")
    if failures:
        raise RuntimeError(" | ".join(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["backtest", "daily"])
    run(parser.parse_args().mode)
