"""File logs plus warning rows in SQLite. Secrets are not logged."""

from __future__ import annotations

import logging
from logging.handlers import TimedRotatingFileHandler

from core.paths import LOG_DIR
from core.secrets import SecretRedactor


class DatabaseLogHandler(logging.Handler):
    def __init__(self, db) -> None:
        super().__init__(level=logging.WARNING)
        self.db = db

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.db.insert_log(record.levelname, record.name, record.getMessage())
        except Exception:
            return


def configure_logging(db=None) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("trade")
    if getattr(root, "_trade_ready", False):
        return
    root.setLevel(logging.INFO)
    root.addFilter(SecretRedactor())
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    file_handler = TimedRotatingFileHandler(
        LOG_DIR / "trade.log",
        when="midnight",
        backupCount=30,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    root.addHandler(file_handler)
    root.addHandler(stream)
    if db is not None:
        root.addHandler(DatabaseLogHandler(db))
    root._trade_ready = True  # type: ignore[attr-defined]
