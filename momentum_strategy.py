import os
import time
import logging
import gc
import pandas as pd
import numpy as np
from datetime import datetime
from dateutil.relativedelta import relativedelta
from truedata import TD_hist

# --- Configuration ---
CONFIG = {
    "universe_files": [
        r"c:\Users\anike\Desktop\Ocean_dev\Nifty_500_2025_Apr (2).csv"
        # Add more paths here for multi-universe execution
    ],
    "base_output_dir": r"c:\Users\anike\Desktop\Ocean_dev\run_outputs\momentum_results",
    "username": "tdwsf695",
    "password": "ocean@695",
    "lookback_months": 6,
    "roll_months": 1,
    "duration": "10 Y",
    "bar_size": "EOD",
    "sleep_time": 0.1
}

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def ensure_dir(path):
    if not os.path.exists(path):
        os.makedirs(path)
    return path

def step1_prepare_universe(file_path):
    """Step 1: Universe Preparation"""
    logger.info(f"Step 1: Preparing universe from {file_path}")
    if file_path.lower().endswith('.csv'):
        df = pd.read_csv(file_path)
    else:
        df = pd.read_excel(file_path)
    
    # Required columns: Symbol, ISIN Code
    if 'Symbol' not in df.columns or 'ISIN Code' not in df.columns:
        raise ValueError("Universe file must contain 'Symbol' and 'ISIN Code' columns.")
    
    # Create Ticker column (matching Symbol from CSV as per daily_new.py)
    df['Ticker'] = df['Symbol'].astype(str)
    
    logger.info(f"Universe prepared with {len(df)} symbols.")
    return df

def step2_fetch_data(ticker_df, individual_out_dir=None):
    """Step 2: Historical Price Data Collection"""
    logger.info("Step 2: Fetching historical data from TrueData")
    td_hist = TD_hist(CONFIG["username"], CONFIG["password"])
    ticker_list = ticker_df['Ticker'].tolist()
    
    df_list = []
    error_list = []
    
    for ticker in ticker_list:
        try:
            # Explicitly set end_time to now to ensure we get the latest data
            now = datetime.now()
            df = td_hist.get_historic_data([ticker], duration=CONFIG["duration"], bar_size=CONFIG["bar_size"], end_time=now)
            if df is not None and not df.empty:
                df['Ticker'] = ticker
                # Rename columns to standard OHLC format
                rename_map = {
                    'timestamp': 'Date',
                    'open': 'Open',
                    'high': 'High',
                    'low': 'Low',
                    'close': 'Close'
                }
                # Filter out columns that don't exist in the df to avoid errors
                rename_map = {k: v for k, v in rename_map.items() if k in df.columns}
                df = df.rename(columns=rename_map)
                
                # Save individual CSV
                if individual_out_dir:
                    symbol_clean = ticker.split('.')[0] # PRAJIND instead of PRAJIND.NS
                    csv_path = os.path.join(individual_out_dir, f"{symbol_clean}.csv")
                    df.to_csv(csv_path, index=False)
                    logger.info(f"Saved {csv_path}")

                df_list.append(df)
                logger.info(f"Fetched {len(df)} rows for {ticker}")
            else:
                logger.warning(f"No data for {ticker}")
                error_list.append(ticker)
            
            # Memory Cleanup
            gc.collect()
            time.sleep(CONFIG["sleep_time"])
        except Exception as e:
            logger.error(f"Failed to fetch {ticker}: {e}")
            error_list.append(ticker)
            gc.collect()
            
    if not df_list:
        raise RuntimeError("No data fetched for any tickers.")
        
    full_data = pd.concat(df_list, ignore_index=True)
    logger.info(f"Fetched total {len(full_data)} rows. Errors: {len(error_list)}")
    return full_data, error_list

def step3_preprocess_data(full_data):
    """Step 3: Price Matrix Construction"""
    logger.info("Step 3: Constructing price matrix")
    # Remove duplicate Date-Ticker rows
    full_data['Date'] = pd.to_datetime(full_data['Date'])
    full_data = full_data.drop_duplicates(subset=['Date', 'Ticker'])
    
    # Pivot into Date x Ticker matrix
    price_matrix = full_data.pivot(index='Date', columns='Ticker', values='Close')
    price_matrix = price_matrix.sort_index()
    
    return price_matrix

def step4_rolling_windows(price_matrix):
    """Step 4: Rolling Window Creation"""
    logger.info("Step 4: Creating rolling windows")
    windows = []
    
    start_date = price_matrix.index.min()
    end_date = price_matrix.index.max()
    
    current_start = start_date
    while True:
        current_end = current_start + relativedelta(months=6)
        if current_end > end_date:
            break
            
        windows.append((current_start, current_end))
        current_start = current_start + relativedelta(months=1)
        
    logger.info(f"Created {len(windows)} rolling windows.")
    return windows

def step5_compute_momentum_fip(price_matrix, windows, universe_df):
    """Step 5: Momentum & FIP Computation"""
    logger.info("Step 5: Computing Momentum and FIP for each window")
    all_window_results = []
    
    for start, end in windows:
        window_prices = price_matrix.loc[start:end]
        if len(window_prices) < 20: # Skip empty or too small windows
            continue
            
        # 1. Momentum: Cumulative Return
        first_prices = window_prices.iloc[0]
        last_prices = window_prices.iloc[-1]
        momentum = (last_prices / first_prices) - 1
        
        # 2. FIP: (Negative Days % - Positive Days %)
        returns = window_prices.pct_change().dropna()
        neg_pct = (returns < 0).mean()
        pos_pct = (returns > 0).mean()
        fip = neg_pct - pos_pct
        
        # Results Dataframe for this window
        window_df = pd.DataFrame({
            'Ticker': momentum.index,
            'Momentum': momentum.values,
            'FIP': fip.reindex(momentum.index).values
        })
        
        # Merge ISIN
        window_df = window_df.merge(universe_df[['Ticker', 'ISIN Code', 'Symbol']], on='Ticker', how='left')
        
        # Ranking
        window_df['Momentum_Rank'] = window_df['Momentum'].rank(ascending=False)
        window_df['FIP_Rank'] = window_df['FIP'].rank(ascending=True) # Lower FIP is better? Adjust if needed
        window_df['Combined_Rank'] = (window_df['Momentum_Rank'] + window_df['FIP_Rank']).rank(ascending=True)
        
        window_df['Window_End_Date'] = end.strftime('%Y-%m-%d')
        all_window_results.append(window_df)
        
    return all_window_results

def step6_7_save_results(all_window_results, out_dir):
    """Steps 6 & 7: Storage & Master Summary"""
    logger.info(f"Steps 6 & 7: Saving results to {out_dir}")
    
    if not all_window_results:
        logger.warning("No window results to save.")
        return None
        
    # Save individual windows
    for i, df in enumerate(all_window_results):
        date_str = df['Window_End_Date'].iloc[0]
        file_name = f"momentum_window_{date_str}.xlsx"
        df.to_excel(os.path.join(out_dir, file_name), index=False)
        
    # Master Summary
    master_summary = pd.concat(all_window_results, ignore_index=True)
    master_file = os.path.join(out_dir, "master_momentum_summary.xlsx")
    master_summary.to_excel(master_file, index=False)
    
    logger.info(f"Master summary saved to {master_file}")
    return master_file

def run_strategy_for_universe(universe_file):
    """Executes the 8-step workflow for a single universe file."""
    universe_name = os.path.splitext(os.path.basename(universe_file))[0]
    logger.info(f"--- Starting Momentum Strategy for Universe: {universe_name} ---")
    
    # Setup Output Dir for this universe
    universe_out_root = os.path.join(CONFIG["base_output_dir"], universe_name)
    out_dir = ensure_dir(universe_out_root)
    individual_out_dir = ensure_dir(os.path.join(universe_out_root, "individual_data"))
    
    try:
        # Step 1: Universe
        universe_df = step1_prepare_universe(universe_file)
        
        # Step 2: Fetch Data
        full_data, errors = step2_fetch_data(universe_df, individual_out_dir=individual_out_dir)
        
        # Step 3: Preprocess
        price_matrix = step3_preprocess_data(full_data)
        
        # Step 4: Windows
        windows = step4_rolling_windows(price_matrix)
        
        # Step 5: Compute Strategy
        all_results = step5_compute_momentum_fip(price_matrix, windows, universe_df)
        
        # Step 6 & 7: Save
        master_file = step6_7_save_results(all_results, out_dir)
        
        logger.info(f"--- Completed Momentum Strategy for Universe: {universe_name} ---")
        
    except Exception as e:
        logger.error(f"Strategy execution failed for {universe_name}: {e}")

def main():
    for universe_file in CONFIG["universe_files"]:
        run_strategy_for_universe(universe_file)
    
    logger.info("All universe executions completed.")

if __name__ == "__main__":
    main()
