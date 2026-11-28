"""Morning watchlist upload and the TradingView alert checklist."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.paths import DATA_DIR, STOCKS_FILE
from services.database_service import Database
from services.watchlist_service import (
    UploadRejected,
    export_csv,
    export_txt,
    install_daily_watchlist,
    setup_status,
    validate_symbol,
)


def render_watchlist(db: Database) -> None:
    st.subheader("Today's watchlist")
    st.caption(
        "A successful upload activates this file and deactivates yesterday's list. "
        "Old lists and old BUY alerts stay in the database. "
        "This app cannot create the TradingView alert for a symbol."
    )
    upload = st.file_uploader("Morning TXT or CSV", type=["txt", "csv"])
    if st.button("Upload today's list"):
        if upload is None:
            st.error("Choose a TXT or CSV file first.")
        else:
            text = upload.getvalue().decode("utf-8", errors="replace")
            kind = "csv" if upload.name.lower().endswith(".csv") else "txt"
            try:
                report = install_daily_watchlist(db, text, kind, upload.name)
            except UploadRejected as exc:
                st.error(
                    "The file was rejected. Today's active list was not changed. "
                    + " ".join(exc.errors)
                )
            else:
                _write_stock_files(db)
                st.success(
                    f"Active stocks: {report['count']}. "
                    f"Continued from yesterday: {report['continued']}. "
                    f"New or reactivated: {report['added']}. "
                    f"Deactivated: {report['deactivated']}."
                )
                st.rerun()

    latest = db.latest_upload()
    if latest is None:
        st.info("No watchlist has been uploaded yet.")
    else:
        st.write(
            f"Last upload {latest.uploaded_at} from {latest.source_name}: "
            f"{latest.stock_count} stocks. Only the active rows below are eligible for alerts."
        )

    st.markdown("**TradingView checklist**")
    st.markdown(
        "1. Open the NSE chart for the symbol on the same timeframe you want.\n"
        "2. Add `st_pivot_bb_rsi_buy.pine` and create an alert on Any alert() function call, once per bar close.\n"
        "3. Set the webhook URL to your HTTPS tunnel plus `/webhook/` and the secret from `.env`. "
        "The dashboard never shows that secret.\n"
        "4. Tick the box below after you save that alert in TradingView.\n"
        "5. The status stays “connection not verified” until a real webhook for that symbol arrives."
    )
    active = db.watchlist(active_only=True)
    if not active:
        st.info("Upload a list to see which symbols still need a TradingView alert.")
    for item in active:
        checked = st.checkbox(
            f"{item.exchange}:{item.symbol} — TradingView alert configured",
            value=item.alert_configured,
            key=f"tv-{item.id}-{int(item.alert_configured)}",
        )
        st.caption(setup_status(item))
        if checked != item.alert_configured:
            db.set_alert_configured(item.id, checked)
            st.rerun()

    st.divider()
    st.markdown("**Add one symbol**")
    with st.form("add_symbol", clear_on_submit=True):
        left, middle = st.columns([2, 1])
        symbol = left.text_input("Symbol", placeholder="RELIANCE")
        exchange = middle.selectbox("Exchange", ["NSE", "BSE"])
        submitted = st.form_submit_button("Add stock")
    if submitted:
        cleaned = symbol.strip().upper()
        error = validate_symbol(cleaned, exchange)
        if error:
            st.error(error)
        else:
            outcome = db.add_watch(cleaned, exchange, True)
            st.success("Added. Mark its TradingView alert after you create it." if outcome == "added" else "That symbol is already listed.")
            _write_stock_files(db)
            st.rerun()

    items = db.watchlist()
    if items:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Symbol": item.symbol,
                        "Exchange": item.exchange,
                        "Active": "Yes" if item.active else "No",
                        "Setup": setup_status(item),
                    }
                    for item in items
                ]
            ),
            hide_index=True,
            use_container_width=True,
        )
        exp_left, exp_right = st.columns(2)
        exp_left.download_button("Export CSV", export_csv(items), file_name="watchlist.csv", mime="text/csv")
        exp_right.download_button("Export TXT", export_txt(items, active_only=False), file_name="stocks.txt", mime="text/plain")


def _write_stock_files(db: Database) -> None:
    payload = export_txt(db.watchlist(), active_only=True)
    STOCKS_FILE.write_text(payload, encoding="utf-8")
    target = DATA_DIR / "stocks.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(payload, encoding="utf-8")
