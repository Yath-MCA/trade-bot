"""SQLite storage. Signals are kept when a watchlist row is removed."""

from __future__ import annotations

import shutil
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from core.paths import BACKUP_DIR, DATABASE_PATH


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass(frozen=True)
class WatchItem:
    id: int
    symbol: str
    exchange: str
    active: bool
    created_at: str
    updated_at: str
    alert_configured: bool = False
    webhook_verified: bool = False
    last_alert_at: str | None = None
    upload_id: int | None = None


@dataclass(frozen=True)
class WatchUpload:
    id: int
    uploaded_at: str
    source_name: str
    stock_count: int


@dataclass(frozen=True)
class StoredSignal:
    id: int
    symbol: str
    exchange: str
    timeframe: str
    candle_time: str
    price: float
    rsi: float | None
    supertrend_status: str | None
    pivot_status: str | None
    bollinger_status: str | None
    source: str
    received_at: str
    buy_status: str | None = None
    signal_id: str | None = None
    open_price: float | None = None
    high_price: float | None = None
    low_price: float | None = None


class Database:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or DATABASE_PATH
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self.migrate()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def migrate(self) -> None:
        script = """
        CREATE TABLE IF NOT EXISTS watchlist (
            id INTEGER PRIMARY KEY,
            symbol TEXT NOT NULL,
            exchange TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(exchange, symbol)
        );
        CREATE TABLE IF NOT EXISTS buy_signals (
            id INTEGER PRIMARY KEY,
            symbol TEXT NOT NULL,
            exchange TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            candle_time TEXT NOT NULL,
            price REAL NOT NULL,
            rsi REAL,
            supertrend_status TEXT,
            pivot_status TEXT,
            bollinger_status TEXT,
            source TEXT NOT NULL,
            received_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(exchange, symbol, timeframe, candle_time)
        );
        CREATE TABLE IF NOT EXISTS alert_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            sound_enabled INTEGER NOT NULL,
            desktop_enabled INTEGER NOT NULL,
            sound_name TEXT NOT NULL,
            cooldown_seconds INTEGER NOT NULL,
            prevent_duplicate_candle INTEGER NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS application_logs (
            id INTEGER PRIMARY KEY,
            created_at TEXT NOT NULL,
            level TEXT NOT NULL,
            logger_name TEXT NOT NULL,
            message TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS app_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS watchlist_uploads (
            id INTEGER PRIMARY KEY,
            uploaded_at TEXT NOT NULL,
            source_name TEXT NOT NULL,
            stock_count INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_buy_signals_time ON buy_signals(candle_time);
        CREATE INDEX IF NOT EXISTS idx_buy_signals_symbol ON buy_signals(exchange, symbol);
        CREATE INDEX IF NOT EXISTS idx_logs_time ON application_logs(created_at);
        """
        with self._lock:
            self._conn.executescript(script)
            self._add_column("watchlist", "alert_configured", "INTEGER NOT NULL DEFAULT 0")
            self._add_column("watchlist", "webhook_verified", "INTEGER NOT NULL DEFAULT 0")
            self._add_column("watchlist", "last_alert_at", "TEXT")
            self._add_column("watchlist", "upload_id", "INTEGER")
            self._add_column("buy_signals", "signal_id", "TEXT")
            self._add_column("buy_signals", "open_price", "REAL")
            self._add_column("buy_signals", "high_price", "REAL")
            self._add_column("buy_signals", "low_price", "REAL")
            self._add_column("buy_signals", "supertrend_value", "REAL")
            self._add_column("buy_signals", "r1_value", "REAL")
            self._add_column("buy_signals", "bb_upper", "REAL")
            self._add_column("buy_signals", "buy_status", "TEXT")
            self._conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_buy_signal_id ON buy_signals(signal_id) WHERE signal_id IS NOT NULL"
            )
            self._conn.commit()

    def _add_column(self, table: str, name: str, declaration: str) -> None:
        existing = {row[1] for row in self._conn.execute(f"PRAGMA table_info({table})")}
        if name not in existing:
            self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {declaration}")

    def get_meta(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO app_meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            self._conn.commit()

    def seed_alert_settings(self, sound: bool, desktop: bool, sound_name: str, cooldown: int, prevent: bool) -> None:
        now = utc_now()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO alert_settings(
                    id, sound_enabled, desktop_enabled, sound_name, cooldown_seconds,
                    prevent_duplicate_candle, updated_at
                ) VALUES(1, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO NOTHING
                """,
                (int(sound), int(desktop), sound_name, cooldown, int(prevent), now),
            )
            self._conn.commit()

    def alert_settings(self) -> sqlite3.Row:
        with self._lock:
            row = self._conn.execute("SELECT * FROM alert_settings WHERE id = 1").fetchone()
        if row is None:
            self.seed_alert_settings(True, True, "system", 60, True)
            return self.alert_settings()
        return row

    def save_alert_settings(self, sound: bool, desktop: bool, sound_name: str, cooldown: int, prevent: bool) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE alert_settings
                SET sound_enabled = ?, desktop_enabled = ?, sound_name = ?,
                    cooldown_seconds = ?, prevent_duplicate_candle = ?, updated_at = ?
                WHERE id = 1
                """,
                (int(sound), int(desktop), sound_name, int(cooldown), int(prevent), utc_now()),
            )
            self._conn.commit()

    def add_watch(self, symbol: str, exchange: str, active: bool = True) -> str:
        now = utc_now()
        try:
            with self._lock:
                self._conn.execute(
                    """
                    INSERT INTO watchlist(symbol, exchange, active, created_at, updated_at)
                    VALUES(?, ?, ?, ?, ?)
                    """,
                    (symbol, exchange, int(active), now, now),
                )
                self._conn.commit()
            return "added"
        except sqlite3.IntegrityError:
            return "exists"

    def update_watch(self, item_id: int, symbol: str, exchange: str, active: bool) -> str:
        now = utc_now()
        try:
            with self._lock:
                cursor = self._conn.execute(
                    """
                    UPDATE watchlist
                    SET symbol = ?, exchange = ?, active = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (symbol, exchange, int(active), now, item_id),
                )
                self._conn.commit()
            return "updated" if cursor.rowcount else "missing"
        except sqlite3.IntegrityError:
            return "exists"

    def remove_watch(self, item_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM watchlist WHERE id = ?", (item_id,))
            self._conn.commit()

    def watchlist(self, active_only: bool = False) -> list[WatchItem]:
        query = "SELECT * FROM watchlist"
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY exchange, symbol"
        with self._lock:
            rows = self._conn.execute(query).fetchall()
        return [
            WatchItem(
                id=int(row["id"]),
                symbol=str(row["symbol"]),
                exchange=str(row["exchange"]),
                active=bool(row["active"]),
                created_at=str(row["created_at"]),
                updated_at=str(row["updated_at"]),
                alert_configured=bool(row["alert_configured"]) if "alert_configured" in row.keys() else False,
                webhook_verified=bool(row["webhook_verified"]) if "webhook_verified" in row.keys() else False,
                last_alert_at=None if "last_alert_at" not in row.keys() or row["last_alert_at"] is None else str(row["last_alert_at"]),
                upload_id=None if "upload_id" not in row.keys() or row["upload_id"] is None else int(row["upload_id"]),
            )
            for row in rows
        ]

    def insert_signal(
        self,
        *,
        symbol: str,
        exchange: str,
        timeframe: str,
        candle_time: str,
        price: float,
        rsi: float | None,
        supertrend_status: str | None,
        pivot_status: str | None,
        bollinger_status: str | None,
        source: str,
        signal_id: str | None = None,
        open_price: float | None = None,
        high_price: float | None = None,
        low_price: float | None = None,
        supertrend_value: float | None = None,
        r1_value: float | None = None,
        bb_upper: float | None = None,
        buy_status: str | None = None,
    ) -> str:
        now = utc_now()
        try:
            with self._lock:
                self._conn.execute(
                    """
                    INSERT INTO buy_signals(
                        symbol, exchange, timeframe, candle_time, price, rsi,
                        supertrend_status, pivot_status, bollinger_status,
                        source, received_at, created_at, signal_id, open_price,
                        high_price, low_price, supertrend_value, r1_value, bb_upper, buy_status
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        symbol,
                        exchange,
                        timeframe,
                        candle_time,
                        price,
                        rsi,
                        supertrend_status,
                        pivot_status,
                        bollinger_status,
                        source,
                        now,
                        now,
                        signal_id,
                        open_price,
                        high_price,
                        low_price,
                        supertrend_value,
                        r1_value,
                        bb_upper,
                        buy_status,
                    ),
                )
                self._conn.commit()
            return "saved"
        except sqlite3.IntegrityError:
            return "duplicate"

    def query_signals(
        self,
        *,
        day: str = "",
        symbol: str = "",
        timeframe: str = "",
        limit: int = 500,
    ) -> list[StoredSignal]:
        clauses = ["1 = 1"]
        params: list[object] = []
        if day:
            clauses.append("candle_time LIKE ?")
            params.append(day + "%")
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol.upper())
        if timeframe:
            clauses.append("timeframe = ?")
            params.append(timeframe)
        params.append(int(limit))
        query = f"""
            SELECT * FROM buy_signals
            WHERE {' AND '.join(clauses)}
            ORDER BY candle_time DESC, id DESC
            LIMIT ?
        """
        with self._lock:
            rows = self._conn.execute(query, params).fetchall()
        return [_signal(row) for row in rows]

    def count_signals_on(self, day: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM buy_signals WHERE candle_time LIKE ?",
                (day + "%",),
            ).fetchone()
        return int(row["n"])

    def latest_signal(self) -> StoredSignal | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM buy_signals ORDER BY candle_time DESC, id DESC LIMIT 1"
            ).fetchone()
        return None if row is None else _signal(row)

    def set_alert_configured(self, item_id: int, configured: bool) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE watchlist SET alert_configured = ?, updated_at = ? WHERE id = ?",
                (int(configured), utc_now(), item_id),
            )
            self._conn.commit()

    def mark_webhook_verified(self, exchange: str, symbol: str, candle_time: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE watchlist
                SET webhook_verified = 1, last_alert_at = ?, updated_at = ?
                WHERE exchange = ? AND symbol = ? AND active = 1
                """,
                (candle_time, utc_now(), exchange, symbol),
            )
            self._conn.commit()

    def latest_upload(self) -> WatchUpload | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM watchlist_uploads ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return WatchUpload(int(row["id"]), str(row["uploaded_at"]), str(row["source_name"]), int(row["stock_count"]))

    def list_uploads(self, limit: int = 30) -> list[WatchUpload]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM watchlist_uploads ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [
            WatchUpload(int(row["id"]), str(row["uploaded_at"]), str(row["source_name"]), int(row["stock_count"]))
            for row in rows
        ]

    def replace_active_watchlist(self, pairs: list[tuple[str, str]], source_name: str) -> dict[str, int | str]:
        """Deactivate the current list and activate `pairs` in one transaction."""
        now = utc_now()
        with self._lock:
            try:
                self._conn.execute("BEGIN")
                cursor = self._conn.execute(
                    "INSERT INTO watchlist_uploads(uploaded_at, source_name, stock_count) VALUES(?, ?, ?)",
                    (now, source_name, len(pairs)),
                )
                upload_id = int(cursor.lastrowid)
                before = {
                    (str(row["exchange"]), str(row["symbol"]))
                    for row in self._conn.execute("SELECT exchange, symbol FROM watchlist WHERE active = 1")
                }
                self._conn.execute("UPDATE watchlist SET active = 0, updated_at = ? WHERE active = 1", (now,))
                added = 0
                continued = 0
                incoming = set(pairs)
                for exchange, symbol in pairs:
                    row = self._conn.execute(
                        "SELECT id, alert_configured, webhook_verified FROM watchlist WHERE exchange = ? AND symbol = ?",
                        (exchange, symbol),
                    ).fetchone()
                    if row is None:
                        self._conn.execute(
                            """
                            INSERT INTO watchlist(
                                symbol, exchange, active, alert_configured, webhook_verified,
                                upload_id, created_at, updated_at
                            ) VALUES(?, ?, 1, 0, 0, ?, ?, ?)
                            """,
                            (symbol, exchange, upload_id, now, now),
                        )
                        added += 1
                        continue
                    if (exchange, symbol) in before:
                        self._conn.execute(
                            "UPDATE watchlist SET active = 1, upload_id = ?, updated_at = ? WHERE id = ?",
                            (upload_id, now, int(row["id"])),
                        )
                        continued += 1
                    else:
                        self._conn.execute(
                            """
                            UPDATE watchlist
                            SET active = 1, alert_configured = 0, webhook_verified = 0,
                                last_alert_at = NULL, upload_id = ?, updated_at = ?
                            WHERE id = ?
                            """,
                            (upload_id, now, int(row["id"])),
                        )
                        added += 1
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
        return {
            "added": added,
            "continued": continued,
            "deactivated": len(before - incoming),
            "count": len(pairs),
            "uploaded_at": now,
        }

    def insert_log(self, level: str, logger_name: str, message: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO application_logs(created_at, level, logger_name, message) VALUES(?, ?, ?, ?)",
                (utc_now(), level, logger_name, message[:2000]),
            )
            self._conn.commit()

    def prune_logs(self, keep_days: int) -> None:
        with self._lock:
            self._conn.execute(
                """
                DELETE FROM application_logs
                WHERE created_at < datetime('now', ?)
                """,
                (f"-{int(keep_days)} days",),
            )
            self._conn.commit()

    def backup(self, directory: Path | None = None) -> Path:
        target_dir = directory or BACKUP_DIR
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = target_dir / f"trade-{stamp}.db"
        with self._lock:
            dest = sqlite3.connect(target)
            try:
                self._conn.backup(dest)
            finally:
                dest.close()
        return target

    def restore(self, source: Path) -> None:
        if not source.exists():
            raise FileNotFoundError(source)
        check = sqlite3.connect(source)
        try:
            row = check.execute("PRAGMA integrity_check").fetchone()
            names = {item[0] for item in check.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            check.close()
        if row is None or row[0] != "ok":
            raise ValueError("Backup failed the integrity check.")
        required = {"watchlist", "buy_signals", "alert_settings", "application_logs"}
        if not required.issubset(names):
            raise ValueError("Backup is missing required tables.")
        safety = self.backup()
        with self._lock:
            self._conn.close()
            shutil.copy2(source, self.path)
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
        if safety:
            return


def _optional_float(row: sqlite3.Row, name: str) -> float | None:
    if name not in row.keys() or row[name] is None:
        return None
    return float(row[name])


def _signal(row: sqlite3.Row) -> StoredSignal:
    rsi = row["rsi"]
    return StoredSignal(
        id=int(row["id"]),
        symbol=str(row["symbol"]),
        exchange=str(row["exchange"]),
        timeframe=str(row["timeframe"]),
        candle_time=str(row["candle_time"]),
        price=float(row["price"]),
        rsi=None if rsi is None else float(rsi),
        supertrend_status=None if row["supertrend_status"] is None else str(row["supertrend_status"]),
        pivot_status=None if row["pivot_status"] is None else str(row["pivot_status"]),
        bollinger_status=None if row["bollinger_status"] is None else str(row["bollinger_status"]),
        source=str(row["source"]),
        received_at=str(row["received_at"]),
        buy_status=None if "buy_status" not in row.keys() or row["buy_status"] is None else str(row["buy_status"]),
        signal_id=None if "signal_id" not in row.keys() or row["signal_id"] is None else str(row["signal_id"]),
        open_price=_optional_float(row, "open_price"),
        high_price=_optional_float(row, "high_price"),
        low_price=_optional_float(row, "low_price"),
    )
