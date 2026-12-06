"""Synthetic data set for the benchmark: python3 scale.py <src> <dst> <k>.

Each real repo is cloned k times under a new hub_oid and a new repo_id; values and timestamps
do not change. Shares, medians and quantiles therefore stay those of the real set, and counts are multiplied by k.
The generated data stays local, like data/.
"""
import glob
import json
import os
import sys

src, dst, k = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(dst, exist_ok=True)
for path in sorted(glob.glob(os.path.join(src, "*.jsonl"))):
    with open(path, encoding="utf-8") as fh, open(os.path.join(dst, os.path.basename(path)), "w", encoding="utf-8") as out:
        rows = [json.loads(line) for line in fh]
        for c in range(k):
            for r in rows:
                r2 = dict(r, hub_oid=f"{c:06x}{r['hub_oid'][6:]}", repo_id=f"{r['repo_id']}-c{c}")
                out.write(json.dumps(r2) + "\n")
