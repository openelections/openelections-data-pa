#!/usr/bin/env python3
"""Parse Lehigh County PA 2026 General precinct CSV export.

Source: ``Lehigh County Precincts_13.csv`` (Precinct, Contest Name, Candidate
Name, Votes, Voter Turnout; two preamble lines). Candidates carry a leading
party code ("DEM Shapiro / Davis"); Governor candidates are printed as last
names only and are expanded to the full names printed by other 2026 reports.
The export has no vote-method breakdown and no registered-voter / ballots-cast
figures, so only the 7 base columns are written. Contest names are truncated by
the export ("... in the 7th Congressional Dist") and are mapped with the shared
2026 general statewide handler.

Usage: python parsers/pa_lehigh_general_2026_results_parser.py <Precincts.csv> <out.csv>
"""
import csv, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa_electionware_general_2026 import statewide_handler  # noqa: E402

GOV_FULL = {"SHAPIRO": "Josh Shapiro", "GARRITY": "Stacy Garrity", "KRAWCHUK": "Ken Krawchuk"}
PARTY = re.compile(r"^(DEM|REP|LIB|GRN|IND|CST|CON|NON)\s+(.+)$")


def main():
    src, out = sys.argv[1:3]
    lines = open(src, encoding="utf-8-sig").read().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("Precinct,"))
    rows = []
    for r in csv.DictReader(lines[start:]):
        off, dist = (statewide_handler(r["Contest Name"]) or (" ".join(r["Contest Name"].split()), ""))
        cand = r["Candidate Name"].strip()
        party = ""
        m = PARTY.match(cand)
        if m:
            party, cand = m.group(1), m.group(2).strip()
        if cand.lower() in ("write-in", "write in"):
            cand = "Write-ins"
        elif off == "Governor":
            cand = re.sub(r"\s*/.*$", "", cand)
            cand = GOV_FULL.get(cand.upper(), cand)
        elif cand.upper() in ("YES", "NO"):
            cand = cand.capitalize()
        rows.append(dict(county="Lehigh", precinct=r["Precinct"].strip(), office=off, district=dist,
                         party=party, candidate=cand, votes=int(r["Votes"].replace(",", ""))))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["county", "precinct", "office", "district", "party", "candidate", "votes"])
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
