#!/usr/bin/env python3
"""Drop the district-total rows (empty county) from the 2000-2012 era
special-election county files.

Those files carry per-county rows for each contest plus, for multi-county
districts, a trailing summary block per candidate with an empty county.
The empty county fails the missing_values data test, and the summary rows
are either derivable from (or inconsistent with) the per-county rows
above them, so they are removed rather than fabricated a county.

Usage: python fix_specials.py [file ...]
"""
import csv
import sys


def clean(path):
    with open(path) as f:
        rows = list(csv.DictReader(f))
    kept = [r for r in rows if r["county"].strip()]
    if len(kept) == len(rows):
        return 0, len(rows)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["candidate", "office", "district",
                                          "party", "county", "votes", "winner"])
        w.writeheader()
        w.writerows(kept)
    return len(rows) - len(kept), len(rows)


if __name__ == "__main__":
    for path in sys.argv[1:]:
        removed, total = clean(path)
        print(f"{path}: removed {removed} of {total} rows")
