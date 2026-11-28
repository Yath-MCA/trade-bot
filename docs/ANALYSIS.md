# TRADE technical analysis

The project is a local BUY monitor. It does not connect to a broker and it does not place orders. That boundary stays in place.

## What already exists

| File | Role |
| --- | --- |
| `st_pivot_bb_rsi_buy.pine` | TradingView indicator. BUY requires all four rules on a confirmed bar, then calls `alert()`. |
| `alert_logger.py` | Local webhook on `127.0.0.1:8787`. Appends one line to `buy_log.txt`. |
| `stocks.txt` | Morning allow-list. `#` lines are ignored. Every symbol line is currently commented, so the list is empty. |
| `alert_token.txt` | Webhook secret. Git ignores it. The file ACL is limited to this Windows user. |
| `README.md` | How to point a TradingView alert at the text logger. |

`alert_logger.py` is left unchanged. It remains a text-file fallback. Do not run it while the desktop app is running: both bind port 8787.

## BUY rule (unchanged)

A candle is a BUY only when every line is true:

1. Supertrend(10, 2): `close > supertrend` and `direction < 0` (TradingView's uptrend sign).
2. RSI(14) of close is strictly greater than 70.
3. Green candle (`close > open`) and `close > R1` from the previous completed daily bar.
4. Green candle, `close >` upper Bollinger band(20, 2), and the previous close is at or below the previous upper band.

`confirmedBuy` also requires `barstate.isconfirmed`. The webhook message is `BUY|symbol|price|yyyy-MM-dd HH:mm` in the exchange timezone. The secret is not in the script.

## Webhook contract

`POST /webhook/<secret>` with a body of at most 512 bytes. The secret is compared by hashing both values and using `hmac.compare_digest`. A symbol is accepted only when it matches the allow-list (`RELIANCE` matches `NSE:RELIANCE`). The same symbol and candle minute are not written twice. Wrong secrets get 404. Malformed bodies get 400.

## Issues found

- The text logger and the new app cannot share port 8787.
- `stocks.txt` has no active symbols until a line is uncommented or added in the app.
- The Pine plot hides pivot lines on the first bar of each day (`not newTradingDay`) and after the historical-day window. The BUY rule does not use that flag. The app follows the BUY rule, so pivot levels are drawn on every bar that has a previous day.
- `ta.stdev` divides by N (population). A sample standard deviation (divide by N-1) would change Bollinger bands.
- `ta.supertrend` uses `direction < 0` for an uptrend. Several Python ports flip that sign.
- The webhook body has no timeframe and no RSI. Those table cells stay empty for a TradingView alert unless they are left blank on purpose. The app does not invent them.
- There is no exported TradingView candle file in the repo, so parity is checked against the Pine formulas, not against a live TradingView run.
- Divergence, RSI smoothing, and the Supertrend direction alerts are display alerts. They are not part of BUY and are not ported.

## Application shape

Streamlit serves `http://127.0.0.1:8501`. A background thread serves the webhook on `127.0.0.1` only. Signals go to SQLite. Windows toasts and sounds are raised by that process, so they do not depend on the browser tab being in front.

Market data is an adapter. The default mode is `none`. No feed is contacted and no candles are invented. A CSV folder can be turned on in settings for files you supply. Those files are historical, not a live feed.
