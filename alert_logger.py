"""Append TradingView BUY alarms to buy_log.txt.

Listens on 127.0.0.1 only. The secret is TRADE_WEBHOOK_SECRET in .env.
Do not run this at the same time as the dashboard; they share port 8787.
The dashboard is the normal way to start the receiver.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

HOST = "127.0.0.1"
PORT = 8787
ROOT = Path(__file__).resolve().parent
TOKEN_PATH = ROOT / "alert_token.txt"
STOCKS_PATH = ROOT / "stocks.txt"
LOG_PATH = ROOT / "buy_log.txt"
MAX_BODY = 4096
MAX_TOKEN_LEN = 128
MIN_TOKEN_LEN = 16
TIME_FMT = "%Y-%m-%d %H:%M"
SYMBOL_RE = re.compile(r"^[A-Za-z0-9._!:/-]+$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]+$")

_write_lock = threading.Lock()


class Rejected(Exception):
    """The request reached this PC but is not a BUY line to store."""


def tokens_match(presented: str, expected: str) -> bool:
    """Compare secrets without leaking the expected value through timing."""
    return hmac.compare_digest(
        hashlib.sha256(presented.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


def load_token() -> str:
    """Use the .env secret. Never read or recreate alert_token.txt."""
    from core.secrets import load_secret

    return load_secret()


def load_stocks() -> set[str]:
    """Morning allow-list. Blank lines and # comments are skipped."""
    if not STOCKS_PATH.exists():
        return set()
    names: set[str] = set()
    for line in STOCKS_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        names.add(line.casefold())
    return names


def symbol_keys(ticker: str) -> set[str]:
    """Full ticker plus the part after the exchange colon."""
    keys = {ticker.casefold()}
    if ":" in ticker:
        keys.add(ticker.split(":", 1)[1].casefold())
    return keys


def is_listed(ticker: str, names: set[str]) -> bool:
    return bool(symbol_keys(ticker) & names)


def parse_buy(body: str) -> tuple[str, str, str]:
    """Return ticker, price text, and candle time from the JSON BUY payload."""
    from services.webhook_server import Rejected as WebRejected
    from services.webhook_server import parse_alert

    try:
        payload = parse_alert(body)
    except WebRejected as exc:
        raise Rejected() from exc
    ticker = f"{payload['exchange']}:{payload['symbol']}"
    return ticker, str(payload["close"]), str(payload["time"])


def already_logged(ticker: str, when: str) -> bool:
    if not LOG_PATH.exists():
        return False
    wanted = ticker.casefold()
    for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) < 4:
            continue
        logged_when = fields[0] + " " + fields[1]
        if logged_when == when and fields[2].casefold() == wanted:
            return True
    return False


def append_buy(ticker: str, price: str, when: str) -> str:
    """Append one line, or return why it was skipped. Caller holds the lock."""
    names = load_stocks()
    if not is_listed(ticker, names):
        return "ignored"
    if already_logged(ticker, when):
        return "duplicate"
    line = f"{when} {ticker} {price}\n"
    with LOG_PATH.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
        handle.flush()
    return "saved"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        """Skip the default log. It would record the secret in the URL."""
        return

    def do_GET(self) -> None:  # noqa: N802
        self._send(404, "not found")

    def do_POST(self) -> None:  # noqa: N802
        body = self._read_body()
        presented = self._presented_token()
        if presented is None or not tokens_match(presented, self.server.token):
            self._send(404, "not found")
            return
        if body is None:
            self._send(400, "rejected")
            return
        try:
            ticker, price, when = parse_buy(body)
        except Rejected:
            self._send(400, "rejected")
            return
        with _write_lock:
            result = append_buy(ticker, price, when)
        if result == "saved":
            print(f"saved {when} {ticker} {price}", flush=True)
            self._send(200, "saved")
            return
        print(f"{result} {when} {ticker}", flush=True)
        self._send(200, result)

    def _presented_token(self) -> str | None:
        parts = urlparse(self.path).path.split("/")
        if len(parts) != 3 or parts[1] != "webhook" or not parts[2]:
            return None
        presented = unquote(parts[2])
        if len(presented) > MAX_TOKEN_LEN:
            return None
        return presented

    def _read_body(self) -> str | None:
        raw_length = self.headers.get("Content-Length", "")
        try:
            length = int(raw_length)
        except ValueError:
            return None
        if length < 0 or length > MAX_BODY:
            return None
        data = self.rfile.read(length)
        try:
            return data.decode("utf-8")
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

    def __init__(self, token: str) -> None:
        self.token = token
        super().__init__((HOST, PORT), Handler)


def main() -> None:
    token = load_token()
    server = Server(token)
    print(f"Listening on http://{HOST}:{PORT}", flush=True)
    print("Webhook secret is TRADE_WEBHOOK_SECRET in .env. It is not printed.", flush=True)
    print("Update the TradingView webhook URL yourself. This program cannot change TradingView.", flush=True)
    print(f"Morning list: {STOCKS_PATH.name}", flush=True)
    print(f"Log: {LOG_PATH.name}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
