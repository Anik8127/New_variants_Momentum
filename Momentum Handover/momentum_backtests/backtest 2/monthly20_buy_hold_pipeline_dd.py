import logging
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

# Import functions from the parent directory
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from Momentum_daily_backup_nov import fetch_truedata_history, generate_buy_hold_file

UNIVERSE_FILE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Universe\Nifty_500_2025_Apr.csv"
OUTPUT_ROOT = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2"
BUY_HOLD_OUTPUT_FOLDER = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2"
BUY_HOLD_RESULT_FILE = os.path.join(BUY_HOLD_OUTPUT_FOLDER, 'buy_hold_top20_dd.xlsx')
BUY_HOLD_BENCHMARK_FILE = os.path.join(BUY_HOLD_OUTPUT_FOLDER, 'buy_hold_today.xlsx')
MAX_ENTRY_PRICE = 7500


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

    print(f"\nDownloading price data for {len(symbol_list)} symbols...")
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

    print(f"Created {len(windows)} rolling windows.")

    for start, end, prices in windows:
        file_suffix = f"{start.strftime('%Y%m%d')}_{end.strftime('%Y%m%d')}"
        print(f"Processing window: {start.date()} to {end.date()}")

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

        # Downside Deviation: average of all negative daily returns per stock
        # Only negative returns contribute; positive days are ignored (not zeroed)
        # A smaller (less negative) average means less downside drag → better rank
        downside_dev = daily_ret[daily_ret < 0].mean()

        current_price = prices.ffill().iloc[-1].rename('Current_Price')

        result = pd.concat([positivechange, negativechange, momentum, downside_dev, current_price], axis=1, join='inner')
        result.columns = ['Positive', 'Negative', 'Momentum', 'Downside_Dev', 'Current_Price']
        result = result.reset_index().rename(columns={'index': 'Ticker'})
        result = pd.merge(result, stock_list[['Ticker', 'ISIN Code']], on='Ticker', how='left')

        ranked = result.copy()

        # First filter: Only stocks with positive momentum
        ranked = ranked[ranked['Momentum'] > 0].copy()

        if ranked.empty:
            print(f"No positive momentum stocks for rebalance month ending {end.date()}; skipping window.")
            continue

        # Step 1: Rank based on Momentum and FIP → Combined_Rank (equity score)
        ranked['Rank_Mom'] = ranked['Momentum'].rank(method='min', ascending=False)
        ranked['FIP'] = ranked['Negative'] - ranked['Positive']
        ranked.dropna(subset=['FIP'], inplace=True)
        ranked['FIP_rank'] = ranked['FIP'].rank(method='first', ascending=True)
        ranked['Combined_Rank'] = ranked['Rank_Mom'] + ranked['FIP_rank']

        # Step 2: Downside Deviation Rank
        # Average Downside_Dev is already per-stock (mean of negative returns for the window).
        # Rank ascending: stock with the smallest absolute downside (closest to 0, i.e. least negative)
        # gets the best (lowest) rank.
        ranked['DD_Rank'] = ranked['Downside_Dev'].rank(method='min', ascending=False)
        # Note: Downside_Dev values are negative numbers (e.g. -0.02).
        # ascending=False means the largest value (-0.001, closest to 0) gets rank 1 → least downside = best.

        # Step 3: Final combined score = equity score + downside deviation rank
        # Lower total score → better stock
        ranked['Final_Score'] = ranked['Combined_Rank'] + ranked['DD_Rank']

        # Step 4: Sort ascending by Final_Score (lower = better); tie-break by Momentum descending
        ranked = ranked.sort_values(by=['Final_Score', 'Momentum'], ascending=[True, False]).copy()

        ranked['Overall_Rank'] = range(1, len(ranked) + 1)

        # Apply specific ticker removals conditionally based on month (as per original logic)
        if end.strftime('%Y-%m-%d') == '2026-01-01':
            ranked = ranked[~ranked['Ticker'].isin(['MARUTI', 'PTCIL'])]

        ranked = ranked[ranked['Current_Price'] < MAX_ENTRY_PRICE].copy()
        if ranked.empty:
            print(f"No stocks below {MAX_ENTRY_PRICE} for rebalance month ending {end.date()}; skipping window.")
            continue

        ranked = ranked.head(top_n).copy()
        ranked['Real_Rank'] = range(1, len(ranked) + 1)
        ranked['End_Date'] = end.strftime('%Y-%m-%d')

        output_file = os.path.join(output_dir, f"momentum_{file_suffix}.xlsx")
        ranked.to_excel(output_file, index=False)

    master_data = []
    for file_name in sorted(os.listdir(output_dir)):
        if file_name.startswith('momentum_') and file_name.endswith('.xlsx'):
            month_df = pd.read_excel(os.path.join(output_dir, file_name))
            # Collecting selected fields to view in master_momentum_summary
            selected_df = month_df[['End_Date', 'ISIN Code', 'Ticker', 'Real_Rank', 'Current_Price',
                                     'Momentum', 'Downside_Dev', 'DD_Rank', 'FIP', 'Combined_Rank',
                                     'Final_Score']].copy()
            master_data.append(selected_df)

    if not master_data:
        raise ValueError('No monthly ranking files were created, so the master summary could not be built.')

    master_df = pd.concat(master_data, ignore_index=True)
    master_df.to_excel(master_file_path, index=False)
    logging.info(f"Master ranking file saved to: {master_file_path}")
    return master_file_path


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
    # HEDGE LOGIC SUMMARY (managed by Momentum_daily_backup_nov):
    # ---------------------------------------------------------
    # Initial Start: 75% Equity / 25% Gold (GOLDBEES).
    # Month-on-Month Hedge Allocations (starting Dec 2025):
    #  - Dec 2025 & Jan 2026: Hedge transitions to 60% GOLDBEES, 20% SILVERBEES, 20% MOGSEC.
    #  - Feb 2026: SILVERBEES is exited. Its capital is split 40% to GOLDBEES and 60% to MOGSEC.
    #  - Mar 2026 onwards: MOGSEC is exited. Its capital transitions into LIQUIDCASE.
    # All dynamic rebalancing rules are inherited precisely from generate_buy_hold_file.
    # ---------------------------------------------------------
    buy_hold_df, benchmark_df = generate_buy_hold_file(
        input_file=master_file_path,
        output_folder=BUY_HOLD_OUTPUT_FOLDER,
        result_file=BUY_HOLD_RESULT_FILE,
        benchmark_file=BUY_HOLD_BENCHMARK_FILE,
        start_date=buy_hold_start_date,
        end_date=ranking_end_date,
        inception_date=buy_hold_inception_date,
        equity_allocation=75,
        gold_allocation=25,
        show_plot=False,  # Changed to false for easier command line execution
        export_benchmark=True,
    )

    return master_file_path, buy_hold_df, benchmark_df


def main():
    master_file_path, _, _ = run_ranking_and_buy_hold_pipeline()
    print(f"Ranking master file: {master_file_path}")
    print(f"Buy-hold file: {BUY_HOLD_RESULT_FILE}")


if __name__ == '__main__':
    main()
