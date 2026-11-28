"""BUY history with date, symbol, and timeframe filters."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from core.settings_store import TIMEFRAMES, load_settings
from services.database_service import Database


def _blank(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "Not available"
    return str(value)


def render_alerts(db: Database) -> None:
    settings = load_settings()
    st.subheader("BUY alerts")
    st.caption("A stored BUY row keeps the values TradingView sent for that closed candle.")
    today = datetime.now(ZoneInfo(settings.market_timezone)).date()
    filters = st.columns(4)
    with filters[0]:
        use_day = st.checkbox("Filter by date", value=True)
        day = st.date_input("Date", value=today, disabled=not use_day)
    with filters[1]:
        symbol = st.text_input("Symbol", placeholder="RELIANCE").strip().upper()
    with filters[2]:
        timeframe = st.selectbox("Timeframe", ["All", *TIMEFRAMES])
    rows = db.query_signals(
        day=day.isoformat() if use_day else "",
        symbol=symbol,
        timeframe="" if timeframe == "All" else timeframe,
    )
    table = pd.DataFrame(
        [
            {
                "Date and time": row.candle_time,
                "Stock symbol": row.symbol,
                "Exchange": row.exchange,
                "Timeframe": row.timeframe,
                "Entry/reference price": row.price,
                "RSI value": "Not available" if row.rsi is None else f"{row.rsi:.2f}",
                "Supertrend status": _blank(row.supertrend_status),
                "Pivot status": _blank(row.pivot_status),
                "Bollinger Band status": _blank(row.bollinger_status),
                "Alert source": row.source,
            }
            for row in rows
        ]
    )
    with filters[3]:
        st.metric("Rows", len(table))
        if use_day:
            st.caption(f"Daily report {day.isoformat()}: {db.count_signals_on(day.isoformat())}")
    if table.empty:
        st.info("No BUY alerts for this filter.")
        return
    st.dataframe(table, use_container_width=True, hide_index=True)
    st.download_button(
        "Download report",
        table.to_csv(index=False).encode("utf-8"),
        file_name="trade-buy-report.csv",
        mime="text/csv",
    )
