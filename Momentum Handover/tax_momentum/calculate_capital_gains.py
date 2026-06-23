import pandas as pd
from datetime import datetime

# Configuration
FILE_PATH = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\Momentum Handover\Trials\Nifty_500_2025_Apr_20_stocks_results_GoldSilverDebt_buy&hold_returns.xlsx"
OUTPUT_CSV = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\tax_momentum\capital_gains_results_current.csv"
START_DATE = datetime(2023, 4, 1)
END_DATE = datetime(2026, 3, 31)
INITIAL_INVESTMENT = 100000


def format_output_date(value):
    if pd.isna(value):
        return ""
    return value.strftime('%d-%m-%Y')


def format_output_number(value):
    rounded_value = round(float(value), 2)
    if abs(rounded_value) < 0.005:
        rounded_value = 0.0

    text = f"{rounded_value:.2f}".rstrip('0').rstrip('.')
    return text if text else "0"

def calculate_capital_gains():
    print(f"Reading {FILE_PATH}...")
    df = pd.read_excel(FILE_PATH)
    df['Date'] = pd.to_datetime(df['Date'])
    
    # Filter for the specific period requested
    df_period = df[(df['Date'] >= START_DATE) & (df['Date'] <= END_DATE)].sort_values(['Ticker', 'Date'])
    
    if df_period.empty:
        print("No stock data found in the requested period.")
        return

    # Determine allocation divisor from the start date of the period
    first_available_date = df_period['Date'].min()
    initial_tickers = df_period[df_period['Date'] == first_available_date]['Ticker'].unique()
    num_slots = len(initial_tickers)
    
    if num_slots == 0:
        num_slots = 25 

    investment_per_slot = INITIAL_INVESTMENT / num_slots
    print(f"Initial Date: {first_available_date.strftime('%Y-%m-%d')}")
    print(f"Number of Portfolio Slots: {num_slots}")
    print(f"Investment per Slot: {round(investment_per_slot, 2)} Rs")

    results = []
    ticker_stats = []
    
    all_tickers_in_period = df_period['Ticker'].unique()
    
    for ticker in all_tickers_in_period:
        ticker_full_data = df[df['Ticker'] == ticker].sort_values('Date')
        ticker_period_data = df_period[df_period['Ticker'] == ticker]
        
        exit_row = ticker_period_data.iloc[-1]
        exit_date = exit_row['Date']
        exit_price = exit_row['Close']
        
        # Continuous holding period trace back
        all_dates = ticker_full_data['Date'].tolist()
        exit_idx = all_dates.index(exit_date)
        
        entry_idx = exit_idx
        while entry_idx > 0:
            prev_date = all_dates[entry_idx - 1]
            curr_date = all_dates[entry_idx]
            if (curr_date - prev_date).days > 7:
                break
            entry_idx -= 1
            
        entry_row = ticker_full_data.iloc[entry_idx]
        entry_date = entry_row['Date']
        entry_price = entry_row['Open']
        
        quantity = investment_per_slot / entry_price
        
        no_of_days = (exit_date - entry_date).days
        unit_gain_loss = exit_price - entry_price
        abs_gain_loss = quantity * unit_gain_loss
        
        # Classification: Unrealized if still held at the END_DATE of the analysis period
        period_max_date = df_period['Date'].max()
        is_unrealized = (exit_date == period_max_date)
        
        ticker_stats.append({
            "Ticker": ticker,
            "Entry Date": entry_date,
            "Exit Date": exit_date,
            "No. of Days": no_of_days,
            "Quantity": quantity,
            "Investment Amount": investment_per_slot,
            "Is Unrealized": is_unrealized,
            "Unit Gain/Loss": unit_gain_loss,
            "Absolute Gain/Loss": abs_gain_loss
        })

    for s in ticker_stats:
        if s['No. of Days'] > 365:
            comment = "LTCG" if s['Unit Gain/Loss'] > 0 else "LTCL"
        else:
            comment = "STCG" if s['Unit Gain/Loss'] > 0 else "STCL"
            
        realized_gain = 0.0
        unrealized_gain = 0.0
        tax_liability = 0.0
        tax_rate = 0.0
        
        if s['Is Unrealized']:
            unrealized_gain = s['Absolute Gain/Loss']
            status_str = "Unrealized"
            display_exit_date = "" # Null as per user request
        else:
            realized_gain = s['Absolute Gain/Loss']
            status_str = "Realized"
            display_exit_date = s['Exit Date'].strftime('%Y-%m-%d')
            # Tax only on realized gains
            if realized_gain > 0:
                if "ST" in comment:
                    tax_rate = 0.20
                elif "LT" in comment:
                    tax_rate = 0.125
                tax_liability = realized_gain * tax_rate
            
        results.append({
            "Ticker": s['Ticker'],
            "Entry Date": format_output_date(s['Entry Date']),
            "Exit Date": format_output_date(s['Exit Date']) if display_exit_date else "",
            "No. of Days": s['No. of Days'],
            "Quantity": format_output_number(s['Quantity']),
            "Investment Amount": format_output_number(s['Investment Amount']),
            "Status": status_str,
            "Realized Gain/Loss": format_output_number(realized_gain),
            "Unrealized Gain/Loss": format_output_number(unrealized_gain),
            "Comment": comment,
            "Tax Liability": format_output_number(tax_liability),
            "_entry_sort": s['Entry Date'],
            "_realized_gain": round(realized_gain, 2),
            "_unrealized_gain": round(unrealized_gain, 2),
            "_tax_liability": round(tax_liability, 2)
        })
        
    results_df = pd.DataFrame(results)
    results_df = results_df.sort_values('_entry_sort', kind='stable').reset_index(drop=True)
    
    total_tax = results_df['_tax_liability'].sum()
    total_realized_gain = results_df['_realized_gain'].sum()
    total_unrealized_gain = results_df['_unrealized_gain'].sum()
    export_columns = [
        "Ticker",
        "Entry Date",
        "Exit Date",
        "No. of Days",
        "Quantity",
        "Investment Amount",
        "Status",
        "Realized Gain/Loss",
        "Unrealized Gain/Loss",
        "Comment",
        "Tax Liability",
    ]
    results_df = results_df[export_columns]
    
    # Append summary row
    results_df = pd.concat([results_df, pd.DataFrame([{col: "" for col in results_df.columns}])], ignore_index=True)
    summary_row = {col: "" for col in results_df.columns}
    summary_row["Ticker"] = "TOTALS"
    summary_row["Realized Gain/Loss"] = format_output_number(total_realized_gain)
    summary_row["Unrealized Gain/Loss"] = format_output_number(total_unrealized_gain)
    summary_row["Tax Liability"] = format_output_number(total_tax)
    results_df = pd.concat([results_df, pd.DataFrame([summary_row])], ignore_index=True)
    
    results_df.to_csv(OUTPUT_CSV, index=False)
    print(f"Report generated: {OUTPUT_CSV}")
    print(f"Total Portfolio Tax Liability: {total_tax}")
    print(f"Total Realized Gain: {total_realized_gain}")
    print(f"Total Unrealized Gain: {total_unrealized_gain}")

if __name__ == "__main__":
    calculate_capital_gains()
