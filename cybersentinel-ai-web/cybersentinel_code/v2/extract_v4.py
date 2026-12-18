"""Arg-driven flow extractor for the v4 rounds. Run INSIDE the victim VM with the nids-env venv:
   ~/nids-env/bin/python ~/extract_v4.py <pcap> <attack_log.csv> <round_no> <out.csv>
Needs features_v2.py, dataset.py, plugins.py in the same folder.
"""
import os, sys
import pandas as pd
from nfstream import NFStreamer
import dataset as ds
from plugins import EndOnRstFin

pcap, log_path, N, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]

log = pd.read_csv(log_path)
print(f"Round {N}: attack log has {len(log)} rows:", list(log.label))

flows = NFStreamer(source=pcap, statistical_analysis=True, idle_timeout=5, active_timeout=30,
                   n_dissections=0, udps=EndOnRstFin()).to_pandas()
flows = flows[flows.src_ip.str.startswith("10.10.10.")].reset_index(drop=True)   # labnet only
table = ds.make_table(flows, log, round_no=N)
os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
table.to_csv(out, index=False)

print(f"\nSaved {out}: {len(table)} flows x {table.shape[1]} columns")
print("\nFlows per label:\n" + table.label.value_counts().to_string())
print("\nFlows per source IP:\n" + table.src_ip.value_counts().to_string())
print("\nAttack-window check (0 attacker flows = a step did not run or clocks differ):")
print(ds.attack_window_report(table, log).to_string(index=False))
