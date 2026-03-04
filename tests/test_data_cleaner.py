import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timezone
import logging

from src.data_cleaner import (
    standardize_timezone,
    remove_crypto_weekends,
    handle_missing_data,
    detect_outliers
)

@pytest.fixture
def sample_stock_data():
    dates = pd.date_range(start="2023-01-01", end="2023-01-20", tz="UTC")
    df = pd.DataFrame({
        "Date": dates,
        "Ticker": ["AAPL"] * 20,
        "Asset_Class": ["Stock"] * 20,
        "Currency": ["USD"] * 20,
        "Close": [100.0 + i for i in range(20)],
        "Adjusted_Close": [100.0 + i for i in range(20)],
        "Volume": [1000] * 20
    })
    # Set ONE missing value (1 out of 20 = 5%)
    df.loc[df.index[3], "Close"] = np.nan
    df.loc[df.index[3], "Adjusted_Close"] = np.nan
    return df.set_index("Date")

@pytest.fixture
def sample_crypto_data():
    dates = pd.date_range(start="2023-01-06", end="2023-01-09", tz="UTC") # Fri to Mon
    df = pd.DataFrame({
        "Date": dates,
        "Ticker": ["BTC-USD"] * 4,
        "Asset_Class": ["Crypto"] * 4,
        "Currency": ["USD"] * 4,
        "Close": [20000, 20100, 20200, 20300], # index 1 and 2 are Sat/Sun
        "Adjusted_Close": [20000, 20100, 20200, 20300],
        "Volume": [100] * 4
    })
    return df.set_index("Date")

def test_standardize_timezone(sample_stock_data):
    df_berlin = standardize_timezone(sample_stock_data)
    assert str(df_berlin.index.tz) == "Europe/Berlin"

def test_remove_crypto_weekends(sample_crypto_data):
    # original length is 4 (Fri, Sat, Sun, Mon)
    df_cleaned = remove_crypto_weekends(sample_crypto_data)
    assert len(df_cleaned) == 2
    # Ensure Saturday (5) and Sunday (6) are removed
    assert not any(df_cleaned.index.dayofweek.isin([5, 6]))

def test_handle_missing_data(sample_stock_data):
    df_cleaned = handle_missing_data(sample_stock_data)
    # The NaN value at index 3 (2023-01-04) should be interpolated to 103.0
    assert df_cleaned['Close'].iloc[3] == 103.0
    assert not df_cleaned.isnull().values.any()

def test_handle_missing_data_drop(sample_stock_data):
    # Introduce more than 5% NaNs (we have 10 rows, so > 0.5 NaNs -> > 1 NaN for simplicity)
    sample_stock_data.loc[sample_stock_data.index[5], "Close"] = np.nan
    
    # Normally, if 2 out of 10 are NaN (20%), handle_missing_data should drop the whole dataset or raise/return empty depending on rules
    df_cleaned = handle_missing_data(sample_stock_data)
    assert df_cleaned.empty

def test_detect_outliers():
    # Construct data with an extreme outlier
    dates = pd.date_range(start="2023-01-01", end="2023-01-04", tz="UTC")
    df = pd.DataFrame({
        "Close": [100, 105, 300, 107] # 105 to 300 is > 100% jump, 300 to 107 is < -50% drop
    }, index=dates)
    
    # Expected to drop the outlier row or log it, depending on the implementation
    df_cleaned = detect_outliers(df)
    # both 300 and 107 are removed because the return vector compares the prev day
    assert len(df_cleaned) == 2
    assert 300 not in df_cleaned['Close'].values
