import pandas as pd
import os

files = {
    "Siddhesh (Desired)": r"C:\Users\anike\Desktop\Ocean_dev\main_workflow\siddhesh's_csv.csv",
    "Master Input (Actual)": r"C:\Users\anike\Desktop\Ocean_dev\main_workflow\Momentum\Momentum_monthly\Results_Optimized\master_momentum_summary.csv"
}

for name, path in files.items():
    print(f"\n--- {name} ---")
    if os.path.exists(path):
        try:
            df = pd.read_csv(path)
            # Check for Date column
            date_col = 'Date' if 'Date' in df.columns else 'End_Date'
            if date_col in df.columns:
                print(df.groupby(date_col)['Ticker'].nunique().head(5))
                print("...")
                print(df.groupby(date_col)['Ticker'].nunique().tail(5))
                
                # Check if 'Real_Rank' exists and max rank
                if 'Real_Rank' in df.columns:
                    print(f"Max Real_Rank: {df['Real_Rank'].max()}")
            else:
                print(f"Could not find Date or End_Date column. Columns: {df.columns}")
        except Exception as e:
            print(f"Error reading {path}: {e}")
    else:
        print(f"File not found: {path}")
