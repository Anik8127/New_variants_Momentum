"""
debug_fullhistory_worker.py
Regenerates buy_hold_top20_two_stage.xlsx directly (no subprocess).
Run with:  python debug_fullhistory_worker.py
"""
import gc
import logging
import os
import sys

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from monthly20_buy_hold_pipeline_std import (
    BUY_HOLD_BENCHMARK_FILE,
    BUY_HOLD_OUTPUT_FOLDER,
    BUY_HOLD_RESULT_FILE,
    generate_buy_hold_file,
)

# Auto-detect master file (supports both _20_ and _25_ stock folders)
def find_master_file(base_folder):
    for entry in os.listdir(base_folder):
        candidate = os.path.join(base_folder, entry, 'master_momentum_summary.xlsx')
        if os.path.isfile(candidate):
            return candidate
    return None

MASTER_FILE = find_master_file(BUY_HOLD_OUTPUT_FOLDER)
if MASTER_FILE is None:
    raise FileNotFoundError(
        "master_momentum_summary.xlsx not found inside " + BUY_HOLD_OUTPUT_FOLDER +
        "\nRun the full pipeline first so the master file exists."
    )

logging.info("Master file : %s", MASTER_FILE)
logging.info("Output file : %s", BUY_HOLD_RESULT_FILE)

kwargs = dict(
    input_file=MASTER_FILE,
    output_folder=BUY_HOLD_OUTPUT_FOLDER,
    result_file=BUY_HOLD_RESULT_FILE,
    benchmark_file=BUY_HOLD_BENCHMARK_FILE,
    start_date='2023-04-01',
    inception_date='2023-04-01',
    equity_allocation=75,
    gold_allocation=25,
    show_plot=False,
    export_benchmark=True,
)

try:
    generate_buy_hold_file(**kwargs)
    logging.info("SUCCESS - file saved to: %s", BUY_HOLD_RESULT_FILE)
except Exception:
    logging.exception("FAILED - full traceback:")
    sys.exit(1)
finally:
    gc.collect()
