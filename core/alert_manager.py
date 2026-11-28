"""Record a BUY once, then notify. Storage and toasts stay separate."""

from __future__ import annotations

import logging

import pandas as pd

from core.market_data import MarketDataAdapter
from core.signal_engine import buy_points, evaluate
from services.database_service import Database
from services.notification_service import NotificationService

LOGGER = logging.getLogger("trade.alerts")


def flag_text(value: bool | None) -> str | None:
    if value is None:
        return None
    return "PASS" if value else "FAIL"


class AlertManager:
    def __init__(self, db: Database, notifier: NotificationService) -> None:
        self.db = db
        self.notifier = notifier

    def record(
        self,
        *,
        symbol: str,
        exchange: str,
        timeframe: str,
        candle_time: str,
        price: float,
        rsi: float | None,
        supertrend_pass: bool | None,
        pivot_pass: bool | None,
        bollinger_pass: bool | None,
        source: str,
        notify: bool,
        signal_id: str | None = None,
        open_price: float | None = None,
        high_price: float | None = None,
        low_price: float | None = None,
        supertrend_value: float | None = None,
        r1_value: float | None = None,
        bb_upper: float | None = None,
        buy_status: str | None = None,
    ) -> str:
        settings = self.db.alert_settings()
        outcome = self.db.insert_signal(
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            candle_time=candle_time,
            price=price,
            rsi=rsi,
            supertrend_status=flag_text(supertrend_pass),
            pivot_status=flag_text(pivot_pass),
            bollinger_status=flag_text(bollinger_pass),
            source=source,
            signal_id=signal_id,
            open_price=open_price,
            high_price=high_price,
            low_price=low_price,
            supertrend_value=supertrend_value,
            r1_value=r1_value,
            bb_upper=bb_upper,
            buy_status=buy_status,
        )
        prevent = bool(settings["prevent_duplicate_candle"])
        should_notify = notify and (outcome == "saved" or not prevent)
        if outcome == "saved":
            self.db.mark_webhook_verified(exchange, symbol, candle_time)
        if should_notify:
            try:
                self.notifier.notify(
                    symbol=symbol,
                    exchange=exchange,
                    price=price,
                    candle_time=candle_time,
                    timeframe=timeframe,
                    sound_enabled=bool(settings["sound_enabled"]),
                    desktop_enabled=bool(settings["desktop_enabled"]),
                    sound_name=str(settings["sound_name"]),
                    cooldown_seconds=int(settings["cooldown_seconds"]),
                )
            except Exception:
                LOGGER.exception("Notification failed after the signal was stored")
        if outcome == "saved":
            LOGGER.info("BUY %s:%s %s %s", exchange, symbol, candle_time, source)
        return outcome


def scan_symbol(
    alerts: AlertManager,
    adapter: MarketDataAdapter,
    *,
    symbol: str,
    exchange: str,
    timeframe: str,
    timezone: str,
    notify_latest: bool,
) -> dict[str, object]:
    """Evaluate closed candles. Notify only for a newly stored latest bar."""
    try:
        raw = adapter.get_candles(symbol, exchange, timeframe)
        frame = evaluate(raw, timezone)
    except Exception:
        LOGGER.exception("Scan failed for %s:%s", exchange, symbol)
        return {"saved": 0, "signals": 0, "frame": evaluate(None), "error": True}
    points = buy_points(frame)
    latest = ""
    closed = frame.loc[frame["is_closed"]] if not frame.empty and "is_closed" in frame.columns else frame
    if not closed.empty:
        latest = pd.Timestamp(closed.iloc[-1]["time"]).strftime("%Y-%m-%d %H:%M")
    saved = 0
    for point in points:
        outcome = alerts.record(
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            candle_time=point.candle_time,
            price=point.price,
            rsi=point.rsi,
            supertrend_pass=point.supertrend_pass,
            pivot_pass=point.pivot_pass,
            bollinger_pass=point.bollinger_pass,
            source="Local engine",
            notify=notify_latest and point.candle_time == latest,
        )
        if outcome == "saved":
            saved += 1
    return {"saved": saved, "signals": len(points), "frame": frame, "error": False}
