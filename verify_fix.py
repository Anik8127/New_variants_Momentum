import pandas as pd
import os

output_file = r"C:\Users\anike\Desktop\Ocean_dev\main_workflow\Momentum_daily\Results_Optimized_GoldSilverDebt_buy&hold_returns.csv"

if os.path.exists(output_file):
    try:
        df = pd.read_csv(output_file)
        if 'Date' in df.columns:
            # Convert to datetime to extract Month/Year
            df['Date'] = pd.to_datetime(df['Date'])
            df['YearMonth'] = df['Date'].dt.to_period('M')
            
            # Check counts for specific months
            counts = df.groupby('YearMonth')['Ticker'].nunique()
            print("\nSymbol Counts per Month:")
            print(counts)
            
            # Specific validation
            nov_2025_count = counts.get(pd.Period('2025-11'), 0)
            dec_2025_count = counts.get(pd.Period('2025-12'), 0)
            
            print(f"\nVerification:")
            print(f"Nov 2025 Count (Expect 21): {nov_2025_count}")
            print(f"Dec 2025 Count (Expect 23): {dec_2025_count}")
            
            if nov_2025_count == 21 and dec_2025_count == 23:
                print("SUCCESS: Symbol counts match expectations.")
            else:
                print("FAILURE: Symbol counts do not match.")
                
        else:
            print("Date column not found.")
    except Exception as e:
        print(f"Error reading output: {e}")
else:
    print(f"Output file not found: {output_file}")
