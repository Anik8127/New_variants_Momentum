import os
import pandas as pd
import logging
from truedata import TD_hist

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def main():
    username = 'tdwsf695'
    password = 'ocean@695'
    
    td_hist = TD_hist(username, password)
    
    # Try common index symbols for Nifty Midcap 150
    symbols_to_try = ['NIFTY MIDCAP 150', 'NIFTY_MIDCAP_150', 'NIFTYMIDCAP150', 'MIDCAP 150', 'MIDCAP150', 'NIFTY MID 150']
    
    for sym in symbols_to_try:
        try:
            df = td_hist.get_historic_data([sym], duration='5 D', bar_size='EOD')
            if df is not None and not df.empty:
                latest_close = df.iloc[-1]['close']
                logging.info(f"SUCCESS: Symbol '{sym}' found. Latest close: {latest_close}")
                
                # If close price is > 1000, it's highly likely the index and not an ETF
                if latest_close > 1000:
                    logging.info(f"Symbol '{sym}' looks like the index! Exporting data...")
                    
                    # Fetch 10 years of data
                    full_df = td_hist.get_historic_data([sym], duration='10 Y', bar_size='EOD')
                    full_df['Ticker'] = sym
                    full_df = full_df.rename(columns={'timestamp': 'Date', 'close': 'Close'})
                    full_df['Date'] = pd.to_datetime(full_df['Date']).dt.date
                    
                    output_file = os.path.join(os.path.dirname(__file__), f"Index_{sym.replace(' ', '_')}_historical_data.csv")
                    full_df.to_csv(output_file, index=False)
                    logging.info(f"Exported to {output_file}")
                    return
        except Exception as e:
            pass
            
    logging.error("Could not find the correct index symbol.")

if __name__ == '__main__':
    main()
