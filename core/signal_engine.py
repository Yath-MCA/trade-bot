"""BUY decisions. All four Pine conditions must pass on a closed candle."""

from __future__ import annotations

from dataclasses import dataclass
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from core.indicators import (
    BB_LENGTH,
    BB_MULT,
    RSI_BUY_LEVEL,
    RSI_LENGTH,
    SUPERTREND_ATR,
    SUPERTREND_FACTOR,
    bollinger,
    rsi,
    supertrend,
    traditional_pivots,
)

REQUIRED_COLUMNS = ("time", "open", "high", "low", "close")


@dataclass(frozen=True)
class BuyPoint:
    candle_time: str
    price: float
    rsi: float
    supertrend_pass: bool
    pivot_pass: bool
    bollinger_pass: bool


def _empty_frame() -> pd.DataFrame:
    columns = [
        "time",
        "open",
        "high",
        "low",
        "close",
        "is_closed",
        "supertrend",
        "st_direction",
        "rsi",
        "bb_basis",
        "bb_upper",
        "bb_lower",
        "pivot",
        "r1",
        "r2",
        "r3",
        "r4",
        "s1",
        "s2",
        "s3",
        "s4",
        "st_pass",
        "rsi_pass",
        "pivot_pass",
        "bb_pass",
        "buy",
    ]
    return pd.DataFrame(columns=columns)


def _as_bool(value: object, default: bool = True) -> bool:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return default
    if isinstance(value, str):
        return value.strip().lower() not in {"0", "false", "no", "open"}
    return bool(value)


def prepare_candles(frame: pd.DataFrame | None, timezone: str = "Asia/Kolkata") -> pd.DataFrame:
    """Drop broken rows. Naive timestamps are already in the market timezone."""
    if frame is None or frame.empty:
        return _empty_frame()
    missing = [name for name in REQUIRED_COLUMNS if name not in frame.columns]
    if missing:
        return _empty_frame()
    work = frame.copy()
    stamps = pd.to_datetime(work["time"], errors="coerce")
    if getattr(stamps.dt, "tz", None) is not None:
        stamps = stamps.dt.tz_convert(ZoneInfo(timezone)).dt.tz_localize(None)
    work["time"] = stamps
    for name in ("open", "high", "low", "close"):
        work[name] = pd.to_numeric(work[name], errors="coerce")
    if "is_closed" not in work.columns:
        work["is_closed"] = True
    else:
        work["is_closed"] = work["is_closed"].map(lambda value: _as_bool(value, True))
    work = work.dropna(subset=["time", "open", "high", "low", "close"])
    if work.empty:
        return _empty_frame()
    ordered = work["low"] <= work["high"]
    inside = (
        work["open"].between(work["low"], work["high"])
        & work["close"].between(work["low"], work["high"])
    )
    work = work.loc[ordered & inside]
    if work.empty:
        return _empty_frame()
    work["candle_time"] = work["time"].dt.strftime("%Y-%m-%d %H:%M")
    work = work.drop_duplicates("candle_time", keep="last").sort_values("time")
    return work.reset_index(drop=True)


def _previous_day_levels(times: pd.Series, high: np.ndarray, low: np.ndarray, close: np.ndarray) -> dict[str, np.ndarray]:
    dates = times.dt.strftime("%Y-%m-%d")
    order: list[str] = []
    buckets: dict[str, list[int]] = {}
    for index, day in enumerate(dates):
        if day not in buckets:
            order.append(day)
            buckets[day] = []
        buckets[day].append(index)
    daily: dict[str, tuple[float, float, float]] = {}
    for day in order:
        rows = buckets[day]
        daily[day] = (float(np.max(high[rows])), float(np.min(low[rows])), float(close[rows[-1]]))
    count = len(times)
    columns = {name: np.full(count, np.nan) for name in ("pivot", "r1", "r2", "r3", "r4", "s1", "s2", "s3", "s4")}
    for position, day in enumerate(order):
        if position == 0:
            continue
        levels = traditional_pivots(*daily[order[position - 1]])
        for index in buckets[day]:
            for name, value in levels.items():
                columns[name][index] = value
    return columns


def evaluate(frame: pd.DataFrame | None, timezone: str = "Asia/Kolkata") -> pd.DataFrame:
    """Return indicator columns and a buy flag. Incomplete input yields an empty frame."""
    work = prepare_candles(frame, timezone)
    if work.empty or "open" not in work.columns or work["open"].empty:
        return _empty_frame()
    high = work["high"].to_numpy(dtype=float)
    low = work["low"].to_numpy(dtype=float)
    close = work["close"].to_numpy(dtype=float)
    opened = work["open"].to_numpy(dtype=float)
    line, direction = supertrend(high, low, close, SUPERTREND_ATR, SUPERTREND_FACTOR)
    strength = rsi(close, RSI_LENGTH)
    basis, upper, lower = bollinger(close, BB_LENGTH, BB_MULT)
    levels = _previous_day_levels(work["time"], high, low, close)
    st_pass = (close > line) & (direction < 0)
    rsi_pass = strength > RSI_BUY_LEVEL
    green = close > opened
    pivot_pass = green & (close > levels["r1"])
    previous_close = np.roll(close, 1)
    previous_upper = np.roll(upper, 1)
    previous_close[0] = np.nan
    previous_upper[0] = np.nan
    bb_pass = green & (close > upper) & (previous_close <= previous_upper)
    closed = work["is_closed"].to_numpy(dtype=bool)
    buy = st_pass & rsi_pass & pivot_pass & bb_pass & closed
    result = work[["time", "open", "high", "low", "close", "is_closed"]].copy()
    result["supertrend"] = line
    result["st_direction"] = direction
    result["rsi"] = strength
    result["bb_basis"] = basis
    result["bb_upper"] = upper
    result["bb_lower"] = lower
    for name, values in levels.items():
        result[name] = values
    result["st_pass"] = np.where(np.isnan(line) | np.isnan(direction), False, st_pass)
    result["rsi_pass"] = np.where(np.isnan(strength), False, rsi_pass)
    result["pivot_pass"] = np.where(np.isnan(levels["r1"]), False, pivot_pass)
    result["bb_pass"] = np.where(np.isnan(upper) | np.isnan(previous_upper), False, bb_pass)
    result["buy"] = buy.astype(bool) & result["st_pass"] & result["rsi_pass"] & result["pivot_pass"] & result["bb_pass"]
    return result.reset_index(drop=True)


def buy_points(frame: pd.DataFrame) -> list[BuyPoint]:
    if frame is None or frame.empty or "buy" not in frame.columns:
        return []
    points: list[BuyPoint] = []
    hits = frame.loc[frame["buy"]]
    for row in hits.itertuples(index=False):
        points.append(
            BuyPoint(
                candle_time=pd.Timestamp(row.time).strftime("%Y-%m-%d %H:%M"),
                price=float(row.close),
                rsi=float(row.rsi),
                supertrend_pass=bool(row.st_pass),
                pivot_pass=bool(row.pivot_pass),
                bollinger_pass=bool(row.bb_pass),
            )
        )
    return points


def latest_closed_row(frame: pd.DataFrame) -> pd.Series | None:
    if frame is None or frame.empty:
        return None
    closed = frame.loc[frame["is_closed"]]
    if closed.empty:
        return None
    return closed.iloc[-1]
