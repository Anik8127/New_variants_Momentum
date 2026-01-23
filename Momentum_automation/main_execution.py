import os
import sys
import time
import logging
import gc
import warnings
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
import concurrent.futures
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tqdm import tqdm

warnings.filterwarnings('ignore')

# --- Configuration ---
BASE_DIR = r"C:\Users\anike\Desktop\Ocean_dev"
WORK_DIR = os.path.join(BASE_DIR, "Momentum Handover", "Momentum Handover")
OUTPUT_DIR = os.path.join(BASE_DIR, "Momentum_automation")
UNIVERSE_FILE = os.path.join(OUTPUT_DIR, "Ticker_Master.xlsx")
CSV_DIR = os.path.join(OUTPUT_DIR, "automation_csvs")
if not os.path.exists(CSV_DIR):
    os.makedirs(CSV_DIR)

# Credentials (from original scripts)
USERNAME = 'td105'
PASSWORD = 'sharma@105'

# Setup Logging
log_file = os.path.join(OUTPUT_DIR, "automation.log")
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler(sys.stdout)
    ]
)

# --- Local Client Import ---
try:
    from td_client import TrueDataClient
except ImportError:
    logging.error("td_client.py not found! Please ensure it is in the same directory.")
    sys.exit(1)

# Global Client Instance
td_client_instance = None

def get_td_client():
    global td_client_instance
    if td_client_instance is None:
        td_client_instance = TrueDataClient(USERNAME, PASSWORD)
    return td_client_instance

def save_dataframe_with_retry(df, path, is_excel=False, retries=5, delay=5):
    """Save DataFrame with retry logic to handle PermissionError."""
    for i in range(retries):
        try:
            if is_excel:
                df.to_excel(path, index=False)
            else:
                df.to_csv(path, index=False)
            logging.info(f"Successfully saved {path}")
            return True
        except PermissionError:
            if i < retries - 1:
                logging.warning(f"Permission denied saving {path}. File might be open. Retrying in {delay}s...")
                time.sleep(delay)
            else:
                logging.error(f"Failed to save {path} after {retries} attempts. Please close the file.")
                raise
        except Exception as e:
            logging.error(f"Error saving {path}: {e}")
            raise

# --- Shared Data Fetching ---

def fetch_single_ticker(ticker, duration, bar_size):
    """Fetch data for a single ticker."""
    time.sleep(0.5) # Throttle requests as per user request
    try:
        client = get_td_client()
        df = client.get_historic_data(ticker, duration=duration, bar_size=bar_size)
        if df is None or df.empty:
            logging.warning(f"No data for {ticker}")
            return None
        
        # DataFrame is already standardized by td_client, just ensuring structure if needed
        return df
    except Exception as e:
        logging.error(f"Error fetching {ticker}: {e}")
        return None

def fetch_truedata_parallel(ticker_list, duration='1 Y', bar_size='EOD', max_workers=4):
    """Fetch data for multiple tickers in parallel."""
    # Reduced max_workers for API stability
    logging.info(f"Fetching data for {len(ticker_list)} tickers (Parallel)...")
    
    results = []
    failed_tickers = []
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_ticker = {
            executor.submit(fetch_single_ticker, ticker, duration, bar_size): ticker 
            for ticker in ticker_list
        }
        
        for future in tqdm(concurrent.futures.as_completed(future_to_ticker), total=len(ticker_list), desc="Fetching Data"):
            ticker = future_to_ticker[future]
            try:
                data = future.result()
                if data is not None:
                    results.append(data)
                else:
                    failed_tickers.append(ticker)
            except Exception as exc:
                logging.error(f"{ticker} generated an exception: {exc}")
                failed_tickers.append(ticker)
                
    if failed_tickers:
        failed_path = os.path.join(OUTPUT_DIR, "failed_tickers.txt")
        # Append mode or Write mode? User probably wants to see failures for current run. 
        # But this function is called multiple times (Step 1, Step 2, etc).
        # Let's use append mode if it exists or write separate files?
        # Simpler: Write, but maybe with timestamp or just overwrite?
        # Given the flow, Step 2 is the big one. Let's just write/overwrite to keep it simple for now, 
        # or append if we want to capture all failures across steps.
        # Let's append to be safe.
        with open(failed_path, "a") as f:
            f.write(f"--- Run at {datetime.now()} ---\n")
            for t in failed_tickers:
                f.write(f"{t}\n")
        logging.warning(f"Failed tickers saved to {failed_path}")
                
    if results:
        final_df = pd.concat(results, ignore_index=True)
        # Ensure Date is unified
        if 'Date' in final_df.columns:
            final_df['Date'] = pd.to_datetime(final_df['Date'])
        return final_df, failed_tickers
    else:
        return pd.DataFrame(), failed_tickers

# --- Step 1: Monthly Momentum Logic ---

def step_1_monthly_analysis(universe_file, start_date, end_date, top_n=20):
    logging.info("--- Starting Step 1: Monthly Momentum Analysis ---")
    
    # Adapt to different file structures
    if universe_file.endswith(".csv"):
        df = pd.read_csv(universe_file)
    else:
        df = pd.read_excel(universe_file)
        
    stock_list = pd.DataFrame()
    if 'Symbol' in df.columns:
        stock_list['Ticker'] = df['Symbol']
    elif 'Ticker' in df.columns:
        stock_list['Ticker'] = df['Ticker']
    else:
        raise ValueError("Universe file must contain 'Symbol' or 'Ticker' column")
        
    if 'ISIN Code' in df.columns:
        stock_list['ISIN Code'] = df['ISIN Code']
    else:
        stock_list['ISIN Code'] = None # Handle missing ISIN
        
    # Clean Ticker Names (Remove .NS, .BO for TrueData)
    stock_list['Ticker'] = stock_list['Ticker'].astype(str).str.replace(r'\.NS$', '', regex=True)
    stock_list['Ticker'] = stock_list['Ticker'].astype(str).str.replace(r'\.BO$', '', regex=True)
    
    # Filter out DUMMY tickers
    stock_list = stock_list[~stock_list['Ticker'].str.upper().str.startswith('DUMMY')]
    
    symbol_list = stock_list["Ticker"].unique().tolist()
    
    # Create Output Subdir
    universe_name = Path(universe_file).stem
    step1_output = os.path.join(OUTPUT_DIR, f"{universe_name}_{top_n}_stocks_results")
    if not os.path.exists(step1_output):
        os.makedirs(step1_output)
        
    # Fetch Data
    # Reduced max_workers to 4
    data, errors = fetch_truedata_parallel(symbol_list, duration='10 Y', bar_size='EOD', max_workers=4)
    
    if data.empty:
        logging.error("Step 1 Failed: No data fetched.")
        return None

    # Processing Logic
    data = data[['Date', 'Close', 'Ticker']]
    data.drop_duplicates(subset=['Date', 'Ticker'], inplace=True)
    prices = data.pivot(index="Date", columns="Ticker", values="Close").sort_index()
    
    total_start = pd.to_datetime(start_date)
    total_end = pd.to_datetime(end_date)
    
    # Rolling Windows
    windows = []
    current_start = total_start
    while True:
        current_end = current_start + relativedelta(months=6)
        if current_end > total_end:
            break
        
        # Slicing
        window_prices = prices.loc[(prices.index >= current_start) & (prices.index < current_end)].copy()
        if not window_prices.empty:
            windows.append((current_start, current_end, window_prices))
        current_start += relativedelta(months=1)
        
    master_data = []
    
    for start, end, w_prices in windows:
        w_prices.dropna(axis=1, how='all', inplace=True)
        if w_prices.empty: continue
        
        # Momentum Calc
        try:
            # Month close/start logic
            # Resample to Month
            # Note: The original script used groupby strftime which is approximate but replicates logic
            month_groups = w_prices.groupby(w_prices.index.strftime('%Y-%m'))
            monthclose = month_groups.tail(1)
            monthstart = month_groups.head(1)
            monthstart.index = monthclose.index
            
            monchange = (monthclose - monthstart) / monthstart
            MOM = (monchange + 1).product() - 1
            mom = MOM * 100
            
            # Daily Returns
            daily_ret = w_prices.pct_change(fill_method=None)
            positivechange = (daily_ret[daily_ret > 0].count() / daily_ret.count()) * 100
            negativechange = (daily_ret[daily_ret < 0].count() / daily_ret.count()) * 100
            
            result = pd.concat([positivechange, negativechange, mom], axis=1, join='inner')
            result.columns = ["Positive", "Negative", "Momentum"]
            result = result.reset_index().rename(columns={'index': 'Ticker'})
            
            # Merge ISIN
            result = pd.merge(result, stock_list[["Ticker", "ISIN Code"]], on="Ticker", how="left")
            
            # Ranking
            df = result.copy()
            df["Rank_Mom"] = df["Momentum"].rank(method='min', ascending=False)
            
            df['FIP'] = df.apply(lambda row: row['Negative'] - row['Positive'] if row['Momentum'] > 0 else np.nan, axis=1)
            
            df.dropna(subset=['Momentum', 'FIP'], inplace=True) # Ensure validity
            df["FIP_rank"] = df["FIP"].rank(method="first", ascending=True)
            df["Combined_Rank"] = df["Rank_Mom"] + df["FIP_rank"]
            
            # Filters (Example from script)
            # if end.strftime('%Y-%m-%d') == '2026-01-01': # This seems specific logic, keeping if needed or generalising?
            #     df = df[~(df['Ticker'].isin(['MARUTI', 'PTCIL']))]
            
            df = df.sort_values(by="Combined_Rank", ascending=True).head(top_n)
            df["Real_Rank"] = range(1, len(df) + 1)
            df["End_Date"] = end.strftime('%Y-%m-%d')
            
            master_data.append(df)
            
        except Exception as e:
            logging.error(f"Error processing window {start} - {end}: {e}")
            continue
        
        gc.collect()

    if master_data:
        master_df = pd.concat(master_data, ignore_index=True)
        master_file_path = os.path.join(step1_output, "master_momentum_summary.xlsx")
        save_dataframe_with_retry(master_df, master_file_path, is_excel=True)
        # CSV to CSV_DIR
        csv_filename = "master_momentum_summary.csv"
        save_dataframe_with_retry(master_df, os.path.join(CSV_DIR, csv_filename), is_excel=False)
        logging.info(f"Step 1 Complete. Master files: {master_file_path}")
        return master_file_path, symbol_list # Return full universe symbol list for potential cache reuse
    
    return None, []

# --- Step 2: Daily Portfolio Processing ---

def process_portfolio_logic(nav_df, ticker_data, initial_value=75, start_date_filter=None):
    df_lis = []
    last_month_value = {}
    last_month_quantity = {}
    
    year_months = nav_df['Year-Month'].unique()
    
    for year_month in year_months:
        logging.info(f"Processing portfolio month: {year_month}")
        
        tickers = nav_df[nav_df['Year-Month'] == year_month]['Ticker'].unique()
        year_month_date = pd.to_datetime(f"{year_month}-01")
        
        curr_month_start = year_month_date.strftime('%Y-%m-%d')
        curr_month_end = (year_month_date + pd.offsets.MonthEnd(0)).strftime('%Y-%m-%d')
        
        # Filter ticker data
        current_data = ticker_data[
            (ticker_data['Date'] >= curr_month_start) & 
            (ticker_data['Date'] <= curr_month_end) & 
            (ticker_data['Ticker'].isin(tickers))
        ].copy()
        
        if start_date_filter:
             current_data = current_data[current_data['Date'] >= start_date_filter]
             
        if current_data.empty:
            logging.warning(f"No data for {year_month}")
            continue

        # Calculate daily % change
        current_data = current_data.sort_values(['Ticker', 'Date'])
        current_data['%change'] = current_data.groupby('Ticker')['Close'].pct_change()
        
        # Allocation Logic
        if not last_month_value:
            # First month
            allocation_per_stock = initial_value / len(tickers)
            stock_allocations = {t: allocation_per_stock for t in tickers}
        else:
            # Rebalancing / Carry over
            stock_allocations = {}
            # Existing stocks
            for t in tickers:
                if t in last_month_value:
                    stock_allocations[t] = last_month_value[t]
            
            # Dropped stocks value
            dropped_stocks = [t for t in last_month_value if t not in tickers]
            dropped_value = sum(last_month_value[t] for t in dropped_stocks)
            
            # New stocks
            new_stocks = [t for t in tickers if t not in last_month_value]
            if new_stocks:
                new_allocation = dropped_value / len(new_stocks)
                for t in new_stocks:
                    stock_allocations[t] = new_allocation
            else:
                pass 
        
        # Apply Value
        for tkr, init_val in stock_allocations.items():
            mask = current_data['Ticker'] == tkr
            if not mask.any(): continue
            
            # Compounding
            current_data.loc[mask, 'Buy_Hold_Value'] = init_val * (1 + current_data.loc[mask, '%change'].fillna(0)).cumprod()
            
            tkr_df = current_data[mask]
            buy_price = tkr_df.iloc[0]['Close']
            
            if tkr in last_month_quantity:
                qty = last_month_quantity[tkr]
            else:
                qty = init_val / buy_price
            
            current_data.loc[mask, 'Quantity'] = qty
            
        
        # Update Last Month
        last_values_series = current_data.groupby('Ticker')['Buy_Hold_Value'].last()
        last_month_value = last_values_series.to_dict()
        
        last_qty_series = current_data.groupby('Ticker')['Quantity'].last()
        last_month_quantity = last_qty_series.to_dict()
        
        # Total Portfolio
        total_daily = current_data.groupby('Date')['Buy_Hold_Value'].sum().reset_index()
        total_daily.rename(columns={'Buy_Hold_Value': 'Total_Portfolio_Value'}, inplace=True)
        
        current_data = pd.merge(current_data, total_daily, on='Date', how='left')
        
        df_lis.append(current_data)
        
    if df_lis:
        final_df = pd.concat(df_lis, ignore_index=True)
        return final_df
    return pd.DataFrame()

def run_hedge_portfolio(data, initial_value=25):
    """
    Custom logic for Hedge:
    - Before Dec 2025: Gold 100% of Hedge.
    - Dec 2025 onwards: Gold 60%, Silver 20%, Debt 20% of Hedge.
    """
    df_lis = []
    
    # Define Tickers
    t_gold = 'GOLDBEES'
    t_silver = 'SILVERBEES'
    t_debt = 'MOGSEC'
    
    # Iterate Months
    start_date = data['Date'].min()
    end_date = data['Date'].max()
    
    current_date = start_date.replace(day=1)
    
    # State tracking
    # Assume we start with "Gold Only" allocation value if before regime change
    portfolio_composition = {t_gold: initial_value} 
    last_quantities = {}
    
    regime_change_date = pd.Timestamp("2025-12-01")
    regime_changed = False
    
    while current_date <= end_date:
        next_month = current_date + pd.offsets.MonthEnd(0)
        curr_month_str = current_date.strftime('%Y-%m')
        
        m_start = current_date.strftime('%Y-%m-%d')
        m_end = next_month.strftime('%Y-%m-%d')
        
        m_data = data[
            (data['Date'] >= m_start) & 
            (data['Date'] <= m_end) &
            (data['Ticker'].isin([t_gold, t_silver, t_debt]))
        ].copy()
        
        if m_data.empty:
            current_date += relativedelta(months=1)
            continue
            
        m_data = m_data.sort_values(['Ticker', 'Date'])
        m_data['%change'] = m_data.groupby('Ticker')['Close'].pct_change()
        
        # Check for Regime Switch at the START of the month processing
        # If this month is Dec 2025, we switch allocation strategy
        if not regime_changed and current_date >= regime_change_date:
            logging.info(f"Hedge Regime Change on {curr_month_str}: Rebalancing to Gold 15, Silver 5, Debt 5")
            regime_changed = True
            
            # Calculate total value to reallocate
            # This is the sum of values carried FROM the previous month
            total_hedge_val = sum(portfolio_composition.values())
            
            # New Allocation Logic (15:5:5 ratio)
            # Gold: 15/25 = 0.6
            # Silver: 5/25 = 0.2
            # Debt: 5/25 = 0.2
            portfolio_composition = {
                t_gold: total_hedge_val * 0.60,
                t_silver: total_hedge_val * 0.20,
                t_debt: total_hedge_val * 0.20
            }
            # Reset quantities so they are recalculated at new price
            last_quantities = {} 
        
        # Normal monthly compounding
        results_tickers = []
        for tkr, val in portfolio_composition.items():
            mask = m_data['Ticker'] == tkr
            if not mask.any(): continue
            
            sub = m_data[mask].copy()
            
            # Compounding
            sub['Buy_Hold_Value'] = val * (1 + sub['%change'].fillna(0)).cumprod()
            
            # Quantity
            start_price = sub.iloc[0]['Close']
            if tkr in last_quantities:
                qty = last_quantities[tkr]
            else:
                qty = val / start_price
            
            sub['Quantity'] = qty
            results_tickers.append(sub)
        
        if results_tickers:
            month_res = pd.concat(results_tickers)
            
            # Update state for next month
            last_vals = month_res.groupby('Ticker')['Buy_Hold_Value'].last()
            portfolio_composition = last_vals.to_dict()
            
            last_qtys = month_res.groupby('Ticker')['Quantity'].last()
            last_quantities = last_qtys.to_dict()
            
            # Total Daily
            total_daily = month_res.groupby('Date')['Buy_Hold_Value'].sum().reset_index()
            total_daily.rename(columns={'Buy_Hold_Value': 'Total_Portfolio_Value'}, inplace=True)
            month_res = pd.merge(month_res, total_daily, on='Date', how='left')
            month_res['Year-Month'] = curr_month_str
            
            df_lis.append(month_res)
            
        current_date += relativedelta(months=1)
        
    if df_lis:
        return pd.concat(df_lis, ignore_index=True)
    return pd.DataFrame()

def step_2_daily_run(master_file, equity_alloc=75, gold_alloc=25):
    logging.info("--- Starting Step 2: Daily Portfolio Processing ---")
    
    # Load Master File (Universe)
    nav_df = pd.read_excel(master_file).rename(columns={'End_Date': 'Date'})
    nav_df['Date'] = pd.to_datetime(nav_df['Date'])
    nav_df['Year-Month'] = nav_df['Date'].dt.to_period('M').astype(str)
    
    # Tickers
    stock_tickers = nav_df['Ticker'].unique().tolist()
    # Ensure Hedge assets are fetched
    all_tickers = stock_tickers + ['GOLDBEES', 'SILVERBEES', 'MOGSEC']
    
    # Fetch Data
    # Optimization: Use duration '2 Y' or as needed
    # Reduced max_workers to 4
    data, _ = fetch_truedata_parallel(all_tickers, duration='3 Y', bar_size='EOD', max_workers=4)
    
    if data.empty:
        return None
    
    # Process Equity
    equity_df = nav_df.copy()
    equity_res = process_portfolio_logic(equity_df, data, initial_value=equity_alloc)
    
    # Process Hedge (Gold/Silver/Debt)
    hedge_res = run_hedge_portfolio(data, initial_value=gold_alloc)
    
    if equity_res.empty or hedge_res.empty:
        logging.error("Failed to generate portfolio results")
        return None

    # Combine
    final_df = pd.concat([equity_res, hedge_res], ignore_index=True).sort_values(['Date', 'Ticker'])
    
    # Calculate Weights
    total_val_by_date = final_df.groupby('Date')['Buy_Hold_Value'].transform('sum')
    final_df['Weight'] = final_df['Buy_Hold_Value'] / total_val_by_date
    final_df['Weight_Percent'] = final_df['Weight'] 
    
    # Save Returns (Excel)
    output_filename = "Consolidated_Returns.xlsx"
    output_path = os.path.join(OUTPUT_DIR, output_filename)
    save_dataframe_with_retry(final_df, output_path, is_excel=True)
    
    # Save Returns (CSV for PowerBI)
    csv_filename = output_filename.replace(".xlsx", ".csv")
    csv_path = os.path.join(CSV_DIR, csv_filename)
    save_dataframe_with_retry(final_df, csv_path, is_excel=False)
    
    logging.info(f"Step 2 Complete. Files: {output_path}, {csv_path}")
    
    return output_path

# --- Step 3: Ratios ---

def calculate_ratios(returns_file, benchmark_ticker='NIFTY 500'):
    logging.info("--- Starting Step 3: Ratios ---")
    
    df = pd.read_excel(returns_file)
    df['Date'] = pd.to_datetime(df['Date'])
    
    # Aggregate Portfolio Value
    portfolio_daily = df.groupby('Date')['Buy_Hold_Value'].sum().reset_index()
    portfolio_daily.rename(columns={'Buy_Hold_Value': 'Portfolio_Value'}, inplace=True)
    portfolio_daily['Pct_Change_Port'] = portfolio_daily['Portfolio_Value'].pct_change()
    
    # Fetch Benchmark
    bench_data, _ = fetch_truedata_parallel([benchmark_ticker], duration='2 Y')
    if bench_data.empty:
        logging.warning("Benchmark data missing")
        return None
        
    bench_data = bench_data[['Date', 'Close']].rename(columns={'Close': 'Benchmark_Value'})
    bench_data['Date'] = pd.to_datetime(bench_data['Date'])
    
    merged = pd.merge(portfolio_daily, bench_data, on='Date', how='inner')
    merged['Pct_Change_Bench'] = merged['Benchmark_Value'].pct_change()
    
    # Ratios
    merged['Rolling_Return_252'] = (1 + merged['Pct_Change_Port']).rolling(252).apply(np.prod, raw=True) - 1
    merged['Rolling_Return_Bench_252'] = (1 + merged['Pct_Change_Bench']).rolling(252).apply(np.prod, raw=True) - 1
    merged['Alpha'] = merged['Rolling_Return_252'] - merged['Rolling_Return_Bench_252']
    
    merged['SD_252'] = merged['Pct_Change_Port'].rolling(252).std() * np.sqrt(252)
    merged['Sharpe'] = (merged['Rolling_Return_252'] - 0.05) / merged['SD_252'] # Risk free 5%
    
    output_path = returns_file.replace("Returns.xlsx", "Ratios.xlsx")
    save_dataframe_with_retry(merged, output_path, is_excel=True)
    
    csv_filename = "Consolidated_Ratios.csv" # Standardized name
    save_dataframe_with_retry(merged, os.path.join(CSV_DIR, csv_filename), is_excel=False)
    logging.info(f"Step 3 Complete. Ratios: {output_path}")
    return output_path

# --- Step 6: PnL ---

def calculate_pnl(returns_file):
    logging.info("--- Starting Step 6: PnL ---")
    df = pd.read_excel(returns_file)
    df['Date'] = pd.to_datetime(df['Date'])
    df['YearMonth'] = df['Date'].dt.to_period("M")
    
    # Identify Trades
    def get_trade_id(g):
        g = g.sort_values('Date')
        diff_months = g['YearMonth'].diff().apply(lambda x: x.n if pd.notna(x) else 1)
        # Change in qty or gap in months > 1 implies new trade/rebalance or break
        # Logic: If qty changes, it's a "rebalance" or "add/reduce". 
        # The provided logic in PnL.ipynb separates trades on Quant change.
        cond = (diff_months > 1) | (g['Quantity'] != g['Quantity'].shift(1))
        return cond.cumsum()

    df['Trade_ID'] = df.groupby('Ticker', group_keys=False).apply(get_trade_id)
    
    metrics = []
    
    for (ticker, trade_id), grp in df.groupby(['Ticker', 'Trade_ID']):
        buy_row = grp.iloc[0]
        sell_row = grp.iloc[-1]
        
        metrics.append({
            'Ticker': ticker,
            'Trade_ID': trade_id,
            'Buy_Date': buy_row['Date'],
            'Sell_Date': sell_row['Date'],
            'Buy_Value': buy_row['Buy_Hold_Value'], # Note: this is current value, not cost.
            # To get strict PnL we need Cost.
            # In daily process we saved 'Buy_Price' and 'Quantity'.
            # Cost = Quantity * Buy Price (Initial)
            # But process logic updates Quantity monthly. 
            'Buy_Price': buy_row.get('Close', 0), # Approx
            'Sell_Price': sell_row.get('Close', 0),
            'Quantity': buy_row.get('Quantity', 0),
            'PnL_Abs': (sell_row['Buy_Hold_Value'] - buy_row['Buy_Hold_Value']) 
        })
        
    pnl_df = pd.DataFrame(metrics)
    output_path = os.path.join(OUTPUT_DIR, "Master_PnL.xlsx")
    save_dataframe_with_retry(pnl_df, output_path, is_excel=True)
    
    csv_filename = "Master_PnL.csv"
    save_dataframe_with_retry(pnl_df, os.path.join(CSV_DIR, csv_filename), is_excel=False)
    logging.info(f"Step 6 Complete. PnL: {output_path}")
    return output_path

# --- Execution ---

def run_pipeline():
    logging.info("Starting Automation Pipeline...")
    
    # 1. Monthly (using existing universe or creating new?)
    # Assuming we run for specific period from Universe file config
    master_file, _ = step_1_monthly_analysis(
        UNIVERSE_FILE, 
        start_date='2019-01-01', 
        end_date='2026-02-01' # Adjust dynamic
    )
    
    if not master_file: 
        logging.error("Pipeline stopped.")
        return

    # 2. Daily
    returns_file = step_2_daily_run(master_file)
    
    if returns_file:
        # 3. Ratios
        calculate_ratios(returns_file)
        
        # 4. PnL
        calculate_pnl(returns_file)
        
    gc.collect()
    logging.info("Pipeline Finished Successfully.")

if __name__ == "__main__":
    run_pipeline()
