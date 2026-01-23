import pandas as pd
import os

def convert_txt_to_csv(input_file, output_file):
    """
    Converts a pipe-delimited text file to a CSV file.
    """
    try:
        print(f"Reading file: {input_file}")
        # Using pipe as separator. Trying 'latin-1' encoding as financial text files
        # often use it if UTF-8 fails or contains special characters.
        import csv
        df = pd.read_csv(
            input_file, 
            sep='|', 
            encoding='latin-1', 
            engine='python',
            quoting=csv.QUOTE_NONE,
            on_bad_lines='warn'
        )
        
        print(f"Successfully read {len(df)} rows.")
        
        # Save to CSV
        df.to_csv(output_file, index=False)
        print(f"Successfully saved to: {output_file}")
        
    except Exception as e:
        print(f"An error occurred: {e}")

if __name__ == "__main__":
    current_dir = os.path.dirname(os.path.abspath(__file__))
    input_path = os.path.join(current_dir, "SCHMSTRPHY_17112025.txt")
    output_path = os.path.join(current_dir, "SCHMSTRPHY_17112025.csv")
    
    convert_txt_to_csv(input_path, output_path)
