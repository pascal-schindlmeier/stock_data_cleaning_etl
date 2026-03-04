import pandas as pd
import numpy as np
import logging

# Logger Setup
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    ch.setFormatter(formatter)
    logger.addHandler(ch)

def standardize_timezone(df: pd.DataFrame) -> pd.DataFrame:
    """
    Standardisiert die DatetimeIndex-Zeitzone auf UTC und konvertiert sie dann in 'Europe/Berlin'.
    Das DataFrame muss einen DatetimeIndex haben.
    """
    df_copy = df.copy()
    if df_copy.index.tz is None:
        # Lokale oder naive Zeitstempel auf UTC zwingen
        df_copy.index = pd.to_datetime(df_copy.index, utc=True)
    else:
        # Falls eine andere Zeitzone besteht, erst auf UTC konvertieren
        df_copy.index = df_copy.index.tz_convert('UTC')
        
    # Am Ende in Europe/Berlin umwandeln
    df_copy.index = df_copy.index.tz_convert('Europe/Berlin')
    return df_copy


def remove_crypto_weekends(df: pd.DataFrame) -> pd.DataFrame:
    """
    Filtert Wochenenddaten aus dem DataFrame heraus, damit Krypto-Zeitreihen
    mit regulären Handelsdaten harmonieren.
    1 = Dienstag... 5 = Samstag, 6 = Sonntag.
    """
    df_copy = df.copy()
    mask = ~df_copy.index.dayofweek.isin([5, 6])
    return df_copy[mask]


def handle_missing_data(df: pd.DataFrame) -> pd.DataFrame:
    """
    Interpoliert fehlende Daten, wenn <= 5% der Datenpunkte fehlen.
    Wenn > 5% fehlen, wird der Datensatz verworfen (gibt leeres DataFrame zurück)
    und eine Warnung geloggt.
    """
    df_copy = df.copy()
    
    # Anteil der fehlenden Zeilen errechnen (für jede Spalte relevant, insb. 'Close')
    missing_ratio = df_copy.isnull().any(axis=1).mean()
    
    if missing_ratio > 0.05:
        logger.warning(f"Dropping dataset: Missing data ratio ({missing_ratio*100:.2f}%) exceeds threshold of 5%.")
        return pd.DataFrame()
    elif missing_ratio > 0:
        logger.info(f"Interpolating missing data ({missing_ratio*100:.2f}% missing limit).")
        # Lineare Interpolation nur für numerische Spalten
        numeric_cols = df_copy.select_dtypes(include=[np.number]).columns
        df_copy[numeric_cols] = df_copy[numeric_cols].interpolate(method='linear', limit_direction='both')
        # Für Strings (z.B. Ticker, Asset_Class) Vorwärtsauffüllen
        non_numeric_cols = df_copy.columns.difference(numeric_cols)
        df_copy[non_numeric_cols] = df_copy[non_numeric_cols].ffill().bfill()
        
    return df_copy


def detect_outliers(df: pd.DataFrame, col: str = 'Close') -> pd.DataFrame:
    """
    Prüft die täglichen log-Renditen. Schließt Reihen aus, 
    die > +100% oder < -50% Rendite zum Vortag aufweisen (Outlier).
    """
    df_copy = df.copy()
    if col not in df_copy.columns:
        return df_copy
        
    # Log Rendite = ln(P_t / P_{t-1})
    log_returns = np.log(df_copy[col] / df_copy[col].shift(1))
    
    # Thresholds: > +100% (log(2) ≈ 0.693), < -50% (log(0.5) ≈ -0.693)
    # Statt log-Grenzen nutzen wir direkte %-Veränderung:
    pct_returns = df_copy[col].pct_change()
    
    outliers = (pct_returns > 1.0) | (pct_returns < -0.5)
    
    if outliers.any():
        num_outliers = outliers.sum()
        logger.error(f"Detected {num_outliers} outliers in log-returns (> +100% or < -50%). Plausibility logic triggered.")
        # Herausfiltern dieser Zeilen
        df_copy = df_copy.drop(df_copy[outliers].index)
        
    return df_copy
