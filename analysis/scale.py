"""Jeu synthétique pour le benchmark : python3 scale.py <src> <dst> <k>.

Chaque repo réel est cloné k fois sous un nouvel hub_oid et un nouveau repo_id ; les valeurs et les horaires
ne changent pas. Les parts, médianes et quantiles restent donc ceux du jeu réel, et les comptes sont multipliés par k.
Les données générées restent locales, comme data/.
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
