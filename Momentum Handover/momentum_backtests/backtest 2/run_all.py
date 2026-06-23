import subprocess
import sys

scripts = [
    "monthly20_buy_hold_pipeline_dd.py",
    "monthly20_buy_hold_pipeline_equal_weight.py",
    "monthly20_buy_hold_pipeline_mean_avg.py",
    "monthly20_buy_hold_pipeline_neg_avg.py",
    "monthly20_buy_hold_pipeline_std.py",
    "monthly25_buy_hold_pipeline_v2.py"
]

print("Starting scripts...")
processes = []
for script in scripts:
    p = subprocess.Popen([sys.executable, script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    processes.append((script, p))

for script, p in processes:
    stdout, _ = p.communicate()
    print(f"--- {script} finished with code {p.returncode} ---")
    print(stdout)
    if p.returncode != 0:
        print(f"Error in {script}!")

print("All scripts finished.")
