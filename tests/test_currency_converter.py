import pytest
import pandas as pd
import numpy as np

from src.currency_converter import convert_to_eur

@pytest.fixture
def sample_usd_asset():
    dates = pd.date_range("2023-01-01", "2023-01-03", tz="Europe/Berlin")
    df = pd.DataFrame({
        "Ticker": ["AAPL", "AAPL", "AAPL"],
        "Asset_Class": ["Stock"] * 3,
        "Currency": ["USD", "USD", "USD"],
        "Close": [110.0, 110.0, 110.0],
        "Adjusted_Close": [110.0, 110.0, 110.0],
        "Volume": [1000, 1000, 1000]
    }, index=dates)
    df.index.name = "Date"
    return df

@pytest.fixture
def sample_eurusd_fx():
    # Angenommen, EURUSD=X notiert bei 1.10 (1 EUR = 1.10 USD)
    dates = pd.date_range("2023-01-01", "2023-01-03", tz="Europe/Berlin")
    df = pd.DataFrame({
        "Close": [1.10, 1.10, 1.10]
    }, index=dates)
    df.index.name = "Date"
    return df

def test_convert_to_eur(sample_usd_asset, sample_eurusd_fx):
    df_eur = convert_to_eur(sample_usd_asset, sample_eurusd_fx)
    
    # 110 USD / 1.10 = 100 EUR
    assert (df_eur['Currency'] == 'EUR').all()
    assert np.allclose(df_eur['Close'], 100.0)
    assert np.allclose(df_eur['Adjusted_Close'], 100.0)
    
    # Volumen darf sich nicht verändern (steht z.B. für Aktienanzahl)
    assert (df_eur['Volume'] == 1000).all()

def test_convert_already_eur(sample_usd_asset, sample_eurusd_fx):
    # Wenn Währung schon EUR ist, sollte nichts umgerechnet werden
    sample_eur_asset = sample_usd_asset.copy()
    sample_eur_asset['Currency'] = 'EUR'
    sample_eur_asset['Close'] = 100.0
    sample_eur_asset['Adjusted_Close'] = 100.0
    
    df_eur = convert_to_eur(sample_eur_asset, sample_eurusd_fx)
    
    assert (df_eur['Currency'] == 'EUR').all()
    assert np.allclose(df_eur['Close'], 100.0)
    assert np.allclose(df_eur['Adjusted_Close'], 100.0)

def test_convert_missing_fx_dates(sample_usd_asset):
    # Wenn an Feiertagen oder Wochenenden keine FX Daten da sind (Lücke) 
    # sollte ffill greifen
    dates = [pd.Timestamp("2023-01-01", tz="Europe/Berlin"), 
             pd.Timestamp("2023-01-03", tz="Europe/Berlin")] # 02.01. fehlt
    df_fx_gaps = pd.DataFrame({
        "Close": [1.10, 1.20]
    }, index=dates)
    
    df_eur = convert_to_eur(sample_usd_asset, df_fx_gaps)
    
    # Der 01.01 = 110 / 1.10 = 100
    # Der 02.01 (Fehlt in FX, durch ffill übernommen, also geteilt durch 1.10) -> 100
    # Der 03.01 = 110 / 1.20 = 91.666...
    assert np.allclose(df_eur['Close'].iloc[0], 100.0)
    assert np.allclose(df_eur['Close'].iloc[1], 100.0)
    assert np.allclose(df_eur['Close'].iloc[2], 110.0 / 1.20)
