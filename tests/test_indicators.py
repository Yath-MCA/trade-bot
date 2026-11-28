import numpy as np

from core.indicators import atr, bollinger, population_stdev, rsi, supertrend, traditional_pivots


def test_atr_uses_wilder_seed():
    close = np.arange(1, 13, dtype=float)
    high = close.copy()
    low = close.copy()
    values = atr(high, low, close, 10)
    assert np.isnan(values[8])
    assert values[9] == np.float64(0.9)


def test_rsi_is_100_when_every_change_is_a_gain():
    close = np.arange(1, 20, dtype=float)
    values = rsi(close, 14)
    assert np.isnan(values[13])
    assert values[14] == 100.0


def test_population_stdev_divides_by_n():
    close = np.array([1, 2, 3, 4, 5, 6], dtype=float)
    values = population_stdev(close, 5)
    window = close[:5]
    expected = np.sqrt(np.sum((window - window.mean()) ** 2) / 5)
    assert values[4] == expected


def test_bollinger_upper_band_matches_population_formula():
    close = np.linspace(100, 120, 25)
    basis, upper, lower = bollinger(close, 20, 2)
    window = close[5:25]
    mean = window.mean()
    deviation = np.sqrt(np.sum((window - mean) ** 2) / 20)
    assert abs(basis[-1] - mean) < 1e-9
    assert abs(upper[-1] - (mean + 2 * deviation)) < 1e-9
    assert abs(lower[-1] - (mean - 2 * deviation)) < 1e-9


def test_traditional_pivot_r1():
    levels = traditional_pivots(110, 90, 100)
    assert levels["pivot"] == 100
    assert levels["r1"] == 110
    assert levels["s1"] == 90
    assert levels["r2"] == 120
    assert levels["s2"] == 80


def test_supertrend_direction_follows_the_trend():
    rise = np.arange(100, 160, dtype=float)
    high = rise + 0.4
    low = rise - 0.4
    _line, direction = supertrend(high, low, rise, 10, 2)
    assert direction[-1] == -1
    fall = np.arange(160, 100, -1, dtype=float)
    _line, down = supertrend(fall + 0.4, fall - 0.4, fall, 10, 2)
    assert down[-1] == 1
