"""JSON settings. The webhook secret is never stored here."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from core.paths import CONFIG_PATH, OHLCV_DIR

TIMEFRAMES = ("1m", "3m", "5m", "15m", "30m", "1h", "1D")
DATA_MODES = ("none", "csv")


@dataclass
class Settings:
    market_timezone: str = "Asia/Kolkata"
    default_timeframe: str = "5m"
    webhook_port: int = 8787
    webhook_enabled: bool = True
    tunnel_base_url: str = ""
    data_source: str = "none"
    csv_folder: str = "data/ohlcv"
    scan_on_startup: bool = False
    log_retention_days: int = 30

    @property
    def csv_path(self) -> Path:
        return OHLCV_DIR if self.csv_folder == "data/ohlcv" else Path(self.csv_folder)


def load_settings(path: Path | None = None) -> Settings:
    target = path or CONFIG_PATH
    if not target.exists():
        settings = Settings()
        save_settings(settings, target)
        return settings
    raw = json.loads(target.read_text(encoding="utf-8"))
    settings = Settings(
        market_timezone=str(raw.get("market_timezone") or "Asia/Kolkata"),
        default_timeframe=str(raw.get("default_timeframe") or "5m"),
        webhook_port=int(raw.get("webhook_port") or 8787),
        webhook_enabled=bool(raw.get("webhook_enabled", True)),
        tunnel_base_url=str(raw.get("tunnel_base_url") or "").rstrip("/"),
        data_source=str(raw.get("data_source") or "none"),
        csv_folder=str(raw.get("csv_folder") or "data/ohlcv"),
        scan_on_startup=bool(raw.get("scan_on_startup", False)),
        log_retention_days=int(raw.get("log_retention_days") or 30),
    )
    return sanitize(settings)


def sanitize(settings: Settings) -> Settings:
    if settings.default_timeframe not in TIMEFRAMES:
        settings.default_timeframe = "5m"
    if settings.data_source not in DATA_MODES:
        settings.data_source = "none"
    if not 1024 <= settings.webhook_port <= 65535 or settings.webhook_port == 8501:
        settings.webhook_port = 8787
    if settings.market_timezone != "Asia/Kolkata":
        settings.market_timezone = "Asia/Kolkata"
    if settings.log_retention_days < 1:
        settings.log_retention_days = 30
    return settings


def save_settings(settings: Settings, path: Path | None = None) -> None:
    target = path or CONFIG_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    clean = sanitize(settings)
    payload = {
        "market_timezone": clean.market_timezone,
        "default_timeframe": clean.default_timeframe,
        "webhook_port": clean.webhook_port,
        "webhook_enabled": clean.webhook_enabled,
        "tunnel_base_url": clean.tunnel_base_url,
        "data_source": clean.data_source,
        "csv_folder": clean.csv_folder,
        "scan_on_startup": clean.scan_on_startup,
        "log_retention_days": clean.log_retention_days,
    }
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
