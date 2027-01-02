#!/usr/bin/env python3
"""Parse 2026 Dominion-style "Statement of Votes Cast" crosstabs (pdftotext -layout).

Profiles: columbia_general, bradford_general, columbia_primary.

Each contest is a block starting at a "Jurisdiction Wide" line and ending at its
"Total" row; contests appear in the order listed in the profile. Row layout:
  general: reg total (votes pct)*(n candidates + write-in)
  primary: reg ballots turnout% reg total (votes pct)*(n + write-in) over under
Every parsed row is checked (candidate votes sum to total) and each contest's
precinct sums are checked against its printed Total row.

Usage: pa_sovc_crosstab_2026_parser.py <profile> <input.pdf> <output.csv>
"""

import csv
import re
import subprocess
import sys
from pathlib import Path

FIELDNAMES = ["county", "precinct", "office", "district", "party", "candidate", "votes"]
NUM = re.compile(r"^(\d[\d,]*|-)$")
PCT = re.compile(r"^(\d[\d,]*\.\d\d%|-)$")

GOV3 = [("Josh Shapiro/Austin Davis", "DEM"), ("Stacy Garrity/Jason Richey", "REP"),
        ("Ken Krawchuk/John", "LIB")]
HOUSE9 = [("Rachel Wallace", "DEM"), ("Dan Meuser", "REP")]


def c(office, district, cands, party_label=""):
    return {"office": office, "district": district, "candidates": cands}


PROFILES = {
    "columbia_general": {
        "county": "Columbia", "primary": False,
        "contests": [
            c("Governor", "", GOV3),
            c("U.S. House", "9", HOUSE9),
            c("State House", "109", [("Justin C. Hummel", "DEM"), ("Robert Leadbeter", "REP")]),
        ],
    },
    "bradford_general": {
        "county": "Bradford", "primary": False,
        "contests": [
            c("Governor", "", GOV3),
            c("U.S. House", "9", HOUSE9),
            c("State House", "68", [("Quentin Gee", "DEM"), ("Clint Owlett", "REP")]),
            c("State House", "110", [("Pamela J. Hemann", "DEM"), ("Tina Pickett", "REP"),
                                     ("Casey McPherson", "WI"), ("Ryan Decker", "WI")]),
        ],
    },
    "columbia_primary": {
        "county": "Columbia", "primary": True,
        "contests": [
            c("Governor", "", [("Josh Shapiro", "DEM")]),
            c("Governor", "", [("Stacy Garrity", "REP")]),
            c("Lieutenant Governor", "", [("Austin Davis", "DEM")]),
            c("Lieutenant Governor", "", [("John Ventre", "REP"), ("Jason Richey", "REP")]),
            c("U.S. House", "9", [("Rachel Wallace", "DEM")]),
            c("U.S. House", "9", [("Dan Meuser", "REP")]),
            c("State House", "109", [("Justin C. Hummel", "DEM")]),
            c("State House", "109", [("Robert Leadbeter", "REP")]),
            c("Member of Democratic State Committee", "19", [("Jessica Brittain", "DEM")]),
            c("Member of Republican State Committee", "19", [("John Wilmington", "REP"),
                                                              ("Linda Quodomine", "REP")]),
        ],
    },
}


def to_int(tok):
    return 0 if tok == "-" else int(tok.replace(",", ""))


def parse_row(tokens, ncols, primary):
    """Return (name, ballots, total, [votes per column]) or None if not a data row."""
    n_pairs = ncols  # candidates + write-in
    if primary:
        need = 3 + 2 + 2 * n_pairs + 2
        kinds = ["n", "n", "p", "n", "n"] + ["n", "p"] * n_pairs + ["n", "n"]
    else:
        need = 2 + 2 * n_pairs
        kinds = ["n", "n"] + ["n", "p"] * n_pairs
    if len(tokens) <= need:
        return None
    vals = tokens[-need:]
    for v, k in zip(vals, kinds):
        if not (NUM if k == "n" else PCT).match(v):
            return None
    name = " ".join(tokens[:-need])
    if primary:
        ballots, total, body = to_int(vals[1]), to_int(vals[4]), vals[5:5 + 2 * n_pairs]
    else:
        ballots, total, body = None, to_int(vals[1]), vals[2:]
    return name, ballots, total, [to_int(x) for x in body[0::2]]


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in PROFILES:
        sys.exit(__doc__)
    prof = PROFILES[sys.argv[1]]
    text = subprocess.run(["pdftotext", "-layout", sys.argv[2], "-"],
                          check=True, capture_output=True, text=True).stdout
    contests = prof["contests"]
    county = prof["county"]
    rows, errors = [], []
    ci = -1
    sums = grand = None
    ballots_seen = {}
    for line in text.splitlines():
        s = line.strip()
        if s == "Jurisdiction Wide":
            ci += 1
            if ci >= len(contests):
                errors.append("more contest blocks than configured")
                break
            ncols = len(contests[ci]["candidates"]) + 1
            sums, grand = [0] * ncols, None
            continue
        if ci < 0 or ci >= len(contests) or sums is None:
            continue
        r = parse_row(s.split(), ncols, prof["primary"])
        if r is None:
            continue
        name, ballots, total, vals = r
        con = contests[ci]
        if name == "Total":
            diffs = [(i, a, b) for i, (a, b) in enumerate(zip(sums, vals)) if a != b]
            if diffs:
                errors.append(f"{con['office']} {con['district']}: precinct sums != Total row {diffs}")
            print(f"{con['office']} {con['district']} {[x[1] for x in con['candidates']]}: "
                  f"{'MISMATCH' if diffs else 'ok'} total={vals}")
            sums = None
            continue
        if sum(vals) != total:
            errors.append(f"{con['office']} {name}: candidates {sum(vals)} != total {total}")
        for i, v in enumerate(vals):
            sums[i] += v
        if ballots is not None and name not in ballots_seen:
            ballots_seen[name] = ballots
            rows.append({"county": county, "precinct": name, "office": "Ballots Cast",
                         "district": "", "party": "", "candidate": "", "votes": ballots})
        # In primaries each contest block belongs to one party, so its write-in
        # column carries the contest party; general write-ins stay party-less.
        wi_party = con["candidates"][0][1] if prof["primary"] else ""
        names = con["candidates"] + [("Write-in", wi_party)]
        for (cand, party), v in zip(names, vals):
            rows.append({"county": county, "precinct": name, "office": con["office"],
                         "district": con["district"], "party": party,
                         "candidate": cand, "votes": v})
    if ci + 1 != len(contests):
        errors.append(f"found {ci + 1} contest blocks, expected {len(contests)}")
    with open(sys.argv[3], "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDNAMES)
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows to {sys.argv[3]}")
    for e in errors:
        print("ERROR:", e)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
