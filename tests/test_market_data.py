import pandas as pd

from core.market_data import CsvFolderAdapter, UnconfiguredAdapter, market_session


def test_unconfigured_adapter_returns_no_candles():
    adapter = UnconfiguredAdapter()
    assert adapter.get_candles("RELIANCE", "NSE", "5m").empty
    assert adapter.status().kind == "unconfigured"


def test_csv_adapter_skips_missing_and_incomplete_files(tmp_path):
    adapter = CsvFolderAdapter(tmp_path)
    assert adapter.get_candles("RELIANCE", "NSE", "5m").empty
    broken = tmp_path / "NSE_RELIANCE_5m.csv"
    broken.write_text("not,a,candle\n1,2,3\n", encoding="utf-8")
    assert adapter.get_candles("RELIANCE", "NSE", "5m").empty
    broken.write_text(
        "time,open,high,low,close\n2026-11-11 09:15,1,2,0.5,1.5\nbad,x,x,x,x\n",
        encoding="utf-8",
    )
    frame = adapter.get_candles("RELIANCE", "NSE", "5m")
    assert len(frame) == 2
    assert bool(frame.iloc[0]["is_closed"])
    assert adapter.status("RELIANCE", "NSE", "5m").kind == "historical"


def test_market_session_uses_nse_clock():
    assert market_session(pd.Timestamp("2026-11-11 09:20")) == "Open"
    assert market_session(pd.Timestamp("2026-11-11 09:05")) == "Pre-open"
    assert market_session(pd.Timestamp("2026-11-11 16:00")) == "Closed"
    assert market_session(pd.Timestamp("2026-11-14 10:00")) == "Closed"
