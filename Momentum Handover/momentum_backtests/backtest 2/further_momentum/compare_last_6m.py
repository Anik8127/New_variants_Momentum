"""
compare_last_6m.py
Compares performance of past ~6 months (Nov 2025 – May 2026) for:
  - 1yr Lookback strategy
  - 6m V4 Reward/Risk strategy

Uses two approaches:
  1. Sliced from full Apr-2023 history files (isolates recent 6m window)
  2. The dedicated Nov-2025 worker output files (live recent-period portfolios)
"""
import pandas as pd
import numpy as np

FURTHER = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2\further_momentum"
VER2    = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2\MOMENTUM_VER2"

# Nov 2025 cutoff for "past 6 months"
WINDOW_START = pd.Timestamp('2025-11-11')

FILES = {
    # Sliced from full Apr-2023 history  →  shows last-6m window of the same portfolio
    "1yr  — last 6m (sliced Apr23 file)":
        (f"{FURTHER}\\buy_hold_1yr_v1_Apr2023.csv",    WINDOW_START),
    "V4 6m — last 6m (sliced Apr23 file)":
        (f"{VER2}\\buy_hold_top20_two_stage_v4_reward_risk.csv", WINDOW_START),

    # Dedicated Nov-2025 worker outputs  →  portfolios constructed from Nov-2025 scores
    "1yr  — Nov2025 worker":
        (f"{FURTHER}\\buy_hold_1yr_v1_Nov2025.csv",    None),
    "V4 6m — Nov2025 worker":
        (f"{VER2}\\buy_hold_top20_two_stage_nov2025_v4_reward_risk.csv", None),
}

TRADING_DAYS = 252

def calc_metrics(filepath, label, start_date=None):
    df = pd.read_csv(filepath, parse_dates=['Date'])
    nav = (
        df.groupby('Date')['Total_Portfolio_Value'].first()
        .sort_index()
        .dropna()
    )
    if start_date:
        nav = nav[nav.index >= start_date]
    if nav.empty or len(nav) < 5:
        return None

    nav = nav / nav.iloc[0] * 100   # re-base to 100 at window start

    total_ret = (nav.iloc[-1] / nav.iloc[0] - 1) * 100
    n_years   = (nav.index[-1] - nav.index[0]).days / 365.25
    cagr      = ((nav.iloc[-1] / nav.iloc[0]) ** (1 / n_years) - 1) * 100 if n_years > 0 else 0
    daily_ret = nav.pct_change().dropna()
    ann_vol   = daily_ret.std() * np.sqrt(TRADING_DAYS) * 100
    sharpe    = cagr / ann_vol if ann_vol > 0 else 0
    roll_max  = nav.cummax()
    max_dd    = ((nav - roll_max) / roll_max * 100).min()
    calmar    = abs(cagr / max_dd) if max_dd != 0 else 0
    period    = f"{nav.index[0].date()} → {nav.index[-1].date()}"

    return {
        'Strategy': label,
        'Period': period,
        'Total Ret %': round(total_ret, 2),
        'CAGR %': round(cagr, 2),
        'Ann Vol %': round(ann_vol, 2),
        'Sharpe': round(sharpe, 3),
        'Max DD %': round(max_dd, 2),
        'Calmar': round(calmar, 3),
    }

rows = []
for label, (fp, cut) in FILES.items():
    try:
        r = calc_metrics(fp, label, start_date=cut)
        if r:
            rows.append(r)
    except Exception as e:
        print(f"[SKIP] {label}: {e}")

df_out = pd.DataFrame(rows)
pd.set_option('display.max_colwidth', 45)
pd.set_option('display.width', 130)

print()
print("=" * 120)
print("  LAST-6-MONTH PERFORMANCE COMPARISON  (Nov 2025 – May 2026)")
print("=" * 120)
print()
print("── Method A: Sliced from full Apr-2023 history (same portfolio, recent window) ──")
print(df_out[df_out['Strategy'].str.contains('sliced')].to_string(index=False))
print()
print("── Method B: Dedicated Nov-2025 worker (portfolio re-scored from Nov-2025) ──")
print(df_out[df_out['Strategy'].str.contains('worker')].to_string(index=False))
print()
print("── Delta (1yr minus V4) ──")
rows_a = df_out[df_out['Strategy'].str.contains('sliced')].set_index('Strategy')
rows_b = df_out[df_out['Strategy'].str.contains('worker')].set_index('Strategy')
for rows_grp, tag in [(rows_a, "sliced"), (rows_b, "worker")]:
    key_1yr = [k for k in rows_grp.index if '1yr' in k]
    key_v4  = [k for k in rows_grp.index if 'V4' in k]
    if key_1yr and key_v4:
        r1 = rows_grp.loc[key_1yr[0]]
        r2 = rows_grp.loc[key_v4[0]]
        for col in ['Total Ret %', 'CAGR %', 'Sharpe', 'Max DD %']:
            delta = r1[col] - r2[col]
            sign  = '+' if delta >= 0 else ''
            print(f"  [{tag}] 1yr vs V4 → {col}: {sign}{round(delta, 3)}")
        print()
