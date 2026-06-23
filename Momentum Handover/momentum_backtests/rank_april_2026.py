"""
Simple FIP ranking script — April 2026
Lookback: past 6 months of EOD price data from today.
Ranks all Nifty 500 stocks and writes a CSV.
"""

import os
import time
import logging
from datetime import date

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta
from truedata import TD_hist

# ── CONFIG ───────────────────────────────────────────────────────────────────
UNIVERSE_FILE = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\Momentum Handover\Ticker_Master.xlsx"
OUTPUT_DIR    = r"C:\Users\anike\Desktop\Ocean_dev\Momentum Handover\momentum_backtests"
OUTPUT_FILE   = os.path.join(OUTPUT_DIR, "fip_ranking_april_2026.csv")

LOOKBACK_MONTHS = 6          # rolling lookback in months
TRUEDATA_USER   = "tdwsf695"
TRUEDATA_PASS   = "ocean@695"
# ─────────────────────────────────────────────────────────────────────────────

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


def fetch_prices(symbol_list: list, duration: str = "8 M") -> pd.DataFrame:
    """Fetch EOD close prices for all symbols from TrueData."""
    td = TD_hist(TRUEDATA_USER, TRUEDATA_PASS)
    frames = []
    errors = []

    for ticker in symbol_list:
        try:
            df = td.get_historic_data([ticker], duration=duration, bar_size="EOD")
            df["Ticker"] = ticker

            # normalise column names
            col_map = {}
            for col in df.columns:
                if col.lower() in ("timestamp", "datetime", "date"):
                    col_map[col] = "Date"
                elif col.lower() == "close":
                    col_map[col] = "Close"
            df = df.rename(columns=col_map)

            if "Date" in df.columns and "Close" in df.columns:
                frames.append(df[["Date", "Ticker", "Close"]])
            time.sleep(0.1)
        except Exception as exc:
            logging.error(f"Failed to fetch {ticker}: {exc}")
            errors.append(ticker)

    if errors:
        logging.warning(f"Skipped {len(errors)} tickers: {errors}")

    if not frames:
        raise RuntimeError("No price data fetched. Check TrueData credentials and connectivity.")

    data = pd.concat(frames, ignore_index=True)
    data["Date"] = pd.to_datetime(data["Date"])
    data.drop_duplicates(subset=["Date", "Ticker"], inplace=True)
    return data


def compute_fip_ranking(prices_all: pd.DataFrame, lookback_start: pd.Timestamp, lookback_end: pd.Timestamp) -> pd.DataFrame:
    """Apply FIP ranking logic over the given date window."""
    window = prices_all.loc[
        (prices_all.index >= lookback_start) & (prices_all.index <= lookback_end)
    ].copy()

    window.dropna(axis=1, how="all", inplace=True)

    # Monthly momentum: (product of monthly close/open changes) - 1
    monthclose  = window.groupby(window.index.strftime("%Y-%m")).tail(1)
    monthstart  = window.groupby(window.index.strftime("%Y-%m")).head(1)
    monthstart.index = monthclose.index
    monchange   = (monthclose - monthstart) / monthstart
    momentum    = ((monchange + 1).product() - 1) * 100   # in %

    # Daily return stats
    daily_ret       = window.pct_change(fill_method=None)
    positivechange  = (daily_ret[daily_ret > 0].count() / daily_ret.count()) * 100
    negativechange  = (daily_ret[daily_ret < 0].count() / daily_ret.count()) * 100
    current_price   = window.ffill().iloc[-1].rename("Current_Price")

    result = pd.concat([positivechange, negativechange, momentum, current_price], axis=1, join="inner")
    result.columns = ["Positive", "Negative", "Momentum", "Current_Price"]
    result = result.reset_index().rename(columns={"index": "Ticker"})

    # FIP: only for stocks with positive momentum
    result["Rank_Mom"] = result["Momentum"].rank(method="min", ascending=False)
    result["FIP"] = result.apply(
        lambda row: row["Negative"] - row["Positive"] if row["Momentum"] > 0 else np.nan,
        axis=1,
    )

    result.dropna(subset=["FIP"], inplace=True)
    result["FIP_rank"]      = result["FIP"].rank(method="first", ascending=True)
    result["Combined_Rank"] = result["Rank_Mom"] + result["FIP_rank"]

    result.sort_values(by=["Combined_Rank", "Momentum"], ascending=[True, False], inplace=True)
    result["Overall_Rank"] = range(1, len(result) + 1)

    return result.reset_index(drop=True)


def main():
    today           = pd.Timestamp(date.today())
    lookback_start  = today - relativedelta(months=LOOKBACK_MONTHS)
    lookback_end    = today

    logging.info(f"Ranking date: {today.date()} | Lookback: {lookback_start.date()} → {lookback_end.date()}")

    # Load universe from Ticker Master
    universe = pd.read_excel(UNIVERSE_FILE)[["Ticker", "Sector", "Industry", "Market Cap"]]
    # Tickers in Ticker Master carry a .NS suffix; strip it for TrueData
    universe["TD_Ticker"] = universe["Ticker"].str.replace(r"\.NS$", "", regex=True)
    symbol_list = universe["TD_Ticker"].tolist()
    logging.info(f"Universe size: {len(symbol_list)} stocks")

    # Fetch prices (8 M to ensure 6 full months of trading data)
    logging.info("Fetching price data from TrueData…")
    raw_data = fetch_prices(symbol_list, duration="8 M")

    # Pivot to wide format
    prices_all = raw_data.pivot(index="Date", columns="Ticker", values="Close").sort_index()

    # Compute FIP ranking (uses TD_Ticker / stripped names)
    logging.info("Computing FIP rankings…")
    ranked = compute_fip_ranking(prices_all, lookback_start, lookback_end)

    # Merge Sector / Industry from Ticker Master (join on stripped ticker)
    ranked = pd.merge(ranked, universe[["TD_Ticker", "Ticker", "Sector", "Industry", "Market Cap"]],
                      left_on="Ticker", right_on="TD_Ticker", how="left")
    # Replace the stripped ticker column with the original .NS ticker
    ranked["Ticker"] = ranked["Ticker_y"].fillna(ranked["Ticker_x"])
    ranked.drop(columns=["Ticker_x", "Ticker_y", "TD_Ticker"], inplace=True)

    # Reorder columns
    cols_order = ["Overall_Rank", "Ticker", "Sector", "Industry", "Market Cap",
                  "Momentum", "Positive", "Negative",
                  "FIP", "FIP_rank", "Rank_Mom", "Combined_Rank", "Current_Price"]
    ranked = ranked[[c for c in cols_order if c in ranked.columns]]

    ranked.to_csv(OUTPUT_FILE, index=False)
    logging.info(f"Saved {len(ranked)} ranked stocks → {OUTPUT_FILE}")
    print(ranked.head(25).to_string(index=False))


if __name__ == "__main__":
    main()
