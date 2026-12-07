"""When the public downloads counter refreshed: one line per poll interval, then the batch bounds.

Usage: python analysis/hunt/refreshes.py [data/polls] [data/hunt] [--all]
--all lifts the pilot window (E56) and reads every poll in the folder.
A batch is an interval where downloads changed in at least half of the repo pairs (download_refreshes).
Output holds counts and UTC times only, never a repo id.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import MIN_GROUP, PILOT_LAST_POLL, Data, iso, load, load_salt, pairs  # noqa: E402


def intervals(data: Data) -> list[tuple[float, float, int, int]]:
    """(start, end, pairs whose downloads changed, pairs) per consecutive poll interval."""
    counts = [[0, 0] for _ in data.polls[1:]]
    for _rp, i, a, b in pairs(data):
        counts[i][1] += 1
        counts[i][0] += a.downloads != b.downloads
    return [(data.polls[i], data.polls[i + 1], m, n) for i, (m, n) in enumerate(counts)]


def batches(rows: list[tuple[float, float, int, int]], share: float = 0.5) -> list[tuple[float, float]]:
    """(last poll before, first poll after) for each interval that counts as a batch refresh."""
    return [(s, e) for s, e, m, n in rows if n >= MIN_GROUP and m / n >= share]


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    polls = args[0] if args else "data/polls"
    outdir = args[1] if len(args) > 1 else "data/hunt"
    data = load(polls, load_salt(os.path.join(outdir, "salt")), until=None if "--all" in argv else PILOT_LAST_POLL)
    rows = intervals(data)
    print(f"{len(data.polls)} polls, {len(rows)} intervals")
    for s, e, m, n in rows:
        print(f"{iso(s)} -> {iso(e)}  changed {m}/{n}" + (f" ({100 * m / n:.0f}%)" if n else ""))
    found = batches(rows)
    for k, (s, e) in enumerate(found, 1):
        print(f"batch {k}: between {iso(s)} and {iso(e)}")
    for (s1, e1), (s2, e2) in zip(found, found[1:]):
        print(f"gap: {(s2 - e1) / 3600:.1f} h to {(e2 - s1) / 3600:.1f} h")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
