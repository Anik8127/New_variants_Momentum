import os
import pandas as pd
import numpy as np
import logging
import time
from truedata import TD_hist

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def fetch_truedata_history(ticker_list: list, duration: str = '10 Y', bar_size: str = 'EOD', sleep_time: float = 0.1):
    """Fetch historical data from TrueData for a list of tickers.

    Returns concatenated DataFrame and list of errors.
    """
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


def main(nav_csv_path: str):
    out_folder = os.path.join(os.path.dirname(nav_csv_path), 'smallcap250_outputs')
    os.makedirs(out_folder, exist_ok=True)

    # load NAVs
    df = pd.read_csv(nav_csv_path)
    df = df.rename(columns={col: col.strip() for col in df.columns})
    if 'Date' not in df.columns:
        raise ValueError('Input CSV must have a Date column')
    if 'Value' not in df.columns and 'NAV' not in df.columns:
        raise ValueError('Input CSV must have a Value or NAV column')
    val_col = 'Value' if 'Value' in df.columns else 'NAV'
    df['Date'] = pd.to_datetime(df['Date']).dt.date
    df = df.dropna(subset=['FundName', 'Date', val_col])

    # unique dates
    nav_dates = sorted(df['Date'].unique())

    # Fetch Nifty Smallcap 250 via TrueData as requested
    symbol = 'SML250'  # Adjust if TrueData uses a different symbol for BSE500
    logging.info(f"Fetching TrueData symbol: {symbol}")
    index_df, errs = fetch_truedata_history([symbol], duration='10 Y', bar_size='EOD')
    if index_df is None or index_df.empty:
        raise RuntimeError(f"TrueData returned no data for symbol: {symbol}")

    # normalize index data
    index_df = index_df.rename(columns={'timestamp': 'Date', 'close': 'Close'})
    index_df['Date'] = pd.to_datetime(index_df['Date']).dt.date
    index_df = index_df[['Date', 'Close']].drop_duplicates(subset=['Date']).sort_values('Date')

    # align and forward-fill for NAV dates
    index_df = index_df.set_index(pd.to_datetime(index_df['Date'])).sort_index()
    index_df = index_df[['Close']]
    all_dates = pd.to_datetime(nav_dates)
    idx_reindexed = index_df.reindex(index=index_df.index.union(all_dates))
    idx_reindexed = idx_reindexed.sort_index().ffill().loc[all_dates]
    idx_reindexed = idx_reindexed.reset_index().rename(columns={'index': 'Date'})
    idx_reindexed['Date'] = pd.to_datetime(idx_reindexed['Date']).dt.date
    idx_reindexed = idx_reindexed.sort_values('Date')
    idx_reindexed['Benchmark_Return'] = idx_reindexed['Close'].pct_change()

    summary_rows = []

    for fund in df['FundName'].unique():
        fund_df = df[df['FundName'] == fund].copy()
        fund_df = fund_df.sort_values('Date')
        fund_df = fund_df[['Date', val_col]].rename(columns={val_col: 'NAV'})
        fund_df['Fund_Return'] = fund_df['NAV'].pct_change()

        merged = pd.merge(fund_df, idx_reindexed[['Date', 'Close', 'Benchmark_Return']], on='Date', how='left')
        merged['Close'] = merged['Close'].ffill()
        merged['Benchmark_Return'] = merged['Benchmark_Return'].fillna(0)
        merged['Alpha'] = merged['Fund_Return'] - merged['Benchmark_Return']

        valid_mask = merged['Fund_Return'].notna() & merged['Benchmark_Return'].notna()
        alpha_days = int((merged.loc[valid_mask, 'Alpha'] > 0).sum())
        total_days = int(valid_mask.sum())
        win_rate = alpha_days / total_days if total_days > 0 else np.nan

        summary_rows.append({'FundName': fund, 'AlphaDays': alpha_days, 'TotalDays': total_days, 'WinningRate': win_rate})

        safe_name = sanitize_filename(fund)
        out_csv = os.path.join(out_folder, f"{safe_name}_vs_BSE500.csv")
        merged.to_csv(out_csv, index=False)
        logging.info(f"Wrote per-fund CSV: {out_csv}")

    summary_df = pd.DataFrame(summary_rows).sort_values('WinningRate', ascending=False)
    summary_csv = os.path.join(out_folder, 'summary_win_rates.csv')
    summary_df.to_csv(summary_csv, index=False)

    log_file = os.path.join(out_folder, 'winrate_log.txt')
    with open(log_file, 'w') as f:
        for _, r in summary_df.iterrows():
            f.write(f"{r['FundName']}: Win Rate = {r['WinningRate']:.4f} ({int(r['AlphaDays'])}/{int(r['TotalDays'])})\n")

    logging.info(f"Summary written to: {summary_csv}")
    logging.info(f"Log written to: {log_file}")


if __name__ == '__main__':
    csv_path = os.path.join(os.path.dirname(__file__), 'HISTORICALNAV20260525.csv')
    main(csv_path)
