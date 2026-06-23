import gc
import logging
import multiprocessing as mp
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

# Import functions from the parent directory
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
# Inlined helpers from Momentum_daily_backup_nov.py so this script is self-contained
import time
import warnings
from truedata import TD_hist

warnings.filterwarnings('ignore')


def fetch_truedata_history(ticker_list, duration='1 Y', bar_size='EOD', sleep_time=0.1):
    """Fetch historical data from TrueData for the provided tickers.
    Returns: (DataFrame, error_list)
    """
    logging.info(f"Fetching TrueData history for {len(ticker_list)} tickers (duration={duration}).")
    username = 'tdwsf695'
    password = 'ocean@695'
    td_hist = TD_hist(username, password)

    df_list = []
    error_list = []
    for ticker in ticker_list:
        try:
            df = td_hist.get_historic_data([ticker], duration=duration, bar_size=bar_size)
            df['Ticker'] = ticker
            rename_dict = {}
            if 'timestamp' in df.columns:
                rename_dict['timestamp'] = 'Date'
            elif 'datetime' in df.columns:
                rename_dict['datetime'] = 'Date'
            elif 'date' in df.columns:
                rename_dict['date'] = 'Date'

            rename_dict.update({'high': 'High', 'low': 'Low', 'close': 'Close', 'open': 'Open'})
            df = df.rename(columns=rename_dict)
            df_list.append(df)
            logging.info(f"Fetched data for {ticker} ({len(df)} rows).")
            time.sleep(sleep_time)
        except Exception as exc:
            logging.error(f"Failed to fetch data for {ticker}: {exc}")
            error_list.append(ticker)

    final_df = pd.concat(df_list, ignore_index=True) if df_list else pd.DataFrame()
    return final_df, error_list


def process_portfolio(nav_df, ticker_data, initial_value=75, inception_date=None, output_file=None):
    logging.info("Processing portfolio time series for buy-and-hold leg.")
    df_lis = []
    last_month_value = {}
    inception_date = pd.to_datetime(inception_date) if inception_date is not None else None

    ticker_data = ticker_data.copy()
    if 'Date' not in ticker_data.columns:
        raise ValueError('Ticker data does not contain a Date column. Check the TrueData fetch result.')

    ticker_data['Date'] = pd.to_datetime(ticker_data['Date'])
    year_months = nav_df['Year-Month'].unique()

    for year_month in year_months:
        logging.info(f"Processing month: {year_month}")
        tickers = nav_df[nav_df['Year-Month'] == year_month]['Ticker'].unique()
        year_month_date = pd.to_datetime(f"{year_month}-01")

        prev_month_start = year_month_date - relativedelta(months=2)
        curr_month_start = year_month_date
        curr_month_end = year_month_date + pd.offsets.MonthEnd(0)

        stock_data = (
            ticker_data[
                (ticker_data['Date'] >= prev_month_start)
                & (ticker_data['Date'] <= curr_month_end)
                & (ticker_data['Ticker'].isin(tickers))
            ]
        ).copy()

        if inception_date is not None:
            stock_data = stock_data[stock_data['Date'] >= inception_date].copy()

        stock_data['%change'] = stock_data.groupby('Ticker')['Close'].pct_change()
        stock_data_flt = stock_data[(stock_data['Date'] >= curr_month_start) & (stock_data['Date'] <= curr_month_end)].copy()

        if stock_data_flt.empty:
            logging.warning(f"No price data available for {year_month}; skipping.")
            continue

        if not last_month_value:
            allocation_per_stock = initial_value / len(tickers)
            stock_allocations = {ticker: allocation_per_stock for ticker in tickers}
        else:
            stock_allocations = {ticker: last_month_value[ticker] for ticker in tickers if ticker in last_month_value}
            dropped_stocks = [ticker for ticker in last_month_value if ticker not in tickers]
            dropped_value = sum(last_month_value[ticker] for ticker in dropped_stocks)
            new_stocks = [ticker for ticker in tickers if ticker not in last_month_value]
            if new_stocks:
                allocation_per_stock = dropped_value / len(new_stocks)
                for ticker in new_stocks:
                    stock_allocations[ticker] = allocation_per_stock

        for ticker, init_value in stock_allocations.items():
            ticker_index = stock_data_flt[stock_data_flt['Ticker'] == ticker].index
            stock_data_flt.loc[ticker_index, 'Buy_Hold_Value'] = init_value * (
                (1 + stock_data_flt.loc[ticker_index, '%change'].fillna(0)).cumprod()
            )

        last_month_value = stock_data_flt.groupby('Ticker')['Buy_Hold_Value'].last().to_dict()
        stock_data_flt['Total_Portfolio_Value'] = stock_data_flt.groupby('Date')['Buy_Hold_Value'].transform('sum')
        df_lis.append(stock_data_flt)

    if not df_lis:
        raise ValueError('No portfolio data was generated. Check the requested date range and ticker price availability.')

    final_df = pd.concat(df_lis, ignore_index=True)
    if output_file:
        final_df.to_excel(output_file, index=False)
        logging.info(f"Saved processed portfolio to {output_file}")
    return final_df


def prepare_and_process_portfolio(
    input_file,
    start_date,
    end_date,
    output_folder,
    process_portfolio,
    equity_allocation=75,
    gold_allocation=25,
    inception_date=None,
):
    logging.info("Preparing and processing portfolio for buy-hold generation.")
    start_date = pd.to_datetime(start_date)
    inception_date = pd.to_datetime(inception_date or start_date)
    end_date = pd.to_datetime(end_date)

    nav_df = pd.read_excel(input_file).rename(columns={'End_Date': 'Date'})
    nav_df['Date'] = pd.to_datetime(nav_df['Date'])
    nav_df = nav_df[(nav_df['Date'] >= start_date) & (nav_df['Date'] <= end_date)].reset_index(drop=True)[['Date', 'Ticker']]

    if nav_df.empty:
        raise ValueError(
            f"No portfolio constituents found between {start_date.date()} and {end_date.date()} in {input_file}."
        )

    nav_df['Year-Month'] = nav_df['Date'].dt.to_period('M').astype(str)

    goldbees_df = pd.DataFrame({'Date': nav_df['Date'].unique(), 'Ticker': 'GOLDBEES'})
    goldbees_df['Year-Month'] = pd.to_datetime(goldbees_df['Date']).dt.to_period('M').astype(str)

    concat_df = pd.concat([nav_df, goldbees_df], ignore_index=True).sort_values(['Date', 'Ticker']).reset_index(drop=True)

    ticker_df = concat_df.query("Ticker != 'GOLDBEES'")
    ticker_data_other_stocks = fetch_truedata_history(ticker_list=ticker_df['Ticker'].unique().tolist(), duration='10 Y', bar_size='EOD', sleep_time=0.1)[0]

    gold_df = concat_df.query("Ticker == 'GOLDBEES'")
    ticker_data_gold = fetch_truedata_history(ticker_list=gold_df['Ticker'].unique().tolist(), duration='10 Y', bar_size='EOD', sleep_time=0.1)[0]

    final_df_other_stocks = process_portfolio(ticker_df, ticker_data_other_stocks, equity_allocation, inception_date=inception_date)
    final_df_gold = process_portfolio(gold_df, ticker_data_gold, gold_allocation, inception_date=inception_date)

    final_df = pd.concat([final_df_other_stocks, final_df_gold], ignore_index=True).sort_values(['Date', 'Ticker']).reset_index(drop=True)
    os.makedirs(output_folder, exist_ok=True)
    logging.info(f"Final output folder ready: {output_folder}")
    return final_df


def build_weighted_hedge_leg(ticker_list, start_date, end_date, ticker_values):
    hedge_df = fetch_truedata_history(ticker_list=ticker_list, duration='5 Y', bar_size='EOD')[0]
    if hedge_df.empty:
        return pd.DataFrame(columns=['Date', 'Ticker', 'Open', 'Close', 'Buy_Hold_Value', '%change'])

    hedge_df = hedge_df[["Date", "Ticker", "Open", "Close"]].copy()
    hedge_df['Date'] = pd.to_datetime(hedge_df['Date'])
    hedge_df = hedge_df[(hedge_df['Date'] >= pd.Timestamp(start_date)) & (hedge_df['Date'] <= pd.Timestamp(end_date))].copy()
    if hedge_df.empty:
        return pd.DataFrame(columns=['Date', 'Ticker', 'Open', 'Close', 'Buy_Hold_Value', '%change'])

    hedge_df['%change'] = hedge_df.groupby('Ticker')['Close'].pct_change()
    hedge_df['BaseValue'] = hedge_df['Ticker'].map(ticker_values)
    hedge_df['%change'] = pd.to_numeric(hedge_df['%change'])
    hedge_df = hedge_df.sort_values(['Ticker', 'Date'])
    hedge_df['ret_factor'] = 1 + hedge_df['%change'].fillna(0)
    hedge_df['cum_factor'] = hedge_df.groupby('Ticker')['ret_factor'].cumprod()
    hedge_df['Value_On_Date'] = hedge_df['BaseValue'] * hedge_df['cum_factor']
    return hedge_df[['Date', 'Ticker', 'Open', 'Close', 'Value_On_Date', '%change']].rename(columns={'Value_On_Date': 'Buy_Hold_Value'})


HEDGE_TICKERS = {'GOLDBEES', 'SILVERBEES', 'MOGSEC', 'LIQUIDCASE'}
MAX_HEDGE_FRACTION = 0.25


def _enforce_hedge_cap(conc_df: pd.DataFrame) -> pd.DataFrame:
    df = conc_df.copy()
    df['Date'] = pd.to_datetime(df['Date'])
    is_hedge = df['Ticker'].isin(HEDGE_TICKERS)

    for date_val, group in df.groupby('Date'):
        total_val = group['Buy_Hold_Value'].sum()
        if total_val <= 0:
            continue

        hedge_mask = group['Ticker'].isin(HEDGE_TICKERS)
        hedge_total = group.loc[hedge_mask, 'Buy_Hold_Value'].sum()
        max_hedge = MAX_HEDGE_FRACTION * total_val

        if hedge_total > max_hedge:
            excess = hedge_total - max_hedge
            scale = max_hedge / hedge_total
            df.loc[(df['Date'] == date_val) & is_hedge, 'Buy_Hold_Value'] *= scale
            equity_mask = (df['Date'] == date_val) & ~is_hedge
            equity_total = df.loc[equity_mask, 'Buy_Hold_Value'].sum()
            if equity_total > 0:
                df.loc[equity_mask, 'Buy_Hold_Value'] *= (equity_total + excess) / equity_total

    return df


def generate_buy_hold_file(
    input_file,
    output_folder,
    result_file,
    benchmark_file,
    start_date='2025-11-01',
    end_date=None,
    inception_date='2025-11-11',
    equity_allocation=75,
    gold_allocation=25,
    show_plot=False,
    export_benchmark=False,
):
    end_date = end_date or date.today().strftime('%Y-%m-%d')

    final_df = prepare_and_process_portfolio(
        input_file=input_file,
        start_date=start_date,
        end_date=end_date,
        output_folder=output_folder,
        process_portfolio=process_portfolio,
        equity_allocation=equity_allocation,
        gold_allocation=gold_allocation,
        inception_date=inception_date,
    )

    old_df = final_df[~((pd.to_datetime(final_df['Date']) > pd.Timestamp('2025-11-30')) & (final_df['Ticker'] == 'GOLDBEES'))].copy()
    hedge_df = build_hedge_book_with_rebalancing(final_df)
    conc_df = pd.concat([old_df, hedge_df], ignore_index=True).sort_values(['Date', 'Ticker']).reset_index(drop=True)
    conc_df = _enforce_hedge_cap(conc_df)
    conc_df['Total_Portfolio_Value'] = conc_df.groupby('Date')['Buy_Hold_Value'].transform('sum')

    # ── Annotate with Stage-1 and Stage-2 rank columns ───────────────────────
    # Combined_Score_Rank   : rank of each selected stock by Combined_Rank
    #                         (Rank_Mom + FIP_rank) within its rebalance month.
    #                         Lower Combined_Rank score → Rank 1 (best Stage-1 stock).
    # Downside_deviation_Rank: rank by Downside_Std within the same month.
    #                         Lower Downside_Std → Rank 1 (least volatile on bad days).
    # Hedge tickers (GOLDBEES, SILVERBEES, etc.) receive NaN — they have no equity rank.
    try:
        # Read the minimal columns needed; 'Stage2_Rank' is optional (older master files
        # may not have it — we recompute from 'Downside_Std' in that case).
        base_cols = ['End_Date', 'Ticker', 'Combined_Rank']
        opt_cols  = ['Stage2_Rank', 'Downside_Std']
        master_cols = pd.read_excel(input_file, nrows=0).columns.tolist()
        read_cols = base_cols + [c for c in opt_cols if c in master_cols]

        rank_ref = pd.read_excel(input_file, usecols=read_cols)
        rank_ref['End_Date'] = pd.to_datetime(rank_ref['End_Date'])
        rank_ref['Year-Month'] = rank_ref['End_Date'].dt.to_period('M').astype(str)
        rank_ref = rank_ref.drop(columns=['End_Date'])

        # Stage-1: re-rank Combined_Rank ascending per month → 1 = lowest score = best
        rank_ref['Combined_Score_Rank'] = (
            rank_ref.groupby('Year-Month')['Combined_Rank']
            .rank(method='min', ascending=True)
            .astype(int)
        )

        # Stage-2: use stored Stage2_Rank if available, else derive from Downside_Std
        if 'Stage2_Rank' in rank_ref.columns:
            rank_ref = rank_ref.rename(columns={'Stage2_Rank': 'Downside_deviation_Rank'})
        elif 'Downside_Std' in rank_ref.columns:
            rank_ref['Downside_deviation_Rank'] = (
                rank_ref.groupby('Year-Month')['Downside_Std']
                .rank(method='min', ascending=True)
                .astype(int)
            )

        keep = ['Year-Month', 'Ticker', 'Combined_Score_Rank', 'Downside_deviation_Rank']
        keep = [c for c in keep if c in rank_ref.columns]
        rank_ref = rank_ref[keep]

        conc_df['Year-Month'] = pd.to_datetime(conc_df['Date']).dt.to_period('M').astype(str)
        conc_df = conc_df.merge(rank_ref, on=['Year-Month', 'Ticker'], how='left')
        conc_df = conc_df.drop(columns=['Year-Month'])
        logging.info("Rank columns (Combined_Score_Rank, Downside_deviation_Rank) merged successfully.")
    except Exception as exc:
        logging.warning(f"Could not merge rank columns: {exc}. Continuing without them.")
    # ─────────────────────────────────────────────────────────────────────────

    os.makedirs(output_folder, exist_ok=True)
    conc_df.to_excel(result_file, index=False)
    logging.info(f"Buy-hold file saved to: {result_file}")

    # benchmark export handled externally if needed
    return conc_df, pd.DataFrame(columns=['Date', 'Buy_Hold_Value', '%change'])

UNIVERSE_FILE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Universe\Nifty_500_2025_Apr.csv"
OUTPUT_ROOT = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2"
BUY_HOLD_OUTPUT_FOLDER = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2"
BUY_HOLD_RESULT_FILE = os.path.join(BUY_HOLD_OUTPUT_FOLDER, 'buy_hold_top20_two_stage.xlsx')
BUY_HOLD_RESULT_FILE_NOV2025 = os.path.join(BUY_HOLD_OUTPUT_FOLDER, 'buy_hold_top20_two_stage_nov2025.xlsx')
BUY_HOLD_BENCHMARK_FILE = os.path.join(BUY_HOLD_OUTPUT_FOLDER, 'buy_hold_today.xlsx')
MAX_ENTRY_PRICE = 7500

# Configure logging for this script
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def build_hedge_book_with_rebalancing(final_df):
    """
    Build hedge book with month-based rebalancing (Dec/Jan -> Feb -> Mar).
    
    Hedge Allocation Timeline:
    - Before Dec 2025: 25% GOLDBEES (handled by generate_buy_hold_file, no rebalancing)
    - Dec 2025 - Jan 2026: GOLDBEES 60% / SILVERBEES 20% / MOGSEC 20% (of 25% hedge bucket)
    - Feb 2026: GOLDBEES 40% / MOGSEC 60% (SILVERBEES exited)
    - Mar 2026 onwards: GOLDBEES / LIQUIDCASE (MOGSEC renamed to LIQUIDCASE)
    
    Returns
    -------
    pd.DataFrame: Concatenated hedge book with columns [Date, Ticker, Open, Close, Buy_Hold_Value, %change]
    NOTE: This function handles rebalancing FROM December 2025 onwards.
          Pre-Dec 2025 period (simple 25% GOLDBEES) is managed by generate_buy_hold_file()
    """
    portfolio_end_date = pd.to_datetime(final_df['Date']).max()
    
    # Use the last GOLDBEES value before Dec as the hedge book starting capital
    hedge_start_rows = final_df[
        (final_df['Ticker'] == 'GOLDBEES') & (pd.to_datetime(final_df['Date']) <= pd.Timestamp('2025-11-30'))
    ].copy()
    if hedge_start_rows.empty:
        hedge_start_factor = 25.0
    else:
        hedge_start_factor = hedge_start_rows.sort_values('Date')['Buy_Hold_Value'].iloc[-1]
    
    logging.info(f"Hedge Start Factor (basis for rebalancing): {hedge_start_factor}")
    
    # --- Dec 2025 to Jan 2026: GOLDBEES 60% / SILVERBEES 20% / MOGSEC 20% ---
    df_decjan = pd.DataFrame()
    dec_start = pd.Timestamp('2025-12-01')
    dec_end = min(pd.Timestamp('2026-01-31'), portfolio_end_date)
    
    if portfolio_end_date >= dec_start:
        logging.info("Building Dec 2025 - Jan 2026 hedge book...")
        df_decjan = fetch_truedata_history(
            ticker_list=['GOLDBEES', 'SILVERBEES', 'MOGSEC'],
            duration='5 Y',
            bar_size='EOD'
        )[0]
        df_decjan = df_decjan[["Date", "Ticker", "Open", "Close"]].copy()
        df_decjan['Date'] = pd.to_datetime(df_decjan['Date'])
        df_decjan = df_decjan[(df_decjan['Date'] >= dec_start) & (df_decjan['Date'] <= dec_end)].copy()
        df_decjan['%change'] = df_decjan.groupby('Ticker')['Close'].pct_change()
        
        ticker_weights_decjan = {'GOLDBEES': 0.60, 'SILVERBEES': 0.20, 'MOGSEC': 0.20}
        ticker_value_decjan = {t: w * hedge_start_factor for t, w in ticker_weights_decjan.items()}
        df_decjan['BaseValue'] = df_decjan['Ticker'].map(ticker_value_decjan)
        df_decjan['%change'] = pd.to_numeric(df_decjan['%change'])
        df_decjan = df_decjan.sort_values(['Ticker', 'Date'])
        df_decjan['ret_factor'] = 1 + df_decjan['%change'].fillna(0)
        df_decjan['cum_factor'] = df_decjan.groupby('Ticker')['ret_factor'].cumprod()
        df_decjan['Value_On_Date'] = df_decjan['BaseValue'] * df_decjan['cum_factor']
        df_decjan = df_decjan[['Date', 'Ticker', 'Open', 'Close', 'Value_On_Date', '%change']].rename(
            columns={'Value_On_Date': 'Buy_Hold_Value'}
        )
    
    # --- Feb 2026: GOLDBEES 40% / MOGSEC 60% (SILVERBEES exited) ---
    df_feb = pd.DataFrame()
    feb_start = pd.Timestamp('2026-02-01')
    feb_end = pd.Timestamp('2026-02-28')
    
    if portfolio_end_date >= feb_start and not df_decjan.empty:
        logging.info("Building Feb 2026 hedge book (SILVERBEES exit)...")
        feb_factor = df_decjan.groupby('Date', as_index=False)['Buy_Hold_Value'].sum().sort_values('Date')['Buy_Hold_Value'].iloc[-1]
        
        df_feb = fetch_truedata_history(
            ticker_list=['GOLDBEES', 'MOGSEC'],
            duration='5 Y',
            bar_size='EOD'
        )[0]
        df_feb = df_feb[["Date", "Ticker", "Open", "Close"]].copy()
        df_feb['Date'] = pd.to_datetime(df_feb['Date'])
        df_feb = df_feb[(df_feb['Date'] >= feb_start) & (df_feb['Date'] <= min(feb_end, portfolio_end_date))].copy()
        df_feb['%change'] = df_feb.groupby('Ticker')['Close'].pct_change()
        
        ticker_weights_feb = {'GOLDBEES': 0.40, 'MOGSEC': 0.60}
        ticker_value_feb = {t: w * feb_factor for t, w in ticker_weights_feb.items()}
        df_feb['BaseValue'] = df_feb['Ticker'].map(ticker_value_feb)
        df_feb['%change'] = pd.to_numeric(df_feb['%change'])
        df_feb = df_feb.sort_values(['Ticker', 'Date'])
        df_feb['ret_factor'] = 1 + df_feb['%change'].fillna(0)
        df_feb['cum_factor'] = df_feb.groupby('Ticker')['ret_factor'].cumprod()
        df_feb['Value_On_Date'] = df_feb['BaseValue'] * df_feb['cum_factor']
        df_feb = df_feb[['Date', 'Ticker', 'Open', 'Close', 'Value_On_Date', '%change']].rename(
            columns={'Value_On_Date': 'Buy_Hold_Value'}
        )
    
    # --- Mar 2026 onwards: GOLDBEES / LIQUIDCASE (MOGSEC renamed to LIQUIDCASE) ---
    df_mar = pd.DataFrame()
    mar_start = pd.Timestamp('2026-03-01')
    
    if portfolio_end_date >= mar_start and not df_feb.empty:
        logging.info("Building Mar 2026 hedge book (MOGSEC -> LIQUIDCASE)...")
        feb_last_date = df_feb['Date'].max()
        feb_last = df_feb[df_feb['Date'] == feb_last_date].set_index('Ticker')['Buy_Hold_Value'].to_dict()
        gold_base_mar = feb_last.get('GOLDBEES', 0.0)
        liquid_base_mar = feb_last.get('MOGSEC', 0.0)
        
        df_mar = fetch_truedata_history(
            ticker_list=['GOLDBEES', 'LIQUIDCASE'],
            duration='5 Y',
            bar_size='EOD'
        )[0]
        df_mar = df_mar[["Date", "Ticker", "Open", "Close"]].copy()
        df_mar['Date'] = pd.to_datetime(df_mar['Date'])
        df_mar = df_mar[(df_mar['Date'] >= mar_start) & (df_mar['Date'] <= portfolio_end_date)].copy()
        df_mar['%change'] = df_mar.groupby('Ticker')['Close'].pct_change()
        
        ticker_value_mar = {'GOLDBEES': gold_base_mar, 'LIQUIDCASE': liquid_base_mar}
        df_mar['BaseValue'] = df_mar['Ticker'].map(ticker_value_mar)
        df_mar['%change'] = pd.to_numeric(df_mar['%change'])
        df_mar = df_mar.sort_values(['Ticker', 'Date'])
        df_mar['ret_factor'] = 1 + df_mar['%change'].fillna(0)
        df_mar['cum_factor'] = df_mar.groupby('Ticker')['ret_factor'].cumprod()
        df_mar['Value_On_Date'] = df_mar['BaseValue'] * df_mar['cum_factor']
        df_mar = df_mar[['Date', 'Ticker', 'Open', 'Close', 'Value_On_Date', '%change']].rename(
            columns={'Value_On_Date': 'Buy_Hold_Value'}
        )
    
    # Combine all hedge periods
    hedge_parts = [df for df in [df_decjan, df_feb, df_mar] if not df.empty]
    if not hedge_parts:
        logging.warning("No hedge book was created.")
        return pd.DataFrame(columns=['Date', 'Ticker', 'Open', 'Close', 'Buy_Hold_Value', '%change'])
    
    hedge_df = pd.concat(hedge_parts, ignore_index=True).sort_values(['Date', 'Ticker']).reset_index(drop=True)
    logging.info(f"Hedge book built with {len(hedge_df)} records")
    return hedge_df


def run_momentum_strategy(universe_file, start_date, end_date, top_n, output_root=OUTPUT_ROOT):
    if universe_file.endswith('.csv'):
        stock_list = pd.read_csv(universe_file)[['Symbol', 'ISIN Code']]
    else:
        stock_list = pd.read_excel(universe_file)[['Symbol', 'ISIN Code']]

    stock_list['Ticker'] = stock_list['Symbol']
    symbol_list = stock_list['Symbol'].tolist()
    universe_name = Path(universe_file).stem
    output_dir = os.path.join(output_root, f"{universe_name}_{top_n}_stocks_results")
    os.makedirs(output_dir, exist_ok=True)

    # Clean old window results and master file mapping if exists
    for file_name in os.listdir(output_dir):
        if file_name.startswith('momentum_') and file_name.endswith('.xlsx'):
            os.remove(os.path.join(output_dir, file_name))
    master_file_path = os.path.join(output_dir, 'master_momentum_summary.xlsx')
    if os.path.exists(master_file_path):
        os.remove(master_file_path)

    total_start = pd.to_datetime(start_date)
    total_end = pd.to_datetime(end_date)

    logging.info(f"Downloading price data for {len(symbol_list)} symbols...")
    data, errors = fetch_truedata_history(symbol_list, duration='10 Y', bar_size='EOD')
    if data.empty:
        raise ValueError('Ranking fetch returned no data. Check TrueData connectivity and universe symbols.')

    data = data[['Date', 'Close', 'Ticker']].copy()
    data['Date'] = pd.to_datetime(data['Date'])
    data.drop_duplicates(subset=['Date', 'Ticker'], inplace=True)
    print('Failed tickers:', errors)

    prices_all = data.pivot(index='Date', columns='Ticker', values='Close').sort_index()

    windows = []
    current_start = total_start
    while True:
        current_end = current_start + relativedelta(months=6)
        if current_end > total_end:
            break
        window_prices = prices_all.loc[
            (prices_all.index >= current_start) & (prices_all.index < current_end)
        ].copy()
        if not window_prices.empty:
            windows.append((current_start, current_end, window_prices))
        current_start += relativedelta(months=1)

    logging.info(f"Created {len(windows)} rolling windows.")

    for start, end, prices in windows:
        file_suffix = f"{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}"
        logging.info(f"Processing window: {start.date()} to {end.date()}")

        prices.dropna(axis=1, how='all', inplace=True)
        if prices.empty:
            continue

        monthclose = prices.groupby(prices.index.strftime('%Y-%m')).tail(1)
        monthstart = prices.groupby(prices.index.strftime('%Y-%m')).head(1)
        monthstart.index = monthclose.index
        monchange = (monthclose - monthstart) / monthstart
        momentum = ((monchange + 1).product() - 1) * 100

        daily_ret = prices.pct_change(fill_method=None)
        positivechange = (daily_ret[daily_ret > 0].count() / daily_ret.count()) * 100
        negativechange = (daily_ret[daily_ret < 0].count() / daily_ret.count()) * 100
        
        # New Metric: Overall Standard Deviation of Daily Returns
        # Smaller deviation signifies less volatility, better rank.
        std_dev = daily_ret.std()
        
        current_price = prices.ffill().iloc[-1].rename('Current_Price')

        result = pd.concat([positivechange, negativechange, momentum, std_dev, current_price], axis=1, join='inner')
        result.columns = ['Positive', 'Negative', 'Momentum', 'Std_Dev', 'Current_Price']
        result = result.reset_index().rename(columns={'index': 'Ticker'})
        result = pd.merge(result, stock_list[['Ticker', 'ISIN Code']], on='Ticker', how='left')

        ranked = result.copy()

        # ── STAGE 1: Rank across the FULL universe first (notebook-matching logic) ──
        # Rank_Mom is computed on ALL stocks (including negative momentum),
        # so a high-momentum stock gets a better (lower) Rank_Mom relative to
        # the complete universe — not just the positive-momentum subset.
        ranked['Rank_Mom'] = ranked['Momentum'].rank(method='min', ascending=False)

        # Now filter to positive-momentum stocks only
        ranked = ranked[ranked['Momentum'] > 0].copy()

        if ranked.empty:
            logging.info(f"No positive momentum stocks for rebalance month ending {end.date()}; skipping window.")
            continue

        # FIP and Combined_Rank (same formula as notebook)
        ranked['FIP'] = ranked['Negative'] - ranked['Positive']
        ranked.dropna(subset=['FIP'], inplace=True)
        ranked['FIP_rank'] = ranked['FIP'].rank(method='first', ascending=True)
        ranked['Combined_Rank'] = ranked['Rank_Mom'] + ranked['FIP_rank']
        
        # ── TWO-STAGE FILTRATION ─────────────────────────────────────────────────
        #
        # STAGE 1 — Combined-Rank ordering  (notebook-aligned)
        # Rank_Mom is computed on the FULL universe (all stocks, including
        # negative momentum) so each stock's momentum rank is relative to the
        # entire investable set.  FIP_rank is computed on the positive-momentum
        # subset only.  Combined_Rank = Rank_Mom + FIP_rank (lower = better).
        # All positive-momentum stocks are sorted by Combined_Rank ascending;
        # no pool cut is applied — every stock is a candidate for Stage 2.
        #
        # STAGE 2 — Downside Std-Dev selection
        # From the FULL Stage-1 pool, compute the standard deviation of ONLY the
        # negative daily returns for each stock (Downside_Std).
        # Lower Downside_Std = less volatile on bad days = preferred.
        # Sort by Downside_Std ascending and take the top_n (20) stocks.
        # ─────────────────────────────────────────────────────────────────────────

        # STAGE 1: sort all positive-momentum stocks by Combined_Rank ascending
        stage1 = ranked.sort_values('Combined_Rank', ascending=True).copy()
        stage1['Stage1_Rank'] = range(1, len(stage1) + 1)
        logging.info(f"  Stage 1: {len(stage1)} stocks ranked by Combined_Rank")

        # Apply specific ticker removals conditionally based on month (original logic)
        if end.strftime('%Y-%m-%d') == '2026-01-01':
            stage1 = stage1[~stage1['Ticker'].isin(['MARUTI', 'PTCIL'])]

        # Price filter — applied before Stage 2 so only investable stocks qualify
        stage1 = stage1[stage1['Current_Price'] < MAX_ENTRY_PRICE].copy()
        if stage1.empty:
            logging.info(f"No stocks below {MAX_ENTRY_PRICE} for rebalance month ending {end.date()}; skipping window.")
            continue

        # STAGE 2: compute Downside_Std (std dev of negative daily returns only) for
        # every stock in the Stage-1 pool, then pick top_n with the smallest value.
        filtered_tickers = stage1['Ticker'].tolist()
        downside_std_map = {}
        for ticker in filtered_tickers:
            neg_ret = daily_ret[ticker].dropna()
            neg_ret = neg_ret[neg_ret < 0]
            # Lower std dev on negative days = stock swings less when it falls = better
            downside_std_map[ticker] = neg_ret.std() if len(neg_ret) > 1 else 0.0

        stage1['Downside_Std'] = stage1['Ticker'].map(downside_std_map)

        # Sort by Downside_Std ascending → smallest downside volatility first
        stage2 = stage1.sort_values('Downside_Std', ascending=True).copy()
        stage2['Stage2_Rank'] = range(1, len(stage2) + 1)

        # Final selection: top_n stocks (lowest Downside_Std)
        ranked = stage2.head(top_n).copy()
        ranked['Real_Rank'] = range(1, len(ranked) + 1)
        ranked['End_Date'] = end.strftime('%Y-%m-%d')
        logging.info(f"  Stage 2: {len(ranked)} stocks selected by lowest Downside_Std")
        # ─────────────────────────────────────────────────────────────────────────

        output_file = os.path.join(output_dir, f"momentum_{file_suffix}.xlsx")
        ranked.to_excel(output_file, index=False)
        logging.info(f"Saved window ranking to {output_file}")

    master_data = []
    for file_name in sorted(os.listdir(output_dir)):
        if file_name.startswith('momentum_') and file_name.endswith('.xlsx'):
            month_df = pd.read_excel(os.path.join(output_dir, file_name))
            # Collecting selected fields to view in master_momentum_summary
            selected_df = month_df[['End_Date', 'ISIN Code', 'Ticker', 'Real_Rank', 'Current_Price',
                                     'Momentum', 'FIP', 'Combined_Rank', 'Stage1_Rank',
                                     'Downside_Std', 'Stage2_Rank']].copy()
            master_data.append(selected_df)

    if not master_data:
        raise ValueError('No monthly ranking files were created, so the master summary could not be built.')

    master_df = pd.concat(master_data, ignore_index=True)
    master_df.to_excel(master_file_path, index=False)
    logging.info(f"Master ranking file saved to: {master_file_path}")
    return master_file_path


def _buy_hold_worker(kwargs: dict) -> None:
    """
    Subprocess entry point: generates one buy-hold Excel file.
    Each worker runs in its own OS process so TrueData connections
    are fully isolated and both files are built in parallel.
    gc.collect() is called on exit to release all memory before
    the process terminates.

    Logging goes BOTH to stdout and to a per-worker log file so
    subprocess output is never lost in the interleaved console.
    Exits with code 1 on any unhandled exception so the parent
    process can detect the failure.
    """
    import gc as _gc
    import sys as _sys
    import traceback as _tb

    process_name = mp.current_process().name
    result_file  = kwargs.get('result_file', 'unknown')

    # Per-worker log file next to the output Excel file
    log_path = os.path.join(
        os.path.dirname(result_file),
        f"worker_{process_name.replace(' ', '_')}.log",
    )
    file_handler = logging.FileHandler(log_path, mode='w', encoding='utf-8')
    file_handler.setFormatter(
        logging.Formatter('%(asctime)s [%(processName)s] %(levelname)s - %(message)s')
    )
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    # Avoid duplicate console handlers if basicConfig already ran
    if not root_logger.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s [%(processName)s] - %(levelname)s - %(message)s',
        )
    root_logger.addHandler(file_handler)

    try:
        logging.info(f"Worker started → {result_file}")
        generate_buy_hold_file(**kwargs)
        logging.info(f"Worker finished successfully → {result_file}")
    except Exception as exc:
        logging.error(
            f"Worker FAILED for {result_file}:\n{''.join(_tb.format_exc())}",
            exc_info=False,   # traceback already in the message above
        )
        _gc.collect()
        _sys.exit(1)          # non-zero exit — parent process will detect failure
    finally:
        _gc.collect()
        file_handler.close()
        root_logger.removeHandler(file_handler)


def run_ranking_and_buy_hold_pipeline(
    universe_file=UNIVERSE_FILE,
    ranking_start_date='2022-10-01',
    ranking_end_date=None,
    top_n=20,
    buy_hold_start_date='2023-04-01',
    buy_hold_inception_date='2023-04-01',
):
    ranking_end_date = ranking_end_date or date.today().strftime('%Y-%m-%d')
    master_file_path = run_momentum_strategy(
        universe_file=universe_file,
        start_date=ranking_start_date,
        end_date=ranking_end_date,
        top_n=top_n,
        output_root=OUTPUT_ROOT,
    )

    # ---------------------------------------------------------
    # HEDGE LOGIC SUMMARY (Integrated from Notebook):
    # CONSTRAINT: Total sum of ALL hedge positions ≤ 25% of portfolio value
    # ---------------------------------------------------------
    # Portfolio Allocation: 75% Equity / 25% Total Hedges
    #
    # TIMELINE:
    # Before Dec 2025 : 75% Equity / 25% GOLDBEES (simple, no rebalancing)
    # Dec 2025-Jan 2026: 60% GOLDBEES + 20% SILVERBEES + 20% MOGSEC
    # Feb 2026         : 40% GOLDBEES + 60% MOGSEC (SILVERBEES exited)
    # Mar 2026+        : GOLDBEES + LIQUIDCASE (MOGSEC → LIQUIDCASE)
    #
    # Both buy-hold files share the same hedge rules; they differ only in
    # start_date / inception_date and the resulting base NAV.
    # ---------------------------------------------------------

    # Free ranking memory before spawning subprocesses
    gc.collect()
    logging.info('Ranking complete. Spawning two parallel buy-hold processes...')

    # Shared kwargs for both workers
    _common = dict(
        input_file=master_file_path,
        output_folder=BUY_HOLD_OUTPUT_FOLDER,
        benchmark_file=BUY_HOLD_BENCHMARK_FILE,
        end_date=ranking_end_date,
        show_plot=False,
    )

    # Process 1 — full history (Apr 2023 start, NAV follows actual portfolio growth)
    p1_kwargs = {
        **_common,
        'result_file': BUY_HOLD_RESULT_FILE,
        'start_date': buy_hold_start_date,
        'inception_date': buy_hold_inception_date,
        'equity_allocation': 75,
        'gold_allocation': 25,
        'export_benchmark': True,
    }

    # Process 2 — Nov-2025 inception, starting NAV = ₹100 (equity 75 + gold 25)
    p2_kwargs = {
        **_common,
        'result_file': BUY_HOLD_RESULT_FILE_NOV2025,
        'start_date': '2025-11-01',      # only Nov-2025+ windows from master
        'inception_date': '2025-11-11',  # value tracking starts 11-Nov-2025
        'equity_allocation': 75,         # 75 + 25 = ₹100 opening NAV
        'gold_allocation': 25,
        'export_benchmark': False,
    }

    p1 = mp.Process(target=_buy_hold_worker, args=(p1_kwargs,), name='BuyHold-FullHistory')
    p2 = mp.Process(target=_buy_hold_worker, args=(p2_kwargs,), name='BuyHold-Nov2025')

    p1.start()
    p2.start()
    logging.info(f"  PID {p1.pid} [{p1.name}] → {BUY_HOLD_RESULT_FILE}")
    logging.info(f"  PID {p2.pid} [{p2.name}] → {BUY_HOLD_RESULT_FILE_NOV2025}")

    p1.join()
    p2.join()

    # Report exit status and point to per-worker log files on failure
    all_ok = True
    for proc in (p1, p2):
        if proc.exitcode == 0:
            logging.info(f"Process '{proc.name}' (PID {proc.pid}) completed successfully.")
        else:
            all_ok = False
            worker_log = os.path.join(
                BUY_HOLD_OUTPUT_FOLDER,
                f"worker_{proc.name.replace(' ', '_')}.log",
            )
            logging.error(
                f"Process '{proc.name}' (PID {proc.pid}) FAILED (exit code {proc.exitcode}). "
                f"Check log: {worker_log}"
            )

    if not all_ok:
        logging.warning("One or more buy-hold workers failed — check the per-worker .log files above.")

    # Release any residual memory in the main process
    gc.collect()
    return master_file_path, None, None


def main():
    master_file_path, _, _ = run_ranking_and_buy_hold_pipeline()
    logging.info(f"Ranking master file: {master_file_path}")
    logging.info(f"Buy-hold file (full history): {BUY_HOLD_RESULT_FILE}")
    logging.info(f"Buy-hold file (Nov-2025, NAV ₹100): {BUY_HOLD_RESULT_FILE_NOV2025}")


if __name__ == '__main__':
    main()
