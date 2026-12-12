#!/usr/bin/env python3
"""Parse Lancaster County PA 2026 General: "Detailed Results Report"
(precinct blocks with a single TOTAL column).

Layout:
    0100 City 1
    Statistics
                             TOTAL
    Ballots Cast                 371
    Voter Registration           649
    Voter Turnout                57.16 %
     GOVERNOR AND LIEUTENANT GOVERNOR
     Vote For 1
                             TOTAL
    Josh Shapiro Austin Davis    338
    Write-In                         0
    SCATTERED                        0
    Total Votes Cast             370

No party codes; run work2026g/assign_party.py afterwards. Governor tickets are
cut to the gubernatorial candidate; Write-In + SCATTERED rows aggregate into
one Write-ins row per contest.

Usage:
    python parsers/pa_lancaster_general_2026_results_parser.py <input.pdf> <out.csv>
"""
import csv
import re
import subprocess
import sys

TICKET_MATES = re.compile(r"\s+(AUSTIN DAVIS|JASON RICHEY|JOHN THOMAS)\s*$", re.I)
DATA = re.compile(r"^(.+?)\s+([\d,]+)\s*$")
OFFICE_HINT = re.compile(r"^(GOVERNOR AND LIEUTENANT GOVERNOR|REPRESENTATIVE IN CONGRESS"
                         r"|SENATOR IN THE GENERAL ASSEMBLY|REPRESENTATIVE IN THE GENERAL ASSEMBLY|COUNTYWIDE REFERENDUM)")


def office_of(ln: str):
    m = re.search(r"(\d+)(?:ST|ND|RD|TH)\s+DISTRICT", ln, re.I)
    dist = str(int(m.group(1))) if m else ""
    up = ln.upper()
    if up.startswith("GOVERNOR"):
        return "Governor", ""
    if up.startswith("REPRESENTATIVE IN CONGRESS"):
        return "U.S. House", dist
    if up.startswith("SENATOR"):
        return "State Senate", dist
    if up.startswith("REPRESENTATIVE"):
        return "State House", dist
    return "Referendum", ""


def main():
    pdf, out = sys.argv[1:3]
    text = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    L = [l.strip() for l in text.replace("\f", "\n").split("\n")]
    rows = []
    precinct = office = dist = None
    wr: dict = {}
    for ln in L:
        if not ln or ln == "TOTAL" or ln == "TOTALS" or ln == "Statistics":
            continue
        if ln.startswith("Lancaster County") or ln.startswith("2026 General") or ln.startswith("November"):
            continue
        if re.match(r"^\d{4}(-\w+)?\s+\S", ln):
            precinct = ln.strip()  # keep the code (matches primary naming)
            office = dist = None
            continue
        if OFFICE_HINT.match(ln):
            office, dist = office_of(ln)
            continue
        if ln.lower().startswith("vote for"):
            continue
        if re.match(r"^(Ballots Cast|Voter Registration|Voter Turnout)", ln):
            m = DATA.match(ln)
            if m and precinct and not ln.lower().startswith("voter turnout"):
                if ln.startswith("Ballots Cast"):
                    rows.append(dict(county="Lancaster", precinct=precinct, office="Ballots Cast",
                                     district="", party="", candidate="", votes=int(m.group(2).replace(",", ""))))
                else:
                    rows.append(dict(county="Lancaster", precinct=precinct, office="Registered Voters",
                                     district="", party="", candidate="", votes=int(m.group(2).replace(",", ""))))
            continue
        m = DATA.match(ln)
        if not m or not office:
            continue
        name, v = m.group(1).strip(), int(m.group(2).replace(",", ""))
        up = name.upper()
        if up.startswith("TOTAL VOTES CAST"):
            continue
        if up == "WRITE-IN" or up == "SCATTERED":
            wr[(precinct, office, dist)] = wr.get((precinct, office, dist), 0) + v
            continue
        if up in ("OVERVOTE", "OVERVOTES", "UNDERVOTE", "UNDERVOTES") or up.startswith(("OVER VOTES", "UNDER VOTES")):
            rows.append(dict(county="Lancaster", precinct=precinct, office=office, district=dist,
                             party="", candidate=name.title() if up in ("OVERVOTE", "UNDERVOTE") else (
                                 "Overvotes" if up.startswith("OVER") else "Undervotes"), votes=v))
            continue
        if office == "Governor":
            name = re.sub(r"\s*/.*$", "", name)
            name = TICKET_MATES.sub("", name).strip()
        if up in ("YES", "NO"):
            name = up.capitalize()
        rows.append(dict(county="Lancaster", precinct=precinct, office=office, district=dist,
                         party="", candidate=name, votes=v))
    for (p, o, d), v in wr.items():
        rows.append(dict(county="Lancaster", precinct=p, office=o, district=d,
                         party="", candidate="Write-ins", votes=v))
    cols = ["county", "precinct", "office", "district", "party", "candidate", "votes"]
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}")


if __name__ == "__main__":
    main()
