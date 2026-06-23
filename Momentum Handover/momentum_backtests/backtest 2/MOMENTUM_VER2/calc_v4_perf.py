# -*- coding: utf-8 -*-
import os
import numpy as np
import pandas as pd

RF_ANNUAL = 0.06          # 6 % risk-free rate
TRADING_DAYS = 252

def compute_metrics(filepath: str, name: str) -> dict:
    if not os.path.exists(filepath):
        return {"Strategy": name, "File Found": False}

    if filepath.endswith(".csv"):
        df = pd.read_csv(filepath, parse_dates=["Date"])
    else:
        df = pd.read_excel(filepath, parse_dates=["Date"])

    if "Total_Portfolio_Value" not in df.columns:
        return {"Strategy": name, "File Found": False, "Error": "Missing Total_Portfolio_Value"}

    # Aggregate per date
    nav = df.groupby("Date")["Total_Portfolio_Value"].first().sort_index().dropna()

    if nav.empty or len(nav) < 5:
        return {"Strategy": name, "File Found": False}

    # Align to unique trading days
    nav = nav[~nav.index.duplicated(keep="first")].sort_index()

    start_val = nav.iloc[0]
    end_val   = nav.iloc[-1]
    n_days    = (nav.index[-1] - nav.index[0]).days
    n_years   = n_days / 365.25

    total_return = (end_val / start_val - 1) * 100
    cagr         = ((end_val / start_val) ** (1 / n_years) - 1) * 100 if n_years > 0 else np.nan

    daily_ret = nav.pct_change().dropna()
    ann_vol   = daily_ret.std() * np.sqrt(TRADING_DAYS) * 100
    rf_daily  = (1 + RF_ANNUAL) ** (1 / TRADING_DAYS) - 1
    sharpe    = ((daily_ret.mean() - rf_daily) / daily_ret.std()) * np.sqrt(TRADING_DAYS) if daily_ret.std() > 0 else np.nan

    # Drawdown
    rolling_max = nav.cummax()
    drawdown    = (nav - rolling_max) / rolling_max * 100
    max_dd      = drawdown.min()          # most negative value
    calmar      = cagr / abs(max_dd) if abs(max_dd) > 0 else np.nan

    return {
        "Strategy":           name,
        "File Found":         True,
        "Start Date":         nav.index[0].date().strftime('%Y-%m-%d'),
        "End Date":           nav.index[-1].date().strftime('%Y-%m-%d'),
        "Days":               n_days,
        "Total Return (%)":   round(total_return, 2),
        "CAGR (%)":           round(cagr, 2),
        "Ann. Vol (%)":       round(ann_vol, 2),
        "Sharpe":             round(sharpe, 3),
        "Max Drawdown (%)":   round(max_dd, 2),
        "Calmar":             round(calmar, 3),
    }

def main():
    filepath = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2\MOMENTUM_VER2\buy_hold_top20_two_stage_v4_reward_risk.csv"
    res = compute_metrics(filepath, "v4 (Reward/Risk)")
    
    print("\n==========================================================================================")
    print("STRATEGY PERFORMANCE COMPARISON")
    print("==========================================================================================")
    for k, v in res.items():
        if k != "File Found":
            print(f"{k:>20} : {v}")

if __name__ == "__main__":
    main()
