"""
debug_nov2025_worker.py
Regenerates buy_hold_top20_two_stage_nov2025.xlsx directly (no subprocess).
Run with:  python debug_nov2025_worker.py
"""
import gc
import glob
import logging
import os
import sys

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from monthly20_buy_hold_pipeline_std import (
    BUY_HOLD_BENCHMARK_FILE,
    BUY_HOLD_OUTPUT_FOLDER,
    BUY_HOLD_RESULT_FILE_NOV2025,
    generate_buy_hold_file,
)

# ── Locate master file ────────────────────────────────────────────────────────
# Use the most recently modified master file so we always pick the one that
# matches the latest pipeline run (avoids picking an old _25_stocks_results
# folder when we ran with top_n=20).
def find_master_file(base_folder):
    candidates = glob.glob(
        os.path.join(base_folder, '*_stocks_results', 'master_momentum_summary.xlsx')
    )
    if not candidates:
        return None
    # Prefer the most recently written master file
    return max(candidates, key=os.path.getmtime)

MASTER_FILE = find_master_file(BUY_HOLD_OUTPUT_FOLDER)
if MASTER_FILE is None:
    raise FileNotFoundError(
        "master_momentum_summary.xlsx not found inside " + BUY_HOLD_OUTPUT_FOLDER +
        "\nRun the full pipeline first so the master file exists."
    )

# Safety check: confirm the master has top_n=20
import pandas as pd
_sample = pd.read_excel(MASTER_FILE, usecols=['Real_Rank'])
_max_rank = int(_sample['Real_Rank'].max())
logging.info("Master file     : %s", MASTER_FILE)
logging.info("Max Real_Rank   : %d  (expected 20)", _max_rank)
logging.info("Output file     : %s", BUY_HOLD_RESULT_FILE_NOV2025)

if _max_rank != 20:
    logging.warning(
        "Max Real_Rank is %d, not 20!  "
        "The master file might be from a top_n=%d run.  "
        "Re-run the full pipeline (monthly20_buy_hold_pipeline_std.py) first.",
        _max_rank, _max_rank,
    )
    sys.exit(1)

kwargs = dict(
    input_file=MASTER_FILE,
    output_folder=BUY_HOLD_OUTPUT_FOLDER,
    result_file=BUY_HOLD_RESULT_FILE_NOV2025,
    benchmark_file=BUY_HOLD_BENCHMARK_FILE,
    start_date='2025-11-01',
    inception_date='2025-11-11',
    equity_allocation=75,
    gold_allocation=25,
    show_plot=False,
    export_benchmark=False,
)

try:
    generate_buy_hold_file(**kwargs)
    logging.info("SUCCESS - file saved to: %s", BUY_HOLD_RESULT_FILE_NOV2025)
except Exception:
    logging.exception("FAILED - full traceback:")
    sys.exit(1)
finally:
    gc.collect()
