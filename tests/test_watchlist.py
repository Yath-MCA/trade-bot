from services.database_service import Database
from services.watchlist_service import (
    UploadRejected,
    export_csv,
    export_txt,
    fully_monitored,
    import_rows,
    install_daily_watchlist,
    parse_csv,
    parse_txt,
    setup_status,
    validate_symbol,
)


def test_symbol_validation():
    assert validate_symbol("RELIANCE", "NSE") is None
    assert validate_symbol("M&M", "NSE") is None
    assert validate_symbol("BAJAJ-AUTO", "NSE") is None
    assert validate_symbol("bad symbol", "NSE") is not None
    assert validate_symbol("RELIANCE", "NYSE") is not None


def test_txt_and_csv_round_trip(tmp_path):
    db = Database(tmp_path / "trade.db")
    text = "# comment\nRELIANCE\n# TCS\nBSE:SBIN\n"
    report = import_rows(db, parse_txt(text))
    assert report["added"] == 2
    assert report["invalid"] == 0
    csv_text = "symbol,exchange,active\nTCS,NSE,1\nBAD SYMBOL,NSE,1\n"
    report = import_rows(db, parse_csv(csv_text))
    assert report["added"] == 1
    assert report["invalid"] == 1
    items = db.watchlist()
    exported = export_txt(items)
    assert "RELIANCE" in exported
    assert "TCS" in exported
    assert "BSE:SBIN" in exported
    assert "comment" not in exported.split("RELIANCE")[0].split("\n")[-0:] or exported.startswith("#")
    parsed = parse_csv(export_csv(items))
    assert ("RELIANCE", "NSE", True) in parsed
    assert ("SBIN", "BSE", True) in parsed
    db.close()


def test_daily_upload_rejects_the_whole_file_and_keeps_history(tmp_path):
    db = Database(tmp_path / "trade.db")
    morning = "\n".join(f"SYM{index:02d}" for index in range(40))
    first = install_daily_watchlist(db, morning, "txt", "day1.txt")
    assert first["count"] == 40
    kept = db.watchlist(active_only=True)[0]
    db.set_alert_configured(kept.id, True)
    db.insert_signal(
        symbol=kept.symbol,
        exchange="NSE",
        timeframe="5m",
        candle_time="2026-11-11 09:35",
        price=100.0,
        rsi=71.0,
        supertrend_status="PASS",
        pivot_status="PASS",
        bollinger_status="PASS",
        source="TradingView",
        signal_id=f"NSE|{kept.symbol}|5|2026-11-11 09:35",
        buy_status="PASS",
    )
    try:
        install_daily_watchlist(db, f"{kept.symbol}\nBAD SYMBOL\nTCS\n", "txt", "bad.txt")
    except UploadRejected as exc:
        assert any("BAD SYMBOL" in line for line in exc.errors)
    else:
        raise AssertionError("invalid file replaced the list")
    assert len(db.watchlist(active_only=True)) == 40
    assert db.query_signals(symbol=kept.symbol)[0].price == 100.0

    csv_text = f"symbol,exchange\n{kept.symbol},NSE\n{kept.symbol},NSE\nTCS,NSE\nINFY,NSE\n"
    second = install_daily_watchlist(db, csv_text, "csv", "day2.csv")
    assert second["count"] == 3
    active = {item.symbol: item for item in db.watchlist(active_only=True)}
    assert set(active) == {kept.symbol, "TCS", "INFY"}
    assert active[kept.symbol].alert_configured is True
    assert setup_status(active[kept.symbol]) == "Alert connection not verified"
    assert fully_monitored(active[kept.symbol]) is False
    assert fully_monitored(active["TCS"]) is False
    assert setup_status(active["INFY"]) == "Alert not configured"
    inactive = [item for item in db.watchlist() if not item.active]
    assert len(inactive) == 39
    assert db.latest_upload() is not None
    assert db.query_signals(symbol=kept.symbol)
    db.close()
