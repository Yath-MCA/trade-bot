import numpy as np
import pandas as pd

from core.signal_engine import buy_points, evaluate


def _bars(day: str, count: int, start: float, step: float, last_jump: float = 0) -> pd.DataFrame:
    rows = []
    price = start
    for index in range(count):
        if index == count - 1 and last_jump:
            opened = price
            closed = price + last_jump
        else:
            opened = price
            closed = price + step
        high = max(opened, closed) + 0.2
        low = min(opened, closed) - 0.2
        hour = 9 + (15 + index * 5) // 60
        minute = (15 + index * 5) % 60
        rows.append(
            {
                "time": f"{day} {hour:02d}:{minute:02d}",
                "open": opened,
                "high": high,
                "low": low,
                "close": closed,
            }
        )
        price = closed
    return pd.DataFrame(rows)


def test_flat_market_is_not_a_buy():
    day1 = _bars("2026-11-10", 30, 100, 0)
    day2 = _bars("2026-11-11", 30, 100, 0)
    result = evaluate(pd.concat([day1, day2], ignore_index=True))
    assert not result["buy"].any()


def test_buy_requires_every_condition_and_a_closed_candle():
    day1 = _bars("2026-11-10", 40, 100, 0.4)
    day2 = _bars("2026-11-11", 40, 120, 0.8, last_jump=15)
    frame = pd.concat([day1, day2], ignore_index=True)
    result = evaluate(frame)
    buys = result.loc[result["buy"]]
    assert not buys.empty
    assert bool(buys.iloc[-1]["st_pass"])
    assert bool(buys.iloc[-1]["rsi_pass"])
    assert bool(buys.iloc[-1]["pivot_pass"])
    assert bool(buys.iloc[-1]["bb_pass"])
    assert result["buy"].sum() == len(buy_points(result))

    opened = frame.copy()
    opened["is_closed"] = False
    held = evaluate(opened)
    assert not held["buy"].any()
    assert held["st_pass"].tolist() == result["st_pass"].tolist()
    assert held["rsi_pass"].tolist() == result["rsi_pass"].tolist()


def test_pivot_uses_the_previous_day_not_the_current_day():
    day1 = _bars("2026-11-10", 5, 100, 0)
    day1["high"] = 110
    day1["low"] = 90
    day1["open"] = 100
    day1["close"] = 100
    day2 = _bars("2026-11-11", 5, 100, 0)
    day2["open"] = 100
    day2["close"] = 111
    day2["high"] = 112
    day2["low"] = 99
    result = evaluate(pd.concat([day1, day2], ignore_index=True))
    second = result[result["time"].dt.strftime("%Y-%m-%d") == "2026-11-11"]
    first = result[result["time"].dt.strftime("%Y-%m-%d") == "2026-11-10"]
    assert first["r1"].isna().all()
    assert np.allclose(second["r1"].to_numpy(), 110)


def test_missing_and_broken_candles_do_not_raise():
    assert evaluate(None).empty
    assert evaluate(pd.DataFrame()).empty
    broken = pd.DataFrame(
        [{"time": "2026-11-11 09:15", "open": 10, "high": 9, "low": 11, "close": 10}]
    )
    assert evaluate(broken).empty
    short = _bars("2026-11-11", 3, 100, 1)
    result = evaluate(short)
    assert not result["buy"].any()
    assert result["rsi"].isna().all()
