"""TRADE local dashboard. No broker connection and no order placement."""

from __future__ import annotations

import atexit
from datetime import timedelta

import streamlit as st

from core.alert_manager import AlertManager, scan_symbol
from core.logging_config import configure_logging
from core.market_data import build_adapter
from core.paths import OHLCV_DIR, ROOT, STOCKS_FILE
from core.settings_store import load_settings
from services.database_service import Database
from services.notification_service import NotificationService
from services.watchlist_service import seed_from_file
from services.webhook_server import WebhookRuntime, accept_buy
from core.secrets import load_secret
from ui.alerts import render_alerts
from ui.dashboard import render_dashboard
from ui.settings import render_settings
from ui.watchlist import render_watchlist

st.set_page_config(page_title="TRADE", page_icon="T", layout="wide", initial_sidebar_state="expanded")
st.markdown(
    """
    <style>
    .brand {display:flex; align-items:center; gap:12px; margin-bottom:8px;}
    .mark {width:36px; height:36px; border-radius:8px; background:#12352A; color:#3DDC97;
           display:flex; align-items:center; justify-content:center; font-weight:500;}
    .title {font-size:1.4rem; font-weight:500; line-height:1.1;}
    .subtitle {color:#8B949E; font-size:0.85rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def services() -> dict[str, object]:
    database = Database()
    configure_logging(database)
    settings = load_settings()
    database.seed_alert_settings(True, True, "system", 60, True)
    database.prune_logs(settings.log_retention_days)
    seed_from_file(database, STOCKS_FILE)
    notifier = NotificationService()
    alerts = AlertManager(database, notifier)
    webhook = WebhookRuntime()
    atexit.register(webhook.stop)
    return {"db": database, "alerts": alerts, "notifier": notifier, "webhook": webhook, "scanned": False}


def scan_all(notify_latest: bool) -> str:
    settings = load_settings()
    adapter = build_adapter(settings.data_source, OHLCV_DIR if settings.csv_folder == "data/ohlcv" else ROOT / settings.csv_folder)
    if adapter.mode == "none":
        return "Data source is not configured. Webhook alerts still work."
    saved = 0
    failed = 0
    for item in services()["db"].watchlist(active_only=True):  # type: ignore[attr-defined]
        result = scan_symbol(
            services()["alerts"],  # type: ignore[arg-type]
            adapter,
            symbol=item.symbol,
            exchange=item.exchange,
            timeframe=settings.default_timeframe,
            timezone=settings.market_timezone,
            notify_latest=notify_latest,
        )
        saved += int(result["saved"])
        failed += int(bool(result["error"]))
    if failed:
        return f"Stored {saved} new BUY signal(s). {failed} symbol(s) could not be read."
    return f"Stored {saved} new BUY signal(s)."


def start_webhook() -> None:
    settings = load_settings()
    webhook: WebhookRuntime = services()["webhook"]  # type: ignore[assignment]
    if not settings.webhook_enabled:
        webhook.stop()
        return
    try:
        token = load_secret()
    except ValueError as exc:
        webhook.last_error = str(exc)
        webhook.listening = False
        return

    def on_buy(payload: dict) -> str:
        return accept_buy(services()["db"], services()["alerts"], payload)  # type: ignore[arg-type]

    webhook.ensure("127.0.0.1", settings.webhook_port, token, on_buy)


def maybe_scan_on_startup() -> None:
    bundle = services()
    settings = load_settings()
    if bundle["scanned"] or not settings.scan_on_startup:
        return
    bundle["scanned"] = True
    scan_all(True)


def main() -> None:
    start_webhook()
    maybe_scan_on_startup()
    settings = load_settings()
    adapter = build_adapter(
        settings.data_source,
        OHLCV_DIR if settings.csv_folder == "data/ohlcv" else ROOT / settings.csv_folder,
    )
    database: Database = services()["db"]  # type: ignore[assignment]
    page = st.sidebar.radio("Page", ["Dashboard", "Watchlist", "Alerts", "Settings"])
    st.sidebar.caption("Local only. No broker and no orders.")
    if page == "Dashboard":
        fragment = getattr(st, "fragment", None)

        def _board() -> None:
            render_dashboard(database, load_settings(), adapter, services()["webhook"], scan_all)  # type: ignore[arg-type]

        if fragment is not None:
            fragment(run_every=timedelta(seconds=5))(_board)()
        else:
            _board()
    elif page == "Watchlist":
        render_watchlist(database)
    elif page == "Alerts":
        render_alerts(database)
    else:
        render_settings(database, services()["notifier"])  # type: ignore[arg-type]


main()
