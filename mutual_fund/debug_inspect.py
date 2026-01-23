import pandas as pd
import os

def debug_inseperable():
    file_path = r"C:\Users\anike\Desktop\Ocean_dev\mutual_fund\inseperable.csv"
    if not os.path.exists(file_path):
        print("File not found")
        return
    
    df = pd.read_csv(file_path)
    print("Comment Counts:")
    print(df['Comment'].value_counts())
    
    print("\nSamples per Comment:")
    for comment in df['Comment'].unique():
        print(f"\n--- {comment} ---")
        samples = df[df['Comment'] == comment][['Scheme Name', 'ISIN']].head(3)
        print(samples)

if __name__ == "__main__":
    debug_inseperable()
