"""Indicator math matched to the Pine BUY script.

The BUY expression uses only these series. RSI smoothing and divergence are
not part of that expression and are not calculated here.
"""

from __future__ import annotations

import numpy as np

SUPERTREND_ATR = 10
SUPERTREND_FACTOR = 2.0
RSI_LENGTH = 14
RSI_BUY_LEVEL = 70.0
BB_LENGTH = 20
BB_MULT = 2.0


def wilder_rma(values: np.ndarray, length: int) -> np.ndarray:
    """Pine ta.rma. Seed is the SMA of the first `length` finite values."""
    source = np.asarray(values, dtype=float)
    out = np.full(source.shape, np.nan)
    if length < 1 or source.size == 0:
        return out
    valid = np.flatnonzero(~np.isnan(source))
    if valid.size < length:
        return out
    first = int(valid[0])
    seed_at = first + length - 1
    if seed_at >= source.size or np.isnan(source[first : seed_at + 1]).any():
        return out
    out[seed_at] = float(np.mean(source[first : seed_at + 1]))
    for index in range(seed_at + 1, source.size):
        value = source[index]
        if np.isnan(value) or np.isnan(out[index - 1]):
            continue
        out[index] = (out[index - 1] * (length - 1) + value) / length
    return out


def true_range(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    """Pine ta.tr. The first bar is high - low."""
    high = np.asarray(high, dtype=float)
    low = np.asarray(low, dtype=float)
    close = np.asarray(close, dtype=float)
    tr = np.empty(close.shape, dtype=float)
    if close.size == 0:
        return tr
    tr[0] = high[0] - low[0]
    if close.size == 1:
        return tr
    span = high[1:] - low[1:]
    up = np.abs(high[1:] - close[:-1])
    down = np.abs(low[1:] - close[:-1])
    tr[1:] = np.maximum(span, np.maximum(up, down))
    return tr


def atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, length: int = SUPERTREND_ATR) -> np.ndarray:
    """Pine ta.atr: Wilder RMA of true range."""
    return wilder_rma(true_range(high, low, close), length)


def rsi(close: np.ndarray, length: int = RSI_LENGTH) -> np.ndarray:
    """Pine RSI used by the script: RMA of gains and losses, level checked by the caller."""
    close = np.asarray(close, dtype=float)
    change = np.full(close.shape, np.nan)
    if close.size > 1:
        change[1:] = close[1:] - close[:-1]
    gains = np.where(np.isnan(change), np.nan, np.maximum(change, 0.0))
    losses = np.where(np.isnan(change), np.nan, np.maximum(-change, 0.0))
    avg_gain = wilder_rma(gains, length)
    avg_loss = wilder_rma(losses, length)
    out = np.full(close.shape, np.nan)
    ready = ~np.isnan(avg_gain) & ~np.isnan(avg_loss)
    down_zero = ready & (avg_loss == 0)
    up_zero = ready & ~down_zero & (avg_gain == 0)
    normal = ready & ~down_zero & ~up_zero
    out[down_zero] = 100.0
    out[up_zero] = 0.0
    out[normal] = 100.0 - (100.0 / (1.0 + avg_gain[normal] / avg_loss[normal]))
    return out


def sma(values: np.ndarray, length: int) -> np.ndarray:
    source = np.asarray(values, dtype=float)
    out = np.full(source.shape, np.nan)
    if length < 1:
        return out
    for index in range(length - 1, source.size):
        window = source[index - length + 1 : index + 1]
        if np.isnan(window).any():
            continue
        out[index] = float(np.mean(window))
    return out


def population_stdev(values: np.ndarray, length: int) -> np.ndarray:
    """Pine ta.stdev. Divides by N, not N - 1."""
    source = np.asarray(values, dtype=float)
    out = np.full(source.shape, np.nan)
    if length < 1:
        return out
    for index in range(length - 1, source.size):
        window = source[index - length + 1 : index + 1]
        if np.isnan(window).any():
            continue
        mean = float(np.mean(window))
        out[index] = float(np.sqrt(np.sum((window - mean) ** 2) / length))
    return out


def bollinger(close: np.ndarray, length: int = BB_LENGTH, mult: float = BB_MULT) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    basis = sma(close, length)
    deviation = population_stdev(close, length) * mult
    return basis, basis + deviation, basis - deviation


def supertrend(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    period: int = SUPERTREND_ATR,
    factor: float = SUPERTREND_FACTOR,
) -> tuple[np.ndarray, np.ndarray]:
    """Pine ta.supertrend.

    direction -1 is an uptrend (line is the lower band). direction 1 is a downtrend.
    """
    high = np.asarray(high, dtype=float)
    low = np.asarray(low, dtype=float)
    close = np.asarray(close, dtype=float)
    count = close.size
    line = np.full(count, np.nan)
    direction = np.full(count, np.nan)
    if count == 0:
        return line, direction
    volatility = atr(high, low, close, period)
    mid = (high + low) / 2.0
    basic_upper = mid + factor * volatility
    basic_lower = mid - factor * volatility
    final_upper = np.full(count, np.nan)
    final_lower = np.full(count, np.nan)
    for index in range(count):
        if np.isnan(volatility[index]):
            continue
        if index == 0 or np.isnan(volatility[index - 1]) or np.isnan(final_upper[index - 1]):
            final_upper[index] = basic_upper[index]
            final_lower[index] = basic_lower[index]
            direction[index] = 1.0
            line[index] = final_upper[index]
            continue
        if basic_lower[index] > final_lower[index - 1] or close[index - 1] < final_lower[index - 1]:
            final_lower[index] = basic_lower[index]
        else:
            final_lower[index] = final_lower[index - 1]
        if basic_upper[index] < final_upper[index - 1] or close[index - 1] > final_upper[index - 1]:
            final_upper[index] = basic_upper[index]
        else:
            final_upper[index] = final_upper[index - 1]
        if line[index - 1] == final_upper[index - 1]:
            direction[index] = -1.0 if close[index] > final_upper[index] else 1.0
        else:
            direction[index] = 1.0 if close[index] < final_lower[index] else -1.0
        line[index] = final_lower[index] if direction[index] == -1.0 else final_upper[index]
    return line, direction


def traditional_pivots(prev_high: float, prev_low: float, prev_close: float) -> dict[str, float]:
    pivot = (prev_high + prev_low + prev_close) / 3.0
    span = prev_high - prev_low
    r1 = (2.0 * pivot) - prev_low
    s1 = (2.0 * pivot) - prev_high
    r2 = pivot + span
    s2 = pivot - span
    r3 = prev_high + 2.0 * (pivot - prev_low)
    s3 = prev_low - 2.0 * (prev_high - pivot)
    return {
        "pivot": pivot,
        "r1": r1,
        "r2": r2,
        "r3": r3,
        "r4": r3 + span,
        "s1": s1,
        "s2": s2,
        "s3": s3,
        "s4": s3 - span,
    }
