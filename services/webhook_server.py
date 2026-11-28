"""Local TradingView webhook. Binds to 127.0.0.1 only."""

from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse
from zoneinfo import ZoneInfo

from core.alert_manager import AlertManager
from core.secrets import load_secret, rotate_secret, tokens_match
from services.database_service import Database

LOGGER = logging.getLogger("trade.webhook")
MAX_BODY = 4096
MAX_TOKEN_LEN = 128
TIME_FMT = "%Y-%m-%d %H:%M"
SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9&-]{0,19}$")
MAX_AGE = timedelta(hours=48)
MAX_FUTURE = timedelta(minutes=15)
_TIMEFRAMES = {
    "1": "1m",
    "3": "3m",
    "5": "5m",
    "15": "15m",
    "30": "30m",
    "60": "1h",
    "120": "2h",
    "240": "4h",
    "D": "1D",
    "1D": "1D",
    "W": "1W",
}


class Rejected(Exception):
    """The body is not a completed BUY message."""


def tighten_secret_acl(path) -> None:
    """Kept so older imports do not break. New secrets use core.secrets."""
    return None


def parse_alert(body: str) -> dict[str, object]:
    """Require a completed candle where all four BUY flags are true."""
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise Rejected() from exc
    if not isinstance(data, dict):
        raise Rejected()
    if data.get("closed") is not True or data.get("buy") is not True:
        raise Rejected()
    for flag in ("st_pass", "rsi_pass", "pivot_pass", "bb_pass"):
        if data.get(flag) is not True:
            raise Rejected()
    symbol = str(data.get("symbol", "")).strip().upper()
    exchange = str(data.get("exchange", "")).strip().upper()
    timeframe = str(data.get("timeframe", "")).strip()
    when = str(data.get("time", "")).strip()
    signal_id = str(data.get("signal_id", "")).strip()
    if SYMBOL_RE.fullmatch(symbol) is None or exchange not in {"NSE", "BSE"}:
        raise Rejected()
    if not timeframe or len(timeframe) > 8 or any(char.isspace() for char in timeframe):
        raise Rejected()
    try:
        stamp = datetime.strptime(when, TIME_FMT).replace(tzinfo=ZoneInfo("Asia/Kolkata"))
    except ValueError as exc:
        raise Rejected() from exc
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    if stamp < now - MAX_AGE or stamp > now + MAX_FUTURE:
        raise Rejected()
    opened = _number(data, "open")
    high = _number(data, "high")
    low = _number(data, "low")
    close = _number(data, "close")
    if close <= 0 or high < low or opened < low or opened > high or close < low or close > high:
        raise Rejected()
    canonical = f"{exchange}|{symbol}|{timeframe}|{when}"
    if signal_id != canonical:
        raise Rejected()
    stored_timeframe = _TIMEFRAMES.get(timeframe, timeframe)
    return {
        "signal_id": canonical,
        "symbol": symbol,
        "exchange": exchange,
        "timeframe": stored_timeframe,
        "time": when,
        "open": opened,
        "high": high,
        "low": low,
        "close": close,
        "rsi": _number(data, "rsi"),
        "supertrend": _number(data, "supertrend"),
        "r1": _number(data, "r1"),
        "bb_upper": _number(data, "bb_upper"),
    }


def is_verify(body: str) -> bool:
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return False
    return isinstance(data, dict) and set(data) == {"verify"} and data.get("verify") is True


def _number(data: dict, name: str) -> float:
    try:
        value = float(data[name])
    except (KeyError, TypeError, ValueError) as exc:
        raise Rejected() from exc
    if not math.isfinite(value):
        raise Rejected()
    return value


class RateLimiter:
    def __init__(self, max_calls: int = 60, window_seconds: float = 60.0) -> None:
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self._times: deque[float] = deque()

    def allow(self, now: float) -> bool:
        while self._times and now - self._times[0] > self.window_seconds:
            self._times.popleft()
        if len(self._times) >= self.max_calls:
            return False
        self._times.append(now)
        return True


class WebhookRuntime:
    def __init__(self) -> None:
        self.server: Server | None = None
        self.thread: threading.Thread | None = None
        self.listening = False
        self.connection_verified = False
        self.last_error = ""
        self._lock = threading.Lock()

    def status(self) -> str:
        if self.listening:
            return "Listening"
        if self.last_error:
            return "Not listening"
        return "Stopped"

    @property
    def last_event(self) -> str:
        if self.server is None:
            return ""
        return self.server.last_event

    @property
    def last_event_at(self) -> str:
        if self.server is None:
            return ""
        return self.server.last_event_at

    def ensure(self, host: str, port: int, token: str, on_buy) -> None:
        with self._lock:
            if self.listening and self.server is not None and self.server.server_address[1] == port:
                self.server.token = token
                self.server.on_buy = on_buy
                return
            self._stop_unlocked()
            try:
                server = Server((host, port), token, on_buy)
            except OSError as exc:
                self.listening = False
                self.last_error = f"Port {port} is in use. Stop alert_logger.py if it is running."
                LOGGER.error("Webhook did not start: %s", exc)
                return
            self.server = server
            self.thread = threading.Thread(target=server.serve_forever, name="trade-webhook", daemon=True)
            self.thread.start()
            self.listening = True
            self.last_error = ""
            LOGGER.info("Webhook listening on %s:%s", host, port)
            self.connection_verified = _verify_loopback(host, port, token)

    def stop(self) -> None:
        with self._lock:
            self._stop_unlocked()

    def _stop_unlocked(self) -> None:
        server = self.server
        self.server = None
        self.listening = False
        self.connection_verified = False
        if server is not None:
            server.shutdown()
            server.server_close()


def _verify_loopback(host: str, port: int, token: str) -> bool:
    """Confirm this process can authenticate a local check. Do not log the URL."""
    if host not in {"127.0.0.1", "localhost"}:
        return False
    for attempt in range(2):
        request = urllib.request.Request(
            f"http://{host}:{port}/webhook/{token}",
            data=b'{"verify":true}',
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                return response.status == 200 and response.read() == b"verified"
        except Exception:
            if attempt == 0:
                time.sleep(0.05)
    LOGGER.warning("Local webhook check did not succeed")
    return False


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        return

    def do_GET(self) -> None:  # noqa: N802
        self._send(404, "not found")

    def do_POST(self) -> None:  # noqa: N802
        limiter: RateLimiter = self.server.limiter  # type: ignore[attr-defined]
        if not limiter.allow(time.monotonic()):
            self._send(429, "busy")
            return
        body = self._read_body()
        presented = self._presented_token()
        expected = self.server.token  # type: ignore[attr-defined]
        if presented is None or not tokens_match(presented, expected):
            self._send(404, "not found")
            return
        if body is None:
            self._send(400, "rejected")
            return
        if is_verify(body):
            self.server.last_event = "verified"  # type: ignore[attr-defined]
            self._send(200, "verified")
            return
        try:
            payload = parse_alert(body)
        except Rejected:
            self.server.last_event = "rejected"  # type: ignore[attr-defined]
            self._send(400, "rejected")
            return
        try:
            result = self.server.on_buy(payload)  # type: ignore[attr-defined]
        except Exception:
            LOGGER.exception("Webhook handler failed")
            self._send(500, "error")
            return
        codes = {"saved": 200, "duplicate": 409, "inactive": 403, "not-in-list": 403}
        self.server.last_event = result  # type: ignore[attr-defined]
        self.server.last_event_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")  # type: ignore[attr-defined]
        self._send(codes.get(result, 400), result)

    def _presented_token(self) -> str | None:
        parts = urlparse(self.path).path.split("/")
        if len(parts) != 3 or parts[1] != "webhook" or not parts[2]:
            return None
        presented = unquote(parts[2])
        if len(presented) > MAX_TOKEN_LEN:
            return None
        return presented

    def _read_body(self) -> str | None:
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return None
        if length < 0 or length > MAX_BODY:
            return None
        try:
            return self.rfile.read(length).decode("utf-8")
        except UnicodeDecodeError:
            return None

    def _send(self, code: int, text: str) -> None:
        payload = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], token: str, on_buy) -> None:
        self.token = token
        self.on_buy = on_buy
        self.limiter = RateLimiter()
        self.last_event = ""
        self.last_event_at = ""
        super().__init__(address, Handler)


def accept_buy(db: Database, alerts: AlertManager, payload: dict) -> str:
    symbol = str(payload["symbol"])
    exchange = str(payload["exchange"])
    matches = [item for item in db.watchlist() if item.symbol == symbol and item.exchange == exchange]
    if not matches:
        return "not-in-list"
    if not matches[0].active:
        return "inactive"
    return alerts.record(
        symbol=symbol,
        exchange=exchange,
        timeframe=str(payload["timeframe"]),
        candle_time=str(payload["time"]),
        price=float(payload["close"]),
        rsi=float(payload["rsi"]),
        supertrend_pass=True,
        pivot_pass=True,
        bollinger_pass=True,
        source="TradingView",
        notify=True,
        signal_id=str(payload["signal_id"]),
        open_price=float(payload["open"]),
        high_price=float(payload["high"]),
        low_price=float(payload["low"]),
        supertrend_value=float(payload["supertrend"]),
        r1_value=float(payload["r1"]),
        bb_upper=float(payload["bb_upper"]),
        buy_status="PASS",
    )
