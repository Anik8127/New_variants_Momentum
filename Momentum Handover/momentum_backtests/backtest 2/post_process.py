import os
import pandas as pd
import numpy as np
import shutil
from datetime import datetime, timedelta

def process_results():
    output_dir = 'comparison_results'
    os.makedirs(output_dir, exist_ok=True)
    
    files_to_process = {
        'buy_hold_top20_dd.xlsx': 'dd',
        'buy_hold_top20_equal_weight.csv': 'equal_weight',
        'buy_hold_top20_two_stage_mean_avg.xlsx': 'mean_avg',
        'buy_hold_top20_two_stage_neg_avg.csv': 'neg_avg',
        'buy_hold_top20_two_stage.xlsx': 'std',
        'buy_hold_top20.xlsx': 'v2'
    }

    log_lines = []
    log_lines.append("Performance Summary till Yesterday")
    log_lines.append("=" * 40)
    
    yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')

    for fname, name in files_to_process.items():
        if not os.path.exists(fname):
            print(f"Skipping {fname}, does not exist.")
            continue
            
        print(f"Processing {fname}...")
        try:
            if fname.endswith('.csv'):
                df = pd.read_csv(fname)
            else:
                df = pd.read_excel(fname)
        except Exception as e:
            print(f"Error reading {fname}: {e}")
            continue
            
        # Extract unique dates and their Total_Portfolio_Value
        df['Date'] = pd.to_datetime(df['Date'])
        # Sort by date
        df = df.sort_values(by='Date')
        
        # Get just the daily portfolio values
        daily_df = df.drop_duplicates(subset=['Date'])[['Date', 'Total_Portfolio_Value']].copy()
        
        # Filter till yesterday
        daily_df = daily_df[daily_df['Date'] <= yesterday]
        
        if daily_df.empty:
            continue
            
        # Calculate full history annualized volatility and return
        daily_df['Daily_Return'] = daily_df['Total_Portfolio_Value'].pct_change()
        
        if len(daily_df) > 1:
            ann_vol = daily_df['Daily_Return'].std() * np.sqrt(252) * 100
            total_ret = (daily_df['Total_Portfolio_Value'].iloc[-1] / daily_df['Total_Portfolio_Value'].iloc[0] - 1) * 100
            
            # Approximate annualized return
            days = (daily_df['Date'].iloc[-1] - daily_df['Date'].iloc[0]).days
            if days > 0:
                ann_ret = ((1 + total_ret / 100) ** (365 / days) - 1) * 100
            else:
                ann_ret = 0.0
                
            log_lines.append(f"--- Strategy: {name} ---")
            log_lines.append(f"Full History Total Return: {total_ret:.2f}%")
            log_lines.append(f"Full History Annualized Return: {ann_ret:.2f}%")
            log_lines.append(f"Full History Annualized Volatility: {ann_vol:.2f}%")
        
        # Now process from Nov 11, 2025
        nov_df = daily_df[daily_df['Date'] >= '2025-11-11'].copy()
        if not nov_df.empty:
            initial_nav = nov_df['Total_Portfolio_Value'].iloc[0]
            nov_df['NAV since 11th November 2025'] = (nov_df['Total_Portfolio_Value'] / initial_nav) * 100
            nov_df['Percentage change in Nav'] = nov_df['NAV since 11th November 2025'].pct_change() * 100
            
            # Select required columns
            output_df = nov_df[['Date', 'NAV since 11th November 2025', 'Percentage change in Nav']]
            
            out_fname = os.path.join(output_dir, f"{name}_nov_11_onwards.csv")
            output_df.to_csv(out_fname, index=False)
            
            # Calculate metrics from Nov 11 as well
            if len(nov_df) > 1:
                nov_vol = nov_df['Percentage change in Nav'].std() * np.sqrt(252) # Note pct_change is already in %, wait, pct_change is % so std is also %
                # wait, pct_change * 100 means std is in %. Correct.
                # Actually, standard deviation of daily returns * sqrt(252)
                nov_vol = (nov_df['Total_Portfolio_Value'].pct_change().std() * np.sqrt(252)) * 100
                nov_ret = (nov_df['Total_Portfolio_Value'].iloc[-1] / initial_nav - 1) * 100
                
                log_lines.append(f"Since 11th Nov 2025 Return: {nov_ret:.2f}%")
                log_lines.append(f"Since 11th Nov 2025 Annualized Volatility: {nov_vol:.2f}%")
        else:
            log_lines.append(f"No data available since 11th Nov 2025.")
            
        log_lines.append("")
        
        # Copy the original file to output_dir
        dest_path = os.path.join(output_dir, fname)
        shutil.copy2(fname, dest_path)
        
    with open(os.path.join(output_dir, 'log.txt'), 'w') as f:
        f.write("\n".join(log_lines))
        
    print("Post-processing complete. Results saved in 'comparison_results' directory.")

if __name__ == "__main__":
    process_results()
