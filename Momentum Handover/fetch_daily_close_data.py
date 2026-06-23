import os
import pandas as pd
import yfinance as yf

# Paths
EXCEL_PATH = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\Momentum Handover\Universe\ticker_master_may26.xlsx"
OUTPUT_DIR = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\Momentum Handover\Daily_Close_Data"

def main():
    # 1. Create output directory
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print(f"Output directory created/verified at: {OUTPUT_DIR}")

    # 2. Read the Ticker Master file
    print("Reading ticker master file...")
    try:
        df = pd.read_excel(EXCEL_PATH)
    except Exception as e:
        print(f"Error reading Excel file: {e}")
        return

    if "Symbol" not in df.columns:
        print("The excel file must contain a 'Symbol' column.")
        return
    
    symbols = df["Symbol"].dropna().astype(str).str.strip().unique().tolist()
    print(f"Found {len(symbols)} unique symbols.")

    # 3. Parameters
    # yfinance dates format: YYYY-MM-DD
    # We add 1 day to end_date because yfinance end date is exclusive.
    start_date = "2023-05-01"
    end_date = "2026-05-01"  # This includes 2026-04-30
    
    # Target date format for output: dd-mm-yyyy
    
    # 4. Fetch and save data
    for sym in symbols:
        # Assuming these are Indian stocks listed on NSE, yfinance requires '.NS'
        yf_sym = f"{sym}.NS"
        
        try:
            # Download daily data
            data = yf.download(yf_sym, start=start_date, end=end_date, interval="1d", progress=False)
            
            if data is not None and not data.empty:
                # Handle possible MultiIndex in newer versions of yfinance
                if isinstance(data.columns, pd.MultiIndex):
                    if 'Close' in data.columns.get_level_values(0):
                        close_data = data['Close']
                    else:
                        print(f"⚠️ 'Close' price missing for {sym}")
                        continue
                else:
                    if 'Close' in data.columns:
                        close_data = data[['Close']]
                    else:
                        print(f"⚠️ 'Close' price missing for {sym}")
                        continue
                
                # Format date index to dd-mm-yyyy
                close_data.index = close_data.index.strftime("%d-%m-%Y")
                close_data.index.name = "Date"
                
                # Rename column to "Close" just in case it took the ticker name
                if isinstance(close_data, pd.DataFrame):
                    if len(close_data.columns) == 1:
                        close_data.columns = ["Close"]
                elif isinstance(close_data, pd.Series):
                    close_data = close_data.to_frame(name="Close")
                
                # Save to CSV
                csv_path = os.path.join(OUTPUT_DIR, f"{sym}.csv")
                close_data.to_csv(csv_path)
                print(f"✅ Fetched and saved: {sym}.csv")
            else:
                print(f"⚠️ No data found for: {sym}")
                
        except Exception as e:
            print(f"❌ Error fetching {sym}: {e}")

if __name__ == "__main__":
    main()
