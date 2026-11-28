"""Project paths. Secrets stay outside settings.json."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "settings.json"
DATABASE_PATH = ROOT / "database" / "trade.db"
BACKUP_DIR = ROOT / "database" / "backups"
LOG_DIR = ROOT / "logs"
STOCKS_FILE = ROOT / "stocks.txt"
DATA_DIR = ROOT / "data"
OHLCV_DIR = DATA_DIR / "ohlcv"
SOUND_DIR = DATA_DIR / "sounds"
ENV_FILE = ROOT / ".env"
RETIRED_SECRET_FILE = ROOT / "alert_token.txt"
SECRET_FILE = RETIRED_SECRET_FILE
