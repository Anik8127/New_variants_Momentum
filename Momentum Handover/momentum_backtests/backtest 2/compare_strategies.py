# -*- coding: utf-8 -*-
"""
compare_strategies.py
---------------------
Reads the already-generated buy-hold output files (CSV/XLSX) for each of the
6 strategies in run_all.py and computes key performance metrics so we can rank
them without re-running the heavy live-data pipelines.

Metrics computed (using full-history files where available):
  - Total Return (%)
  - CAGR (%)
  - Annualised Volatility (%)
  - Sharpe Ratio  (rf = 6% p.a.)
  - Max Drawdown (%)
  - Calmar Ratio  (CAGR / |Max Drawdown|)
"""

import os
import numpy as np
import pandas as pd

# ── File map ──────────────────────────────────────────────────────────────────
BASE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests\backtest 2"

STRATEGIES = {
    "DD (Downside-Dev)":         os.path.join(BASE, "buy_hold_top20_dd.xlsx"),
    "Equal-Weight (3-factor)":   os.path.join(BASE, "buy_hold_top20_equal_weight.csv"),
    "Mean-Avg (2-stage)":        os.path.join(BASE, "buy_hold_top20_two_stage_mean_avg.xlsx"),
    "Neg-Avg (2-stage)":         os.path.join(BASE, "buy_hold_top20_two_stage_neg_avg.csv"),
    "Std-Dev (2-stage)":         os.path.join(BASE, "buy_hold_top20_two_stage.xlsx"),
    "Top-25 Neg-Dev (v2)":       os.path.join(BASE, "buy_hold_top20.xlsx"),
}

RF_ANNUAL = 0.06          # 6 % risk-free rate
TRADING_DAYS = 252


def load_nav(filepath: str) -> pd.Series:
    """Load Total_Portfolio_Value as a date-indexed Series, deduplicated."""
    if not os.path.exists(filepath):
        return pd.Series(dtype=float, name="nav")

    if filepath.endswith(".csv"):
        df = pd.read_csv(filepath, parse_dates=["Date"])
    else:
        df = pd.read_excel(filepath, parse_dates=["Date"])

    if "Total_Portfolio_Value" not in df.columns:
        return pd.Series(dtype=float, name="nav")

    # Aggregate per date (sum across tickers already done in the file, but
    # duplicate rows may exist — take the first occurrence per date)
    daily = (
        df.groupby("Date")["Total_Portfolio_Value"].first()
        .sort_index()
        .dropna()
    )
    return daily


def compute_metrics(nav: pd.Series, name: str) -> dict:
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
        "Start Date":         nav.index[0].date(),
        "End Date":           nav.index[-1].date(),
        "Days":               n_days,
        "Total Return (%)":   round(total_return, 2),
        "CAGR (%)":           round(cagr, 2),
        "Ann. Vol (%)":       round(ann_vol, 2),
        "Sharpe":             round(sharpe, 3),
        "Max Drawdown (%)":   round(max_dd, 2),
        "Calmar":             round(calmar, 3),
    }


def main():
    rows = []
    for name, path in STRATEGIES.items():
        nav = load_nav(path)
        metrics = compute_metrics(nav, name)
        rows.append(metrics)
        status = "OK" if metrics.get("File Found") else "MISSING"
        print(f"[{status}] {name}: {path}")

    df = pd.DataFrame(rows)

    # Separate found vs missing
    found  = df[df["File Found"] == True].copy()
    missing = df[df["File Found"] != True][["Strategy"]].copy()

    if found.empty:
        print("[!] No output files found. Run the strategy scripts first.")
        return

    # -- Rankings --------------------------------------------------------------
    display_cols = [
        "Strategy", "Start Date", "End Date",
        "Total Return (%)", "CAGR (%)", "Ann. Vol (%)",
        "Sharpe", "Max Drawdown (%)", "Calmar",
    ]
    found_display = found[display_cols].copy()

    # Composite score: rank by Sharpe + CAGR + Calmar (higher = better), then sum
    for col in ["Sharpe", "CAGR (%)", "Calmar"]:
        found_display[f"_rank_{col}"] = found_display[col].rank(ascending=False, method="min")
    found_display["_composite_rank"] = (
        found_display["_rank_Sharpe"] +
        found_display["_rank_CAGR (%)"] +
        found_display["_rank_Calmar"]
    )
    found_display = found_display.sort_values("_composite_rank")

    rank_cols = [c for c in found_display.columns if c.startswith("_")]
    found_display.drop(columns=rank_cols, inplace=True)

    print("\n" + "=" * 90)
    print("STRATEGY PERFORMANCE COMPARISON  (sorted by composite rank: Sharpe + CAGR + Calmar)")
    print("=" * 90)
    print(found_display.to_string(index=False))

    if not missing.empty:
        print(f"[!] Missing output files for: {', '.join(missing['Strategy'].tolist())}")
        print("   Run run_all.py to generate them.\n")

    # -- Top 2 -----------------------------------------------------------------
    top2 = found_display.head(2)
    print("\n" + "=" * 90)
    print("*** TOP 2 BEST STRATEGIES ***")
    print("=" * 90)
    for rank_idx, (_, row) in enumerate(top2.iterrows(), start=1):
        print(f"\n  #{rank_idx}  {row['Strategy']}")
        print(f"       Total Return : {row['Total Return (%)']:>8.2f}%")
        print(f"       CAGR         : {row['CAGR (%)']:>8.2f}%")
        print(f"       Ann. Vol     : {row['Ann. Vol (%)']:>8.2f}%")
        print(f"       Sharpe       : {row['Sharpe']:>8.3f}")
        print(f"       Max Drawdown : {row['Max Drawdown (%)']:>8.2f}%")
        print(f"       Calmar       : {row['Calmar']:>8.3f}")


if __name__ == "__main__":
    main()
