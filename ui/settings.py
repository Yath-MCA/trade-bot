"""Local settings. The webhook secret is never shown on this page."""

from __future__ import annotations

import streamlit as st

from core.secrets import ENV_KEY, rotate_secret
from core.settings_store import DATA_MODES, TIMEFRAMES, Settings, load_settings, save_settings
from services.database_service import Database
from services.notification_service import NotificationService


def render_settings(db: Database, notifier: NotificationService) -> None:
    st.subheader("Settings")
    current = load_settings()
    alerts = db.alert_settings()
    st.markdown("**Market**")
    timeframe = st.selectbox(
        "Default timeframe",
        TIMEFRAMES,
        index=TIMEFRAMES.index(current.default_timeframe),
        help="Use the same timeframe on each TradingView chart. The webhook message carries the chart timeframe.",
    )
    st.text_input("Market timezone", value="Asia/Kolkata", disabled=True)
    st.caption("Day boundaries follow Asia/Kolkata. Exchange holidays are not listed.")

    st.markdown("**Webhook**")
    enabled = st.checkbox("Listen for TradingView alerts", value=current.webhook_enabled)
    port = st.number_input("Webhook port", min_value=1024, max_value=65535, value=int(current.webhook_port), step=1)
    tunnel = st.text_input(
        "HTTPS tunnel base URL",
        value=current.tunnel_base_url,
        placeholder="https://example.ngrok-free.app",
    )
    st.caption(
        "TradingView cannot call 127.0.0.1. Start ngrok or Cloudflare Tunnel yourself, "
        "then paste the https address here. The secret stays in .env as "
        f"{ENV_KEY} and is not displayed."
    )
    host = tunnel.rstrip("/") if tunnel.strip() else f"http://127.0.0.1:{int(port)}"
    st.code(f"{host}/webhook/<secret from .env>", language=None)
    st.caption(
        "Changing the secret here does not change TradingView. "
        "After you rotate it, edit every alert webhook URL yourself."
    )
    if st.button("Rotate webhook secret"):
        rotate_secret()
        st.warning("A new secret was written to .env. Update every TradingView alert. The new value is not shown here.")

    st.markdown("**Market data**")
    source = st.selectbox(
        "Data source",
        DATA_MODES,
        index=DATA_MODES.index(current.data_source) if current.data_source in DATA_MODES else 0,
        format_func=lambda item: "Not configured" if item == "none" else "Historical CSV files",
    )
    st.caption("CSV files are historical and are not a live feed. File name: NSE_RELIANCE_5m.csv inside data/ohlcv.")
    scan_on_startup = st.checkbox("Scan CSV files when the app starts", value=current.scan_on_startup)

    st.markdown("**Notifications**")
    sound = st.checkbox("Play a sound", value=bool(alerts["sound_enabled"]))
    desktop = st.checkbox("Show a Windows notification", value=bool(alerts["desktop_enabled"]))
    sound_name = st.selectbox(
        "Alert sound",
        ["system", "chime"],
        index=0 if str(alerts["sound_name"]) == "system" else 1,
    )
    cooldown = st.number_input(
        "Notification cooldown (seconds)",
        min_value=0,
        max_value=3600,
        value=int(alerts["cooldown_seconds"]),
        help="A later BUY for the same symbol inside this window is stored, but the toast and sound are skipped.",
    )
    prevent = st.checkbox(
        "Prevent repeated alerts for the same candle",
        value=bool(alerts["prevent_duplicate_candle"]),
    )

    if st.button("Save settings"):
        if int(port) == 8501:
            st.error("Port 8501 is the dashboard. Choose another webhook port.")
            return
        updated = Settings(
            market_timezone="Asia/Kolkata",
            default_timeframe=timeframe,
            webhook_port=int(port),
            webhook_enabled=bool(enabled),
            tunnel_base_url=tunnel.strip().rstrip("/"),
            data_source=source,
            csv_folder=current.csv_folder,
            scan_on_startup=bool(scan_on_startup),
            log_retention_days=current.log_retention_days,
        )
        save_settings(updated)
        db.save_alert_settings(bool(sound), bool(desktop), sound_name, int(cooldown), bool(prevent))
        st.success("Saved.")
        st.rerun()

    if st.button("Send a test notification"):
        result = notifier.notify(
            symbol="TEST",
            exchange="NSE",
            price=1.0,
            candle_time="test",
            sound_enabled=bool(alerts["sound_enabled"]),
            desktop_enabled=bool(alerts["desktop_enabled"]),
            sound_name=str(alerts["sound_name"]),
            cooldown_seconds=0,
        )
        st.info(f"Notification result: {result}. This does not create a BUY row.")

    st.divider()
    st.markdown("**Database**")
    backup_col, restore_col = st.columns(2)
    if backup_col.button("Backup database"):
        path = db.backup()
        st.success(f"Backup written to {path.name}.")
    upload = restore_col.file_uploader("Restore a backup", type=["db"])
    if upload is not None and restore_col.button("Restore backup"):
        target = db.path.parent / "restore-upload.db"
        target.write_bytes(upload.getvalue())
        try:
            db.restore(target)
            st.success("Database restored.")
            st.rerun()
        except (ValueError, OSError) as exc:
            st.error(str(exc))
