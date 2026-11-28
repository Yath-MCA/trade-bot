"""Market-data adapters. No provider is contacted unless settings select one."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from core.paths import OHLCV_DIR


@dataclass(frozen=True)
class DataStatus:
    mode: str
    state: str
    detail: str
    kind: str


class MarketDataAdapter:
    """Historical or delayed candles. Live is reserved for a future provider."""

    mode = "none"
    kind = "unconfigured"

    def status(self, symbol: str = "", exchange: str = "", timeframe: str = "") -> DataStatus:
        raise NotImplementedError

    def get_candles(self, symbol: str, exchange: str, timeframe: str) -> pd.DataFrame:
        raise NotImplementedError


class UnconfiguredAdapter(MarketDataAdapter):
    mode = "none"
    kind = "unconfigured"

    def status(self, symbol: str = "", exchange: str = "", timeframe: str = "") -> DataStatus:
        return DataStatus("none", "Not configured", "No market-data provider is selected.", "unconfigured")

    def get_candles(self, symbol: str, exchange: str, timeframe: str) -> pd.DataFrame:
        return pd.DataFrame(columns=["time", "open", "high", "low", "close", "is_closed"])


class CsvFolderAdapter(MarketDataAdapter):
    """User-supplied historical files. This is not a live or delayed feed.

    File name: {EXCHANGE}_{SYMBOL}_{TIMEFRAME}.csv
    Columns: time, open, high, low, close, and optional volume.
    Timestamps are exchange-local. Every row is a closed historical candle.
    """

    mode = "csv"
    kind = "historical"
    max_rows = 20000

    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or OHLCV_DIR

    def path_for(self, symbol: str, exchange: str, timeframe: str) -> Path:
        name = f"{exchange.upper()}_{symbol.upper()}_{timeframe}.csv"
        return self.folder / name

    def status(self, symbol: str = "", exchange: str = "", timeframe: str = "") -> DataStatus:
        if not symbol:
            return DataStatus("csv", "Historical files", "CSV mode reads files you supply. It is not a live feed.", "historical")
        path = self.path_for(symbol, exchange, timeframe)
        if not path.exists():
            return DataStatus("csv", "No file", f"Missing {path.name}.", "historical")
        return DataStatus("csv", "Historical file", path.name, "historical")

    def get_candles(self, symbol: str, exchange: str, timeframe: str) -> pd.DataFrame:
        path = self.path_for(symbol, exchange, timeframe)
        if not path.exists():
            return pd.DataFrame(columns=["time", "open", "high", "low", "close", "is_closed"])
        try:
            frame = pd.read_csv(path)
        except (OSError, pd.errors.ParserError, UnicodeError):
            return pd.DataFrame(columns=["time", "open", "high", "low", "close", "is_closed"])
        if frame.empty:
            return pd.DataFrame(columns=["time", "open", "high", "low", "close", "is_closed"])
        frame.columns = [str(column).strip().lower() for column in frame.columns]
        required = {"time", "open", "high", "low", "close"}
        if not required.issubset(frame.columns):
            return pd.DataFrame(columns=["time", "open", "high", "low", "close", "is_closed"])
        if len(frame) > self.max_rows:
            frame = frame.tail(self.max_rows)
        frame = frame.copy()
        frame["is_closed"] = True
        return frame


def build_adapter(mode: str, folder: Path | None = None) -> MarketDataAdapter:
    if mode == "csv":
        return CsvFolderAdapter(folder)
    return UnconfiguredAdapter()


def market_session(now: pd.Timestamp) -> str:
    """NSE regular session in Asia/Kolkata. Exchange holidays are not included."""
    if now.tzinfo is None:
        stamp = now
    else:
        stamp = now.tz_convert("Asia/Kolkata").tz_localize(None)
    if stamp.weekday() >= 5:
        return "Closed"
    minutes = stamp.hour * 60 + stamp.minute
    if 9 * 60 <= minutes < 9 * 60 + 15:
        return "Pre-open"
    if 9 * 60 + 15 <= minutes <= 15 * 60 + 30:
        return "Open"
    return "Closed"
