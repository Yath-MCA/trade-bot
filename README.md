# TRADE — NSE BUY alert monitor

Local Windows app for one job: receive a BUY alert after a candle closes, store it, and show it on this PC. It does not place orders, connect to a broker, or produce SELL signals.

The BUY rule is the four conditions in `st_pivot_bb_rsi_buy.pine`. Those conditions were not changed.

## What you do each morning

1. Open this folder and run `run.bat`.
2. The dashboard opens at http://127.0.0.1:8501. It listens only on this PC.
3. On **Watchlist**, upload a TXT or CSV list. There is no fixed stock count.
4. If any symbol is invalid, the upload is rejected and yesterday’s active list stays as it is.
5. A valid upload activates the new symbols and deactivates the previous active list. Old lists and old BUY alerts stay in the database.
6. Create or confirm a TradingView alert for each active symbol. Uploading the file does not do that.

TXT example:

```text
RELIANCE
TCS
INFY
BSE:SBIN
```

CSV example:

```text
symbol,exchange
RELIANCE,NSE
SBIN,BSE
```

Duplicate symbols are kept once. Blank lines and lines starting with `#` are ignored.

## Installation

- Windows 10 or 11
- Python 3.11 or newer (this project was run on Python 3.13)
- Packages in `requirements.txt`: Streamlit, Plotly, pandas, NumPy, pytest, winotify

`run.bat` installs those packages if they are missing, then starts the dashboard.

Leave the command window open. Closing it stops the webhook.

## TradingView setup (once per symbol and timeframe)

TradingView cannot be configured by this app. A stock is not fully monitored until both of these are true:

- You tick **TradingView alert configured** on the Watchlist page.
- A webhook for that symbol has been received. Until then the status is **Alert connection not verified**.

Steps:

1. Open the NSE (or BSE) chart for the symbol.
2. Add `st_pivot_bb_rsi_buy.pine`. Do not change the Supertrend, RSI, pivot, or Bollinger inputs if you want the same BUY rule.
3. Create an alert: Condition = this script, Any alert() function call, Once Per Bar Close.
4. Enable Webhook URL. The URL is your HTTPS tunnel, then `/webhook/`, then the secret from `.env`. Example shape: `https://your-tunnel.example/webhook/<secret>`.
5. The alert message is already built by the script. Leave the message box empty if TradingView uses the script `alert()` message.
6. Tick the checkbox for that symbol in this app.

The script sends JSON only after the candle is confirmed and all four conditions are true: Supertrend (`close > supertrend` and direction up), RSI above 70, green close above daily R1, and a close above the upper Bollinger band that the previous close had not already cleared. The server rejects the alert unless those flags are all true and `closed` is true.

TradingView’s 5-minute period is stored as `5m`.

## Webhook, HTTPS, and the secret

TradingView’s servers cannot call `127.0.0.1`. You need an HTTPS tunnel you start yourself, such as ngrok or Cloudflare Tunnel, forwarding to `127.0.0.1:8787`. Paste the `https://` base into Settings so the page can show the URL shape. The tunnel host can see alert traffic. Use a tunnel you trust, and stop it when you are done. Do not open the dashboard port to the internet.

On first start the app writes `.env`:

```text
TRADE_WEBHOOK_SECRET=<new random value>
```

You can set `TRADE_WEBHOOK_SECRET` in the environment instead. The dashboard never shows the value. Logs redact it after it has been loaded.

`alert_token.txt` is retired. If that file, or an old ZIP of this folder, was copied anywhere, treat the old secret as exposed. Do not paste it into `.env`. Settings → **Rotate webhook secret** writes a new value. Rotation does not edit TradingView. Update every alert URL yourself.

The receiver checks the secret with a hash compare, limits body size, limits request rate, rejects old or future candles, rejects symbols that are not on today’s active list, and stores one row per signal id.

## Security measures and limits

Implemented:

- New secret in `.env` or the environment, not in source code and not in the Pine script.
- Retired `alert_token.txt` is not reused.
- `.env`, `alert_token.txt`, databases, backups, and logs are listed in `.gitignore`.
- ZIP export used by the app skips those files.
- Dashboard and webhook bind to `127.0.0.1`.
- No broker credentials and no order placement.

Limits: this is not a claim that the app is fully secure. Anyone who can use your Windows login can read `.env`. Anyone who can see the tunnel can send requests, which is why the secret must stay private. Git history in this folder did not contain `alert_token.txt` or `.env`. If you already shared `TRADE.zip`, the old secret in that archive is burned even though Git never stored it. The old ZIP was removed from this folder because it contained `alert_token.txt` and database backups.

## Notifications

A new valid BUY shows a Windows toast and plays a sound with the symbol, timeframe, and price. The same candle is not notified twice. The receiver keeps running while the dashboard window is open.

## Database

SQLite file: `database/trade.db`. Backups from Settings go to `database/backups`. Watchlist replacement runs in one transaction. History is kept when the morning list changes.

## Troubleshooting

- **Port in use.** Stop `alert_logger.py` if it is running. The dashboard already listens on port 8787. `alert_logger.py` is only a text-file fallback and must not run at the same time.
- **Webhook stays “local check failed”.** Another program has the port, or the secret file is unreadable.
- **TradingView says the webhook failed.** The tunnel is down, the URL still has the old secret, or the alert was created before the script’s JSON message.
- **Alert rejected.** The symbol is not on today’s active list, a condition flag is false, the candle is not closed, or the same candle was already stored.
- **Upload rejected.** One invalid symbol rejects the whole file. Fix the file and upload again.

## Tests

From this folder:

```text
python -m pytest tests -q
```
