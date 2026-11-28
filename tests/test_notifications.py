from core.alert_manager import AlertManager
from services.database_service import Database
from services.notification_service import NotificationService


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def test_notification_sound_desktop_and_cooldown(tmp_path):
    played: list[str] = []
    posted: list[tuple[str, str]] = []
    clock = Clock()
    notifier = NotificationService(player=played.append, poster=lambda title, message: posted.append((title, message)), clock=clock)
    db = Database(tmp_path / "trade.db")
    db.seed_alert_settings(True, True, "chime", 60, True)
    alerts = AlertManager(db, notifier)
    outcome = alerts.record(
        symbol="RELIANCE",
        exchange="NSE",
        timeframe="5m",
        candle_time="2026-11-11 09:35",
        price=2450.5,
        rsi=74.0,
        supertrend_pass=True,
        pivot_pass=True,
        bollinger_pass=True,
        source="TradingView",
        notify=True,
    )
    assert outcome == "saved"
    assert played == ["chime"]
    assert posted[0][0] == "BUY RELIANCE"
    assert "2450.50" in posted[0][1]
    assert "2026-11-11 09:35" in posted[0][1]

    clock.now += 10
    again = alerts.record(
        symbol="TCS",
        exchange="NSE",
        timeframe="5m",
        candle_time="2026-11-11 09:40",
        price=4000,
        rsi=None,
        supertrend_pass=None,
        pivot_pass=None,
        bollinger_pass=None,
        source="TradingView",
        notify=True,
    )
    assert again == "saved"
    assert len(posted) == 2

    clock.now += 10
    duplicate = alerts.record(
        symbol="TCS",
        exchange="NSE",
        timeframe="5m",
        candle_time="2026-11-11 09:40",
        price=4000,
        rsi=None,
        supertrend_pass=None,
        pivot_pass=None,
        bollinger_pass=None,
        source="TradingView",
        notify=True,
    )
    assert duplicate == "duplicate"
    assert len(posted) == 2

    db.save_alert_settings(False, False, "system", 60, True)
    clock.now += 120
    silent = alerts.record(
        symbol="INFY",
        exchange="NSE",
        timeframe="5m",
        candle_time="2026-11-11 10:00",
        price=1800,
        rsi=71,
        supertrend_pass=True,
        pivot_pass=True,
        bollinger_pass=True,
        source="Local engine",
        notify=True,
    )
    assert silent == "saved"
    assert len(posted) == 2
    db.close()
