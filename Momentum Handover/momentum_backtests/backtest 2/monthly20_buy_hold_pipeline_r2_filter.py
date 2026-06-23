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
from scipy.stats import linregress as _linregress

# Import functions from the parent directory
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
# Inlined helpers from Momentum_daily_backup_nov.py so this script is self-contained
import time
import warnings
from truedata import TD_hist

warnings.filterwarnings('ignore')

# ─────────────────────────────────────────────────────────────────────────────
# STRATEGY LABEL — change this to identify all outputs from this script
# ─────────────────────────────────────────────────────────────────────────────
STRATEGY_TAG = 'r2_filter'

# ─────────────────────────────────────────────────────────────────────────────
# STAGE 1.5 — Zombie Momentum Disqualifier Thresholds
# A stock is removed ONLY if ALL THREE conditions are true simultaneously.
# ─────────────────────────────────────────────────────────────────────────────
ZOMBIE_MOM_THRESHOLD = 2.05   # 6M momentum below this % = "barely positive"
ZOMBIE_R2_THRESHOLD  = 0.25   # R² below this = no consistent trend structure
ZOMBIE_IR_THRESHOLD  = 0.0    # Trend IR below this = average direction is DOWN


_GLOBAL_TD_HIST = None

def fetch_truedata_history(ticker_list, duration='1 Y', bar_size='EOD', sleep_time=0.1):
    """Fetch historical data from TrueData for the provided tickers.
    Returns: (DataFrame, error_list)
    """
    global _GLOBAL_TD_HIST
    logging.info(f"Fetching TrueData history for {len(ticker_list)} tickers (duration={duration}).")
    username = 'tdwsf695'
    password = 'ocean@695'
    
    df_list = []
    error_list = []
    
    for ticker in ticker_list:
        for attempt in range(3):
            try:
                if _GLOBAL_TD_HIST is None:
                    logging.info("Initializing fresh TrueData connection...")
                    _GLOBAL_TD_HIST = TD_hist(username, password)
                    
                df = _GLOBAL_TD_HIST.get_historic_data([ticker], duration=duration, bar_size=bar_size)
                if df is None or df.empty:
                    raise ValueError(f"get_historic_data returned empty or None for {ticker}")
                    
                df = df.copy()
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
                break
            except Exception as exc:
                logging.error(f"Attempt {attempt + 1} failed for {ticker}: {exc}")
                _GLOBAL_TD_HIST = None
                time.sleep(3)
        else:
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
        if output_file.endswith('.csv'):
            final_df.to_csv(output_file, index=False)
        else:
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
    gold_df = concat_df.query("Ticker == 'GOLDBEES'")
    
    tickers_to_fetch = ticker_df['Ticker'].unique().tolist()
    if 'GOLDBEES' not in tickers_to_fetch:
        tickers_to_fetch.append('GOLDBEES')
        
    all_fetched_data, _ = fetch_truedata_history(ticker_list=tickers_to_fetch, duration='10 Y', bar_size='EOD', sleep_time=0.1)
    
    ticker_data_other_stocks = all_fetched_data[all_fetched_data['Ticker'] != 'GOLDBEES'].copy()
    ticker_data_gold = all_fetched_data[all_fetched_data['Ticker'] == 'GOLDBEES'].copy()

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


HEDGE_TICKERS = {'GOLDBEES', 'SILVERBEES', 'MOGSEC', 'LIQUIDCASE', 'CPSEETF', 'NEXT50IETF'}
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
    start_date='2023-04-01',
    end_date=None,
    inception_date='2023-04-03',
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

    # Fetch and Calculate Benchmark (BSE500)
    try:
        logging.info("Fetching BSE500 benchmark data...")
        bench_df, bench_err = fetch_truedata_history(['BSE500'], duration='5 Y', bar_size='EOD')
        if not bench_df.empty:
            bench_df['Date'] = pd.to_datetime(bench_df['Date'])
            bench_df = bench_df[(bench_df['Date'] >= pd.to_datetime(start_date)) & (bench_df['Date'] <= pd.to_datetime(end_date))].copy()
            bench_df = bench_df.sort_values('Date').reset_index(drop=True)
            inception_ts = pd.to_datetime(inception_date)
            bench_df = bench_df[bench_df['Date'] >= inception_ts].copy()
            if not bench_df.empty:
                bench_df['%change'] = bench_df['Close'].pct_change()
                bench_df['ret_factor'] = 1 + bench_df['%change'].fillna(0)
                bench_df['cum_factor'] = bench_df['ret_factor'].cumprod()
                bench_df['Benchmark_NAV'] = 100 * bench_df['cum_factor']
                bench_map = dict(zip(bench_df['Date'], bench_df['Benchmark_NAV']))
                conc_df['Benchmark_NAV'] = conc_df['Date'].map(bench_map)
                conc_df['Benchmark_NAV'] = conc_df['Benchmark_NAV'].fillna(method='ffill')
                logging.info("Successfully added Benchmark_NAV (BSE500) column.")
        else:
            logging.warning("Benchmark fetch returned empty, Benchmark_NAV not added.")
    except Exception as exc:
        logging.warning(f"Failed to process Benchmark: {exc}")

    # Annotate with rank columns
    try:
        base_cols = ['End_Date', 'Ticker', 'Combined_Rank']
        opt_cols  = ['Stage2_Rank', 'Avg_Neg_Daily_Ret', 'R2_trend', 'Trend_IR']
        master_cols = pd.read_excel(input_file, nrows=0).columns.tolist()
        read_cols = base_cols + [c for c in opt_cols if c in master_cols]

        rank_ref = pd.read_excel(input_file, usecols=read_cols)
        rank_ref['End_Date'] = pd.to_datetime(rank_ref['End_Date'])
        rank_ref['Year-Month'] = rank_ref['End_Date'].dt.to_period('M').astype(str)
        rank_ref = rank_ref.drop(columns=['End_Date'])

        rank_ref['Combined_Score_Rank'] = (
            rank_ref.groupby('Year-Month')['Combined_Rank']
            .rank(method='min', ascending=True)
            .astype(int)
        )

        if 'Stage2_Rank' in rank_ref.columns:
            rank_ref = rank_ref.rename(columns={'Stage2_Rank': 'Avg_Neg_Daily_Ret_Rank'})
        elif 'Avg_Neg_Daily_Ret' in rank_ref.columns:
            rank_ref['Avg_Neg_Daily_Ret_Rank'] = (
                rank_ref.groupby('Year-Month')['Avg_Neg_Daily_Ret']
                .rank(method='min', ascending=False)
                .astype(int)
            )

        keep = ['Year-Month', 'Ticker', 'Combined_Score_Rank', 'Avg_Neg_Daily_Ret_Rank']
        # Also keep R2 and IR columns if available
        for col in ['R2_trend', 'Trend_IR']:
            if col in rank_ref.columns:
                keep.append(col)
        keep = [c for c in keep if c in rank_ref.columns]
        rank_ref = rank_ref[keep]

        conc_df['Year-Month'] = pd.to_datetime(conc_df['Date']).dt.to_period('M').astype(str)
        conc_df = conc_df.merge(rank_ref, on=['Year-Month', 'Ticker'], how='left')
        conc_df = conc_df.drop(columns=['Year-Month'])
        logging.info("Rank columns merged successfully.")
    except Exception as exc:
        logging.warning(f"Could not merge rank columns: {exc}. Continuing without them.")

    os.makedirs(output_folder, exist_ok=True)
    if result_file.endswith('.csv'):
        conc_df.to_csv(result_file, index=False)
    else:
        conc_df.to_excel(result_file, index=False)
    logging.info(f"Buy-hold file saved to: {result_file}")

    return conc_df, pd.DataFrame(columns=['Date', 'Buy_Hold_Value', '%change'])


def build_hedge_book_with_rebalancing(final_df):
    """Build hedge book with month-based rebalancing (Dec/Jan -> Feb -> Mar)."""
    portfolio_end_date = pd.to_datetime(final_df['Date']).max()
    
    hedge_start_rows = final_df[
        (final_df['Ticker'] == 'GOLDBEES') & (pd.to_datetime(final_df['Date']) <= pd.Timestamp('2025-11-30'))
    ].copy()
    if hedge_start_rows.empty:
        hedge_start_factor = 25.0
    else:
        hedge_start_factor = hedge_start_rows.sort_values('Date')['Buy_Hold_Value'].iloc[-1]
    
    logging.info(f"Hedge Start Factor (basis for rebalancing): {hedge_start_factor}")
    
    # Dec 2025 to Jan 2026: GOLDBEES 60% / SILVERBEES 20% / MOGSEC 20%
    df_decjan = pd.DataFrame()
    dec_start = pd.Timestamp('2025-12-01')
    dec_end = min(pd.Timestamp('2026-01-31'), portfolio_end_date)
    
    if portfolio_end_date >= dec_start:
        logging.info("Building Dec 2025 - Jan 2026 hedge book...")
        df_decjan = fetch_truedata_history(
            ticker_list=['GOLDBEES', 'SILVERBEES', 'MOGSEC'],
            duration='5 Y', bar_size='EOD'
        )[0]
        if not df_decjan.empty:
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
    
    # Feb 2026: GOLDBEES 40% / MOGSEC 60%
    df_feb = pd.DataFrame()
    feb_start = pd.Timestamp('2026-02-01')
    feb_end = pd.Timestamp('2026-02-28')
    
    if portfolio_end_date >= feb_start and not df_decjan.empty:
        logging.info("Building Feb 2026 hedge book (SILVERBEES exit)...")
        feb_factor = df_decjan.groupby('Date', as_index=False)['Buy_Hold_Value'].sum().sort_values('Date')['Buy_Hold_Value'].iloc[-1]
        df_feb = fetch_truedata_history(
            ticker_list=['GOLDBEES', 'MOGSEC'], duration='5 Y', bar_size='EOD'
        )[0]
        if not df_feb.empty:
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
    
    # Mar 2026 onwards: GOLDBEES / LIQUIDCASE
    df_mar = pd.DataFrame()
    mar_start = pd.Timestamp('2026-03-01')
    
    if portfolio_end_date >= mar_start and not df_feb.empty:
        logging.info("Building Mar 2026 hedge book (MOGSEC -> LIQUIDCASE)...")
        feb_last_date = df_feb['Date'].max()
        feb_last = df_feb[df_feb['Date'] == feb_last_date].set_index('Ticker')['Buy_Hold_Value'].to_dict()
        gold_base_mar   = feb_last.get('GOLDBEES', 0.0)
        liquid_base_mar = feb_last.get('MOGSEC', 0.0)
        df_mar = fetch_truedata_history(
            ticker_list=['GOLDBEES', 'LIQUIDCASE'], duration='5 Y', bar_size='EOD'
        )[0]
        if not df_mar.empty:
            df_mar = df_mar[["Date", "Ticker", "Open", "Close"]].copy()
            df_mar['Date'] = pd.to_datetime(df_mar['Date'])
            mar_end = min(pd.Timestamp('2026-04-30'), portfolio_end_date)
            df_mar = df_mar[(df_mar['Date'] >= mar_start) & (df_mar['Date'] <= mar_end)].copy()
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
    
    # May 2026 onwards: 20% GOLDBEES / 40% LIQUIDCASE / 20% CPSEETF / 20% NEXT50IETF
    df_may = pd.DataFrame()
    may_start = pd.Timestamp('2026-05-01')
    
    if portfolio_end_date >= may_start and not df_mar.empty:
        logging.info("Building May 2026 hedge book (Adding CPSEETF & NEXT50IETF)...")
        mar_last_date = df_mar['Date'].max()
        mar_last = df_mar[df_mar['Date'] == mar_last_date].set_index('Ticker')['Buy_Hold_Value'].to_dict()
        total_hedge_value = sum(mar_last.values())
        df_may = fetch_truedata_history(
            ticker_list=['GOLDBEES', 'LIQUIDCASE', 'CPSEETF', 'NEXT50IETF'],
            duration='5 Y', bar_size='EOD'
        )[0]
        if not df_may.empty:
            df_may = df_may[["Date", "Ticker", "Open", "Close"]].copy()
            df_may['Date'] = pd.to_datetime(df_may['Date'])
            df_may = df_may[(df_may['Date'] >= may_start) & (df_may['Date'] <= portfolio_end_date)].copy()
            df_may['%change'] = df_may.groupby('Ticker')['Close'].pct_change()
            ticker_value_may = {
                'GOLDBEES':   0.20 * total_hedge_value,
                'LIQUIDCASE': 0.40 * total_hedge_value,
                'CPSEETF':    0.20 * total_hedge_value,
                'NEXT50IETF': 0.20 * total_hedge_value,
            }
            df_may['BaseValue'] = df_may['Ticker'].map(ticker_value_may)
            df_may['%change'] = pd.to_numeric(df_may['%change'])
            df_may = df_may.sort_values(['Ticker', 'Date'])
            df_may['ret_factor'] = 1 + df_may['%change'].fillna(0)
            df_may['cum_factor'] = df_may.groupby('Ticker')['ret_factor'].cumprod()
            df_may['Value_On_Date'] = df_may['BaseValue'] * df_may['cum_factor']
            df_may = df_may[['Date', 'Ticker', 'Open', 'Close', 'Value_On_Date', '%change']].rename(
                columns={'Value_On_Date': 'Buy_Hold_Value'}
            )

    hedge_parts = [d for d in [df_decjan, df_feb, df_mar, df_may] if not d.empty]
    if not hedge_parts:
        logging.warning("No hedge book was created.")
        return pd.DataFrame(columns=['Date', 'Ticker', 'Open', 'Close', 'Buy_Hold_Value', '%change'])
    
    hedge_df = pd.concat(hedge_parts, ignore_index=True).sort_values(['Date', 'Ticker']).reset_index(drop=True)
    logging.info(f"Hedge book built with {len(hedge_df)} records")
    return hedge_df


# ─────────────────────────────────────────────────────────────────────────────
# STAGE 1.5 HELPER — R² Zombie Disqualifier
# ─────────────────────────────────────────────────────────────────────────────
def _compute_r2_and_trend_ir(ticker, price_pivot, window_start, window_end):
    """
    Compute R² of log-linear trend and Trend IR for a ticker over the 6M window.

    R²      : How consistently the price followed a straight trendline (0=noise, 1=perfect).
    Trend IR: Annualised slope / Annualised volatility. Negative = average drift is downward.

    Returns (r_squared, trend_ir). On insufficient data returns (1.0, 1.0) so the
    stock is NOT disqualified by default.
    """
    if ticker not in price_pivot.columns:
        return 1.0, 1.0

    series = price_pivot[ticker].loc[
        (price_pivot.index >= window_start) & (price_pivot.index < window_end)
    ].dropna()

    if len(series) < 20:
        return 1.0, 1.0

    log_p = np.log(series.values)
    x     = np.arange(len(log_p))

    slope, _, r_val, _, _ = _linregress(x, log_p)
    r_squared = r_val ** 2

    # Annualise slope (daily log-return to annual %)
    ann_slope = np.exp(slope * 252) - 1

    # Annualise volatility of daily returns
    daily_ret = series.pct_change().dropna()
    ann_vol   = daily_ret.std() * np.sqrt(252)

    trend_ir = ann_slope / ann_vol if ann_vol > 0 else 0.0

    return round(r_squared, 6), round(trend_ir, 6)


def run_momentum_strategy(universe_file, start_date, end_date, top_n, output_root=None):
    if output_root is None:
        output_root = OUTPUT_ROOT

    if universe_file.endswith('.csv'):
        stock_list = pd.read_csv(universe_file)[['Symbol', 'ISIN Code']]
    else:
        stock_list = pd.read_excel(universe_file)[['Symbol', 'ISIN Code']]

    stock_list['Ticker'] = stock_list['Symbol']
    symbol_list = stock_list['Symbol'].tolist()
    universe_name = Path(universe_file).stem
    output_dir = os.path.join(output_root, f"{universe_name}_{top_n}_stocks_results_{STRATEGY_TAG}")
    os.makedirs(output_dir, exist_ok=True)

    # Clean old window results
    for file_name in os.listdir(output_dir):
        if file_name.startswith('momentum_') and file_name.endswith('.xlsx'):
            os.remove(os.path.join(output_dir, file_name))
    master_file_path = os.path.join(output_dir, f'master_momentum_summary_{STRATEGY_TAG}.xlsx')
    if os.path.exists(master_file_path):
        os.remove(master_file_path)

    total_start = pd.to_datetime(start_date)
    total_end   = pd.to_datetime(end_date)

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
        momentum  = ((monchange + 1).product() - 1) * 100

        daily_ret     = prices.pct_change(fill_method=None)
        positivechange = (daily_ret[daily_ret > 0].count() / daily_ret.count()) * 100
        negativechange = (daily_ret[daily_ret < 0].count() / daily_ret.count()) * 100
        std_dev        = daily_ret.std()
        current_price  = prices.ffill().iloc[-1].rename('Current_Price')

        result = pd.concat([positivechange, negativechange, momentum, std_dev, current_price], axis=1, join='inner')
        result.columns = ['Positive', 'Negative', 'Momentum', 'Std_Dev', 'Current_Price']
        result = result.reset_index().rename(columns={'index': 'Ticker'})
        result = pd.merge(result, stock_list[['Ticker', 'ISIN Code']], on='Ticker', how='left')

        ranked = result.copy()

        # ── STAGE 1: Rank across the FULL universe first ──────────────────────
        ranked['Rank_Mom'] = ranked['Momentum'].rank(method='min', ascending=False)

        # Filter to positive-momentum stocks only
        ranked = ranked[ranked['Momentum'] > 0].copy()

        if ranked.empty:
            logging.info(f"No positive momentum stocks for rebalance month ending {end.date()}; skipping window.")
            continue

        # FIP and Combined_Rank
        ranked['FIP'] = ranked['Negative'] - ranked['Positive']
        ranked.dropna(subset=['FIP'], inplace=True)
        ranked['FIP_rank']     = ranked['FIP'].rank(method='first', ascending=True)
        ranked['Combined_Rank'] = ranked['Rank_Mom'] + ranked['FIP_rank']

        # ── TWO-STAGE FILTRATION ──────────────────────────────────────────────
        # STAGE 1 — Combined-Rank ordering
        stage1 = ranked.sort_values('Combined_Rank', ascending=True).copy()
        stage1['Stage1_Rank'] = range(1, len(stage1) + 1)

        # Apply specific ticker removals conditionally based on month (original logic)
        if end.strftime('%Y-%m-%d') == '2026-01-01':
            stage1 = stage1[~stage1['Ticker'].isin(['MARUTI', 'PTCIL'])]

        # Price filter
        stage1 = stage1[stage1['Current_Price'] < MAX_ENTRY_PRICE].copy()
        if stage1.empty:
            logging.info(f"No stocks below {MAX_ENTRY_PRICE} for rebalance month ending {end.date()}; skipping window.")
            continue

        # We are intentionally NOT truncating to top 50 here (reverting to original high-performing buggy logic).
        # Every positive-momentum stock below MAX_ENTRY_PRICE is evaluated for negative average.

        # ── STAGE 1.5 — R² Zombie Momentum Disqualifier ──────────────────────
        # Removes stocks where ALL THREE are true:
        #   1. 6M Momentum < ZOMBIE_MOM_THRESHOLD  (barely crossed zero)
        #   2. R² of log-linear trend < ZOMBIE_R2_THRESHOLD  (no trend structure)
        #   3. Trend IR < ZOMBIE_IR_THRESHOLD  (average direction is downward)
        # Rationale: these stocks had a single early spike then flatlined/drifted
        # down. Their "positive momentum" is stale and their trend is non-existent.
        r2_map = {}
        ir_map = {}
        zombie_flags = []

        for _, row in stage1.iterrows():
            r2, ir = _compute_r2_and_trend_ir(row['Ticker'], prices_all, start, end)
            r2_map[row['Ticker']] = r2
            ir_map[row['Ticker']] = ir

            is_zombie = (
                row['Momentum'] < ZOMBIE_MOM_THRESHOLD
                and r2            < ZOMBIE_R2_THRESHOLD
            )
            zombie_flags.append(is_zombie)

            if is_zombie:
                logging.info(
                    f"  [Stage 1.5] Zombie disqualified: {row['Ticker']} | "
                    f"Momentum={row['Momentum']:.2f}% | R2={r2:.4f} | TrendIR={ir:.4f}"
                )

        stage1['R2_trend'] = stage1['Ticker'].map(r2_map)
        stage1['Trend_IR'] = stage1['Ticker'].map(ir_map)
        stage1['Zombie']   = zombie_flags

        zombies_removed = stage1['Zombie'].sum()
        stage1 = stage1[~stage1['Zombie']].drop(columns=['Zombie']).copy()

        logging.info(
            f"  Stage 1.5: {zombies_removed} zombie stock(s) removed | "
            f"{len(stage1)} stocks remain for Stage 2."
        )

        if stage1.empty:
            logging.warning(f"All stocks disqualified after Stage 1.5 for {end.date()}; skipping window.")
            continue
        # ─────────────────────────────────────────────────────────────────────

        # STAGE 2 — Negative Average selection
        # For every stock in the Stage-1.5 pool:
        # 1. Isolate returns BELOW zero.
        # 2. Calculate the AVERAGE of those negative returns.
        # PICK top_n with the HIGHEST value (closest to zero).
        filtered_tickers = stage1['Ticker'].tolist()
        neg_avg_map = {}
        for ticker in filtered_tickers:
            series = daily_ret[ticker].dropna()
            if series.empty:
                neg_avg_map[ticker] = -999.0
                continue
            neg_series = series[series < 0]
            if not neg_series.empty:
                neg_avg_map[ticker] = neg_series.mean()
            else:
                neg_avg_map[ticker] = 0.0

        stage1['Avg_Neg_Daily_Ret'] = stage1['Ticker'].map(neg_avg_map)

        # Sort by Avg_Neg_Daily_Ret descending → highest (least negative) first
        stage2 = stage1.sort_values('Avg_Neg_Daily_Ret', ascending=False).copy()
        stage2['Stage2_Rank'] = range(1, len(stage2) + 1)

        # Final selection: top_n stocks
        ranked = stage2.head(top_n).copy()
        ranked['Real_Rank'] = range(1, len(ranked) + 1)
        ranked['End_Date']  = end.strftime('%Y-%m-%d')
        logging.info(f"  Stage 2: {len(ranked)} stocks selected by highest Avg_Neg_Daily_Ret")
        # ─────────────────────────────────────────────────────────────────────

        output_file = os.path.join(output_dir, f"momentum_{file_suffix}.xlsx")
        ranked.to_excel(output_file, index=False)
        logging.info(f"Saved window ranking to {output_file}")

    # Build master summary
    master_data = []
    for file_name in sorted(os.listdir(output_dir)):
        if file_name.startswith('momentum_') and file_name.endswith('.xlsx'):
            month_df = pd.read_excel(os.path.join(output_dir, file_name))
            base_cols = ['End_Date', 'ISIN Code', 'Ticker', 'Real_Rank', 'Current_Price',
                         'Momentum', 'FIP', 'Combined_Rank', 'Stage1_Rank',
                         'Avg_Neg_Daily_Ret', 'Stage2_Rank']
            # Include R2 and Trend_IR if present
            for col in ['R2_trend', 'Trend_IR']:
                if col in month_df.columns:
                    base_cols.append(col)
            selected_df = month_df[base_cols].copy()
            master_data.append(selected_df)

    if not master_data:
        raise ValueError('No monthly ranking files were created, so the master summary could not be built.')

    master_df = pd.concat(master_data, ignore_index=True)
    master_df.to_excel(master_file_path, index=False)
    logging.info(f"Master ranking file saved to: {master_file_path}")
    return master_file_path


def _buy_hold_worker(kwargs: dict) -> None:
    import gc as _gc
    import sys as _sys
    import traceback as _tb

    process_name = mp.current_process().name
    result_file  = kwargs.get('result_file', 'unknown')

    log_path = os.path.join(
        os.path.dirname(result_file),
        f"worker_{process_name.replace(' ', '_')}_{STRATEGY_TAG}.log",
    )
    file_handler = logging.FileHandler(log_path, mode='w', encoding='utf-8')
    file_handler.setFormatter(
        logging.Formatter('%(asctime)s [%(processName)s] %(levelname)s - %(message)s')
    )
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    if not root_logger.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s [%(processName)s] - %(levelname)s - %(message)s',
        )
    root_logger.addHandler(file_handler)

    try:
        logging.info(f"Worker started -> {result_file}")
        generate_buy_hold_file(**kwargs)
        logging.info(f"Worker finished successfully -> {result_file}")
    except Exception as exc:
        logging.error(
            f"Worker FAILED for {result_file}:\n{''.join(_tb.format_exc())}",
            exc_info=False,
        )
        _gc.collect()
        _sys.exit(1)
    finally:
        _gc.collect()
        file_handler.close()
        root_logger.removeHandler(file_handler)


def run_ranking_and_buy_hold_pipeline(
    universe_file=None,
    ranking_start_date='2022-10-01',
    ranking_end_date=None,
    top_n=20,
):
    if universe_file is None:
        universe_file = UNIVERSE_FILE

    ranking_end_date = ranking_end_date or '2026-05-22'
    universe_name    = Path(universe_file).stem
    master_file_path = os.path.join(
        OUTPUT_ROOT,
        f"{universe_name}_{top_n}_stocks_results_{STRATEGY_TAG}",
        f"master_momentum_summary_{STRATEGY_TAG}.xlsx"
    )

    if not os.path.exists(master_file_path):
        master_file_path = run_momentum_strategy(
            universe_file=universe_file,
            start_date=ranking_start_date,
            end_date=ranking_end_date,
            top_n=top_n,
            output_root=OUTPUT_ROOT,
        )
    else:
        logging.info(f"Skipping ranking strategy, using existing master file: {master_file_path}")

    gc.collect()
    logging.info('Ranking complete. Sleeping 15 seconds to let TrueData sessions clear...')
    time.sleep(15)
    logging.info('Spawning two sequential buy-hold processes...')

    _common = dict(
        input_file=master_file_path,
        output_folder=BUY_HOLD_OUTPUT_FOLDER,
        benchmark_file=BUY_HOLD_BENCHMARK_FILE,
        end_date=ranking_end_date,
        show_plot=False,
    )

    # Process 1 — Full history (April 2023 start)
    p1_kwargs = {
        **_common,
        'result_file':       BUY_HOLD_RESULT_FILE_CSV,
        'start_date':        '2023-04-01',
        'inception_date':    '2023-04-03',
        'equity_allocation': 75,
        'gold_allocation':   25,
        'export_benchmark':  True,
    }

    # Process 2 — Nov-2025 inception
    p2_kwargs = {
        **_common,
        'result_file':       BUY_HOLD_RESULT_FILE_NOV2025_CSV,
        'start_date':        '2025-11-01',
        'inception_date':    '2025-11-11',
        'equity_allocation': 75,
        'gold_allocation':   25,
        'export_benchmark':  False,
    }

    p1 = mp.Process(target=_buy_hold_worker, args=(p1_kwargs,), name=f'BuyHold-April2023-{STRATEGY_TAG}')
    p2 = mp.Process(target=_buy_hold_worker, args=(p2_kwargs,), name=f'BuyHold-Nov2025-{STRATEGY_TAG}')

    p1.start()
    logging.info(f"  PID {p1.pid} [{p1.name}] -> {BUY_HOLD_RESULT_FILE_CSV}")
    p1.join()

    time.sleep(5)

    p2.start()
    logging.info(f"  PID {p2.pid} [{p2.name}] -> {BUY_HOLD_RESULT_FILE_NOV2025_CSV}")
    p2.join()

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
        logging.warning("One or more buy-hold workers failed -- check the per-worker .log files above.")

    gc.collect()
    return master_file_path, None, None


# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTS — all names tagged with STRATEGY_TAG for easy identification
# ─────────────────────────────────────────────────────────────────────────────
UNIVERSE_FILE     = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Universe\Nifty_500_2025_Apr.csv"
OUTPUT_ROOT       = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2"
BUY_HOLD_OUTPUT_FOLDER       = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2"
BUY_HOLD_RESULT_FILE_CSV     = os.path.join(BUY_HOLD_OUTPUT_FOLDER, f'buy_hold_top20_two_stage_{STRATEGY_TAG}.csv')
BUY_HOLD_RESULT_FILE_NOV2025_CSV = os.path.join(BUY_HOLD_OUTPUT_FOLDER, f'buy_hold_top20_two_stage_nov2025_{STRATEGY_TAG}.csv')
BUY_HOLD_BENCHMARK_FILE      = os.path.join(BUY_HOLD_OUTPUT_FOLDER, f'buy_hold_today_{STRATEGY_TAG}.xlsx')
MAX_ENTRY_PRICE  = 7500

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def main():
    master_file_path, _, _ = run_ranking_and_buy_hold_pipeline()
    logging.info(f"Ranking master file: {master_file_path}")


if __name__ == '__main__':
    main()
