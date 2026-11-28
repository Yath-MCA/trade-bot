"""One local page: today's list, setup status, and BUY alerts."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from core.market_data import MarketDataAdapter
from core.settings_store import Settings
from services.database_service import Database
from services.watchlist_service import fully_monitored, setup_status
from services.webhook_server import WebhookRuntime


def render_dashboard(
    db: Database,
    settings: Settings,
    adapter: MarketDataAdapter,
    webhook: WebhookRuntime,
    scan_all,
) -> None:
    del adapter, scan_all
    now = datetime.now(ZoneInfo(settings.market_timezone))
    today = now.strftime("%Y-%m-%d")
    active = db.watchlist(active_only=True)
    upload = db.latest_upload()
    ready = sum(1 for item in active if fully_monitored(item))
    st.markdown(
        """
        <div class="brand">
          <div class="mark">T</div>
          <div>
            <div class="title">TRADE</div>
            <div class="subtitle">NSE BUY alerts</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    metrics = st.columns(5)
    metrics[0].metric("Watchlist uploaded", "Not yet" if upload is None else upload.uploaded_at[:16])
    metrics[1].metric("Active stocks", len(active))
    metrics[2].metric("TradingView ready", f"{ready} of {len(active)}")
    webhook_label = webhook.status()
    if webhook.listening and webhook.connection_verified:
        webhook_label = "Verified on this PC"
    elif webhook.listening:
        webhook_label = "Listening, local check failed"
    metrics[3].metric("Webhook", webhook_label)
    metrics[4].metric("Today's BUY alerts", db.count_signals_on(today))
    st.caption(
        "Uploading a stock does not create its TradingView alert. "
        "A stock is fully monitored only after you mark the alert configured and a webhook for it has been received. "
        "TradingView cannot reach this PC until you start an HTTPS tunnel."
    )
    if webhook.last_error:
        st.warning(webhook.last_error)

    st.markdown("**Active watchlist**")
    if not active:
        st.info("Upload today's list on the Watchlist page.")
    else:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Symbol": item.symbol,
                        "Exchange": item.exchange,
                        "Active": "Yes" if item.active else "No",
                        "TradingView setup": setup_status(item),
                        "Last alert": item.last_alert_at or "None",
                    }
                    for item in active
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )

    st.markdown("**Today's BUY alerts**")
    _alert_table(db.query_signals(day=today, limit=200))

    st.markdown("**History**")
    filters = st.columns(2)
    symbol = filters[0].text_input("Search symbol", placeholder="RELIANCE").strip().upper()
    use_day = filters[1].checkbox("Limit history to one date")
    day = filters[1].date_input("Date", value=now.date(), disabled=not use_day)
    _alert_table(
        db.query_signals(day=day.isoformat() if use_day else "", symbol=symbol, limit=500)
    )
    uploads = db.list_uploads()
    if uploads:
        st.markdown("**Watchlist uploads**")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Uploaded": item.uploaded_at,
                        "File": item.source_name,
                        "Stocks": item.stock_count,
                    }
                    for item in uploads
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )


def _alert_table(rows) -> None:
    if not rows:
        st.caption("No BUY alerts for this view.")
        return
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Date and time": item.candle_time,
                    "Symbol": item.symbol,
                    "Timeframe": item.timeframe,
                    "BUY price": item.price,
                    "RSI": "Not available" if item.rsi is None else f"{item.rsi:.2f}",
                    "Supertrend": item.supertrend_status or "Not available",
                    "Pivot": item.pivot_status or "Not available",
                    "Bollinger": item.bollinger_status or "Not available",
                    "Final BUY": item.buy_status or "PASS",
                }
                for item in rows
            ]
        ),
        hide_index=True,
        use_container_width=True,
    )
