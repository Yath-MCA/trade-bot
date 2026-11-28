# Pine Script and Python BUY parity

The Python engine uses the same defaults as `st_pivot_bb_rsi_buy.pine`. These values are not settings.

| Input | Value |
| --- | --- |
| Supertrend ATR / factor | 10 / 2 |
| Supertrend source | hl2 |
| RSI length / source / level | 14 / close / strictly above 70 |
| Bollinger length / source / mult | 20 / close / 2 |
| Bollinger deviation | population standard deviation (divide by N) |
| Pivots | previous completed daily high, low, and close |
| Confirmation | closed candles only |

## Formulas

RSI follows the script's `ta.rma` path. The first change is missing. Wilder's RMA is seeded with a simple average of the first 14 changes, then `(previous * 13 + current) / 14`. If the down average is 0, RSI is 100, including the case where the up average is also 0.

ATR is Wilder's RMA of true range. The first bar's true range is high minus low. Supertrend bands start at `hl2 ± factor * ATR`. The band and direction rules follow `ta.supertrend`: direction `-1` is the uptrend and the line is the lower band.

Daily pivots use the previous trading day present in the candles, which is the previous daily bar, not the calendar day before when that day has no candles. Levels match the script:

- P = (H + L + C) / 3
- R1 = 2P − L
- S1 = 2P − H
- R2 = P + (H − L), S2 = P − (H − L)
- R3 = H + 2(P − L), S3 = L − 2(H − P)
- R4 = R3 + (H − L), S4 = S3 − (H − L)

The first day has no previous bar, so the pivot rule fails. That matches Pine `na` comparisons.

## Differences that remain

- Pine `pivotVisible` drops the drawing on the first bar of a new day and outside the historical window. Python still uses R1 there, because the BUY expression does not check `pivotVisible`.
- Naive candle timestamps are treated as Asia/Kolkata, which is the NSE exchange zone used by `str.format_time(..., syminfo.timezone)`.
- Candle keys are truncated to the minute, matching `yyyy-MM-dd HH:mm`.
- TradingView's internal rounding can differ in the last decimal places. Tests lock the formulas with an independent NumPy calculation at 1e-9. This repo has no TradingView candle export, so a chart-to-chart diff was not run.
- RSI smoothing and divergence are not part of the BUY expression and are not calculated.
- A TradingView webhook does not include RSI or the four flags. Stored webhook rows leave those fields empty instead of estimating them.
