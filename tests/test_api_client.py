import pytest
import pandas as pd
import numpy as np
from unittest.mock import patch
import os

from src.api_client import fetch_yfinance_data, update_ticker_data

@pytest.fixture
def mock_yf_download_full():
    dates = pd.date_range("2023-01-01", "2023-01-05", tz="America/New_York")
    df = pd.DataFrame({
        "Open": [100]*5,
        "High": [105]*5,
        "Low": [95]*5,
        "Close": [100, 101, 102, 103, 104],
        "Adj Close": [100, 101, 102, 103, 104],
        "Volume": [1000]*5
    }, index=dates)
    return df

@pytest.fixture
def mock_yf_download_incremental():
    # Neue Daten ab 06.01
    dates = pd.date_range("2023-01-06", "2023-01-07", tz="America/New_York")
    df = pd.DataFrame({
        "Open": [105]*2,
        "High": [110]*2,
        "Low": [100]*2,
        "Close": [105, 106],
        "Adj Close": [105, 106],
        "Volume": [1000]*2
    }, index=dates)
    return df

@pytest.fixture
def mock_yf_download_empty():
    return pd.DataFrame()


@patch('src.api_client.yf.download')
def test_fetch_yfinance_data(mock_download, mock_yf_download_full):
    mock_download.return_value = mock_yf_download_full
    
    df = fetch_yfinance_data("AAPL", "Stock", "USD")
    
    assert not df.empty
    assert len(df) == 5
    assert "Adjusted_Close" in df.columns
    assert df["Ticker"].iloc[0] == "AAPL"
    assert df["Currency"].iloc[0] == "USD"
    assert df["Asset_Class"].iloc[0] == "Stock"
    # Prüfe, ob die Zeitzone korrekt zu UTC standardisiert wurde
    assert str(df.index.tz) == "UTC"


@patch('src.api_client.yf.download')
def test_update_ticker_data_full(mock_download, mock_yf_download_full, tmp_path):
    # tmp_path ist ein isoliertes temporäres Verzeichnis (eingebaut in Pytest)
    mock_download.return_value = mock_yf_download_full
    data_dir = str(tmp_path)
    
    df = update_ticker_data("AAPL", "Stock", "USD", data_dir=data_dir)
    
    assert not df.empty
    assert len(df) == 5
    
    # Check if saved to parquet accurately
    parquet_path = os.path.join(data_dir, "AAPL.parquet")
    assert os.path.exists(parquet_path)
    
    loaded_df = pd.read_parquet(parquet_path)
    assert len(loaded_df) == 5
    assert list(loaded_df["Close"].values) == [100, 101, 102, 103, 104]


@patch('src.api_client.yf.download')
def test_update_ticker_data_incremental(mock_download, mock_yf_download_incremental, tmp_path):
    data_dir = str(tmp_path)
    parquet_path = os.path.join(data_dir, "AAPL.parquet")
    
    # 1. Simuliere einen existierenden Cache (Daten bis 2023-01-05)
    dates = pd.date_range("2023-01-01", "2023-01-05", tz="UTC")
    existing_df = pd.DataFrame({
        "Ticker": ["AAPL"]*5,
        "Asset_Class": ["Stock"]*5,
        "Currency": ["USD"]*5,
        "Close": [100.0, 101.0, 102.0, 103.0, 104.0],
        "Adjusted_Close": [100.0, 101.0, 102.0, 103.0, 104.0],
        "Volume": [1000]*5
    }, index=dates)
    existing_df.index.name = "Date"
    existing_df.to_parquet(parquet_path)
    
    # 2. Führe update() aus. API-Aufruf liefert die incremental Daten
    mock_download.return_value = mock_yf_download_incremental
    
    df_final = update_ticker_data("AAPL", "Stock", "USD", data_dir=data_dir)
    
    # Ergebnis müssen 7 Zeilen sein (5 aus Cache + 2 neue)
    assert len(df_final) == 7
    # Der letzte Punkt sollte der 07. Januar sein
    assert df_final.index.max().strftime('%Y-%m-%d') == "2023-01-07"
    assert list(df_final['Close'].values) == [100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0]

    # Wichtig: Prüfe, ob die Methode NUR nach den neuen Tagen fragt, und nicht die API missbruacht
    mock_download.assert_called_once()
    call_kwargs = mock_download.call_args[1]
    assert call_kwargs["start"] == "2023-01-06" # Last_date + 1 Tag
