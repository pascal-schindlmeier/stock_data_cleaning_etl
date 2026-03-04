import pandas as pd
import yfinance as yf
import logging
import os
from typing import Any, Optional

# Logger Setup
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
if not logger.handlers:
    ch = logging.StreamHandler()
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    ch.setFormatter(formatter)
    logger.addHandler(ch)


def _extract_symbol_from_results(results: Any) -> Optional[str]:
    """Extract the first ticker symbol from yfinance search/lookup results."""
    if isinstance(results, pd.DataFrame) and not results.empty:
        for col in ('symbol', 'Symbol', 'ticker', 'Ticker'):
            if col in results.columns:
                symbol = str(results[col].iloc[0]).strip()
                if symbol and symbol.lower() != 'nan':
                    return symbol

    if isinstance(results, list):
        for item in results:
            if isinstance(item, dict):
                symbol = item.get('symbol') or item.get('ticker')
                if isinstance(symbol, str) and symbol.strip():
                    return symbol.strip()

    return None


def _run_yf_search(query: str) -> Optional[str]:
    """Run yfinance.Search if available and return the first resolved symbol."""
    search_cls = getattr(yf, 'Search', None)
    if search_cls is None:
        return None

    try:
        # Keep args conservative to avoid version-specific breakage.
        search_obj = search_cls(query=query, max_results=8, news_count=0, lists_count=0, raise_errors=False)
    except TypeError:
        try:
            search_obj = search_cls(query)
        except Exception:
            return None
    except Exception:
        return None

    symbol = _extract_symbol_from_results(getattr(search_obj, 'quotes', None))
    if symbol:
        return symbol

    search_method = getattr(search_obj, 'search', None)
    if callable(search_method):
        try:
            search_method()
            return _extract_symbol_from_results(getattr(search_obj, 'quotes', None))
        except Exception:
            return None

    return None


def _run_yf_lookup(query: str) -> Optional[str]:
    """Run yfinance.Lookup fallback if available and return the first resolved symbol."""
    lookup_cls = getattr(yf, 'Lookup', None)
    if lookup_cls is None:
        return None

    try:
        lookup_obj = lookup_cls(query=query, raise_errors=False)
    except TypeError:
        try:
            lookup_obj = lookup_cls(query)
        except Exception:
            return None
    except Exception:
        return None

    for method_name in ('get_all', 'get_etf', 'get_stock', 'get_mutualfund'):
        method = getattr(lookup_obj, method_name, None)
        if not callable(method):
            continue

        try:
            results = method(count=25)
        except TypeError:
            try:
                results = method()
            except Exception:
                continue
        except Exception:
            continue

        symbol = _extract_symbol_from_results(results)
        if symbol:
            return symbol

    for attr_name in ('all', 'etf', 'stock', 'mutualfund'):
        symbol = _extract_symbol_from_results(getattr(lookup_obj, attr_name, None))
        if symbol:
            return symbol

    return None


def resolve_yahoo_ticker(
    ticker: Optional[str] = None,
    isin: Optional[str] = None,
    wkn: Optional[str] = None,
) -> Optional[str]:
    """
    Resolve user identifiers to a Yahoo Finance symbol.

    Priority:
    1) explicit ticker from config
    2) ISIN lookup via Search/Lookup
    3) WKN lookup via Search/Lookup
    """
    if isinstance(ticker, str) and ticker.strip():
        return ticker.strip()

    query_candidates = []
    if isinstance(isin, str) and isin.strip():
        clean_isin = isin.strip().upper()
        query_candidates.extend([clean_isin, f"ISIN {clean_isin}"])

    if isinstance(wkn, str) and wkn.strip():
        clean_wkn = wkn.strip().upper()
        query_candidates.extend([clean_wkn, f"WKN {clean_wkn}"])

    # Preserve order, but avoid duplicate API calls.
    seen = set()
    unique_queries = []
    for query in query_candidates:
        if query not in seen:
            seen.add(query)
            unique_queries.append(query)

    for query in unique_queries:
        symbol = _run_yf_search(query)
        if symbol:
            logger.info(f"Resolved identifier '{query}' to Yahoo symbol '{symbol}' via Search.")
            return symbol

        symbol = _run_yf_lookup(query)
        if symbol:
            logger.info(f"Resolved identifier '{query}' to Yahoo symbol '{symbol}' via Lookup.")
            return symbol

    identifier = isin or wkn
    if identifier:
        logger.warning(f"Could not resolve identifier '{identifier}' to a Yahoo symbol.")

    return None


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
