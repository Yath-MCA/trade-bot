import logging
import os
import subprocess
import zipfile
from pathlib import Path

from core.alert_manager import AlertManager
from core.bundle import export_safe_zip
from core.secrets import SecretRedactor, load_secret, tokens_match
from services.database_service import Database
from services.notification_service import NotificationService
from services.watchlist_service import fully_monitored, install_daily_watchlist
from services.webhook_server import accept_buy


ROOT = Path(__file__).resolve().parents[1]


def _payload(symbol: str, when: str) -> dict:
    return {
        "signal_id": f"NSE|{symbol}|5|{when}",
        "symbol": symbol,
        "exchange": "NSE",
        "timeframe": "5m",
        "time": when,
        "open": 100.0,
        "high": 110.0,
        "low": 99.0,
        "close": 108.0,
        "rsi": 74.0,
        "supertrend": 101.0,
        "r1": 105.0,
        "bb_upper": 107.0,
    }


def test_new_secret_does_not_reuse_the_retired_file(tmp_path, monkeypatch):
    retired = tmp_path / "alert_token.txt"
    env_file = tmp_path / ".env"
    retired.write_text("retired-secret-value\n", encoding="utf-8")
    monkeypatch.setattr("core.secrets.RETIRED_SECRET_FILE", retired)
    monkeypatch.setattr("core.secrets.ENV_FILE", env_file)
    monkeypatch.delenv("TRADE_WEBHOOK_SECRET", raising=False)
    monkeypatch.setattr("core.secrets._loaded", "")
    secret = load_secret()
    assert not tokens_match(secret, "retired-secret-value")
    assert "retired-secret-value" not in env_file.read_text(encoding="utf-8")
    monkeypatch.setenv("TRADE_WEBHOOK_SECRET", "retired-secret-value")
    monkeypatch.setattr("core.secrets._loaded", "")
    try:
        load_secret()
    except ValueError:
        return
    raise AssertionError("retired secret was accepted")


def test_secret_is_redacted_from_logs(monkeypatch):
    monkeypatch.setattr("core.secrets._loaded", "super-secret-value")
    record = logging.LogRecord("trade", logging.INFO, __file__, 1, "token super-secret-value", (), None)
    assert SecretRedactor().filter(record)
    assert "super-secret-value" not in str(record.msg)
    assert "[redacted]" in str(record.msg)


def test_sensitive_files_stay_out_of_zip_and_git(tmp_path):
    root = tmp_path / "project"
    (root / "core").mkdir(parents=True)
    (root / "core" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (root / ".env").write_text("TRADE_WEBHOOK_SECRET=not-for-export\n", encoding="utf-8")
    (root / "alert_token.txt").write_text("retired\n", encoding="utf-8")
    (root / "database").mkdir()
    (root / "database" / "trade.db").write_text("db", encoding="utf-8")
    destination = tmp_path / "export.zip"
    export_safe_zip(root, destination)
    names = zipfile.ZipFile(destination).namelist()
    assert "core/app.py" in names
    assert ".env" not in names
    assert "alert_token.txt" not in names
    assert "database/trade.db" not in names
    ignored = subprocess.run(
        ["git", "check-ignore", ".env", "alert_token.txt"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ignored.returncode == 0
    assert ".env" in ignored.stdout
    assert "alert_token.txt" in ignored.stdout
    assert "127.0.0.1" in (ROOT / "run.bat").read_text(encoding="utf-8")
    assert 'address = "127.0.0.1"' in (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")


def test_inactive_and_unconfigured_alerts(tmp_path):
    db = Database(tmp_path / "trade.db")
    db.seed_alert_settings(True, True, "system", 0, True)
    install_daily_watchlist(db, "RELIANCE\nTCS\n", "txt", "day1.txt")
    install_daily_watchlist(db, "TCS\n", "txt", "day2.txt")
    reliance = next(item for item in db.watchlist() if item.symbol == "RELIANCE")
    tcs = next(item for item in db.watchlist() if item.symbol == "TCS")
    assert reliance.active is False
    assert fully_monitored(tcs) is False
    notifier = NotificationService(player=lambda _name: None, poster=lambda _title, _message: None)
    alerts = AlertManager(db, notifier)
    when = "2026-11-11 10:05"
    assert accept_buy(db, alerts, _payload("RELIANCE", when)) == "inactive"
    assert db.query_signals(symbol="RELIANCE") == []
    assert accept_buy(db, alerts, _payload("INFY", when)) == "not-in-list"
    assert accept_buy(db, alerts, _payload("TCS", when)) == "saved"
    assert accept_buy(db, alerts, _payload("TCS", when)) == "duplicate"
    refreshed = next(item for item in db.watchlist() if item.symbol == "TCS")
    assert refreshed.webhook_verified is True
    assert fully_monitored(refreshed) is False
    db.set_alert_configured(refreshed.id, True)
    ready = next(item for item in db.watchlist() if item.symbol == "TCS")
    assert fully_monitored(ready) is True
    db.close()


def test_process_environment_is_not_required_for_ignore_rules():
    assert os.environ.get("TRADE_WEBHOOK_SECRET", "") != "retired-secret-value"
