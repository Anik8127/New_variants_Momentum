import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

from Momentum_daily_backup_nov import fetch_truedata_history

UNIVERSE_FILE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Universe\Nifty_500_2025_Apr.csv"
OUTPUT_ROOT = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Universe"
DEFAULT_TARGET_MONTH = "2026-04-01"
DEFAULT_TOP_N = 25
DEFAULT_LOOKBACK_MONTHS = 6
DEFAULT_MAX_PRICE = 6000


def load_universe(universe_file):
    if universe_file.endswith('.csv'):
        stock_list = pd.read_csv(universe_file)[['Symbol', 'ISIN Code']]
    else:
        stock_list = pd.read_excel(universe_file)[['Symbol', 'ISIN Code']]

    stock_list['Ticker'] = stock_list['Symbol']
    return stock_list


def rank_window(prices, stock_list, target_month, max_price, top_n):
    prices = prices.copy()
    prices.dropna(axis=1, how='all', inplace=True)
    if prices.empty:
        raise ValueError('No price data found in the requested 6-month window.')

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

    if target_month.strftime('%Y-%m-%d') == '2026-01-01':
        ranked = ranked[~ranked['Ticker'].isin(['MARUTI', 'PTCIL'])]

    ranked = ranked[ranked['Current_Price'] < max_price].copy()
    if ranked.empty:
        raise ValueError(f'No stocks below {max_price} for {target_month.strftime("%Y-%m-%d")}.')

    ranked = ranked.head(top_n).copy()
    ranked['Real_Rank'] = range(1, len(ranked) + 1)
    ranked['End_Date'] = target_month.strftime('%Y-%m-%d')
    return ranked


def check_top25_for_month(
    universe_file=UNIVERSE_FILE,
    output_root=OUTPUT_ROOT,
    target_month=DEFAULT_TARGET_MONTH,
    lookback_months=DEFAULT_LOOKBACK_MONTHS,
    max_price=DEFAULT_MAX_PRICE,
    top_n=DEFAULT_TOP_N,
):
    target_month = pd.to_datetime(target_month)
    window_start = target_month - relativedelta(months=lookback_months)

    stock_list = load_universe(universe_file)
    symbol_list = stock_list['Ticker'].tolist()

    print(
        f"Fetching data for {len(symbol_list)} symbols for the window "
        f"{window_start.date()} to {target_month.date()}..."
    )
    data, errors = fetch_truedata_history(symbol_list, duration='10 Y', bar_size='EOD')
    if data.empty:
        raise ValueError('Ranking fetch returned no data. Check TrueData connectivity and universe symbols.')

    data = data[['Date', 'Close', 'Ticker']].copy()
    data['Date'] = pd.to_datetime(data['Date'])
    data.drop_duplicates(subset=['Date', 'Ticker'], inplace=True)

    if errors:
        print('Failed tickers:', errors)

    prices_all = data.pivot(index='Date', columns='Ticker', values='Close').sort_index()
    window_prices = prices_all.loc[
        (prices_all.index >= window_start) & (prices_all.index < target_month)
    ].copy()
    ranked = rank_window(
        prices=window_prices,
        stock_list=stock_list,
        target_month=target_month,
        max_price=max_price,
        top_n=top_n,
    )

    universe_name = Path(universe_file).stem
    output_dir = os.path.join(output_root, f"{universe_name}_{top_n}_stocks_results")
    os.makedirs(output_dir, exist_ok=True)
    output_file = os.path.join(output_dir, f"top_{top_n}_{target_month.strftime('%Y%m')}_check.xlsx")
    ranked.to_excel(output_file, index=False)

    preview_columns = ['Real_Rank', 'Ticker', 'ISIN Code', 'Current_Price', 'Momentum', 'FIP']
    print('\nSelected stocks:')
    print(ranked[preview_columns].to_string(index=False))
    print(f"\nSaved file: {output_file}")
    return output_file, ranked


def parse_args():
    parser = argparse.ArgumentParser(
        description='Check the top momentum stocks for a single rebalance month.'
    )
    parser.add_argument('--universe-file', default=UNIVERSE_FILE)
    parser.add_argument('--output-root', default=OUTPUT_ROOT)
    parser.add_argument('--target-month', default=DEFAULT_TARGET_MONTH)
    parser.add_argument('--lookback-months', type=int, default=DEFAULT_LOOKBACK_MONTHS)
    parser.add_argument('--max-price', type=float, default=DEFAULT_MAX_PRICE)
    parser.add_argument('--top-n', type=int, default=DEFAULT_TOP_N)
    return parser.parse_args()


def main():
    args = parse_args()
    check_top25_for_month(
        universe_file=args.universe_file,
        output_root=args.output_root,
        target_month=args.target_month,
        lookback_months=args.lookback_months,
        max_price=args.max_price,
        top_n=args.top_n,
    )


if __name__ == '__main__':
    main()