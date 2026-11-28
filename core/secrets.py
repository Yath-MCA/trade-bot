"""Webhook secret loaded from the environment or a local .env file.

The retired alert_token.txt value is never accepted again and is never logged.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
from pathlib import Path

from core import paths as _paths

_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = getattr(_paths, "ENV_FILE", _ROOT / ".env")
RETIRED_SECRET_FILE = getattr(_paths, "RETIRED_SECRET_FILE", _ROOT / "alert_token.txt")

LOGGER = logging.getLogger("trade.secrets")
ENV_KEY = "TRADE_WEBHOOK_SECRET"
MIN_TOKEN_LEN = 16
MAX_TOKEN_LEN = 128

_loaded = ""


def tokens_match(presented: str, expected: str) -> bool:
    """Compare secrets without leaking the expected value through timing."""
    return hmac.compare_digest(
        hashlib.sha256(presented.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


def peek_secret() -> str:
    """Return the secret already loaded in this process. Does not create one."""
    return _loaded


def load_secret() -> str:
    """Return the current secret, creating a new .env entry when none exists."""
    global _loaded
    retired = _read_retired()
    from_env = os.environ.get(ENV_KEY, "").strip()
    if from_env:
        _reject_retired(from_env, retired)
        _check_shape(from_env)
        _loaded = from_env
        return _loaded
    if ENV_FILE.exists():
        stored = _read_env_file(ENV_FILE)
        if stored:
            if retired and tokens_match(stored, retired):
                LOGGER.info("Replacing a webhook secret that matches the retired token file.")
                stored = _write_new_secret(retired)
            else:
                _check_shape(stored)
            _loaded = stored
            return _loaded
    _loaded = _write_new_secret(retired)
    LOGGER.info("Wrote a new webhook secret to .env. Update TradingView manually. The value was not logged.")
    return _loaded


def rotate_secret() -> None:
    """Create a different secret. TradingView is not updated by this call."""
    global _loaded
    retired = _read_retired()
    current = _loaded or _read_env_file(ENV_FILE)
    _loaded = _write_new_secret(retired, avoid=current)
    os.environ.pop(ENV_KEY, None)
    LOGGER.info("Rotated the webhook secret in .env. TradingView alerts must be updated manually.")


def _reject_retired(candidate: str, retired: str) -> None:
    if retired and tokens_match(candidate, retired):
        raise ValueError(
            "TRADE_WEBHOOK_SECRET still matches the retired alert_token.txt value. "
            "Remove that environment variable and start the app again so it can write a new .env secret. "
            "Then update every TradingView alert. The old value was not logged."
        )


def _check_shape(token: str) -> None:
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    if not MIN_TOKEN_LEN <= len(token) <= MAX_TOKEN_LEN or any(char not in allowed for char in token):
        raise ValueError("The webhook secret must be 16 to 128 url-safe characters.")


def _read_retired() -> str:
    if not RETIRED_SECRET_FILE.exists():
        return ""
    try:
        return RETIRED_SECRET_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _read_env_file(path: Path) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines:
        item = line.strip()
        if not item or item.startswith("#") or "=" not in item:
            continue
        key, value = item.split("=", 1)
        if key.strip() == ENV_KEY:
            return value.strip().strip('"').strip("'")
    return ""


def _write_new_secret(retired: str, avoid: str = "") -> str:
    token = ""
    for _ in range(5):
        token = secrets.token_urlsafe(32)
        if retired and tokens_match(token, retired):
            continue
        if avoid and tokens_match(token, avoid):
            continue
        break
    _check_shape(token)
    ENV_FILE.write_text(f"{ENV_KEY}={token}\n", encoding="utf-8")
    _tighten(ENV_FILE)
    return token


def _tighten(path: Path) -> None:
    if os.name != "nt":
        return
    username = os.environ.get("USERNAME", "")
    if not username:
        return
    import subprocess

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["icacls", str(path), "/inheritance:r", "/grant:r", f"{username}:(R,W)"],
        check=False,
        capture_output=True,
        creationflags=flags,
    )


class SecretRedactor(logging.Filter):
    """Remove the loaded secret from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        secret = peek_secret()
        if not secret:
            return True
        record.msg = str(record.msg).replace(secret, "[redacted]")
        if isinstance(record.args, tuple):
            record.args = tuple(_redact(secret, arg) for arg in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: _redact(secret, value) for key, value in record.args.items()}
        return True


def _redact(secret: str, value: object) -> object:
    if isinstance(value, str) and secret in value:
        return value.replace(secret, "[redacted]")
    return value
