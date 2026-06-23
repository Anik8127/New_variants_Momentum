import os
import pandas as pd
import logging
from truedata import TD_hist

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def main():
    username = 'tdwsf695'
    password = 'ocean@695'
    
    logging.info("Connecting to TrueData...")
    td_hist = TD_hist(username, password)
    
    symbol = 'MID150'
    duration = '10 Y'
    bar_size = 'EOD'
    
    logging.info(f"Fetching historical data for {symbol}...")
    try:
        df = td_hist.get_historic_data([symbol], duration=duration, bar_size=bar_size)
        if df is None or df.empty:
            logging.error(f"No data returned for {symbol}")
            return
            
        # Format the dataframe
        df['Ticker'] = symbol
        df = df.rename(columns={'timestamp': 'Date', 'close': 'Close'})
        df['Date'] = pd.to_datetime(df['Date']).dt.date
        
        # Save to CSV
        output_dir = os.path.dirname(__file__)
        output_file = os.path.join(output_dir, f"{symbol}_historical_data.csv")
        df.to_csv(output_file, index=False)
        logging.info(f"Successfully exported {len(df)} rows to {output_file}")
        
    except Exception as e:
        logging.error(f"Failed to fetch data: {e}")

if __name__ == '__main__':
    main()
