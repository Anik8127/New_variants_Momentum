import os
import pandas as pd
import numpy as np
import logging
import time
from truedata import TD_hist

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def fetch_truedata_history(ticker_list: list, duration: str = '10 Y', bar_size: str = 'EOD', sleep_time: float = 0.1):
    """Fetch historical data from TrueData for a list of tickers."""
    username = 'tdwsf695'
    password = 'ocean@695'
    td_hist = TD_hist(username, password)
    df_list = []
    error_list = []
    for ticker in ticker_list:
        try:
            df = td_hist.get_historic_data([ticker], duration=duration, bar_size=bar_size)
            if df is None or df.empty:
                error_list.append(ticker)
            else:
                df['Ticker'] = ticker
                df_list.append(df)
            time.sleep(sleep_time)
        except Exception as e:
            logging.error(f"Failed to fetch {ticker} from TrueData: {e}")
            error_list.append(ticker)

    final_df = pd.concat(df_list, ignore_index=True) if df_list else pd.DataFrame()
    return final_df, error_list


def sanitize_filename(name: str) -> str:
    return "".join(c for c in name if c.isalnum() or c in (' ', '-', '_')).rstrip().replace(' ', '_')


def get_benchmark_symbol(fund_name: str) -> str:
    name_lower = fund_name.lower()
    
    # Large Cap check
    if 'nippon' in name_lower and 'large' in name_lower:
        return 'SENSEX'
    if ('white oak' in name_lower or 'whiteoak' in name_lower) and 'large' in name_lower:
        return 'SENSEX'
        
    # Mid Cap check
    if ('white oak' in name_lower or 'whiteoak' in name_lower) and 'mid' in name_lower:
        return 'NIFTY MIDCAP 150'
    if 'hdfc' in name_lower and 'mid' in name_lower:
        return 'NIFTY MIDCAP 150'
        
    # Multi Cap check
    if 'kotak' in name_lower and 'multi' in name_lower:
        return 'BSE500'
    if 'bank of india' in name_lower and 'multi' in name_lower:
        return 'BSE500'
        
    # Flexi Cap check
    if 'iti' in name_lower and 'flexi' in name_lower:
        return 'BSE500'
    if 'bank of india' in name_lower and 'flexi' in name_lower:
        return 'BSE500'
        
    # Default fallback
    return 'BSE500'


def main(nav_csv_path: str):
    out_folder = os.path.join(os.path.dirname(nav_csv_path), 'custom_benchmarks_outputs')
    os.makedirs(out_folder, exist_ok=True)

    # Load NAVs
    df = pd.read_csv(nav_csv_path)
    df = df.rename(columns={col: col.strip() for col in df.columns})
    if 'Date' not in df.columns:
        raise ValueError('Input CSV must have a Date column')
    if 'Value' not in df.columns and 'NAV' not in df.columns:
        raise ValueError('Input CSV must have a Value or NAV column')
    val_col = 'Value' if 'Value' in df.columns else 'NAV'
    df['Date'] = pd.to_datetime(df['Date']).dt.date
    df = df.dropna(subset=['FundName', 'Date', val_col])

    # Unique dates
    nav_dates = sorted(df['Date'].unique())
    all_dates = pd.to_datetime(nav_dates)

    # Fetch required benchmarks
    symbols_needed = ['SENSEX', 'NIFTY MIDCAP 150', 'BSE500']
    logging.info(f"Fetching TrueData symbols: {symbols_needed}")
    indices_df, errs = fetch_truedata_history(symbols_needed, duration='10 Y', bar_size='EOD')
    
    if indices_df.empty:
        raise RuntimeError("TrueData returned no data for any symbols.")

    # Normalize index data
    indices_df = indices_df.rename(columns={'timestamp': 'Date', 'close': 'Close'})
    indices_df['Date'] = pd.to_datetime(indices_df['Date']).dt.date

    # Process each symbol into a reindexed series
    benchmarks_data = {}
    for sym in symbols_needed:
        sym_df = indices_df[indices_df['Ticker'] == sym].copy()
        if sym_df.empty:
            logging.warning(f"No data fetched for {sym}")
            continue
        
        sym_df = sym_df[['Date', 'Close']].drop_duplicates(subset=['Date']).sort_values('Date')
        sym_df = sym_df.set_index(pd.to_datetime(sym_df['Date'])).sort_index()
        sym_df = sym_df[['Close']]
        
        # Align and forward-fill for NAV dates
        idx_reindexed = sym_df.reindex(index=sym_df.index.union(all_dates))
        idx_reindexed = idx_reindexed.sort_index().ffill().loc[all_dates]
        idx_reindexed = idx_reindexed.reset_index().rename(columns={'index': 'Date'})
        idx_reindexed['Date'] = pd.to_datetime(idx_reindexed['Date']).dt.date
        idx_reindexed = idx_reindexed.sort_values('Date')
        idx_reindexed['Benchmark_Return'] = idx_reindexed['Close'].pct_change()
        
        benchmarks_data[sym] = idx_reindexed

    summary_rows = []

    for fund in df['FundName'].unique():
        benchmark_sym = get_benchmark_symbol(fund)
        if benchmark_sym not in benchmarks_data:
            logging.warning(f"Benchmark {benchmark_sym} missing for {fund}. Skipping.")
            continue
        
        idx_reindexed = benchmarks_data[benchmark_sym]

        fund_df = df[df['FundName'] == fund].copy()
        fund_df = fund_df.sort_values('Date')
        fund_df = fund_df[['Date', val_col]].rename(columns={val_col: 'NAV'})
        fund_df['Fund_Return'] = fund_df['NAV'].pct_change()

        merged = pd.merge(fund_df, idx_reindexed[['Date', 'Close', 'Benchmark_Return']], on='Date', how='left')
        merged = merged.rename(columns={'Close': 'Benchmark_Close'})
        merged['Benchmark_Close'] = merged['Benchmark_Close'].ffill()
        merged['Benchmark_Return'] = merged['Benchmark_Return'].fillna(0)
        merged['Alpha'] = merged['Fund_Return'] - merged['Benchmark_Return']

        valid_mask = merged['Fund_Return'].notna() & merged['Benchmark_Return'].notna()
        alpha_days = int((merged.loc[valid_mask, 'Alpha'] > 0).sum())
        total_days = int(valid_mask.sum())
        win_rate = alpha_days / total_days if total_days > 0 else np.nan

        summary_rows.append({'FundName': fund, 'Benchmark': benchmark_sym, 'AlphaDays': alpha_days, 'TotalDays': total_days, 'WinningRate': win_rate})

        safe_name = sanitize_filename(fund)
        out_csv = os.path.join(out_folder, f"{safe_name}_vs_{benchmark_sym}.csv")
        merged.to_csv(out_csv, index=False)
        logging.info(f"Wrote per-fund CSV: {out_csv}")

    summary_df = pd.DataFrame(summary_rows)
    if not summary_df.empty:
        summary_df = summary_df.sort_values('WinningRate', ascending=False)
        summary_csv = os.path.join(out_folder, 'summary_win_rates.csv')
        summary_df.to_csv(summary_csv, index=False)

        log_file = os.path.join(out_folder, 'winrate_log.txt')
        with open(log_file, 'w') as f:
            for _, r in summary_df.iterrows():
                f.write(f"{r['FundName']} (vs {r['Benchmark']}): Win Rate = {r['WinningRate']:.4f} ({int(r['AlphaDays'])}/{int(r['TotalDays'])})\n")

        logging.info(f"Summary written to: {summary_csv}")
        logging.info(f"Log written to: {log_file}")
    else:
        logging.info("No funds processed.")


if __name__ == '__main__':
    csv_path = os.path.join(os.path.dirname(__file__), 'HISTORICALNAV20260526.csv')
    main(csv_path)
