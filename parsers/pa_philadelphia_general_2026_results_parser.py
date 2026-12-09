#!/usr/bin/env python3
"""Parse Philadelphia County PA 2026 General precinct results (xlsx).

Source: ``Philadelphia County General Totals 2026 General.xlsx`` with two
sheets sharing a wide layout (one column per candidate, header text like
"REPRESENTATIVE IN CONGRESS \\n2ND DISTRICT\\nBRENDAN F BOYLE DEM"):

  * ``Totals``  - one row per precinct (votes, Public Count, Registration)
  * ``By_Type`` - one row per precinct x vote method (Election Day /
    Mail Votes / Provisional)

``votes`` comes from Totals; election_day / mail / provisional from By_Type
(a missing method row = 0). The script verifies the three methods sum to the
Totals value for every cell and reports any mismatch. Registered Voters
(Registration - Total) and Ballots Cast (Public Count - Total) come from Totals.
Candidate party is the trailing party token of the header; "Write-in" columns
become ``Write-ins``; "QUESTION #n YES/NO" columns become office
"Question #n" with candidates Yes/No. Governor "A & B" tickets are cut to the
gubernatorial candidate. Three non-precinct rows ("2nd/3rd/5th Congressional": 661 ballots with
U.S. House votes only, no registration) are kept as pseudo-precincts with
Ballots Cast and their non-zero candidate rows, so the file's countywide sums
equal the sheet's COUNTY TOTALS row. The COUNTY TOTALS row is skipped.

Usage: python parsers/pa_philadelphia_general_2026_results_parser.py <in.xlsx> <out.csv>
"""
import csv, re, sys
from collections import defaultdict
import openpyxl

PREC = re.compile(r"^\d\d-\d\d$")
CONG = re.compile(r"^\d(?:st|nd|rd|th) Congressional$")
PARTIES = {"DEM", "REP", "LIB", "GRN", "IND", "TIP", "CST", "CON", "NON", "ASP"}


def parse_header(h):
    t = " ".join(str(h).split())
    m = re.match(r"^QUESTION #(\d+)\s+(YES|NO)$", t, re.I)
    if m:
        return ("Question #" + m.group(1), "", "", m.group(2).capitalize())
    m = re.match(r"^GOVERNOR AND LIEUTENANT GOVERNOR\s+(.+)$", t)
    if m:
        office, dist, rest = "Governor", "", m.group(1)
    else:
        m = re.match(r"^(REPRESENTATIVE IN CONGRESS|SENATOR IN THE GENERAL ASSEMBLY|REPRESENTATIVE IN THE GENERAL ASSEMBLY)\s+(\d+)(?:ST|ND|RD|TH)\s+DISTRICT\s+(.+)$", t)
        if not m:
            return None
        office = {"REPRESENTATIVE IN CONGRESS": "U.S. House", "SENATOR IN THE GENERAL ASSEMBLY": "State Senate",
                  "REPRESENTATIVE IN THE GENERAL ASSEMBLY": "State House"}[m.group(1)]
        dist, rest = str(int(m.group(2))), m.group(3)
    if rest.lower() == "write-in":
        return (office, dist, "", "Write-ins")
    toks = rest.split()
    party = toks[-1] if toks[-1] in PARTIES else ""
    name = " ".join(toks[:-1] if party else toks)
    if office == "Governor":
        name = re.sub(r"\s*&.*$", "", name)
    return (office, dist, party, name)


def main():
    src, out = sys.argv[1:3]
    wb = openpyxl.load_workbook(src, read_only=True, data_only=True)
    tot = list(wb["Totals"].iter_rows(values_only=True))
    byt = list(wb["By_Type"].iter_rows(values_only=True))
    heads = tot[0]
    spec = {i: parse_header(h) for i, h in enumerate(heads) if i >= 9}
    bad = [heads[i] for i, s in spec.items() if s is None]
    if bad:
        sys.exit(f"unparsed headers: {bad}")
    meth = defaultdict(dict)
    for r in byt[1:]:
        if r[0] and (PREC.match(str(r[0])) or CONG.match(str(r[0]))):
            meth[r[0]][r[1]] = r
    rows, mism = [], 0
    for r in tot[1:]:
        p = r[0]
        cong = bool(p and CONG.match(str(p)))
        if not (p and (PREC.match(str(p)) or cong)):
            continue
        if not cong:
            rows.append(dict(county="Philadelphia", precinct=p, office="Registered Voters", district="", party="",
                             candidate="", votes=r[2], election_day="", mail="", provisional=""))
        bm = meth[p]
        rows.append(dict(county="Philadelphia", precinct=p, office="Ballots Cast", district="", party="", candidate="",
                         votes=r[1], election_day=(bm.get("Election Day") or [0, 0, 0])[2],
                         mail=(bm.get("Mail Votes") or [0, 0, 0])[2], provisional=(bm.get("Provisional") or [0, 0, 0])[2]))
        for i, (off, dist, party, cand) in spec.items():
            v = int(r[i] or 0)
            if cong and v == 0:
                continue
            ed = int((bm.get("Election Day") or [0] * (i + 2))[i + 1] or 0)
            ml = int((bm.get("Mail Votes") or [0] * (i + 2))[i + 1] or 0)
            pv = int((bm.get("Provisional") or [0] * (i + 2))[i + 1] or 0)
            if ed + ml + pv != v:
                mism += 1
            rows.append(dict(county="Philadelphia", precinct=p, office=off, district=dist, party=party, candidate=cand,
                             votes=v, election_day=ed, mail=ml, provisional=pv))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["county", "precinct", "office", "district", "party", "candidate", "votes",
                                           "election_day", "mail", "provisional"])
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} rows across {len({r['precinct'] for r in rows})} precincts to {out}; method-sum mismatches: {mism}")


if __name__ == "__main__":
    main()
