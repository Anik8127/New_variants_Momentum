import os
import logging
import pandas as pd
import time
from truedata import TD_hist

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def fetch_small250(start_date: str, end_date: str, out_path: str):
    username = 'tdwsf695'
    password = 'ocean@695'
    td_hist = TD_hist(username, password)

    symbol = 'NIFTYSMLCAP250'
    logging.info(f"Requesting TrueData history for {symbol}")
    df = td_hist.get_historic_data([symbol], duration='10 Y', bar_size='EOD')

    if df is None or df.empty:
        raise RuntimeError(f"No data returned for {symbol}")

    # Normalize common column names
    cols = {c.lower(): c for c in df.columns}
    date_col = None
    price_col = None
    for candidate in ('timestamp', 'date', 'datetime'):
        if candidate in cols:
            date_col = cols[candidate]
            break
    for candidate in ('close', 'last', 'close_price', 'price'):
        if candidate in cols:
            price_col = cols[candidate]
            break

    # If no explicit date column, check index
    if date_col is None:
        try:
            df = df.reset_index()
            if 'index' in df.columns:
                date_col = 'index'
        except Exception:
            pass

    if date_col is None or price_col is None:
        raise RuntimeError(f"Unexpected TrueData format for {symbol}; columns: {list(df.columns)}")

    df = df.rename(columns={date_col: 'Date', price_col: 'Close'})
    df['Date'] = pd.to_datetime(df['Date']).dt.date

    start = pd.to_datetime(start_date).date()
    end = pd.to_datetime(end_date).date()

    df = df[(df['Date'] >= start) & (df['Date'] <= end)].copy()
    df = df.sort_values('Date')

    df.to_csv(out_path, index=False)
    logging.info(f"Saved {len(df)} rows to {out_path}")


if __name__ == '__main__':
    out_dir = os.path.dirname(__file__)
    out_file = os.path.join(out_dir, 'NIFTYSMLCAP250_20251110_20260522.csv')
    fetch_small250('2025-11-10', '2026-05-22', out_file)
