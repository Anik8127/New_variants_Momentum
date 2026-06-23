import pandas as pd
import numpy as np
import os
from datetime import datetime, timedelta

def main():
    file_path = 'buy_hold_top20_two_stage_nov2025_neg_avg_fixed.csv'
    output_txt = 'neg_avg_fixed_performance.txt'
    
    if not os.path.exists(file_path):
        print(f"Waiting for {file_path} to be generated...")
        return
        
    df = pd.read_csv(file_path)
    df['Date'] = pd.to_datetime(df['Date'])
    
    # Sort and remove duplicate dates
    df = df.sort_values(by='Date')
    df = df.drop_duplicates(subset=['Date'])
    
    # Filter till 22nd May 2026
    df = df[df['Date'] <= '2026-05-22'].copy()
    
    if df.empty:
        print("No data available.")
        return
        
    initial_nav = df['Total_Portfolio_Value'].iloc[0]
    
    # Scale to 100
    df['NAV_scaled'] = df['Total_Portfolio_Value'] / initial_nav * 100
    
    # Return
    total_return = (df['NAV_scaled'].iloc[-1] / 100 - 1) * 100
    
    # Volatility
    df['Daily_Return'] = df['Total_Portfolio_Value'].pct_change()
    ann_vol = df['Daily_Return'].std() * np.sqrt(252) * 100
    
    with open(output_txt, 'w') as f:
        f.write("Performance since 11th Nov 2025 (Initial NAV = 100)\n")
        f.write("="*50 + "\n")
        f.write(f"Total Return till 22nd May 2026: {total_return:.2f}%\n")
        f.write(f"Annualized Volatility: {ann_vol:.2f}%\n")
        
    print(f"Performance metrics saved to {output_txt}")
    
if __name__ == '__main__':
    main()
