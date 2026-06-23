import logging
import os
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

from Momentum_daily_backup_nov import fetch_truedata_history, generate_buy_hold_file

UNIVERSE_FILE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Universe\Nifty_500_2025_Apr.csv"
RANKING_OUTPUT_ROOT = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Universe"
BUY_HOLD_OUTPUT_FOLDER = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Trials"
BUY_HOLD_RESULT_FILE = os.path.join(BUY_HOLD_OUTPUT_FOLDER, 'buy_hold_returns.xlsx')
BUY_HOLD_BENCHMARK_FILE = os.path.join(BUY_HOLD_OUTPUT_FOLDER, 'buy_hold_today.xlsx')
MAX_ENTRY_PRICE = 6000


def run_momentum_strategy(universe_file, start_date, end_date, top_n, output_root=RANKING_OUTPUT_ROOT):
    if universe_file.endswith('.csv'):
        stock_list = pd.read_csv(universe_file)[['Symbol', 'ISIN Code']]
    else:
        stock_list = pd.read_excel(universe_file)[['Symbol', 'ISIN Code']]

    stock_list['Ticker'] = stock_list['Symbol']
    symbol_list = stock_list['Symbol'].tolist()
    universe_name = Path(universe_file).stem
    output_dir = os.path.join(output_root, f"{universe_name}_{top_n}_stocks_results")
    os.makedirs(output_dir, exist_ok=True)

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
        current_price = prices.ffill().iloc[-1].rename('Current_Price')

        result = pd.concat([positivechange, negativechange, momentum, current_price], axis=1, join='inner')
        result.columns = ['Positive', 'Negative', 'Momentum', 'Current_Price']
        result = result.reset_index().rename(columns={'index': 'Ticker'})
        result = pd.merge(result, stock_list[['Ticker', 'ISIN Code']], on='Ticker', how='left')

        ranked = result.copy()
        ranked['Rank_Mom'] = ranked['Momentum'].rank(method='min', ascending=False)
        ranked['FIP'] = ranked.apply(
            lambda row: row['Negative'] - row['Positive'] if row['Momentum'] > 0 else np.nan,
            axis=1,
        )
        ranked.dropna(inplace=True)
        ranked['FIP_rank'] = ranked['FIP'].rank(method='first', ascending=True)
        ranked['Combined_Rank'] = ranked['Rank_Mom'] + ranked['FIP_rank']
        ranked = ranked.sort_values(by=['Combined_Rank', 'Momentum'], ascending=[True, False]).copy()
        ranked['Overall_Rank'] = range(1, len(ranked) + 1)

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
            selected_df = month_df[['End_Date', 'ISIN Code', 'Ticker', 'Real_Rank']].copy()
            master_data.append(selected_df)

    if not master_data:
        raise ValueError('No monthly ranking files were created, so the master summary could not be built.')

    master_df = pd.concat(master_data, ignore_index=True)
    master_df.to_excel(master_file_path, index=False)
    logging.info(f"Master ranking file saved to: {master_file_path}")
    return master_file_path


def run_ranking_and_buy_hold_pipeline(
    universe_file=UNIVERSE_FILE,
    ranking_start_date='2025-05-01',
    ranking_end_date=None,
    top_n=25,
    buy_hold_start_date='2025-11-01',
    buy_hold_inception_date='2025-11-11',
):
    ranking_end_date = ranking_end_date or date.today().strftime('%Y-%m-%d')
    master_file_path = run_momentum_strategy(
        universe_file=universe_file,
        start_date=ranking_start_date,
        end_date=ranking_end_date,
        top_n=top_n,
        output_root=RANKING_OUTPUT_ROOT,
    )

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
        show_plot=True,
        export_benchmark=True,
    )

    return master_file_path, buy_hold_df, benchmark_df


def main():
    master_file_path, _, _ = run_ranking_and_buy_hold_pipeline()
    print(f"Ranking master file: {master_file_path}")
    print(f"Buy-hold file: {BUY_HOLD_RESULT_FILE}")


if __name__ == '__main__':
    main()