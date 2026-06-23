import logging
import os
import time
import warnings
from datetime import date

import pandas as pd
import plotly.express as px
from dateutil.relativedelta import relativedelta
from truedata import TD_hist

warnings.filterwarnings('ignore')

INPUT_FILE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Universe\Nifty_500_2025_Apr_25_stocks_results\master_momentum_summary.xlsx"
OUTPUT_FOLDER = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\Trials"
RESULT_FILE = os.path.join(OUTPUT_FOLDER, 'buy_hold_returns.xlsx')
BENCHMARK_FILE = os.path.join(OUTPUT_FOLDER, 'buy_hold_today.xlsx')


def fetch_truedata_history(
    ticker_list: list,
    duration: str = '1 Y',
    bar_size: str = 'EOD',
    sleep_time: float = 0.1,
) -> tuple[pd.DataFrame, list]:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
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

            rename_dict.update({
                'high': 'High',
                'low': 'Low',
                'close': 'Close',
                'open': 'Open',
            })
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
    df_lis = []
    last_month_value = {}
    inception_date = pd.to_datetime(inception_date) if inception_date is not None else None

    ticker_data = ticker_data.copy()
    if 'Date' not in ticker_data.columns:
        raise ValueError('Ticker data does not contain a Date column. Check the TrueData fetch result.')

    ticker_data['Date'] = pd.to_datetime(ticker_data['Date'])
    year_months = nav_df['Year-Month'].unique()

    for year_month in year_months:
        print(f"\nProcessing: {year_month}")
        print('Last Month Value:', last_month_value)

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
        stock_data_flt = stock_data[
            (stock_data['Date'] >= curr_month_start) & (stock_data['Date'] <= curr_month_end)
        ].copy()

        if stock_data_flt.empty:
            print(f"No price data available for {year_month}; skipping.")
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
) -> pd.DataFrame:
    start_date = pd.to_datetime(start_date)
    inception_date = pd.to_datetime(inception_date or start_date)
    end_date = pd.to_datetime(end_date)

    nav_df = pd.read_excel(input_file).rename(columns={'End_Date': 'Date'})
    nav_df['Date'] = pd.to_datetime(nav_df['Date'])
    nav_df = nav_df[
        (nav_df['Date'] >= start_date) & (nav_df['Date'] <= end_date)
    ].reset_index(drop=True)[['Date', 'Ticker']]

    if nav_df.empty:
        raise ValueError(
            f"No portfolio constituents found between {start_date.date()} and {end_date.date()} in {input_file}. "
            'This workbook uses monthly rebalance dates, so choose the relevant rebalance date range first.'
        )

    nav_df['Year-Month'] = nav_df['Date'].dt.to_period('M').astype(str)

    goldbees_df = pd.DataFrame({
        'Date': nav_df['Date'].unique(),
        'Ticker': 'GOLDBEES',
    })
    goldbees_df['Year-Month'] = pd.to_datetime(goldbees_df['Date']).dt.to_period('M').astype(str)

    concat_df = (
        pd.concat([nav_df, goldbees_df], ignore_index=True)
        .sort_values(['Date', 'Ticker'])
        .reset_index(drop=True)
    )

    ticker_df = concat_df.query("Ticker != 'GOLDBEES'")
    ticker_data_other_stocks = fetch_truedata_history(
        ticker_list=ticker_df['Ticker'].unique().tolist(),
        duration='10 Y',
        bar_size='EOD',
        sleep_time=0.1,
    )[0]

    gold_df = concat_df.query("Ticker == 'GOLDBEES'")
    ticker_data_gold = fetch_truedata_history(
        ticker_list=gold_df['Ticker'].unique().tolist(),
        duration='10 Y',
        bar_size='EOD',
        sleep_time=0.1,
    )[0]

    final_df_other_stocks = process_portfolio(
        ticker_df,
        ticker_data_other_stocks,
        equity_allocation,
        inception_date=inception_date,
    )
    final_df_gold = process_portfolio(
        gold_df,
        ticker_data_gold,
        gold_allocation,
        inception_date=inception_date,
    )

    final_df = (
        pd.concat([final_df_other_stocks, final_df_gold], ignore_index=True)
        .sort_values(['Date', 'Ticker'])
        .reset_index(drop=True)
    )

    os.makedirs(output_folder, exist_ok=True)
    print(f"Final output folder ready: {output_folder}")
    return final_df


def build_weighted_hedge_leg(ticker_list, start_date, end_date, ticker_values):
    hedge_df = fetch_truedata_history(
        ticker_list=ticker_list,
        duration='5 Y',
        bar_size='EOD',
        sleep_time=0.1,
    )[0]

    if hedge_df.empty:
        return pd.DataFrame(columns=['Date', 'Ticker', 'Open', 'Close', 'Buy_Hold_Value', '%change'])

    hedge_df = hedge_df[["Date", "Ticker", "Open", "Close"]].copy()
    hedge_df['Date'] = pd.to_datetime(hedge_df['Date'])
    hedge_df = hedge_df[
        (hedge_df['Date'] >= pd.Timestamp(start_date)) & (hedge_df['Date'] <= pd.Timestamp(end_date))
    ].copy()

    if hedge_df.empty:
        return pd.DataFrame(columns=['Date', 'Ticker', 'Open', 'Close', 'Buy_Hold_Value', '%change'])

    hedge_df['%change'] = hedge_df.groupby('Ticker')['Close'].pct_change()
    hedge_df['BaseValue'] = hedge_df['Ticker'].map(ticker_values)
    hedge_df['%change'] = pd.to_numeric(hedge_df['%change'])
    hedge_df = hedge_df.sort_values(['Ticker', 'Date'])
    hedge_df['ret_factor'] = 1 + hedge_df['%change'].fillna(0)
    hedge_df['cum_factor'] = hedge_df.groupby('Ticker')['ret_factor'].cumprod()
    hedge_df['Value_On_Date'] = hedge_df['BaseValue'] * hedge_df['cum_factor']

    return hedge_df[[
        'Date', 'Ticker', 'Open', 'Close', 'Value_On_Date', '%change'
    ]].rename(columns={'Value_On_Date': 'Buy_Hold_Value'})




def build_rebalanced_hedge_book(final_df):
    """Build the hedge book exactly as per the reference notebook logic.

    Periods:
    - Dec 2025 – Jan 2026 : GOLDBEES 60% / SILVERBEES 20% / MOGSEC 20%
                            (weights applied to `hedge_start_factor` = last GOLDBEES
                            Buy_Hold_Value on or before 2025-11-30)
    - Feb 2026            : Sell SILVERBEES; treat total Jan-end hedge book as a fresh
                            pool (`feb_factor`) and split 40% GOLDBEES / 60% MOGSEC.
    - Mar 2026 onwards    : MOGSEC renamed to LIQUIDCASE; GOLDBEES and LIQUIDCASE carry
                            their Feb-end values forward.

    Returns
    -------
    hedge_df : pd.DataFrame  (columns: Date, Ticker, Open, Close, Buy_Hold_Value, %change)
    """
    portfolio_end_date = pd.to_datetime(final_df['Date']).max()

    # --- Starting capital for the hedge book ---
    hedge_start_rows = final_df[
        (final_df['Ticker'] == 'GOLDBEES') & (pd.to_datetime(final_df['Date']) <= pd.Timestamp('2025-11-30'))
    ].copy()
    if hedge_start_rows.empty:
        hedge_start_factor = 25.0
    else:
        hedge_start_factor = hedge_start_rows.sort_values('Date')['Buy_Hold_Value'].iloc[-1]

    # --- Dec 2025 – Jan 2026: GOLDBEES(60%) / SILVERBEES(20%) / MOGSEC(20%) ---
    df_decjan = build_weighted_hedge_leg(
        ticker_list=['GOLDBEES', 'SILVERBEES', 'MOGSEC'],
        start_date='2025-12-01',
        end_date=min(pd.Timestamp('2026-01-31'), portfolio_end_date),
        ticker_values={
            'GOLDBEES': 0.60 * hedge_start_factor,
            'SILVERBEES': 0.20 * hedge_start_factor,
            'MOGSEC': 0.20 * hedge_start_factor,
        },
    )

    # --- Feb 2026: sell SILVERBEES; redistribute total Jan-end pool 40/60 ---
    feb_start = pd.Timestamp('2026-02-01')
    feb_end = pd.Timestamp('2026-02-28')
    df_feb = pd.DataFrame(columns=['Date', 'Ticker', 'Open', 'Close', 'Buy_Hold_Value', '%change'])
    if portfolio_end_date >= feb_start and not df_decjan.empty:
        # Total Jan-end hedge pool (notebook: groupby Date sum, take last row)
        feb_factor = (
            df_decjan.groupby('Date', as_index=False)['Buy_Hold_Value']
            .sum()
            .sort_values('Date')['Buy_Hold_Value']
            .iloc[-1]
        )
        feb_base_values = {
            'GOLDBEES': 0.40 * feb_factor,
            'MOGSEC':   0.60 * feb_factor,
        }
        df_feb = build_weighted_hedge_leg(
            ticker_list=['GOLDBEES', 'MOGSEC'],
            start_date=feb_start,
            end_date=min(feb_end, portfolio_end_date),
            ticker_values=feb_base_values,
        )

    # --- Mar 2026 onwards: MOGSEC → LIQUIDCASE; carry Feb-end values forward ---
    mar_start = pd.Timestamp('2026-03-01')
    df_mar = pd.DataFrame(columns=['Date', 'Ticker', 'Open', 'Close', 'Buy_Hold_Value', '%change'])
    if portfolio_end_date >= mar_start and not df_feb.empty:
        feb_last_date = df_feb['Date'].max()
        feb_last = df_feb[df_feb['Date'] == feb_last_date].set_index('Ticker')['Buy_Hold_Value'].to_dict()
        mar_base_values = {
            'GOLDBEES':   feb_last.get('GOLDBEES', 0.0),
            'LIQUIDCASE': feb_last.get('MOGSEC', 0.0),
        }
        df_mar = build_weighted_hedge_leg(
            ticker_list=['GOLDBEES', 'LIQUIDCASE'],
            start_date=mar_start,
            end_date=portfolio_end_date,
            ticker_values=mar_base_values,
        )

    hedge_parts = [df for df in [df_decjan, df_feb, df_mar] if not df.empty]
    if not hedge_parts:
        return pd.DataFrame(columns=['Date', 'Ticker', 'Open', 'Close', 'Buy_Hold_Value', '%change'])

    hedge_df = pd.concat(hedge_parts, ignore_index=True).sort_values(['Date', 'Ticker']).reset_index(drop=True)
    return hedge_df


HEDGE_TICKERS = {'GOLDBEES', 'SILVERBEES', 'MOGSEC', 'LIQUIDCASE'}
MAX_HEDGE_FRACTION = 0.25  # hedge leg must never exceed 25% of total portfolio


def _enforce_hedge_cap(conc_df: pd.DataFrame) -> pd.DataFrame:
    """Scale hedge positions down on any date where their combined Buy_Hold_Value
    exceeds MAX_HEDGE_FRACTION of the total portfolio value on that date.
    The excess is redistributed proportionally across the equity leg.

    Returns a new DataFrame with adjusted Buy_Hold_Value values.
    """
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
            scale = max_hedge / hedge_total  # shrink hedge proportionally

            # Scale hedge rows down
            df.loc[(df['Date'] == date_val) & is_hedge, 'Buy_Hold_Value'] *= scale

            # Redistribute excess to equity rows proportionally
            equity_mask = (df['Date'] == date_val) & ~is_hedge
            equity_total = df.loc[equity_mask, 'Buy_Hold_Value'].sum()
            if equity_total > 0:
                df.loc[equity_mask, 'Buy_Hold_Value'] *= (equity_total + excess) / equity_total

    return df


def export_benchmark_history(start_date, output_file):
    benchmark_symbols = ['BSE500']

    for symbol in benchmark_symbols:
        benchmark_df, _ = fetch_truedata_history(
            ticker_list=[symbol],
            duration='5 Y',
            bar_size='EOD',
            sleep_time=0.1,
        )

        if benchmark_df.empty or not {'Date', 'Close'}.issubset(benchmark_df.columns):
            logging.warning(f"Skipping benchmark symbol {symbol}: TrueData did not return Date/Close columns.")
            continue

        benchmark_df = benchmark_df[["Date", "Close"]].rename(columns={'Close': 'Buy_Hold_Value'})
        benchmark_df['Date'] = pd.to_datetime(benchmark_df['Date'])
        benchmark_df['%change'] = benchmark_df['Buy_Hold_Value'].pct_change()
        benchmark_df = benchmark_df[benchmark_df['Date'] >= pd.Timestamp(start_date)]
        benchmark_df.to_excel(output_file, index=False)
        logging.info(f"Benchmark history exported using symbol {symbol}.")
        return benchmark_df

    logging.warning('Benchmark export skipped because no benchmark symbol returned usable data.')
    return pd.DataFrame(columns=['Date', 'Buy_Hold_Value', '%change'])


def generate_buy_hold_file(
    input_file=INPUT_FILE,
    output_folder=OUTPUT_FOLDER,
    result_file=RESULT_FILE,
    benchmark_file=BENCHMARK_FILE,
    start_date='2025-11-01',
    end_date=None,
    inception_date='2025-11-11',
    equity_allocation=75,
    gold_allocation=25,
    show_plot=True,
    export_benchmark=True,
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

    old_df = final_df[
        ~((pd.to_datetime(final_df['Date']) > pd.Timestamp('2025-11-30')) & (final_df['Ticker'] == 'GOLDBEES'))
    ].copy()
    # Build hedge book using notebook-exact logic (no equity transfers needed)
    hedge_df = build_rebalanced_hedge_book(final_df)

    conc_df = pd.concat([old_df, hedge_df], ignore_index=True).sort_values(['Date', 'Ticker']).reset_index(drop=True)

    # ── Enforce: Hedge total must never exceed 25% of total portfolio value ──
    conc_df = _enforce_hedge_cap(conc_df)

    conc_df['Total_Portfolio_Value'] = conc_df.groupby('Date')['Buy_Hold_Value'].transform('sum')

    if show_plot:
        portfolio_summary = conc_df.groupby('Date', as_index=False)['Buy_Hold_Value'].sum()
        fig = px.line(
            portfolio_summary,
            x='Date',
            y='Buy_Hold_Value',
            title='Buy_Hold_Value Over Time',
            labels={'Date': 'Date', 'Buy_Hold_Value': 'Buy_Hold_Value'},
            markers=True,
        )
        fig.update_traces(line=dict(width=2))
        fig.update_layout(width=1000, height=500)
        fig.show()

    conc_df.to_excel(result_file, index=False)
    logging.info(f"Buy-hold file saved to: {result_file}")

    benchmark_df = pd.DataFrame(columns=['Date', 'Buy_Hold_Value', '%change'])
    if export_benchmark:
        benchmark_df = export_benchmark_history(inception_date, benchmark_file)

    return conc_df, benchmark_df


def main():
    generate_buy_hold_file()


if __name__ == '__main__':
    main()
