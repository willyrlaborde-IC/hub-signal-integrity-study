"""Compare two {"m","k","v"} outputs: python3 compare.py a.jsonl b.jsonl. Exits 1 if any value differs by more than 1e-4."""
import json
import sys


def read(path):
    with open(path, encoding="utf-8") as fh:
        return {(d["m"], d["k"]): float(d["v"]) for d in map(json.loads, fh)}


a, b = read(sys.argv[1]), read(sys.argv[2])
diff = [(k, a.get(k), b.get(k)) for k in sorted(a.keys() | b.keys())
        if k not in a or k not in b or abs(a[k] - b[k]) > 1e-4]
exact = sum(1 for k in a.keys() & b.keys() if a[k] == b[k])
print(f"{len(a.keys() & b.keys())} values in common, {exact} identical, {len(diff)} differences")
for k, x, y in diff:
    print("  ", k, x, y)
sys.exit(1 if diff else 0)
