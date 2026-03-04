import pandas as pd
import logging

# Logger Setup
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    ch.setFormatter(formatter)
    logger.addHandler(ch)


def convert_to_eur(df_asset: pd.DataFrame, df_fx: pd.DataFrame) -> pd.DataFrame:
    """
    Konvertiert die Asset-Preise (Close, Adjusted_Close) in EUR basierend auf historischen FX-Daten (EURUSD).
    Nimmt an, dass df_fx die Historie für 1 EUR in der Fremdwährung darstellt (z.B. EUR/USD -> FX_Rate z.B. 1.10).
    Umrechnung: Preis_EUR = Preis_USD / FX_Rate.
    """
    df = df_asset.copy()
    
    if 'Currency' not in df.columns or df.empty:
        return df
        
    # Wenn alle Assets bereits EUR sind, beende
    if (df['Currency'] == 'EUR').all():
        logger.info("All assets are already in EUR currency.")
        return df
        
    # Erstelle eine Maske für alle Assets in Fremdwährung (in unserem Kontext meist USD)
    non_eur_mask = df['Currency'] != 'EUR'
    
    # Isoliere die Exchange Rates
    # Wir nehmen an, dass 'Close' des FX-Dataframes der entsprechende Wechselkurs ist.
    if 'Close' not in df_fx.columns:
        logger.error("'Close' column missing in FX dataframe.")
        raise ValueError("FX dataframe must contain a 'Close' column representing the exchange rate.")
        
    fx_series = df_fx['Close'].rename('FX_Rate')
    
    # Join der FX Rates an unser Haupt-DataFrame
    # Das DataFrame hat den Type DatetimeIndex, wir mergen via left join, 
    # sodass wir für jeden Asset-Kalendertag einen FX-Wert haben.
    df = df.join(fx_series, how='left')
    
    # Füllen von potenziellen Datenlücken ('NaN') in den Cross Rates
    # durch Forward Fill (z.B. bei Währungspaaren an Wochenenden/Feiertagen)
    # und Backward Fill (falls der erste bekannte Preis fehlt)
    df['FX_Rate'] = df['FX_Rate'].ffill().bfill()
    
    # Anwenden der Umrechnung nur für die geänderten Spalten und Non-EUR
    # Logik: x USD / (1.10 USD / 1 EUR) = (x / 1.10) EUR
    cols_to_convert = ['Close', 'Adjusted_Close']
    for col in cols_to_convert:
        if col in df.columns:
            # Iteriere und teile
            df.loc[non_eur_mask, col] = df.loc[non_eur_mask, col] / df.loc[non_eur_mask, 'FX_Rate']
            
    # Wir aktualisieren den Currency Tracker final 
    df.loc[non_eur_mask, 'Currency'] = 'EUR'
    
    # Das temporäre Rate Attribute wird wieder entfernt
    df = df.drop(columns=['FX_Rate'])
    
    logger.info("Successfully converted currencies (Close, Adjusted_Close) to EUR based on FX rates.")
    return df
