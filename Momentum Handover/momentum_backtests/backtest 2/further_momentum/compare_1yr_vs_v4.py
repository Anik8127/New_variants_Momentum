"""
compare_1yr_vs_v4.py
Compares 1yr lookback strategy vs 6m V4 strategy performance.
"""
import pandas as pd
import numpy as np

BASE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2\further_momentum"
V4_BASE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2\MOMENTUM_VER2"

FILES = {
    "1yr lookback  (Apr 2023)": f"{BASE}\\buy_hold_1yr_v1_Apr2023.csv",
    "1yr lookback  (Nov 2025)": f"{BASE}\\buy_hold_1yr_v1_Nov2025.csv",
    "V4 6m Reward/Risk (Apr 2023)": f"{V4_BASE}\\buy_hold_top20_two_stage_v4_reward_risk.csv",
    "V4 6m Reward/Risk (Nov 2025)": f"{V4_BASE}\\buy_hold_top20_two_stage_nov2025_v4_reward_risk.csv",
}

TRADING_DAYS = 252

def calc_metrics(filepath, label):
    df = pd.read_csv(filepath, parse_dates=['Date'])
    nav = (
        df.groupby('Date')['Total_Portfolio_Value'].first()
        .sort_index()
        .dropna()
    )
    if nav.empty:
        return None
    nav = nav / nav.iloc[0] * 100    # normalise to 100

    total_ret   = (nav.iloc[-1] / nav.iloc[0] - 1) * 100
    n_years     = (nav.index[-1] - nav.index[0]).days / 365.25
    cagr        = ((nav.iloc[-1] / nav.iloc[0]) ** (1 / n_years) - 1) * 100 if n_years > 0 else 0
    daily_ret   = nav.pct_change().dropna()
    ann_vol     = daily_ret.std() * np.sqrt(TRADING_DAYS) * 100
    sharpe      = (cagr / ann_vol) if ann_vol > 0 else 0
    roll_max    = nav.cummax()
    drawdown    = (nav - roll_max) / roll_max * 100
    max_dd      = drawdown.min()
    calmar      = abs(cagr / max_dd) if max_dd != 0 else 0
    period      = f"{nav.index[0].date()} -> {nav.index[-1].date()}"

    return {
        'Strategy': label,
        'Period': period,
        'Total Return (%)': round(total_ret, 2),
        'CAGR (%)': round(cagr, 2),
        'Ann. Vol (%)': round(ann_vol, 2),
        'Sharpe': round(sharpe, 3),
        'Max DD (%)': round(max_dd, 2),
        'Calmar': round(calmar, 3),
    }

rows = []
for label, fp in FILES.items():
    try:
        r = calc_metrics(fp, label)
        if r:
            rows.append(r)
    except Exception as e:
        print(f"[SKIP] {label}: {e}")

df = pd.DataFrame(rows)
pd.set_option('display.max_colwidth', 50)
pd.set_option('display.width', 130)
print("\n" + "="*115)
print("PERFORMANCE COMPARISON — 1-Year Lookback vs 6-Month V4 (Reward/Risk)")
print("="*115)
print(df.to_string(index=False))
print()
