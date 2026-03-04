import yaml
import logging
import os
import pandas as pd
from typing import Dict, Any

from src.api_client import update_ticker_data, resolve_yahoo_ticker
from src.data_cleaner import standardize_timezone, remove_crypto_weekends, handle_missing_data, detect_outliers
from src.currency_converter import convert_to_eur

# Logger Setup
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("MainOrchestrator")


def load_config(config_path: str = 'config.yaml') -> Dict[str, Any]:
    """Lädt die YAML Konfigurationsdatei."""
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    except Exception as e:
        logger.error(f"Failed to read config file {config_path}: {e}")
        raise


def run_database_update(config: Dict[str, Any]) -> None:
    """
    Führt den ETL-Prozess aus:
    1. Iteriere über alle Ticker aus der Config.
    2. Prüfe auf bestehenden Cache und lade nur neue Daten (yfinance API).
    3. Wende Cleaning und Outlier Detection an.
    4. Konvertiere Währungen zu 'base_currency'.
    5. Speichere/Update lokale .parquet Dateien.
    """
    update_cfg = config.get('database_update', {})
    if not update_cfg.get('run_update', False):
        logger.info("Skipping Database Update (run_update is false).")
        return
        
    logger.info("Starting Database Update Pipeline...")
    
    settings = update_cfg.get('settings', {})
    assets = update_cfg.get('assets', {})
    
    base_currency = settings.get('base_currency', 'EUR')
    storage_dir = settings.get('storage_dir', 'data')
    master_file = settings.get('master_file', 'data/master_data.parquet')
    
    # 1. Sammeln aller Ticker Definitionen aus der YAML
    all_assets = []
    
    def append_assets(asset_list: list, asset_class: str) -> None:
        for item in asset_list:
            currency = item.get('currency')
            if not currency:
                logger.warning(f"Skipping {asset_class} entry without currency: {item}")
                continue

            all_assets.append({
                'ticker': item.get('ticker'),
                'isin': item.get('isin'),
                'wkn': item.get('wkn'),
                'currency': currency,
                'asset_class': asset_class
            })

    append_assets(assets.get('stocks', []), 'Stock')
    append_assets(assets.get('etfs', []), 'ETF')
    append_assets(assets.get('cryptos', []), 'Crypto')

    logger.info(f"Loaded {len(all_assets)} assets to update.")
    
    # ---------------------------------------------------------
    # 1. Fetch FX Data (Währungskurse) für Konvertierung
    # ---------------------------------------------------------
    fx_map = {}
    needed_currencies = set([a['currency'] for a in all_assets if a['currency'] != base_currency])
    
    for curr in needed_currencies:
        # e.g. EURUSD=X (1 EUR = x USD)
        fx_ticker = f"{base_currency}{curr}=X"
        logger.info(f"Updating FX data: {fx_ticker}...")
        
        # We treat FX like any asset regarding caching
        df_fx = update_ticker_data(fx_ticker, "FX", curr, data_dir=storage_dir) 
        
        if not df_fx.empty:
            df_fx = standardize_timezone(df_fx)
            # FX markets have gaps (weekends), fill them
            df_fx = handle_missing_data(df_fx)
            fx_map[curr] = df_fx
        else:
            logger.warning(f"Could not load FX data for {curr}. Skip conversion.")

    # ---------------------------------------------------------
    # 2. Process Assets
    # ---------------------------------------------------------
    processed_dfs = []

    for asset in all_assets:
        input_identifier = asset.get('ticker') or asset.get('isin') or asset.get('wkn')
        ticker = resolve_yahoo_ticker(
            ticker=asset.get('ticker'),
            isin=asset.get('isin'),
            wkn=asset.get('wkn')
        )

        if not ticker:
            logger.warning(f"Skipping asset '{input_identifier}' because no Yahoo symbol was resolved.")
            continue

        if input_identifier and input_identifier != ticker:
            logger.info(f"Resolved '{input_identifier}' to Yahoo ticker '{ticker}'.")

        currency = asset['currency']
        asset_class = asset['asset_class']
        
        logger.info(f"Processing {ticker} ({asset_class})...")
        
        # 1. Load / Update Data
        try:
            df = update_ticker_data(ticker, asset_class, currency, data_dir=storage_dir)
        except Exception as e:
            logger.error(f"Error updating {ticker}: {e}")
            continue
        
        if df.empty:
            continue

        # 2. Cleaning Pipeline
        df = standardize_timezone(df)
        
        if asset_class == 'Crypto':
            df = remove_crypto_weekends(df)
            
        df = handle_missing_data(df)
        df = detect_outliers(df)
        
        # 3. Currency Conversion
        if currency != base_currency:
            if currency in fx_map:
                try:
                    df = convert_to_eur(df, fx_map[currency])
                except Exception as e:
                    logger.error(f"Conversion failed for {ticker}: {e}")
            else:
                logger.warning(f"Missing FX data for {currency}. Cannot convert {ticker}.")
        
        processed_dfs.append(df)

    # ---------------------------------------------------------
    # 3. Save Master File
    # ---------------------------------------------------------
    if processed_dfs:
        master_df = pd.concat(processed_dfs)
        master_df.sort_index(inplace=True)
        
        # Ensure directory exists
        os.makedirs(os.path.dirname(master_file), exist_ok=True)
        
        master_df.to_parquet(master_file)
        logger.info(f"Successfully saved Master Dataset to {master_file}. Rows: {len(master_df)}")
    else:
        logger.warning("No data processed.")

    logger.info("Finished Database Update Pipeline successfully.")


def apply_resampling(df: pd.DataFrame, freq: str, pos: str) -> pd.DataFrame:
    """Helper to resample data based on user configuration (weekly, monthly, etc)."""
    if freq == 'daily':
        return df

    rule = None
    agg_func = 'last'
    
    # Logic Map
    if freq == 'weekly':
        if pos == 'start':
            # Start of week (Monday) -> We use 'W' (defaults to Sunday) and take 'first' of the next period? 
            # Or 'W-MON' logic? 
            # Simplest: resample('W').first() typically gives the Monday (or first avail day).
            rule = 'W'
            agg_func = 'first'
        elif pos == 'mid':
            # Wednesday
            rule = 'W-WED'
            agg_func = 'last' # Last observation on/before Wednesday
        else:
            # End (Friday)
            rule = 'W-FRI'
            agg_func = 'last'
            
    elif freq == 'monthly':
        if pos == 'start':
            rule = 'MS' # Month Start
            agg_func = 'first'
        elif pos == 'mid':
            # Custom logic for 15th of month
            def nearest_to_15th(x):
                if x.empty: return None
                # Index of row closest to 15
                idx = (x.index.day - 15).abs().argmin()
                return x.iloc[idx]
                
            # Complex apply
            logger.info("Resampling to Mid-Month (nearest to 15th)...")
            resampled = df.groupby('Ticker', group_keys=False).resample('ME').apply(nearest_to_15th)
            # Ensure we don't return an integer index like the bug
            # For this specific apply, Ticker is omitted when group_keys=False
            # Wait, best to use the generic flow
            rule = 'ME'
            agg_func = 'mid'
            
        else:
            rule = 'ME' # Month End
            agg_func = 'last'
            
    elif freq == 'yearly':
        if pos == 'start':
            rule = 'YS'
            agg_func = 'first'
        elif pos == 'mid':
            rule = 'BYE-JUN' # Business Year End June
            agg_func = 'last'
        else:
            rule = 'YE'
            agg_func = 'last'
            
    if rule:
        logger.info(f"Resampling data: Rule={rule}, Agg={agg_func}")
        # Group by Ticker to treat each asset separately
        # We use group_keys=False to avoid adding Ticker to Index again if not needed, 
        # but resample() usually complicates index.
        # Let's accept MultiIndex and reset later.
        grouped = df.groupby('Ticker')
        
        if agg_func == 'first':
            resampled = grouped.resample(rule).first()
        elif agg_func == 'mid':
            def nearest_to_15th(x):
                if x.empty: return None
                # with MultiIndex in apply, x.index could be MultiIndex. But within resample apply, x is usually just Date index.
                # Actually, safe approach is fallback to standard daily index nearest
                idx = (x.index.day - 15).abs().argmin()
                return x.iloc[idx]
            resampled = grouped.resample(rule).apply(nearest_to_15th)
        else:
            resampled = grouped.resample(rule).last()
            
        # Cleanup: Drop rows that are fully NaN (e.g. gaps in resampling)
        resampled = resampled.dropna(subset=['Close'])
        
        # The index is now (Ticker, Date). We want 'Date' as index and 'Ticker' as a regular column.
        # Ensure we don't have duplicated Ticker column if pandas kept it
        if 'Ticker' in resampled.columns:
            resampled = resampled.drop(columns=['Ticker'])
            
        return resampled.reset_index(level=0)


def run_csv_export(config: Dict[str, Any]) -> None:
    """
    Lädt lokale Parquet-Daten OHNE API-Calls, wendet Filter (Datum, Ticker) an
    und exportiert das Ergebnis als CSV.
    """
    export_cfg = config.get('csv_export', {})
    if not export_cfg.get('run_export', False):
        logger.info("Skipping CSV Export (run_export is false).")
        return
        
    logger.info("Starting CSV Export Process (Offline Mode)...")
    
    query = export_cfg.get('query', {})
    export_settings = export_cfg.get('export_settings', {})
    
    # Master-Datei (oder kombinierte Einzeldateien)
    master_file = config.get('database_update', {}).get('settings', {}).get('master_file', 'data/master_data.parquet')
    
    if not os.path.exists(master_file):
        logger.error(f"Cannot run export. Master Parquet file NOT found: {master_file}")
        return

    try:
        df = pd.read_parquet(master_file)
        
        if df.empty:
            logger.warning("Master Parquet file is empty. Nothing to export.")
            return

        # 1. Filter by Tickers
        tickers_to_export = query.get('tickers_to_export', ['ALL'])
        if "ALL" not in tickers_to_export:
            # tickers_to_export can be a list. Filter lines where Ticker is in list.
            df = df[df['Ticker'].isin(tickers_to_export)]
            
        # 2. Filter by Dates
        start_date = query.get('start_date')
        end_date = query.get('end_date')
        
        if start_date:
            try:
                # Ensure index is timezone aware (UTC or Berlin) to match config (naive or other)
                tz_info = df.index.tz
                start_dt = pd.to_datetime(start_date)
                if tz_info:
                    start_dt = start_dt.tz_localize(tz_info)
                df = df[df.index >= start_dt]
            except Exception as ex:
                logger.warning(f"Date filtering issue (Start): {ex}")
            
        if end_date:
            try:
                tz_info = df.index.tz
                end_dt = pd.to_datetime(end_date)
                if tz_info:
                    end_dt = end_dt.tz_localize(tz_info)
                # Set end date to end of day
                end_dt = end_dt + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
                df = df[df.index <= end_dt]
            except Exception as ex:
                logger.warning(f"Date filtering issue (End): {ex}")

        # 3. Resampling / Frequency
        freq = query.get('frequency', 'daily').lower()
        pos = query.get('position', 'end').lower()
        
        if freq != 'daily':
            df = apply_resampling(df, freq, pos)

        export_path = export_settings.get('export_path', 'data/export_filtered.csv')
        os.makedirs(os.path.dirname(export_path), exist_ok=True)
        
        df.to_csv(export_path, index=True)
        
        logger.info(f"Export finished successfully. Data saved to {export_path} ({len(df)} rows).")

    except Exception as e:
        logger.error(f"Failed during export: {e}")


def main():
    logger.info("--- Entering Main Pipeline ---")
    
    # Config einlesen
    config = load_config('config.yaml')
    
    # Ausführen je nach Toggles in der YAML
    run_database_update(config)
    run_csv_export(config)
    
    logger.info("--- Pipeline Completed ---")


if __name__ == "__main__":
    main()
