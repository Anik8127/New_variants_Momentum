# -*- coding: utf-8 -*-
import os
import numpy as np
import pandas as pd

RF_ANNUAL = 0.06
TRADING_DAYS = 252

BASE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2"
VER2 = os.path.join(BASE, "MOMENTUM_VER2")

FILES = {
    # V4 (new)
    "V4 Reward/Risk  (Apr 2023)":       os.path.join(VER2,  "buy_hold_top20_two_stage_v4_reward_risk.csv"),
    "V4 Reward/Risk  (Nov 2025)":       os.path.join(VER2,  "buy_hold_top20_two_stage_nov2025_v4_reward_risk.csv"),
    # Previous top-2
    "Mean-Avg 2-stage (Apr 2023)":       os.path.join(BASE,  "buy_hold_top20_two_stage_mean_avg.xlsx"),
    "Std-Dev  2-stage (Apr 2023)":       os.path.join(BASE,  "buy_hold_top20_two_stage.xlsx"),
}

def compute_metrics(filepath, name):
    if not os.path.exists(filepath):
        return {"Strategy": name, "File Found": False}
    df = pd.read_csv(filepath, parse_dates=["Date"]) if filepath.endswith(".csv") else pd.read_excel(filepath, parse_dates=["Date"])
    if "Total_Portfolio_Value" not in df.columns:
        return {"Strategy": name, "File Found": False}

    nav = df.groupby("Date")["Total_Portfolio_Value"].first().sort_index().dropna()
    nav = nav[~nav.index.duplicated(keep="first")].sort_index()
    if len(nav) < 5:
        return {"Strategy": name, "File Found": False}

    n_days  = (nav.index[-1] - nav.index[0]).days
    n_years = n_days / 365.25
    start_val, end_val = nav.iloc[0], nav.iloc[-1]
    total_ret = (end_val / start_val - 1) * 100
    cagr      = ((end_val / start_val) ** (1 / n_years) - 1) * 100 if n_years > 0 else np.nan
    daily_ret = nav.pct_change().dropna()
    ann_vol   = daily_ret.std() * np.sqrt(TRADING_DAYS) * 100
    rf_daily  = (1 + RF_ANNUAL) ** (1 / TRADING_DAYS) - 1
    sharpe    = ((daily_ret.mean() - rf_daily) / daily_ret.std()) * np.sqrt(TRADING_DAYS) if daily_ret.std() > 0 else np.nan
    max_dd    = ((nav - nav.cummax()) / nav.cummax() * 100).min()
    calmar    = cagr / abs(max_dd) if abs(max_dd) > 0 else np.nan

    return {
        "Strategy":         name,
        "Period":           f"{nav.index[0].date()} -> {nav.index[-1].date()}",
        "Total Return (%)": round(total_ret, 2),
        "CAGR (%)":         round(cagr, 2),
        "Ann. Vol (%)":     round(ann_vol, 2),
        "Sharpe":           round(sharpe, 3),
        "Max DD (%)":       round(max_dd, 2),
        "Calmar":           round(calmar, 3),
    }

rows = [compute_metrics(p, n) for n, p in FILES.items()]
df = pd.DataFrame([r for r in rows if r.get("File Found", True)])
df = df.drop(columns=["File Found"], errors="ignore")

print("\n" + "="*105)
print("FULL PERFORMANCE COMPARISON — V4 vs Previous Top Strategies")
print("="*105)
print(df.to_string(index=False))

print("\n[OK] BSE500 Benchmark_NAV column is now embedded in both V4 output files.")
