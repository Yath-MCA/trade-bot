"""Watchlist import, export, and NSE symbol checks."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from services.database_service import Database, WatchItem

SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9&-]{0,19}$")
EXCHANGES = {"NSE", "BSE"}


def normalize_symbol(value: str) -> str:
    return value.strip().upper()


def validate_symbol(symbol: str, exchange: str) -> str | None:
    if exchange not in EXCHANGES:
        return "Exchange must be NSE or BSE."
    if SYMBOL_RE.fullmatch(symbol) is None:
        return "Use an NSE-style symbol such as RELIANCE, TCS, or M&M."
    return None


def parse_txt(text: str) -> list[tuple[str, str, bool]]:
    rows: list[tuple[str, str, bool]] = []
    for line in text.splitlines():
        item = line.strip()
        if not item or item.startswith("#"):
            continue
        if ":" in item:
            exchange, symbol = item.split(":", 1)
            rows.append((normalize_symbol(symbol), normalize_symbol(exchange), True))
        else:
            rows.append((normalize_symbol(item), "NSE", True))
    return rows


def parse_csv(text: str) -> list[tuple[str, str, bool]]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    fields = {name.strip().lower(): name for name in reader.fieldnames}
    if "symbol" not in fields:
        return []
    rows: list[tuple[str, str, bool]] = []
    for raw in reader:
        symbol = normalize_symbol(raw.get(fields["symbol"]) or "")
        exchange = normalize_symbol(raw.get(fields["exchange"]) or "NSE") if "exchange" in fields else "NSE"
        active_text = (raw.get(fields["active"]) or "1").strip().lower() if "active" in fields else "1"
        active = active_text not in {"0", "false", "no", "inactive"}
        if symbol:
            rows.append((symbol, exchange, active))
    return rows


def export_txt(items: list[WatchItem], active_only: bool = True) -> str:
    lines = ["# TRADE watchlist. One symbol per line."]
    for item in items:
        if active_only and not item.active:
            continue
        lines.append(item.symbol if item.exchange == "NSE" else f"{item.exchange}:{item.symbol}")
    return "\n".join(lines) + "\n"


def export_csv(items: list[WatchItem]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["symbol", "exchange", "active"])
    for item in items:
        writer.writerow([item.symbol, item.exchange, int(item.active)])
    return buffer.getvalue()


def import_rows(db: Database, rows: list[tuple[str, str, bool]], replace: bool = False) -> dict[str, int]:
    report = {"added": 0, "exists": 0, "invalid": 0, "removed": 0}
    valid: list[tuple[str, str, bool]] = []
    for symbol, exchange, active in rows:
        if validate_symbol(symbol, exchange):
            report["invalid"] += 1
            continue
        valid.append((symbol, exchange, active))
    if replace:
        keep = {(symbol, exchange) for symbol, exchange, _active in valid}
        for item in db.watchlist():
            if (item.symbol, item.exchange) not in keep:
                db.remove_watch(item.id)
                report["removed"] += 1
    for symbol, exchange, active in valid:
        outcome = db.add_watch(symbol, exchange, active)
        if outcome == "added":
            report["added"] += 1
        else:
            existing = next((item for item in db.watchlist() if item.symbol == symbol and item.exchange == exchange), None)
            if existing is not None and existing.active != active:
                db.update_watch(existing.id, symbol, exchange, active)
            report["exists"] += 1
    return report


def setup_status(item: WatchItem) -> str:
    """One status label. Fully monitored is a separate check."""
    if not item.active:
        return "Inactive stock"
    if not item.alert_configured:
        return "Alert not configured"
    if not item.webhook_verified:
        return "Alert connection not verified"
    return "Alert received"


def fully_monitored(item: WatchItem) -> bool:
    return bool(item.active and item.alert_configured and item.webhook_verified)


class UploadRejected(Exception):
    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


def prepare_daily_upload(rows: list[tuple[str, str, bool]]) -> list[tuple[str, str]]:
    """Validate the whole file. Duplicates are dropped. Any invalid row rejects the file."""
    errors: list[str] = []
    clean: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for symbol, exchange, _active in rows:
        message = validate_symbol(symbol, exchange)
        if message:
            errors.append(f"{exchange}:{symbol or '?'} — {message}")
            continue
        key = (exchange, symbol)
        if key in seen:
            continue
        seen.add(key)
        clean.append(key)
    if errors:
        raise UploadRejected(errors)
    if not clean:
        raise UploadRejected(
            ["The file has no stock symbols. Add one symbol per line, such as RELIANCE. Lines starting with # are ignored."]
        )
    return clean


def install_daily_watchlist(db: Database, text: str, kind: str, source_name: str) -> dict[str, int | str]:
    rows = parse_csv(text) if kind == "csv" else parse_txt(text)
    pairs = prepare_daily_upload(rows)
    return db.replace_active_watchlist(pairs, source_name)


def seed_from_file(db: Database, path: Path) -> dict[str, int] | None:
    if db.get_meta("watchlist_seeded") == "1":
        return None
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    report = import_rows(db, parse_txt(text), replace=False)
    db.set_meta("watchlist_seeded", "1")
    return report
