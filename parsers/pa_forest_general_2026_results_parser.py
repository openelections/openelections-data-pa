#!/usr/bin/env python3
"""Parse Forest County PA 2026 General: transposed XLSX workbook ("Final
Results"); rows are candidates, columns are precincts, contests are separated
by a title row and a repeated precinct-name header row.

    Governor and Lieutenant Governor                 (title row, col0)
             Barnett Green ... Tionesta Borough Totals  (header row)
    Josh Shapiro, Austin Davis (D)   49  57  ... 93  718
    SCATTERED                         0   0  ...  0    0

The "Totals" column is skipped. No registered-voters or breakdown data.
Governor tickets are cut to the gubernatorial candidate.

Usage:
    python parsers/pa_forest_general_2026_results_parser.py <input.xlsx> <out.csv>
"""
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa_electionware_general_2026 import statewide_handler  # noqa: E402


def main():
    xl, out = sys.argv[1:3]
    import pandas as pd
    df = pd.read_excel(xl, header=None, dtype=str)
    grid = [[("" if pd.isna(c) else str(c).strip()) for c in row] for row in df.itertuples(index=False)]
    rows = []
    precincts = {}
    office, dist = None, ""
    for row in grid:
        first = row[0] if row else ""
        rest = row[1:]
        numeric = [c for c in rest if c.replace(",", "").replace(".", "").isdigit() and c]
        if not first and not numeric:
            # header row: precinct names in cols without numbers next to them
            names = [(i + 1, c) for i, c in enumerate(rest) if c and c != "Totals"]
            # exclude the turnout column if present (non-name numeric col)
            precincts = {i: n for i, n in names}
            continue
        if not numeric:
            t = first
            sw = statewide_handler(" ".join(t.upper().split()))
            if sw:
                office, dist = sw
            else:
                office, dist = t.title(), ""
            continue
        # candidate/scattered row
        name = first
        party = ""
        m = re.search(r"\(([^)]+)\)\s*$", name)
        if m:
            tag = m.group(1).upper().strip()
            name = name[: m.start()].strip()
            party = {"DEMOCRATIC": "DEM", "REPUBLICAN": "REP", "LIBERTARIAN": "LIB",
                     "D": "DEM", "R": "REP", "LIB": "LIB", "(D": "DEM", "(R": "REP",
                     "(LIB": "LIB", "DEM": "DEM", "GREEN": "GRN"}.get(tag, "")
        if name.upper() == "SCATTERED":
            cand, party = "Write-ins", ""
        elif office == "Governor":
            cand = re.sub(r",.*$", "", name).strip()
        else:
            cand = name
        for i, prec in precincts.items():
            v = row[i] if i < len(row) else ""
            if not str(v).replace(",", "").isdigit():
                continue
            rows.append(dict(county="Forest", precinct=prec, office=office, district=dist,
                             party=party, candidate=cand, votes=int(str(v).replace(",", ""))))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["county", "precinct", "office", "district", "party", "candidate", "votes"])
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
