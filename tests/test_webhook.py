import json
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

import urllib.error
import urllib.request

from services.database_service import Database
from services.webhook_server import RateLimiter, Rejected, Server, parse_alert, tokens_match


def _post(port: int, token: str, body: str, length: int | None = None, path: str | None = None) -> tuple[int, str]:
    data = body.encode("utf-8")
    target = path or f"/webhook/{token}"
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{target}",
        data=data,
        method="POST",
    )
    if length is not None:
        request.add_header("Content-Length", str(length))
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def _payload(when: str | None = None, **overrides) -> str:
    stamp = when or datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M")
    body = {
        "signal_id": f"NSE|RELIANCE|5|{stamp}",
        "symbol": "RELIANCE",
        "exchange": "NSE",
        "timeframe": "5",
        "time": stamp,
        "open": 100.0,
        "high": 110.0,
        "low": 99.0,
        "close": 108.0,
        "supertrend": 101.0,
        "st_pass": True,
        "rsi": 74.0,
        "rsi_pass": True,
        "r1": 105.0,
        "pivot_pass": True,
        "bb_upper": 107.0,
        "bb_pass": True,
        "buy": True,
        "closed": True,
    }
    body.update(overrides)
    return json.dumps(body)


def test_token_compare_and_bad_payloads():
    assert tokens_match("same-secret-value", "same-secret-value")
    assert not tokens_match("same-secret-value", "other-secret-value")
    payload = parse_alert(_payload())
    assert payload["symbol"] == "RELIANCE"
    assert payload["timeframe"] == "5m"
    assert payload["close"] == 108.0
    for sample in (
        "BUY|NSE:RELIANCE|2450.50|2026-11-11 09:35",
        _payload(buy=False),
        _payload(closed=False),
        _payload(rsi_pass=False),
        _payload(time="2020-01-01 09:35", signal_id="NSE|RELIANCE|5|2020-01-01 09:35"),
        "{",
    ):
        try:
            parse_alert(sample)
        except Rejected:
            continue
        raise AssertionError("payload was accepted")


def test_webhook_auth_and_duplicates():
    seen: list[str] = []

    def on_buy(payload: dict) -> str:
        key = str(payload["signal_id"])
        if key in seen:
            return "duplicate"
        seen.append(key)
        return "saved"

    server = Server(("127.0.0.1", 0), "new-secret-value-ok", on_buy)
    port = server.server_address[1]
    thread_started = threading.Thread(target=server.serve_forever, daemon=True)
    thread_started.start()
    body = _payload()
    try:
        status, text = _post(port, "new-secret-value-ok", body)
        assert status == 200 and text == "saved"
        status, text = _post(port, "new-secret-value-ok", body)
        assert status == 409 and text == "duplicate"
        status, _text = _post(port, "old-secret-value-ok", body)
        assert status == 404
        status, _text = _post(port, "new-secret-value-ok", body, path="/webhook")
        assert status == 404
        status, text = _post(port, "new-secret-value-ok", "HELLO")
        assert status == 400 and text == "rejected"
        status, text = _post(port, "new-secret-value-ok", "x" * 5000, length=5000)
        assert status == 400
        status, text = _post(port, "new-secret-value-ok", '{"verify":true}')
        assert status == 200 and text == "verified"
        assert len(seen) == 1
    finally:
        server.shutdown()
        server.server_close()


def test_rate_limiter_blocks_the_extra_call():
    limiter = RateLimiter(max_calls=2, window_seconds=10)
    assert limiter.allow(1)
    assert limiter.allow(2)
    assert not limiter.allow(3)


def test_sqlite_keeps_a_signal_after_the_watchlist_row_is_removed(tmp_path):
    db = Database(tmp_path / "trade.db")
    db.seed_alert_settings(True, True, "system", 60, True)
    assert db.add_watch("RELIANCE", "NSE") == "added"
    assert (
        db.insert_signal(
            symbol="RELIANCE",
            exchange="NSE",
            timeframe="5m",
            candle_time="2026-11-11 09:35",
            price=2450.5,
            rsi=72.0,
            supertrend_status="PASS",
            pivot_status="PASS",
            bollinger_status="PASS",
            source="Local engine",
        )
        == "saved"
    )
    assert (
        db.insert_signal(
            symbol="RELIANCE",
            exchange="NSE",
            timeframe="5m",
            candle_time="2026-11-11 09:35",
            price=2450.5,
            rsi=72.0,
            supertrend_status="PASS",
            pivot_status="PASS",
            bollinger_status="PASS",
            source="Local engine",
        )
        == "duplicate"
    )
    item = db.watchlist()[0]
    db.remove_watch(item.id)
    assert db.watchlist() == []
    rows = db.query_signals(symbol="RELIANCE")
    assert len(rows) == 1
    assert rows[0].price == 2450.5
    assert db.count_signals_on("2026-11-11") == 1
    backup = db.backup(tmp_path / "backups")
    db.remove_watch(item.id)
    db.restore(backup)
    assert db.query_signals(symbol="RELIANCE")[0].candle_time == "2026-11-11 09:35"
    db.close()
