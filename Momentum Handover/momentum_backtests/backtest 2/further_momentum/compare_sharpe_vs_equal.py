import pandas as pd
import numpy as np

def analyze_portfolio(file_path, name):
    try:
        df = pd.read_csv(file_path)
    except Exception as e:
        print(f"Error reading {file_path}: {e}")
        return None
        
    if 'Date' not in df.columns or 'Total_Portfolio_Value' not in df.columns:
        print(f"Missing required columns in {file_path}")
        return None

    df['Date'] = pd.to_datetime(df['Date'])
    
    # Calculate daily total portfolio value
    daily_val = df.groupby('Date')['Total_Portfolio_Value'].first()
    
    if daily_val.empty:
        return None

    # Calculate metrics
    initial_val = daily_val.iloc[0]
    final_val = daily_val.iloc[-1]
    total_return = (final_val - initial_val) / initial_val * 100
    
    # Annualized return
    days = (daily_val.index[-1] - daily_val.index[0]).days
    years = days / 365.25
    cagr = ((final_val / initial_val) ** (1 / years) - 1) * 100 if years > 0 else 0
    
    # Drawdown
    running_max = daily_val.cummax()
    drawdown = (daily_val - running_max) / running_max * 100
    max_drawdown = drawdown.min()
    
    # Daily returns for Sharpe Ratio
    daily_returns = daily_val.pct_change().dropna()
    mean_daily_ret = daily_returns.mean()
    std_daily_ret = daily_returns.std()
    
    # Annualized Volatility and Sharpe (assuming risk-free rate = 0)
    ann_volatility = std_daily_ret * np.sqrt(252) * 100
    sharpe_ratio = (mean_daily_ret / std_daily_ret) * np.sqrt(252) if std_daily_ret > 0 else 0

    return {
        'Name': name,
        'Initial Value': initial_val,
        'Final Value': final_val,
        'Total Return (%)': total_return,
        'CAGR (%)': cagr,
        'Max Drawdown (%)': max_drawdown,
        'Ann. Volatility (%)': ann_volatility,
        'Sharpe Ratio': sharpe_ratio
    }

def main():
    print("=== Comparison: Equal Weight vs Sharpe Weight (Apr 2023 Inception) ===")
    old_stats = analyze_portfolio("buy_hold_1yr_v1_Apr2023_equal_weight.csv", "Equal Weight")
    new_stats = analyze_portfolio("buy_hold_1yr_v1_Apr2023.csv", "Sharpe Weight")
    
    if old_stats and new_stats:
        metrics = ['Initial Value', 'Final Value', 'Total Return (%)', 'CAGR (%)', 'Max Drawdown (%)', 'Ann. Volatility (%)', 'Sharpe Ratio']
        
        # Create a dataframe for nice printing
        comparison = pd.DataFrame([old_stats, new_stats])
        comparison.set_index('Name', inplace=True)
        print("\n", comparison[metrics].round(2).to_string())
        
        diff = comparison.loc['Sharpe Weight'] - comparison.loc['Equal Weight']
        print("\n=== Difference (Sharpe - Equal) ===")
        print(diff[metrics].round(2).to_string())
    else:
        print("Could not compare due to missing files or data.")

if __name__ == "__main__":
    main()
