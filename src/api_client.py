import pandas as pd
import yfinance as yf
import logging
import os
from datetime import datetime

# Logger Setup
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    ch.setFormatter(formatter)
    logger.addHandler(ch)


def fetch_yfinance_data(ticker: str, asset_class: str, currency: str, start_date: str = None) -> pd.DataFrame:
    """
    Lädt historische Daten für einen Ticker über yfinance herunter.
    Konvertiert das Schema in: Ticker, Asset_Class, Currency, Close, Adjusted_Close, Volume.
    Setzt den Zeitstempel zwingend auf UTC.
    """
    # Wenn kein Startdatum gesetzt ist, nehmen wir "1980-01-01" um sicher die Historie zu bekommen
    actual_start_date = start_date if start_date else "1980-01-01"
    logger.info(f"Fetching data for '{ticker}' starting from {actual_start_date}...")
    
    try:
        # auto_adjust=False garantiert, dass wir 'Close' und 'Adj Close' getrennt erhalten
        df = yf.download(tickers=ticker, start=actual_start_date, auto_adjust=False, progress=False)
        
        if df.empty:
            logger.warning(f"No data returned for '{ticker}'.")
            return pd.DataFrame()

        # Fallback für yfinance MultiIndex Spalten bei Single Ticker Download
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        # Sicherstellen, dass die benötigten Preis-Spalten existieren
        expected_cols = {'Close', 'Adj Close', 'Volume'}
        if not expected_cols.issubset(set(df.columns)):
            logger.error(f"Missing expected columns in yfinance response for {ticker}: {df.columns}")
            return pd.DataFrame()

        # Umbenennen und Auswahl der finalen Features
        df = df.rename(columns={'Adj Close': 'Adjusted_Close'})
        df = df[['Close', 'Adjusted_Close', 'Volume']].copy()
        
        # Zeitzone auf UTC erzwingen und Name festlegen
        if df.index.tz is None:
            df.index = pd.to_datetime(df.index, utc=True)
        else:
            df.index = df.index.tz_convert('UTC')
            
        df.index.name = "Date"

        # Metadaten hinzufügen
        df['Ticker'] = ticker
        df['Asset_Class'] = asset_class
        df['Currency'] = currency

        # Strukturvorgabe garantieren
        df = df[['Ticker', 'Asset_Class', 'Currency', 'Close', 'Adjusted_Close', 'Volume']]
        
        # Fehlerhafte leere Zeilen bereinigen (yfinance gibt ab und zu Rows zurück mit reinen NaNs am Ende)
        df = df.dropna(subset=['Close', 'Adjusted_Close'])

        return df
        
    except Exception as e:
        logger.error(f"Failed to fetch data from yfinance for {ticker}: {str(e)}")
        return pd.DataFrame()


def update_ticker_data(ticker: str, asset_class: str, currency: str, data_dir: str = "data") -> pd.DataFrame:
    """
    Idempotenter Daten-Updater: 
    Prüft ob bereits eine `.parquet` Datei im `data_dir` liegt.
    Falls ja: Lese das max. Datum ein und feure über die API nur Anfragen ab Datum+1 in die Zukunft.
    Appende diese neuen Daten und überschreibe das `.parquet` File.
    Falls nein: Hole die gesamte Historie und speicher ab.
    """
    os.makedirs(data_dir, exist_ok=True)
    file_path = os.path.join(data_dir, f"{ticker}.parquet")
    
    if os.path.exists(file_path):
        logger.info(f"Local cache found for {ticker}. Loading existing data...")
        try:
            existing_df = pd.read_parquet(file_path)
            
            # Überprüfen ob Cache valide ist
            if not existing_df.empty and 'Close' in existing_df.columns:
                last_date = existing_df.index.max()
                
                # Nächsten Tag als start_date für yfinance definieren
                start_date_str = (last_date + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
                
                new_df = fetch_yfinance_data(ticker, asset_class, currency, start_date=start_date_str)
                
                if not new_df.empty:
                    # Append new data
                    final_df = pd.concat([existing_df, new_df])
                    # Verhindere Duplikate am selben Tag (wobei yfinance die Tage strikt trennen sollte)
                    final_df = final_df[~final_df.index.duplicated(keep='last')]
                    final_df.sort_index(inplace=True)
                    
                    final_df.to_parquet(file_path)
                    logger.info(f"Appended {len(new_df)} new records for {ticker}. Total scope: {len(final_df)} days.")
                    return final_df
                else:
                    logger.info(f"Yfinance: No new data available for {ticker} since {last_date}.")
                    return existing_df
        except Exception as e:
            logger.error(f"Corrupt cache file {file_path}. Error: {e}. Re-fetching full history.")
            # Bei Fehlern in der Parquet-Datei laden wir einfach alles neu
            pass
            
    # Falls Datei nicht existiert oder defekt ist
    logger.info(f"No valid local cache for {ticker}. Fetching full history...")
    final_df = fetch_yfinance_data(ticker, asset_class, currency, start_date=None)
    
    if not final_df.empty:
        final_df.to_parquet(file_path)
        logger.info(f"Successfully saved full history ({len(final_df)} records) for {ticker} to {file_path}.")
        
    return final_df
